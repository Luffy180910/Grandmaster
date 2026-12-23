"""云顶统计数据：阵容、弈子、羁绊的名次。两个来源整理成同一种结构 :class:`TftStats`。

- ``riot``：本项目自己用 Riot 官方接口采集、汇总的（``tools/tft_collect``）；
- ``tftstats``：stats.tftsimulator.app 公开页面用的数据。

两边都来自 Riot 官方接口，都是韩服、欧服、美服大师以上的排位，**有大量重复的对局，不能相加**，
只能选一个用，或者互相对照。
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Mapping

from hexaram.data.tft.model import Catalog

RIOT, TFTSTATS = "riot", "tftstats"
SOURCE_LABELS = {RIOT: "Riot 官方接口采集", TFTSTATS: "tftstats（stats.tftsimulator.app）"}
SCHEMA = 1
CORE_SHARE = 0.5  # 一半以上的对局都有，算阵容的固定成员
FLEX_SHARE = 0.2


class StatsFormatError(ValueError):
    pass


@dataclass(frozen=True)
class Place:
    """一组对局的名次。平均名次越低越好，全体玩家的平均是 4.5。"""

    n: int
    avg: float
    top4: float
    win: float

    @classmethod
    def of(cls, counts: list) -> "Place":
        """[局数, 名次之和, 前四次数, 第一次数]"""
        n, total, top4, win = counts
        return cls(int(n), total / n, top4 / n, win / n) if n else cls(0, 0.0, 0.0, 0.0)


@dataclass(frozen=True)
class UnitRecord:
    unit: str
    place: Place
    stars: Mapping[int, Place]
    items: Mapping[str, Place]  # 带着这件装备时的名次
    builds: Mapping[tuple[str, ...], Place]  # 三件套，编号按字母排序


@dataclass(frozen=True)
class TraitRecord:
    trait: str
    count: int  # 激活到几人
    place: Place


@dataclass(frozen=True)
class CompUnit:
    unit: str
    share: float  # 这套阵容里有多少对局上了它
    star: float
    avg: float


@dataclass(frozen=True)
class CompRecord:
    key: str
    carries: tuple[str, ...]
    trait: str
    place: Place
    share: float  # 占全部对局的比例
    level: float
    reroll: bool  # 低费赌三星
    units: tuple[CompUnit, ...]
    items: Mapping[str, tuple[str, ...]]

    @property
    def core(self) -> tuple[CompUnit, ...]:
        return tuple(u for u in self.units if u.share >= CORE_SHARE)

    @property
    def flex(self) -> tuple[CompUnit, ...]:
        return tuple(u for u in self.units if FLEX_SHARE <= u.share < CORE_SHARE)


@dataclass(frozen=True)
class TftStats:
    source: str
    set_no: int
    patch: str  # 云顶自己的版本号，例如 19.2
    updated: str
    games: int
    boards: int
    units: Mapping[str, UnitRecord]
    traits: tuple[TraitRecord, ...]
    comps: tuple[CompRecord, ...]

    def describe(self) -> str:
        return f"{SOURCE_LABELS.get(self.source, self.source)}，{self.patch} 版本，{self.games:,} 局，更新于 {self.updated[:10]}"


def patch_key(patch: str) -> tuple[int, ...]:
    return tuple(int(x) for x in patch.split(".") if x.isdigit())


def _trait_count(catalog: Catalog, trait_id: str, tier: int) -> int:
    """接口给的是第几档，换成几人。"""
    trait = catalog.trait(trait_id)
    levels = trait.levels if trait else ()
    return levels[tier - 1].count if 0 < tier <= len(levels) else tier


# ---------------------------------------------------------------------- 自己采集的
def parse_riot(raw: dict, catalog: Catalog) -> TftStats:
    """``latest.json``：格式见 ``tools/tft_collect/tally.py`` 的 ``publish``。编号采集时已经统一过。"""
    try:
        if raw["schema"] != SCHEMA:
            raise StatsFormatError(f"统计数据的格式版本是 {raw['schema']}，这个程序只认得 {SCHEMA}")
        boards = int(raw["boards"])
        units = {
            uid: UnitRecord(
                uid, Place.of(u["r"]),
                {int(s): Place.of(c) for s, c in u["stars"].items()},
                {i: Place.of(c) for i, c in u["items"].items()},
                {tuple(b.split("+")): Place.of(c) for b, c in u["builds"].items()},
            )
            for uid, u in raw["units"].items() if uid in catalog.units
        }
        traits = tuple(TraitRecord(t, int(count), Place.of(c)) for key, c in raw["traits"].items()
                       for t, _, count in [key.rpartition(":")] if t in catalog.traits)
        comps = tuple(
            CompRecord(
                c["key"], tuple(c["carries"]), c["trait"], place := Place.of(c["r"]), place.n / max(1, boards),
                float(c["level"]), bool(c["reroll"]),
                tuple(CompUnit(u, n / place.n, stars / n, total / n) for u, (n, total, stars) in c["units"].items()
                      if n and u in catalog.units),
                {u: tuple(items) for u, items in c["items"].items()},
            )
            for c in raw["comps"]
        )
        return TftStats(RIOT, int(raw["set"]), str(raw["patch"]), str(raw["updated"]), int(raw["games"]), boards,
                        units, traits, comps)
    except StatsFormatError:
        raise
    except (KeyError, TypeError, ValueError, AttributeError, ZeroDivisionError) as exc:
        raise StatsFormatError(f"自己采集的统计数据读不懂：{exc.__class__.__name__} {exc}") from exc


# ---------------------------------------------------------------------- tftstats
def tftstats_combo(meta: dict, min_boards: int = 3000) -> tuple[str, str]:
    """选用哪一份：最新版本、大师以上、全部大区；新版本刚出、对局还太少时用上一个版本。返回 (编号, 版本)。"""
    try:
        boards = {c["id"]: int(c["boards"]) for c in meta["combos"]}
        for patch in meta["patches"]:
            combo = f"{patch}_master_all"
            if boards.get(combo, 0) >= min_boards:
                return combo, str(patch)
    except (KeyError, TypeError, ValueError) as exc:
        raise StatsFormatError(f"tftstats 的 meta.json 读不懂：{exc}") from exc
    raise StatsFormatError("tftstats 还没有对局足够多的版本")


def parse_tftstats(meta: dict, stats: dict, details: dict, catalog: Catalog) -> TftStats:
    def place(r: dict) -> Place:
        return Place(int(r["n"]), float(r["avg"]), float(r["top4"]), float(r["win"]))

    def item_id(raw: str) -> str:
        item = catalog.item(raw)
        return item.id if item else raw

    try:
        _, patch = tftstats_combo(meta)
        units: dict[str, UnitRecord] = {}
        for r in stats["units"]:
            unit = catalog.unit(r["key"])
            if unit is None:
                continue  # 召唤物
            d = details.get(r["key"]) or {}
            units[unit.id] = UnitRecord(
                unit.id, place(r),
                {int(s["star"]): place(s) for s in d.get("stars", ())},
                {item_id(i["key"]): place(i) for i in d.get("items", ())},
                {tuple(sorted(map(item_id, b["items"]))): place(b) for b in d.get("builds", ())},
            )
        traits = tuple(TraitRecord(t.id, _trait_count(catalog, t.id, int(r["tier"])), place(r))
                       for r in stats["traits"] if (t := catalog.trait(r["key"])))
        comps = []
        for c in stats["comps"]:
            carries = tuple(u.id for k in c["carries"] if (u := catalog.unit(k)))
            trait = catalog.trait(c.get("trait") or "")
            if not carries:
                continue
            comps.append(CompRecord(
                str(c["id"]), carries, trait.id if trait else "", place(c), float(c["rate"]), float(c["level"]),
                bool(c["reroll"]),
                tuple(CompUnit(u.id, float(share), float(star), float(avg))
                      for k, share, star, avg in [*c["core"], *c["flex"]] if (u := catalog.unit(k))),
                {u.id: tuple(map(item_id, items)) for k, items in c["items"].items() if (u := catalog.unit(k))},
            ))
        return TftStats(TFTSTATS, catalog.set_no or 0, patch, str(meta["updated"]), int(stats["games"]),
                        int(stats["boards"]), units, traits, tuple(comps))
    except StatsFormatError:
        raise
    except (KeyError, TypeError, ValueError, AttributeError) as exc:
        raise StatsFormatError(f"tftstats 的数据读不懂，格式可能变了：{exc.__class__.__name__} {exc}") from exc
