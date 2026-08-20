"""核心游戏逻辑：抽题、比对、胜负判定与反馈渲染。

共鸣者（角色）模式对比 5 个维度：
- attribute   属性     （相等 match，否则 different）
- star_rating 星级     （任何不同均判 near）
- weapon      武器     （相等 match，否则 different）
- birthplace  出生地   （相等 match，否则 different）
- version     实装版本 （版本序差 <=2 判 near，否则 different；另有方向提示 ↑/↓）

反馈状态（对应原网页颜色）：
- MATCH     🟢 绿 完全一致
- NEAR      🟠 橙 接近 / 邻近
- DIFFERENT ⚪ 灰 完全不同
"""

from dataclasses import dataclass, field
from enum import Enum
from typing import List, Optional

from .data import Character, get_character, random_target, version_order


class FieldStatus(str, Enum):
    MATCH = "match"  # 绿
    NEAR = "near"  # 橙
    DIFFERENT = "different"  # 灰


# 维度顺序，渲染与 all_match 校验均按此顺序
DIMENSIONS = ["attribute", "star_rating", "weapon", "birthplace", "version"]
DIMENSION_LABELS = {
    "attribute": "属性",
    "star_rating": "星级",
    "weapon": "武器",
    "birthplace": "出生地",
    "version": "版本",
}

# 单人 / 多人每局猜测次数（共鸣者模式固定 4 次）
MAX_GUESSES = 4


@dataclass
class CompareResult:
    attribute: FieldStatus
    star_rating: FieldStatus
    weapon: FieldStatus
    birthplace: FieldStatus
    version: FieldStatus
    version_hint: str = ""  # "↑" 猜低了（往高猜）/ "↓" 猜高了（往低猜）/ ""

    def status_of(self, dim: str) -> FieldStatus:
        return getattr(self, dim)

    def all_match(self) -> bool:
        return all(self.status_of(d) == FieldStatus.MATCH for d in DIMENSIONS)


def _version_index(version: float) -> Optional[int]:
    """将版本号整数化（×10 取整）后查序表，避免浮点比较误差。"""
    order = version_order()
    iv = int(round(version * 10))
    for i, v in enumerate(order):
        if int(round(v * 10)) == iv:
            return i
    return None


def compare(guess: Character, target: Character) -> CompareResult:
    """对一次猜测执行 5 维比对，返回结构化结果。"""
    # 属性 / 武器 / 出生地：完全相等才算 match
    attribute = FieldStatus.MATCH if guess.attribute == target.attribute else FieldStatus.DIFFERENT
    weapon = FieldStatus.MATCH if guess.weapon == target.weapon else FieldStatus.DIFFERENT
    birthplace = FieldStatus.MATCH if guess.birthplace == target.birthplace else FieldStatus.DIFFERENT

    # 星级：任何不同均判 near（只要都是合法星级，差一点也算接近）
    star_rating = FieldStatus.MATCH if guess.star_rating == target.star_rating else FieldStatus.NEAR

    # 版本：序差 <= 2 判 near，否则 different；并给方向提示
    version_hint = ""
    gi = _version_index(guess.version)
    ti = _version_index(target.version)
    if gi is not None and ti is not None:
        diff = gi - ti
        if diff == 0:
            version = FieldStatus.MATCH
        elif abs(diff) <= 2:
            version = FieldStatus.NEAR
        else:
            version = FieldStatus.DIFFERENT
        if diff < 0:
            version_hint = "↑"  # 猜低了，提示往高猜
        elif diff > 0:
            version_hint = "↓"  # 猜高了，提示往低猜
    else:
        # 版本不在序表中（理论上不会发生），退化为精确比较
        version = FieldStatus.MATCH if abs(guess.version - target.version) < 1e-9 else FieldStatus.DIFFERENT

    return CompareResult(
        attribute=attribute,
        star_rating=star_rating,
        weapon=weapon,
        birthplace=birthplace,
        version=version,
        version_hint=version_hint,
    )


_EMOJI = {
    FieldStatus.MATCH: "🟢",
    FieldStatus.NEAR: "🟠",
    FieldStatus.DIFFERENT: "⚪",
}


def render_feedback_line(name: str, result: CompareResult) -> str:
    """渲染单次猜测的反馈行（单行文本，兼容 QQ 群纯文本）。"""
    cells = []
    for dim in DIMENSIONS:
        status = result.status_of(dim)
        emoji = _EMOJI[status]
        label = DIMENSION_LABELS[dim]
        # 版本维度附加方向箭头
        extra = ""
        if dim == "version" and result.version_hint:
            extra = result.version_hint
        cells.append(f"{emoji}{label}{extra}")
    return f"{name} → " + " ".join(cells)


def render_target_hint(target: Character) -> str:
    """渲染谜底自身的属性行（揭晓 / 提示用）。"""
    row = target.to_row()
    parts = [f"{label}:{val}" for label, val in row.items()]
    return f"{target.name}（" + " / ".join(parts) + "）"


def normalize_name(raw: str) -> Optional[Character]:
    """将用户输入规范化为角色对象；找不到返回 None。"""
    if not raw:
        return None
    return get_character(raw.strip())


def draw_target(exclude: Optional[Character] = None) -> Character:
    return random_target(exclude=exclude)
