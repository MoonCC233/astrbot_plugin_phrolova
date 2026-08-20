import sys
sys.path.insert(0, ".")
from game.data import CHARACTERS, _VERSION_ORDER

attrs = {"衍射", "湮灭", "气动", "导电", "热熔", "冷凝"}
weapons = {"迅刀", "长刃", "臂铠", "佩枪", "音感仪"}
stars = {4, 5}

names = [c.name for c in CHARACTERS]
print("总数:", len(CHARACTERS))
assert len(names) == len(set(names)), "名字重复: " + str([n for n in names if names.count(n) > 1])

bad = []
for c in CHARACTERS:
    if c.attribute not in attrs: bad.append((c.name, "属性", c.attribute))
    if c.weapon not in weapons: bad.append((c.name, "武器", c.weapon))
    if c.star_rating not in stars: bad.append((c.name, "星级", c.star_rating))
    if c.version not in _VERSION_ORDER: bad.append((c.name, "版本不在序列表", c.version))

print("非法字段:", bad if bad else "无")
# 出生地分布
from collections import Counter
print("出生地分布:", dict(Counter(c.birthplace for c in CHARACTERS)))
print("属性分布:", dict(Counter(c.attribute for c in CHARACTERS)))
print("武器分布:", dict(Counter(c.weapon for c in CHARACTERS)))
print("版本分布:", dict(Counter(c.version for c in CHARACTERS)))
