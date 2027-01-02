"""云顶的海克斯按主要给什么分组。资料里没有分类，只能看效果文字。

规则只有一条：效果里先提到的奖励是什么，就归到哪一组。个别会分得不准（比如先给一点金币、真正有用的是后面的
战斗加成），所以界面上要能搜索，也要说明是按文字分的。
"""

from __future__ import annotations

import re
from functools import lru_cache

from grandmaster.data.tft.model import Augment, Catalog

GROUPS = {"gold": "金币和经验", "gear": "装备", "emblem": "纹章", "unit": "弈子", "fight": "战斗加成", "other": "其他"}

_GIVES = re.compile(r"(?:获得|提供|得到|给予|掉落|偷取|变形为|变为)([^。；\n]*)")
_WORTH = re.compile(r"价值\d+金币")  # 「总价值 10 金币的弈子」给的是弈子
_WORDS = re.compile(
    r"【(?P<thing>[^】]+)】|(?P<other>强化符文)|(?P<gold>金币|经验|刷新|利息|玩家生命值)"
    r"|(?P<emblem>纹章)|(?P<gear>装备|成装|锻造器|神器|重铸器|拆卸器)|(?P<unit>弈子|英雄|假人|人口|队伍规模)"
    r"|(?P<fight>伤害|晕眩|护甲|魔抗|魔法抗性|攻击速度|生命值|法力|吸血|护盾|治疗|加成|暴击|减免|属性)"
)


_TAG_GROUPS = (
    ("Augment.Category.GrantsEmblem", "emblem"),
    ("Augment.Category.GrantsItems", "gear"),
    ("Augment.Category.Economic", "gold"),
    ("Augment.Category.Reroll", "gold"),
    ("Augment.Category.Hero", "unit"),
    ("Augment.Category.Positioning.Pair", "fight"),
    ("Augment.Category.Positioning.Line", "fight"),
    ("Augment.Category.Positioning.Clump", "fight"),
)


def augment_group(augment: Augment, catalog: Catalog) -> str:
    """返回 GROUPS 的键：有 CommunityDragon 官方分类标签时优先使用，否则回退文本首词解析。"""
    cd = getattr(catalog, "cdragon", None)
    if cd is not None and (cda := cd.augment(augment.id)) is not None and cda.tags:
        tags = set(cda.tags)
        for tag, group in _TAG_GROUPS:
            if tag in tags:
                return group
    text = _WORTH.sub("", augment.text)
    items, units = _names(tuple(i.name for i in catalog.items.values())), _names(tuple(u.name for u in catalog.units.values()))
    for given in _GIVES.finditer(text):
        group = _first(given[1], items, units)
        if group:
            return group
    return _first(text, items, units) or "other"


@lru_cache(maxsize=4)
def _names(names: tuple[str, ...]) -> frozenset[str]:
    return frozenset(names)


def _first(text: str, items: frozenset[str], units: frozenset[str]) -> str:
    """这段文字里最先出现的奖励。【】里的是专有名词，先看是哪件装备、哪个弈子。"""
    for m in _WORDS.finditer(text):
        name = m["thing"]
        if name is None:
            return m.lastgroup or ""
        if "纹章" in name:
            return "emblem"
        if name in items:
            return "gear"
        group = "unit" if name in units else _first(name, items, units)
        if group:
            return group
    return ""
