"""云顶统计数据：阵容、弈子、羁绊的名次，整理成 :class:`TftStats`。

来源是 tftstats（stats.tftsimulator.app），已征得作者同意。它用 Riot 官方接口收集韩服、欧服、美服大师以上的排位，分成几个段位，
不含国服。
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Mapping

from grandmaster.data.tft.model import Catalog

SOURCE_LABEL = "tftstats（stats.tftsimulator.app）"
# 段位分组，从低到高。大师以上含同一局里的全部玩家；后两档只算这些高分玩家自己的盘面，所以平均名次本来就比 4.5 好
RANKS = {"master": "大师以上", "gm": "宗师以上", "chal": "王者"}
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


@dataclass(frozen=True)
class UnitRecord:
    unit: str
    place: Place
    stars: Mapping[int, Place]
    items: Mapping[str, Place]  # 带着这件装备时的名次
    builds: Mapping[tuple[str, ...], Place]  # 三件套，编号按字母排序


@dataclass(frozen=True)
class ItemRecord:
    """一件装备在全部弈子身上的合计。一个盘面上两个人都带，算两次。"""

    item: str
    place: Place
    share: float  # 平均每个盘面上有几件
    holders: tuple[str, ...]  # 最常带它的弈子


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
    rank: str  # RANKS 里的编号
    set_no: int
    patch: str  # 云顶自己的版本号，例如 19.2
    updated: str
    games: int
    boards: int
    units: Mapping[str, UnitRecord]
    traits: tuple[TraitRecord, ...]
    comps: tuple[CompRecord, ...]
    items: Mapping[str, ItemRecord]

    @property
    def rank_label(self) -> str:
        return RANKS.get(self.rank, self.rank)

    def describe(self) -> str:
        return f"{SOURCE_LABEL}，{self.patch} 版本，{self.rank_label}，{self.games:,} 局，更新于 {self.updated[:10]}"


def patch_key(patch: str) -> tuple[int, ...]:
    return tuple(int(x) for x in patch.split(".") if x.isdigit())


def _trait_count(catalog: Catalog, trait_id: str, tier: int) -> int:
    """接口给的是第几档，换成几人。"""
    trait = catalog.trait(trait_id)
    levels = trait.levels if trait else ()
    return levels[tier - 1].count if 0 < tier <= len(levels) else tier


# ---------------------------------------------------------------------- tftstats
def tftstats_combo(meta: dict, rank: str = "master", min_boards: int = 3000) -> tuple[str, str]:
    """一个段位选用哪一份：最新版本、全部大区；新版本刚出、对局还太少时用上一个版本。返回 (编号, 版本)。"""
    try:
        boards = {c["id"]: int(c["boards"]) for c in meta["combos"]}
        for patch in meta["patches"]:
            combo = f"{patch}_{rank}_all"
            if boards.get(combo, 0) >= min_boards:
                return combo, str(patch)
    except (KeyError, TypeError, ValueError) as exc:
        raise StatsFormatError(f"tftstats 的 meta.json 读不懂：{exc}") from exc
    raise StatsFormatError("tftstats 还没有对局足够多的版本")


def parse_tftstats(meta: dict, stats: dict, details: dict, catalog: Catalog, rank: str = "master") -> TftStats:
    def place(r: dict) -> Place:
        return Place(int(r["n"]), float(r["avg"]), float(r["top4"]), float(r["win"]))

    def item_id(raw: str) -> str:
        item = catalog.item(raw)
        return item.id if item else raw

    try:
        _, patch = tftstats_combo(meta, rank)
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
        items = {
            i.id: ItemRecord(i.id, place(r), float(r["rate"]),
                             tuple(u.id for k, _ in r["holders"] if (u := catalog.unit(k))))
            for r in stats["items"] if (i := catalog.item(r["key"]))  # 占位条目和资料里没有的特殊装备不要
        }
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
        return TftStats(rank, catalog.set_no or 0, patch, str(meta["updated"]), int(stats["games"]), int(stats["boards"]),
                        units, traits, tuple(comps), items)
    except StatsFormatError:
        raise
    except (KeyError, TypeError, ValueError, AttributeError) as exc:
        raise StatsFormatError(f"tftstats 的数据读不懂，格式可能变了：{exc.__class__.__name__} {exc}") from exc
