"""单人会话状态管理。

以 (group_id, user_id) 为键维护单人居状态。使用 per-key 的 asyncio.Lock
避免同一用户并发猜测竞态；不同用户之间互不阻塞。
"""

import asyncio
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Tuple

from .core import CompareResult, MAX_GUESSES, compare, draw_target, normalize_name
from .data import Character

# 群聊无 group_id 时用此占位（如私聊）
SOLO_GROUP = "private"


@dataclass
class SingleGame:
    target: Character
    max_guesses: int = MAX_GUESSES
    guesses: List[Tuple[str, CompareResult]] = field(default_factory=list)
    finished: bool = False
    won: bool = False

    @property
    def remaining(self) -> int:
        return self.max_guesses - len(self.guesses)

    @property
    def has_remaining(self) -> bool:
        return self.remaining > 0 and not self.finished


class StateManager:
    """内存单人局状态管理器（进程内单实例部署足够）。"""

    def __init__(self, max_guesses: int = MAX_GUESSES) -> None:
        self._games: Dict[Tuple[str, str], SingleGame] = {}
        self._locks: Dict[Tuple[str, str], asyncio.Lock] = {}
        self._global_lock = asyncio.Lock()
        self.max_guesses = max_guesses

    def _key(self, group_id: str, user_id: str) -> Tuple[str, str]:
        return (group_id or SOLO_GROUP, user_id)

    async def _lock_for(self, key: Tuple[str, str]) -> asyncio.Lock:
        async with self._global_lock:
            if key not in self._locks:
                self._locks[key] = asyncio.Lock()
            return self._locks[key]

    def get(self, group_id: str, user_id: str) -> Optional[SingleGame]:
        return self._games.get(self._key(group_id, user_id))

    async def start(self, group_id: str, user_id: str, exclude: Optional[Character] = None) -> SingleGame:
        key = self._key(group_id, user_id)
        lock = await self._lock_for(key)
        async with lock:
            game = SingleGame(target=draw_target(exclude=exclude), max_guesses=self.max_guesses)
            self._games[key] = game
            return game

    async def guess(self, group_id: str, user_id: str, name: str):
        """执行一次猜测。返回 (game, character, result, error)。

        error 为 None 表示成功；否则为友好提示字符串。
        """
        key = self._key(group_id, user_id)
        lock = await self._lock_for(key)
        async with lock:
            game = self._games.get(key)
            if game is None:
                return None, None, None, "你还没有开始游戏，发送「弗一把 开始」来开局～"
            if game.finished:
                return game, None, None, "本局已结束，发送「弗一把 开始」开新局～"
            if not game.has_remaining:
                return game, None, None, "猜测次数已用完，发送「弗一把 结束」揭晓答案或「弗一把 开始」开新局～"

            char = normalize_name(name)
            if char is None:
                return game, None, None, (
                    f"没找到角色「{name}」，请检查名称。可发送「弗一把 帮助」查看已知角色提示。"
                )

            result = compare(char, game.target)
            game.guesses.append((char.name, result))
            if result.all_match():
                game.finished = True
                game.won = True
            elif not game.has_remaining:
                game.finished = True  # 次数耗尽，本局失败结束
            return game, char, result, None

    async def end(self, group_id: str, user_id: str) -> Optional[SingleGame]:
        """结束并移除当前局，返回被结束的局（用于揭晓答案）。"""
        key = self._key(group_id, user_id)
        lock = await self._lock_for(key)
        async with lock:
            game = self._games.pop(key, None)
            if game is not None:
                game.finished = True
            return game
