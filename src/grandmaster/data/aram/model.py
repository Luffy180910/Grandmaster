"""大乱斗统计数据里有什么：英雄、海克斯、装备、三件套，各打了多少局、赢了多少。"""

from __future__ import annotations

from dataclasses import dataclass, field

RARITIES = ("silver", "gold", "prismatic")
RARITY_LABELS = {"silver": "白银", "gold": "黄金", "prismatic": "棱彩"}
DESTINY_AUGMENT_ID = 3081  # 命运之武器


class _Winning:
    """有局数和胜场的，都能算胜率。"""

    games: int
    wins: int

    @property
    def win_rate(self) -> float | None:
        return self.wins / self.games if self.games else None


@dataclass(frozen=True)
class Record(_Winning):
    games: int
    wins: int


@dataclass(frozen=True)
class Champion(_Winning):
    id: int
    name: str
    title: str
    games: int
    wins: int
    roles: tuple[str, ...] = ()
    balance: dict[str, float] = field(default_factory=dict)


@dataclass(frozen=True)
class Augment:
    id: int
    name: str
    rarity: str  # silver / gold / prismatic
    text: str = ""  # 游戏里的说明，可能有好几行；安装包里没有这个版本的就是空的
    tags: tuple[str, ...] = ()  # 结构化 tooltip 语义标签（用于海克斯 → 流派映射）

    @property
    def rarity_label(self) -> str:
        return RARITY_LABELS.get(self.rarity, self.rarity)


@dataclass(frozen=True)
class Item:
    id: int
    name: str
    icon: str = ""
    category: str = ""
    types: tuple[str, ...] = ()
    total_cost: int = 0
    parts: tuple[int, ...] = ()  # 直接用来合成它的配件；同样的配件要两个时也只写一次


@dataclass(frozen=True)
class CoreBuild(_Winning):
    items: tuple[int, ...]
    games: int
    wins: int
    pick: float
    ordered: bool = True
    archetype: str = ""


@dataclass(frozen=True)
class AugmentSynergy(_Winning):
    pair: tuple[int, int]
    games: int
    wins: int
    pick: float


@dataclass(frozen=True)
class AugmentItemLink(_Winning):
    """海克斯专属商店装备联动（来自 ARAMKit ``items.unfiltered`` 的 ``augmentSpecific``）。"""

    augment_id: int
    item_id: int
    games: int
    wins: int
    pick: float
    synergy_delta: float


@dataclass(frozen=True)
class SkillOrder(_Winning):
    """技能主加点顺序（如 ``E>Q>W``）。"""

    order: str
    games: int
    wins: int
    pick: float


@dataclass(frozen=True)
class StarterBuild(_Winning):
    items: tuple[int, ...]
    games: int
    wins: int
    pick: float


@dataclass(frozen=True)
class ArchetypeRoute(_Winning):
    archetype: str
    items: tuple[int, ...]
    games: int
    wins: int
    pick: float
    starters: tuple[StarterBuild, ...] = ()
    boots: tuple[tuple[int, Record, float], ...] = ()
    later_items: tuple[tuple[int, Record, float], ...] = ()


@dataclass(frozen=True)
class ArchetypeBuild(_Winning):
    archetype: str
    games: int
    wins: int
    pick: float
    routes: tuple[ArchetypeRoute, ...] = ()


@dataclass(frozen=True)
class DestinyItem(_Winning):
    item_id: int
    name: str
    games: int
    wins: int
    style: str = ""
    low_sample: bool = False


@dataclass(frozen=True)
class DestinyAdvice:
    baseline: Record
    items: tuple[DestinyItem, ...]
    note: str = ""


@dataclass(frozen=True)
class DatasetMeta:
    patch: str
    mode: str
    label: str
    snapshot_at: str
    valid_matches: int
    seq: int | None = None
    excluded_augments: dict[int, str] = field(default_factory=dict)
    low_sample_threshold: int = 3000


class DatasetError(RuntimeError):
    pass
