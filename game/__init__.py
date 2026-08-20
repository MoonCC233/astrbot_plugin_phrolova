"""弗一把（鸣潮猜共鸣者）游戏核心子模块。"""

from .core import (
    CompareResult,
    FieldStatus,
    MAX_GUESSES,
    compare,
    draw_target,
    normalize_name,
    render_feedback_line,
    render_target_hint,
)
from .data import Character
from .state import SingleGame, StateManager
from .room import Room, RoomManager, RoomStatus

__all__ = [
    "CompareResult",
    "FieldStatus",
    "MAX_GUESSES",
    "compare",
    "draw_target",
    "normalize_name",
    "render_feedback_line",
    "render_target_hint",
    "Character",
    "SingleGame",
    "StateManager",
    "Room",
    "RoomManager",
    "RoomStatus",
]
