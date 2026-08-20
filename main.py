"""弗一把 · AstrBot 插件入口。

将网页小游戏「鸣潮猜共鸣者」（类 Wordle）适配为 QQ 群文字指令游戏。
支持单人模式与群内双人实时竞技（含计时 / BO 局制 / 积分结算）。

指令（前缀可配置，默认「弗一把」，别名「phrolova」）：
  弗一把 开始          开始单人游戏（抽题）
  弗一把 猜 <角色名>   提交一次猜测
  弗一把 状态          查看当前进度 / 已猜历史
  弗一把 结束          放弃并揭晓答案
  弗一把 帮助          查看规则与指令
  —— 多人竞技 ——
  弗一把 建房 [BO1|BO3|BO5]   创建房间（默认 BO3）
  弗一把 加入 <房间号>        加入好友房间
  弗一把 开始对战             房主开始（需 2 人）
  弗一把 猜 <角色名>          对战中同样用「猜」提交
  弗一把 退出                 离开 / 解散房间（对战中视为逃逸判负）
  弗一把 房间                 查看房间状态
"""

from typing import AsyncGenerator

from astrbot.api import AstrBotConfig, logger
from astrbot.api.event import AstrMessageEvent, MessageEventResult, filter
from astrbot.api.star import Context, Star

from .game import (
    MAX_GUESSES,
    RoomManager,
    RoomStatus,
    StateManager,
    render_feedback_line,
    render_target_hint,
)


class PhrolovaPlugin(Star):
    def __init__(self, context: Context, config: AstrBotConfig):
        super().__init__(context)
        self.config = config

        # 读取配置项（带默认值），并下传给各管理器覆盖硬编码常量
        self.default_bo: str = str(config.get("default_bo", "BO3")).upper()
        if self.default_bo not in ("BO1", "BO3", "BO5"):
            self.default_bo = "BO3"
        self.round_seconds: int = int(config.get("round_seconds", 90))
        self.max_guesses: int = int(config.get("max_guesses", MAX_GUESSES))

        # 配置读取完成后再初始化管理器（依赖 self.max_guesses）
        self.state = StateManager(max_guesses=self.max_guesses)
        self.rooms = RoomManager(
            round_seconds=self.round_seconds,
            max_guesses=self.max_guesses,
        )

        # 多人模式计时超时后向群推送提示
        def _on_timeout(room):
            try:
                gid = room.group_id
                logger.info(
                    f"[弗一把] 房间超时平局 group={gid} room={room.room_id} "
                    f"round={room.round_index}"
                )
                umo = self._group_unified_origin(gid)
                if umo:
                    text = (
                        f"⏰ 房间 {room.room_id} 第 {room.round_index} 局超时，本局平局，进入下一局！\n"
                        f"当前比分：{self._score_text(room)}"
                    )
                    self.context.send_message(umo, text)
            except Exception:  # 推送失败不影响游戏
                pass

        self.rooms._on_timeout = _on_timeout

    # ---------------- 工具方法 ----------------
    def _extract_subcommand(self, event: AstrMessageEvent, args: object = None) -> str:
        """从原始消息文本中提取指令前缀之后的子命令串。

        优先使用 event.message_str（包含完整消息），截掉指令前缀「弗一把 /
        phrolova / 弗洛洛」后返回剩余文本。若 message_str 取不到，则回退到
        解析 args（兼容字符串或列表两种形态）。
        """
        try:
            raw = getattr(event, "message_str", None)
        except Exception:
            raw = None
        if raw:
            # 去掉行首的 @机器人 / 空格等，再匹配指令前缀
            text = raw.strip()
            # 去掉可能的 @机器人 前缀（形如 "@xxx "）
            if text.startswith("@"):
                idx = text.find(" ")
                if idx != -1:
                    text = text[idx + 1:].strip()
            prefixes = ("弗一把", "phrolova", "弗洛洛")
            for p in prefixes:
                if text == p:
                    return ""
                if text.startswith(p + " "):
                    return text[len(p) + 1:].strip()
                # 大小写不敏感匹配英文前缀
                if p.isascii() and text.lower().startswith(p.lower() + " "):
                    return text[len(p) + 1:].strip()
        # 回退：解析 args
        if args is None:
            return ""
        if isinstance(args, (list, tuple)):
            return " ".join(str(a) for a in args).strip()
        return str(args).strip()

    @staticmethod
    def _group_id(event: AstrMessageEvent) -> str:
        gid = event.get_group_id()
        return gid if gid else "private"

    @staticmethod
    def _user_id(event: AstrMessageEvent) -> str:
        return event.get_sender_id()

    @staticmethod
    def _user_name(event: AstrMessageEvent) -> str:
        # AstrBot 标准 API：get_sender_name() 获取昵称，get_sender_id() 获取 ID
        try:
            name = event.get_sender_name()
            if name:
                return name
        except Exception:
            pass
        return event.get_sender_id()

    def _group_unified_origin(self, group_id: str):
        """根据 group_id 构造 unified_msg_origin 以便主动推送。"""
        try:
            # 优先尝试从当前事件取模板；此处用最简单的 onebot 形式
            platform = self.config.get("platform", "aiocqhttp")
            return f"{platform}:GroupMessage:{group_id}"
        except Exception:
            return None

    def _score_text(self, room) -> str:
        parts = []
        for uid, wins in room.scores.items():
            parts.append(f"{uid}:{wins}局")
        return " / ".join(parts) if parts else "无"

    # ---------------- 主指令分发 ----------------
    @filter.command("弗一把", alias=["phrolova", "弗洛洛", "phrolova_game"])
    async def main_cmd(self, event: AstrMessageEvent, args: object = None):
        # 不要依赖 `args` 的传参行为（不同版本/适配器下 args 可能是字符串、
        # 字符串列表，且多 token 时可能无法完整包含后续内容，导致「猜 <名>」
        # 取不到角色名）。统一从原始消息文本 message_str 中截掉指令前缀后解析，
        # 这样无论 args 传什么都能稳定拿到完整子命令与参数。
        sub = self._extract_subcommand(event, args)
        parts = sub.split(maxsplit=1)
        cmd = parts[0] if parts else ""
        rest = parts[1] if len(parts) > 1 else ""

        cmd = cmd.lower() if cmd else cmd
        # 子命令归一化
        handler = {
            "": self._cmd_help,
            "帮助": self._cmd_help,
            "help": self._cmd_help,
            "开始": self._cmd_start_single,
            "单人": self._cmd_start_single,
            "single": self._cmd_start_single,
            "start": self._cmd_start_single,
            "猜": self._cmd_guess,
            "guess": self._cmd_guess,
            "状态": self._cmd_status,
            "status": self._cmd_status,
            "结束": self._cmd_end,
            "放弃": self._cmd_end,
            "end": self._cmd_end,
            "giveup": self._cmd_end,
            "建房": self._cmd_create_room,
            "create": self._cmd_create_room,
            "加入": self._cmd_join_room,
            "join": self._cmd_join_room,
            "开始对战": self._cmd_begin_room,
            "退出": self._cmd_leave_room,
            "离开": self._cmd_leave_room,
            "leave": self._cmd_leave_room,
            "房间": self._cmd_room_status,
            "room": self._cmd_room_status,
        }.get(cmd)

        if handler is None:
            yield event.plain_result(
                f"未知指令「{cmd}」。发送「弗一把 帮助」查看可用指令。"
            )
            return

        async for msg in handler(event, rest):
            yield msg

    # ---------------- 单人指令 ----------------
    async def _cmd_help(self, event: AstrMessageEvent, rest: str):
        text = (
            "🎯 弗一把 · 鸣潮猜共鸣者\n"
            "——类 Wordle 的文字猜角色游戏——\n\n"
            "【单人】\n"
            "· 弗一把 开始 —— 抽一名角色作为谜底（4 次机会）\n"
            "· 弗一把 猜 <角色名> —— 提交猜测，返回 5 维反馈\n"
            "· 弗一把 状态 —— 查看进度与已猜历史\n"
            "· 弗一把 结束 —— 放弃并揭晓答案\n\n"
            "【多人竞技】\n"
            "· 弗一把 建房 [BO1|BO3|BO5] —— 建房（默认 BO3）\n"
            "· 弗一把 加入 <房间号> —— 加入好友房间\n"
            "· 弗一把 开始对战 —— 房主开始（需 2 人）\n"
            "· 弗一把 猜 <角色名> —— 对战中提交猜测\n"
            "· 弗一把 退出 —— 离开/解散房间（对战中=逃逸判负）\n"
            "· 弗一把 房间 —— 查看房间状态\n\n"
            "【反馈含义】\n"
            "🟢绿=完全一致  🟠橙=接近  ⚪灰=不同\n"
            "版本维度：↑你猜低了（往高猜） ↓你猜高了（往低猜）\n"
            "5 维（属性/星级/武器/出生地/版本）全绿即胜！"
        )
        yield event.plain_result(text)

    async def _cmd_start_single(self, event: AstrMessageEvent, rest: str):
        gid, uid = self._group_id(event), self._user_id(event)
        # 若已在多人房间，提示先退出
        if self.rooms.get_by_user(gid, uid) is not None:
            yield event.plain_result("你正在多人房间中，先「弗一把 退出」再开始单人游戏。")
            return
        game = await self.state.start(gid, uid)
        logger.info(f"[弗一把] 单人开局 group={gid} user={uid}")
        yield event.plain_result(
            f"🎲 已为你抽取一名鸣潮共鸣者！你有 {self.max_guesses} 次机会。\n"
            f"发送「弗一把 猜 <角色名>」开始猜测。\n"
            f"提示：5 个维度为 属性 / 星级 / 武器 / 出生地 / 版本。"
        )

    async def _cmd_guess(self, event: AstrMessageEvent, rest: str):
        gid, uid = self._group_id(event), self._user_id(event)
        name = rest.strip()
        if not name:
            yield event.plain_result("请在「猜」后填写角色名，例如：弗一把 猜 卡卡罗")
            return

        # 优先处理多人房间内的猜测
        room = self.rooms.get_by_user(gid, uid)
        if room is not None and room.status == RoomStatus.PLAYING:
            async for msg in self._room_guess(event, room, name):
                yield msg
            return

        # 单人猜测
        game, char, result, error = await self.state.guess(gid, uid, name)
        if error is not None:
            yield event.plain_result(error)
            return
        if game is None or result is None or char is None:
            yield event.plain_result("内部错误：猜测结果缺失，请稍后重试。")
            return

        line = render_feedback_line(char.name, result)
        footer = f"剩余次数：{game.remaining} / {self.max_guesses}"

        if game.won:
            logger.info(f"[弗一把] 单人胜利 group={gid} user={uid}")
            footer = "🎉 恭喜，全部命中！你赢了这一局！"
            yield event.plain_result(f"{line}\n{footer}\n答案：{render_target_hint(game.target)}")
            await self.state.end(gid, uid)
            return

        if game.finished:  # 次数耗尽失败
            logger.info(f"[弗一把] 单人失败 group={gid} user={uid}")
            yield event.plain_result(
                f"{line}\n💀 次数用完，本局失败。\n答案：{render_target_hint(game.target)}"
            )
            await self.state.end(gid, uid)
            return

        yield event.plain_result(f"{line}\n{footer}")

    async def _cmd_status(self, event: AstrMessageEvent, rest: str):
        gid, uid = self._group_id(event), self._user_id(event)
        # 多人房间状态优先
        room = self.rooms.get_by_user(gid, uid)
        if room is not None:
            async for msg in self._room_status_text(event, room):
                yield msg
            return

        game = self.state.get(gid, uid)
        if game is None:
            yield event.plain_result("你还没有开始游戏，发送「弗一把 开始」。")
            return
        lines = [f"📊 单人进度（剩余 {game.remaining}/{self.max_guesses} 次）："]
        if not game.guesses:
            lines.append("（暂无猜测记录）")
        else:
            for i, (nm, res) in enumerate(game.guesses, 1):
                lines.append(f"{i}. {render_feedback_line(nm, res)}")
        yield event.plain_result("\n".join(lines))

    async def _cmd_end(self, event: AstrMessageEvent, rest: str):
        gid, uid = self._group_id(event), self._user_id(event)
        # 若在多人房间，结束=退出
        if self.rooms.get_by_user(gid, uid) is not None:
            async for msg in self._cmd_leave_room(event, rest):
                yield msg
            return
        game = await self.state.end(gid, uid)
        if game is None:
            yield event.plain_result("你当前没有进行中的游戏。")
            return
        logger.info(f"[弗一把] 单人结束 group={gid} user={uid}")
        yield event.plain_result(f"已结束本局。答案：{render_target_hint(game.target)}")

    # ---------------- 多人指令 ----------------
    async def _cmd_create_room(self, event: AstrMessageEvent, rest: str):
        if not self.config.get("enable_multiplayer", True):
            yield event.plain_result("当前配置已禁用多人竞技模式。")
            return
        gid, uid = self._group_id(event), self._user_id(event)
        bo = self.default_bo  # 默认使用配置项 default_bo
        note = ""
        raw = rest.strip().upper()
        if raw:  # 用户显式指定局制
            if raw in ("BO1", "BO3", "BO5"):
                bo = raw
            else:
                note = f"\n⚠️ 未知局制「{raw}」，已使用默认 {bo}。"
        # 单人局先收尾
        await self.state.end(gid, uid)
        room = await self.rooms.create(gid, uid, bo)
        yield event.plain_result(
            f"🏠 房间已创建：{room.room_id}（{bo} 制，需 {room.needed_wins()} 胜）\n"
            f"把房间号发给好友，让他发送「弗一把 加入 {room.room_id}」\n"
            f"人齐后你发送「弗一把 开始对战」开战。{note}"
        )

    async def _cmd_join_room(self, event: AstrMessageEvent, rest: str):
        if not self.config.get("enable_multiplayer", True):
            yield event.plain_result("当前配置已禁用多人竞技模式。")
            return
        gid, uid = self._group_id(event), self._user_id(event)
        rid = rest.strip()
        if not rid:
            yield event.plain_result("请填写房间号，例如：弗一把 加入 r_123456")
            return
        room, error = await self.rooms.join(gid, uid, rid)
        if error is not None:
            yield event.plain_result(error)
            return
        await self.state.end(gid, uid)
        logger.info(f"[弗一把] 加入房间 group={gid} room={room.room_id} user={uid}")
        yield event.plain_result(
            f"✅ 已加入房间 {room.room_id}！等待房主「弗一把 开始对战」。\n"
            f"当前成员：{len(room.players)}/2"
        )

    async def _cmd_begin_room(self, event: AstrMessageEvent, rest: str):
        gid, uid = self._group_id(event), self._user_id(event)
        room, error = await self.rooms.begin(gid, uid)
        if error is not None:
            yield event.plain_result(error)
            return
        if room is None:
            return
        logger.info(
            f"[弗一把] 多人对战开始 group={gid} room={room.room_id} bo={room.bo} "
            f"players={list(room.players.keys())}"
        )
        opp = room.opponent_of(uid)
        yield event.plain_result(
            f"⚔️ 对战开始！{room.bo} 制，每局限时 {self.round_seconds} 秒，每人 {self.max_guesses} 次猜测。\n"
            f"第 {room.round_index} 局：双方各自用「弗一把 猜 <角色名>」提交。\n"
            f"先全绿者胜本局，先达 {room.needed_wins()} 胜者赢整场！"
        )

    async def _room_guess(self, event: AstrMessageEvent, room, name: str):
        gid, uid = self._group_id(event), self._user_id(event)
        outcome = await self.rooms.guess(gid, uid, name)
        if not outcome.ok:
            yield event.plain_result(outcome.error)
            return
        if outcome.result is None or outcome.char_name is None:
            yield event.plain_result("内部错误：比对结果缺失，请稍后重试。")
            return
        # 自己看到完整反馈
        line = render_feedback_line(outcome.char_name, outcome.result)
        opp = room.opponent_of(uid)
        opp_pr = room.players.get(opp) if opp else None

        if outcome.round_won:
            if outcome.match_won:
                delta = self.rooms.compute_score_delta(room)
                winner_name = self._user_name(event)
                logger.info(
                    f"[弗一把] 多人对战结束 group={gid} room={room.room_id} "
                    f"winner={uid} bo={room.bo} score={self._score_text(room)}"
                )
                # 向败者主动推送"你输了"通知（群内可见，与超时提示一致）
                if opp is not None:
                    opp_umo = self._group_unified_origin(gid)
                    if opp_umo:
                        try:
                            self.context.send_message(
                                opp_umo,
                                f"💀 {opp} 你在对战房间 {room.room_id} 中落败，"
                                f"{winner_name} 达成 {room.needed_wins()} 胜赢得整场。"
                                f"（积分 ±{delta}）",
                            )
                        except Exception:
                            pass
                yield event.plain_result(
                    f"{line}\n🏆 {winner_name} 猜中并达成 {room.needed_wins()} 胜，赢得整场！\n"
                    f"比分：{self._score_text(room)}（积分 ±{delta}）\n"
                    f"本场结束，房间已解散。"
                )
                await self.rooms.leave(gid, uid)  # 清理房间
                return
            # 仅赢一局，进入下一局
            logger.info(
                f"[弗一把] 一局结束 group={gid} room={room.room_id} "
                f"round_winner={uid} score={self._score_text(room)}"
            )
            yield event.plain_result(
                f"{line}\n🎯 你赢下第 {room.round_index} 局！比分：{self._score_text(room)}\n"
                f"进入下一局，继续用「弗一把 猜 <角色名>」。"
            )
            return

        # 未赢：展示自己反馈 + 对手可见的打码提示
        status_note = ""
        if opp_pr is not None:
            masked = opp_pr.masked_feedback()
            status_note = f"\n对手已猜 {len(masked)} 次（仅见底色，角色名隐藏）。"
        yield event.plain_result(
            f"{line}\n剩余次数：{room.players[uid].remaining}/{self.max_guesses}{status_note}"
        )

    async def _cmd_leave_room(self, event: AstrMessageEvent, rest: str):
        gid, uid = self._group_id(event), self._user_id(event)
        room, is_owner_escape, opp = await self.rooms.leave(gid, uid)
        if room is None:
            yield event.plain_result("你不在任何房间中。")
            return
        if room.status == RoomStatus.FINISHED and room.escape_winner:
            winner = room.escape_winner
            logger.info(
                f"[弗一把] 逃逸结束 group={gid} room={room.room_id} "
                f"escaper={uid} winner={winner}"
            )
            yield event.plain_result(
                f"💥 {('房主' if is_owner_escape else '玩家')}逃逸，房间解散。\n"
                f"对手（{winner}）不战而胜，本场结束。"
            )
            return
        logger.info(f"[弗一把] 离开房间 group={gid} room={room.room_id} user={uid}")
        yield event.plain_result("你已离开房间。")

    async def _cmd_room_status(self, event: AstrMessageEvent, rest: str):
        gid, uid = self._group_id(event), self._user_id(event)
        room = self.rooms.get_by_user(gid, uid)
        if room is None:
            yield event.plain_result("你不在任何房间中。")
            return
        async for msg in self._room_status_text(event, room):
            yield msg

    async def _room_status_text(self, event: AstrMessageEvent, room):
        status_cn = {
            RoomStatus.WAITING: "等待对手加入",
            RoomStatus.PLAYING: "对战中",
            RoomStatus.FINISHED: "已结束",
        }.get(room.status, room.status.value)
        lines = [
            f"🏠 房间 {room.room_id}（{room.bo}）",
            f"状态：{status_cn}  成员：{len(room.players)}/2",
            f"比分：{self._score_text(room)}",
            f"当前局：第 {room.round_index} 局",
        ]
        me = room.players.get(self._user_id(event))
        if me is not None:
            lines.append(f"你的剩余次数：{me.remaining}/{self.max_guesses}，已猜 {len(me.guesses)} 次")
        yield event.plain_result("\n".join(lines))
