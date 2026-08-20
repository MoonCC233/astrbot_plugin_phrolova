"""多人房间状态机：群内双人实时竞技。

规则（复刻原网页多人模式，共鸣者）：
- 两人对战，建房者选局制 BO1 / BO3 / BO5。
- 先猜中者赢一局，先达局数者胜整场。
- 共鸣者每局限时 1 分 30 秒，每人 4 次猜测。
- 限时未中 = 平局，进入下一回合；主动退出 = 逃逸，立刻判负。
- 自己猜测完整显示；对手猜测仅见底色（角色名打码为 ***）。
- 积分结算：BO1 ±10 / BO3 ±30 / BO5 ±50；平局不计分；逃逸判负。

实现上每个房间维护两名玩家的独立猜测状态，并持有一个 asyncio 计时任务，
超时回调将本局判为平局并推进下一局。房间销毁时取消计时任务避免悬挂协程。
"""

import asyncio
import time
from dataclasses import dataclass, field
from enum import Enum
from typing import Callable, Dict, List, Optional, Tuple

from .core import (
    CompareResult,
    MAX_GUESSES,
    compare,
    draw_target,
    normalize_name,
    render_feedback_line,
)
from .data import Character

# 局制 -> 胜场所需局数 / 单局积分差
BO_TARGETS = {"BO1": 1, "BO3": 2, "BO5": 3}
BO_SCORE_DELTA = {"BO1": 10, "BO3": 30, "BO5": 50}

ROUND_SECONDS = 90  # 共鸣者每局限时 1 分 30 秒（可被配置覆盖）


class RoomStatus(str, Enum):
    WAITING = "waiting"  # 等待对手加入
    PLAYING = "playing"  # 对战中
    FINISHED = "finished"  # 已结束


@dataclass
class PlayerRound:
    """单名玩家在某一局中的状态。"""

    user_id: str
    target: Character
    max_guesses: int = MAX_GUESSES
    guesses: List[Tuple[str, CompareResult]] = field(default_factory=list)
    won_round: bool = False

    @property
    def remaining(self) -> int:
        return self.max_guesses - len(self.guesses)

    @property
    def has_remaining(self) -> bool:
        return self.remaining > 0 and not self.won_round

    def masked_feedback(self) -> List[str]:
        """对手可见：仅底色行（角色名打码）。"""
        lines = []
        for name, result in self.guesses:
            # 复用渲染但覆盖名字为 ***
            line = render_feedback_line("***", result)
            lines.append(line)
        return lines


@dataclass
class Room:
    room_id: str
    group_id: str
    owner_id: str
    bo: str = "BO3"
    status: RoomStatus = RoomStatus.WAITING
    players: Dict[str, PlayerRound] = field(default_factory=dict)
    scores: Dict[str, int] = field(default_factory=dict)  # 累计胜负局数
    round_index: int = 0  # 当前第几局（从 0 计）
    timer_task: Optional[asyncio.Task] = None
    on_timeout: Optional[Callable] = None  # 由外部注入的超时回调（推进下一局）
    escape_winner: Optional[str] = None  # 逃逸时的胜者（对手）
    created_at: float = field(default_factory=time.time)

    # ---- 房间基础操作 ----
    def is_full(self) -> bool:
        return len(self.players) >= 2

    def add_player(self, user_id: str, target: Character, max_guesses: int = MAX_GUESSES) -> None:
        self.players[user_id] = PlayerRound(
            user_id=user_id, target=target, max_guesses=max_guesses
        )
        self.scores.setdefault(user_id, 0)

    def opponent_of(self, user_id: str) -> Optional[str]:
        for uid in self.players:
            if uid != user_id:
                return uid
        return None

    def needed_wins(self) -> int:
        return BO_TARGETS.get(self.bo, 2)

    def start_round(self) -> None:
        """为本局重新抽题（双方独立谜底，公平且互不可见）。"""
        self.round_index += 1
        for pr in self.players.values():
            pr.target = draw_target()
            pr.guesses = []
            pr.won_round = False

    def cancel_timer(self) -> None:
        if self.timer_task is not None and not self.timer_task.done():
            self.timer_task.cancel()


@dataclass
class GuessOutcome:
    ok: bool
    error: Optional[str] = None
    result: Optional[CompareResult] = None
    char_name: Optional[str] = None
    round_won: bool = False  # 本次猜测是否直接赢下本局
    match_won: bool = False  # 本次赢局是否导致整场胜利
    winner_id: Optional[str] = None


class RoomManager:
    """内存多人房间管理器。"""

    def __init__(self, round_seconds: int = ROUND_SECONDS, max_guesses: int = MAX_GUESSES) -> None:
        self._rooms: Dict[Tuple[str, str], Room] = {}
        self._user_room: Dict[Tuple[str, str], str] = {}  # (group,user) -> room_id
        self._global_lock = asyncio.Lock()
        self.round_seconds = round_seconds
        self.max_guesses = max_guesses

    def _key(self, group_id: str, room_id: str) -> Tuple[str, str]:
        return (group_id, room_id)

    def _user_key(self, group_id: str, user_id: str) -> Tuple[str, str]:
        return (group_id or "private", user_id)

    def get(self, group_id: str, room_id: str) -> Optional[Room]:
        return self._rooms.get(self._key(group_id, room_id))

    def get_by_user(self, group_id: str, user_id: str) -> Optional[Room]:
        rid = self._user_room.get(self._user_key(group_id, user_id))
        if rid is None:
            return None
        return self._rooms.get(self._key(group_id, rid))

    async def create(self, group_id: str, owner_id: str, bo: str = "BO3") -> Room:
        async with self._global_lock:
            # 若已在其它房间，先清理
            existing = self.get_by_user(group_id, owner_id)
            if existing is not None:
                await self._destroy(existing)
            rid = f"r_{owner_id}"
            room = Room(room_id=rid, group_id=group_id, owner_id=owner_id, bo=bo)
            room.add_player(owner_id, draw_target(), max_guesses=self.max_guesses)
            self._rooms[self._key(group_id, rid)] = room
            self._user_room[self._user_key(group_id, owner_id)] = rid
            return room

    async def join(self, group_id: str, user_id: str, room_id: str) -> Tuple[Optional[Room], Optional[str]]:
        """加入房间。返回 (room, error)。error 为 None 表示成功。"""
        async with self._global_lock:
            room = self.get(group_id, room_id)
            if room is None:
                return None, "房间不存在或已解散，请确认房间号。"
            if room.status != RoomStatus.WAITING:
                return None, "该房间已开始对战，无法加入。"
            if user_id == room.owner_id:
                return None, "你不能加入自己创建的房间。"
            if self.get_by_user(group_id, user_id) is not None:
                return None, "你已在其它房间中，请先退出。"
            if room.is_full():
                return None, "房间已满（仅限 2 人）。"
            room.add_player(user_id, draw_target(), max_guesses=self.max_guesses)
            self._user_room[self._user_key(group_id, user_id)] = room.room_id
            return room, None

    async def begin(self, group_id: str, user_id: str) -> Tuple[Optional[Room], Optional[str]]:
        """房主开始对战（需 2 人）。会启动首局与计时。"""
        async with self._global_lock:
            room = self.get_by_user(group_id, user_id)  # 经由 _user_room 反查房间号
            if room is None:
                return None, "你还没有创建房间。"
            if room.owner_id != user_id:
                return None, "只有房主可以开始对战。"
            if not room.is_full():
                return None, "房间还差 1 人，等对手加入后再开始。"
            room.status = RoomStatus.PLAYING
            room.start_round()
            self._schedule_timer(room)
            return room, None

    async def guess(self, group_id: str, user_id: str, name: str) -> GuessOutcome:
        # 整个比对 / 计分 / 回合推进 / 整场结算均在全局锁内原子执行，
        # 避免两名玩家并发猜测相互覆盖 scores / round_index 或重复推进回合。
        async with self._global_lock:
            room = self.get_by_user(group_id, user_id)
            if room is None:
                return GuessOutcome(ok=False, error="你不在任何房间中。")
            if room.status != RoomStatus.PLAYING:
                return GuessOutcome(ok=False, error="房间尚未开始对战。")
            pr = room.players.get(user_id)
            if pr is None:
                return GuessOutcome(ok=False, error="你不在该房间中。")
            if pr.won_round:
                return GuessOutcome(ok=False, error="你已猜中本局，等待对手或下一局～")
            if not pr.has_remaining:
                return GuessOutcome(ok=False, error="你本局猜测次数已用完，等待对手或下一局～")

            char = normalize_name(name)
            if char is None:
                return GuessOutcome(ok=False, error=f"没找到角色「{name}」，请检查名称。")

            result = compare(char, pr.target)
            pr.guesses.append((char.name, result))

            outcome = GuessOutcome(ok=True, result=result, char_name=char.name)

            if result.all_match():
                pr.won_round = True
                room.scores[user_id] += 1
                outcome.round_won = True
                # 判断是否赢下整场
                if room.scores[user_id] >= room.needed_wins():
                    room.status = RoomStatus.FINISHED
                    room.cancel_timer()
                    outcome.match_won = True
                    outcome.winner_id = user_id
                else:
                    # 本局结束，进入下一局（取消旧计时，开新局）
                    room.cancel_timer()
                    self._next_round(room)
            elif not pr.has_remaining:
                # 该玩家本局次数耗尽但未中；若对手也已用完或未中则本局平局
                opp = room.opponent_of(user_id)
                opp_pr = room.players.get(opp) if opp else None
                if opp_pr is not None and not opp_pr.has_remaining and not opp_pr.won_round:
                    # 双方均用尽且无人猜中 -> 本局平局
                    room.cancel_timer()
                    self._next_round(room)

            return outcome

    def _next_round(self, room: Room) -> None:
        """进入下一局（平局或一方已胜本局后）。注意：调用方需持有锁或在协程内。"""
        room.start_round()
        self._schedule_timer(room)

    def _schedule_timer(self, room: Room) -> None:
        """安排本局限时任务；超时则本局平局并推进下一局。"""
        room.cancel_timer()
        seconds = self.round_seconds

        async def _timeout():
            await asyncio.sleep(seconds)
            # 超时：本局无人猜中 -> 平局，进下一局；若房间已结束则忽略
            if room.status != RoomStatus.PLAYING:
                return
            # 取消计时已在 next_round 中处理；此处直接推进
            self._advance_after_timeout(room)

        if room.on_timeout is not None:
            # on_timeout 由 main.py 注入，用于在超时后向群推送提示
            async def _wrapped():
                await asyncio.sleep(seconds)
                if room.status != RoomStatus.PLAYING:
                    return
                self._advance_after_timeout(room)
                try:
                    room.on_timeout(room)
                except Exception:
                    pass

            room.timer_task = asyncio.create_task(_wrapped())
        else:
            room.timer_task = asyncio.create_task(_timeout())

    def _advance_after_timeout(self, room: Room) -> None:
        if room.status != RoomStatus.PLAYING:
            return
        # 平局不计分，直接进入下一局（加锁防止与 guess 并发修改房间状态）
        # 注：此处为同步调用，使用事件循环线程内的锁需异步；改为协程更安全
        asyncio.create_task(self._advance_after_timeout_async(room))

    async def _advance_after_timeout_async(self, room: Room) -> None:
        async with self._global_lock:
            if room.status != RoomStatus.PLAYING:
                return
            room.start_round()
            self._schedule_timer(room)

    async def leave(self, group_id: str, user_id: str) -> Tuple[Optional[Room], bool, Optional[str]]:
        """玩家离开房间。返回 (room, is_owner_escape, opponent_id)。

        - 房主主动退出 = 逃逸，立刻判负（对手获胜，整场结束）。
        - 非房主退出（对战中）= 逃逸判负；WAITING 阶段退出仅离开。
        """
        async with self._global_lock:
            room = self.get_by_user(group_id, user_id)
            if room is None:
                return None, False, None
            opponent = room.opponent_of(user_id)
            is_owner_escape = user_id == room.owner_id
            # 对战进行中的退出均视为逃逸判负
            if room.status == RoomStatus.PLAYING and opponent is not None:
                room.status = RoomStatus.FINISHED
                room.cancel_timer()
                # 对手获胜（整场胜者记为 escape_winner）
                room.escape_winner = opponent
            await self._destroy(room)
            return room, is_owner_escape, opponent

    async def _destroy(self, room: Room) -> None:
        room.cancel_timer()
        key = self._key(room.group_id, room.room_id)
        self._rooms.pop(key, None)
        for uid in list(room.players.keys()):
            self._user_room.pop(self._user_key(room.group_id, uid), None)

    def compute_score_delta(self, room: Room) -> int:
        return BO_SCORE_DELTA.get(room.bo, 30)
