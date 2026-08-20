"""内置鸣潮共鸣者（角色）题库。

数据维度（对应原网页猜共鸣者模式）：
- name:        角色名（唯一）
- attribute:   属性（衍射/湮灭/气动/导电/热熔/冷凝）
- star_rating: 星级（4 / 5）
- weapon:      武器类型（迅刀/长刃/臂铠/佩枪/音感仪）
- birthplace:  出生地（未知/瑝珑/新联邦/黑海岸/黎那汐塔/苇原/拉海洛 等）
- version:     实装版本号（real，1.0 ~ 3.5）

题目数据精选自开源仓库 MoonCC233/Phrolova（灵感：弗一把 shnlfriberg.online），
覆盖各属性 / 星级 / 武器 / 出生地 / 版本分布，保证开箱即玩、无外部依赖。
"""

from dataclasses import dataclass
from typing import Optional

# 版本顺序表：用于判定 version 是否"接近"（索引差 <= 2 视为 near）
_VERSION_ORDER: list[float] = [
    1.0, 1.1, 1.2, 1.3, 1.4, 2.0, 2.1, 2.2, 2.3, 2.4,
    2.5, 2.6, 2.7, 2.8, 3.0, 3.1, 3.2, 3.3, 3.4, 3.5,
]

# 共鸣者题库（name, attribute, star_rating, weapon, birthplace, version）
# 数据来源：MoonCC233/Phrolova 仓库 seed/seed_part1_characters.sql（截至 3.5 版本，共 56 位）
_RAW_CHARACTERS: list[tuple] = [
    ("漂泊者·衍射", "衍射", 5, "迅刀", "未知", 1.0),
    ("漂泊者·湮灭", "湮灭", 5, "迅刀", "未知", 1.0),
    ("漂泊者·气动", "气动", 5, "迅刀", "未知", 2.2),
    ("漂泊者·导电", "导电", 5, "迅刀", "未知", 3.5),
    ("桃祈", "湮灭", 4, "长刃", "瑝珑", 1.0),
    ("渊武", "导电", 4, "臂铠", "瑝珑", 1.0),
    ("莫特斐", "热熔", 4, "佩枪", "新联邦", 1.0),
    ("丹瑾", "湮灭", 4, "迅刀", "瑝珑", 1.0),
    ("秋水", "气动", 4, "佩枪", "新联邦", 1.0),
    ("散华", "冷凝", 4, "迅刀", "瑝珑", 1.0),
    ("炽霞", "热熔", 4, "佩枪", "瑝珑", 1.0),
    ("白芷", "冷凝", 4, "音感仪", "瑝珑", 1.0),
    ("釉瑚", "冷凝", 4, "臂铠", "瑝珑", 1.3),
    ("秧秧", "气动", 4, "迅刀", "瑝珑", 1.0),
    ("灯灯", "导电", 4, "长刃", "瑝珑", 1.4),
    ("卜灵", "导电", 4, "音感仪", "瑝珑", 2.8),
    ("凌阳", "冷凝", 5, "臂铠", "瑝珑", 1.0),
    ("维里奈", "衍射", 5, "音感仪", "新联邦", 1.0),
    ("安可", "热熔", 5, "音感仪", "新联邦", 1.0),
    ("卡卡罗", "导电", 5, "长刃", "新联邦", 1.0),
    ("鉴心", "气动", 5, "臂铠", "瑝珑", 1.0),
    ("守岸人", "衍射", 5, "音感仪", "黑海岸", 1.3),
    ("椿", "湮灭", 5, "迅刀", "未知", 1.4),
    ("珂莱塔", "冷凝", 5, "佩枪", "黎那汐塔", 2.0),
    ("洛可可", "湮灭", 5, "臂铠", "黎那汐塔", 2.0),
    ("布兰特", "热熔", 5, "迅刀", "黎那汐塔", 2.1),
    ("菲比", "衍射", 5, "音感仪", "黎那汐塔", 2.1),
    ("坎特蕾拉", "湮灭", 5, "音感仪", "黎那汐塔", 2.2),
    ("赞妮", "衍射", 5, "臂铠", "黎那汐塔", 2.3),
    ("卡提希娅", "气动", 5, "迅刀", "黎那汐塔", 2.4),
    ("夏空", "气动", 5, "佩枪", "黎那汐塔", 2.3),
    ("露帕", "热熔", 5, "长刃", "黎那汐塔", 2.4),
    ("弗洛洛", "湮灭", 5, "音感仪", "未知", 2.5),
    ("奥古斯塔", "导电", 5, "长刃", "黎那汐塔", 2.6),
    ("尤诺", "气动", 5, "臂铠", "黎那汐塔", 2.6),
    ("嘉贝莉娜", "热熔", 5, "佩枪", "黎那汐塔", 2.7),
    ("仇远", "气动", 5, "迅刀", "瑝珑", 2.7),
    ("千咲", "湮灭", 5, "长刃", "苇原", 2.8),
    ("琳奈", "衍射", 5, "佩枪", "新联邦", 3.0),
    ("莫宁", "热熔", 5, "长刃", "新联邦", 3.0),
    ("陆·赫斯", "衍射", 5, "臂铠", "新联邦", 3.1),
    ("西格莉卡", "气动", 5, "臂铠", "拉海洛", 3.2),
    ("绯雪", "冷凝", 5, "迅刀", "苇原", 3.3),
    ("达妮娅", "热熔", 5, "音感仪", "未知", 3.3),
    ("丽贝卡", "导电", 5, "佩枪", "未知", 3.4),
    ("露西", "衍射", 5, "佩枪", "未知", 3.4),
    ("洛瑟菈", "冷凝", 5, "音感仪", "新联邦", 3.4),
    ("秧秧·玄翎", "湮灭", 5, "迅刀", "瑝珑", 3.5),
    ("忌炎", "气动", 5, "长刃", "瑝珑", 1.0),
    ("吟霖", "导电", 5, "音感仪", "瑝珑", 1.0),
    ("今汐", "衍射", 5, "长刃", "瑝珑", 1.1),
    ("长离", "热熔", 5, "迅刀", "瑝珑", 1.1),
    ("相里要", "导电", 5, "臂铠", "瑝珑", 1.2),
    ("折枝", "冷凝", 5, "音感仪", "瑝珑", 1.2),
    ("穗穗", "冷凝", 5, "音感仪", "瑝珑", 3.5),
    ("爱弥斯", "热熔", 5, "迅刀", "拉海洛", 3.1),
]


@dataclass(frozen=True)
class Character:
    name: str
    attribute: str
    star_rating: int
    weapon: str
    birthplace: str
    version: float

    def to_row(self) -> dict:
        return {
            "属性": self.attribute,
            "星级": f"{self.star_rating}★",
            "武器": self.weapon,
            "出生地": self.birthplace,
            "版本": f"{self.version:.1f}",
        }


def _build_pool() -> list[Character]:
    return [
        Character(name, attribute, star_rating, weapon, birthplace, version)
        for (name, attribute, star_rating, weapon, birthplace, version) in _RAW_CHARACTERS
    ]


# 角色名 -> Character 索引，用于按名查询与别名归一
CHARACTERS: list[Character] = _build_pool()
_NAME_INDEX: dict[str, Character] = {c.name: c for c in CHARACTERS}


def version_order() -> list[float]:
    """返回版本顺序表（只读副本）。"""
    return list(_VERSION_ORDER)


def get_character(name: str) -> Optional[Character]:
    """按角色名精确查询（已做去空格 / strip 处理）。"""
    if not name:
        return None
    return _NAME_INDEX.get(name.strip())


def random_target(exclude: Optional[Character] = None) -> Character:
    """随机抽取一名角色作为谜底，可排除某个（避免连续重复）。"""
    import random

    pool = CHARACTERS
    if exclude is not None and len(pool) > 1:
        pool = [c for c in pool if c.name != exclude.name]
    return random.choice(pool)


def all_names() -> list[str]:
    """返回所有角色名，用于提示 / 自动补全建议。"""
    return [c.name for c in CHARACTERS]
