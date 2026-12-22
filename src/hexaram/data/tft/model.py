"""云顶资料的数据结构。纯数据，不联网、不依赖 Qt。"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Mapping

# equip.js 的 type。9 是强化符文给的特殊装备（能量圣杯、兰顿之兆等）
ITEM_KINDS = {
    1: "散件",
    2: "成装",
    3: "光明装备",
    4: "专属装备",
    5: "纹章",
    6: "神器",
    9: "强化符文装备",
}
AUGMENT_TIERS = {1: "白银", 2: "黄金", 3: "棱彩"}


def match_key(raw_id: str, set_no: int | None = None) -> str:
    """把同一个东西的不同写法归成一个键。

    赛季编号的位置在各个来源里不统一：弈子表里是 ``DA_Ahri19``，官方阵容和 Riot 接口里是
    ``DA_19_Ahri``；萨勒芬妮的独立形态是 ``DA_SeraphineIndie19`` 和 ``DA_Seraphine19_Indie``。
    去掉赛季编号和下划线再比较就一致了。
    """
    s = raw_id.strip()
    if set_no is not None:
        s = re.sub(rf"(?<!\d){set_no}(?!\d)", "", s)
    return re.sub(r"[^0-9a-z]", "", s.lower())


@dataclass(frozen=True)
class UnitStats:
    health: tuple[float, ...]  # 一星、二星、三星
    attack: tuple[float, ...]
    armor: float
    magic_resist: float
    attack_speed: float
    attack_range: int
    mana_start: float
    mana_max: float


@dataclass(frozen=True)
class Unit:
    id: str
    planner_id: str  # 腾讯的 chessId，官方阵容的抽牌顺序用它
    name: str
    cost: int
    traits: tuple[str, ...]
    role: str
    skill: str
    skill_text: str
    stats: UnitStats
    icon: str = ""


@dataclass(frozen=True)
class TraitLevel:
    count: int
    text: str
    style: int = 0  # 徽章颜色：1 铜、2 银、3 金、4 棱彩、5 单人羁绊；0 是没有写


@dataclass(frozen=True)
class Trait:
    id: str
    name: str
    kind: str  # race 特质 / job 职业，官网分两个文件
    text: str
    levels: tuple[TraitLevel, ...]
    icon: str = ""

    @property
    def unique(self) -> bool:
        """单人羁绊：一个弈子自带、一个就激活。史密奇的解锁条件不算这种。"""
        return self.id.lower().endswith("_uniquetrait")

    def active_level(self, count: int) -> TraitLevel | None:
        reached = [lv for lv in self.levels if lv.count <= count]
        return reached[-1] if reached else None


@dataclass(frozen=True)
class Item:
    id: str
    name: str
    kind: int
    text: str
    recipe: tuple[str, ...] = ()
    trait: str = ""  # 纹章对应的羁绊
    icon: str = ""

    @property
    def kind_label(self) -> str:
        return ITEM_KINDS.get(self.kind, "其他")


@dataclass(frozen=True)
class Augment:
    id: str
    name: str
    tier: int
    text: str
    icon: str = ""

    @property
    def tier_label(self) -> str:
        return AUGMENT_TIERS.get(self.tier, "其他")


@dataclass(frozen=True)
class Slot:
    """阵容里的一个弈子。行 1 是最前排，列从左到右 1 到 7。"""

    unit: str
    row: int
    col: int
    items: tuple[str, ...] = ()
    carry: bool = False
    star: int = 1


@dataclass(frozen=True)
class Lineup:
    id: str
    name: str
    grade: str  # 官方给的评级：SS / S / A……，是人工评的，不是胜率
    author: str
    updated: str
    patch: str
    level: int
    final: tuple[Slot, ...]
    early: tuple[Slot, ...] = ()
    middle: tuple[Slot, ...] = ()
    augments: tuple[str, ...] = ()
    augments_alt: tuple[str, ...] = ()
    component_order: tuple[str, ...] = ()
    tips: tuple[tuple[str, str], ...] = ()  # 作者写的打法说明，文字归作者，显示时要带作者名

    @property
    def carries(self) -> tuple[Slot, ...]:
        return tuple(s for s in self.final if s.carry)


@dataclass(frozen=True)
class Catalog:
    season: str  # 例如 2026.S19
    patch: str  # 英雄联盟的版本号，例如 16.24
    updated: str
    units: Mapping[str, Unit]
    traits: Mapping[str, Trait]
    items: Mapping[str, Item]
    augments: Mapping[str, Augment]
    lineups: tuple[Lineup, ...] = ()
    warnings: tuple[str, ...] = ()  # 跳过的坏条目，给命令行和日志看
    _index: dict[str, dict[str, str]] = field(default_factory=dict, repr=False, compare=False)

    @property
    def set_no(self) -> int | None:
        m = re.search(r"S(\d+)$", self.season, re.IGNORECASE)
        return int(m.group(1)) if m else None

    def _lookup(self, table: str, raw_id: str) -> str | None:
        """任意写法的编号 → 资料里的编号，找不到返回 None。"""
        rows: Mapping[str, object] = getattr(self, table)
        if raw_id in rows:
            return raw_id
        if table not in self._index:
            self._index[table] = {match_key(i, self.set_no): i for i in rows}
        return self._index[table].get(match_key(raw_id, self.set_no))

    def unit(self, raw_id: str) -> Unit | None:
        key = self._lookup("units", raw_id)
        return self.units[key] if key else None

    def trait(self, raw_id: str) -> Trait | None:
        key = self._lookup("traits", raw_id)
        return self.traits[key] if key else None

    def item(self, raw_id: str) -> Item | None:
        key = self._lookup("items", raw_id)
        return self.items[key] if key else None

    def augment(self, raw_id: str) -> Augment | None:
        key = self._lookup("augments", raw_id)
        return self.augments[key] if key else None

    def units_named(self, name: str) -> list[Unit]:
        """按中文名找弈子。同名的会有多个（例如萨勒芬妮的两个形态）。"""
        exact = [u for u in self.units.values() if u.name == name]
        return exact or [u for u in self.units.values() if name and name in u.name]

    def trait_counts(self, unit_ids: list[str] | tuple[str, ...]) -> dict[str, int]:
        """一组弈子凑出的羁绊人数，重复的弈子只算一次。不含纹章。"""
        counts: dict[str, int] = {}
        for uid in dict.fromkeys(self._lookup("units", u) for u in unit_ids):
            for t in self.units[uid].traits if uid else ():
                counts[t] = counts.get(t, 0) + 1
        return counts

    def describe(self) -> str:
        return (
            f"云顶 S{self.set_no}（{self.patch}，{self.updated[:10]}）："
            f"{len(self.units)} 个弈子、{len(self.traits)} 个羁绊、{len(self.items)} 件装备、"
            f"{len(self.augments)} 个强化符文、{len(self.lineups)} 套官方推荐阵容"
        )
