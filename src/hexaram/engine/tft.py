"""云顶的排行：阵容评级、弈子的装备、官方推荐阵容的实际表现。

所有数字都是「对局结束时的盘面」和名次的相关关系，不是因果：能凑出高费弈子、三星、三件套的，
往往本来就活得久。所以

- 阵容按弈子和主 C 分组，不按有没有三星、几级分，没凑成的对局也算在里面；
- 装备只和同一个弈子的其他装备比，不和没带装备的对局比。
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Iterable, Mapping

from hexaram.data.tft.model import Catalog, Lineup
from hexaram.data.tft.stats import CompRecord, Place, TftStats, UnitRecord

AVG_PLACE = 4.5
PLACE_SD = 2.29  # 1 到 8 名均匀分布的标准差，单局名次的随机波动
# 修正后的平均名次 → 档位。19.2 的 48 套阵容里 S 约占一成
TIERS = ((4.30, "S"), (4.45, "A"), (4.60, "B"), (4.85, "C"))
COMP_PRIOR = 50.0  # 名次向 4.5 收缩的强度（局数），由 19.2 各阵容之间的真实差异估出来
MIN_COMP_GAMES = 200
MIN_ITEM_GAMES = 30
# 只排常做的。少见的装备名次往往特别好，但那是后期顺手挂上去的（19.2 里 3.5% 的泽丽带窃贼手套，平均第 2.9 名），
# 说明的是「已经活到后期」，不是这件装备强
MIN_ITEM_SHARE = 0.05
MIN_BUILD_SHARE = 0.04
CRAFTED = (2,)  # 成装
LINEUP_MATCH = 0.6


def shrink(place: Place, prior: float, strength: float) -> float:
    """局数少的往先验靠，避免几十局的运气排到最前面。"""
    return (place.n * place.avg + strength * prior) / (place.n + strength)


def tier_of(avg: float) -> str:
    return next((t for limit, t in TIERS if avg <= limit), "D")


@dataclass(frozen=True)
class CompRating:
    comp: CompRecord
    name: str
    avg: float  # 修正后的平均名次
    tier: str
    lineup: Lineup | None = None  # 最接近的官方推荐阵容，用来看站位

    @property
    def margin(self) -> float:
        """平均名次的误差范围（95%）。"""
        return 1.96 * PLACE_SD / math.sqrt(max(1, self.comp.place.n))


@dataclass(frozen=True)
class ItemRating:
    items: tuple[str, ...]  # 一件，或者三件套
    place: Place
    gain: float  # 比这个弈子的平均情况好多少名，正数是更好；已经按局数修正
    share: float  # 占这个弈子全部同类装备（或三件套）的比例


def comp_name(comp: CompRecord, catalog: Catalog) -> str:
    trait = catalog.traits.get(comp.trait)
    carries = "、".join(catalog.units[c].name for c in comp.carries[:2] if c in catalog.units)
    return f"{trait.name} {carries}" if trait else carries


def rate_comps(stats: TftStats, catalog: Catalog, min_games: int = MIN_COMP_GAMES) -> list[CompRating]:
    """阵容从好到坏。"""
    rows = []
    for comp in stats.comps:
        if comp.place.n < min_games:
            continue
        avg = shrink(comp.place, AVG_PLACE, COMP_PRIOR)
        rows.append(CompRating(comp, comp_name(comp, catalog), avg, tier_of(avg), closest_lineup(comp, catalog, stats)))
    return sorted(rows, key=lambda r: r.avg)


# ---------------------------------------------------------------------- 装备
def _baseline(places: Iterable[Place]) -> tuple[float, float]:
    """一组装备的平均名次，以及收缩强度：装备之间的真实差异越小，越往平均靠。"""
    rows = [p for p in places if p.n >= MIN_ITEM_GAMES]
    total = sum(p.n for p in rows)
    if not total:
        return AVG_PLACE, 200.0
    mean = sum(p.n * p.avg for p in rows) / total
    spread = sum(p.n * (p.avg - mean) ** 2 for p in rows) / total
    noise = len(rows) * PLACE_SD ** 2 / total  # 只靠运气也会有这么大的差异
    real = max(spread - noise, 0.005)
    return mean, min(1000.0, max(30.0, PLACE_SD ** 2 / real))


def rate_items(record: UnitRecord, catalog: Catalog, kinds: tuple[int, ...] = CRAFTED) -> list[ItemRating]:
    """一个弈子的装备，从好到坏。只在同一类里比：神器、光明装备靠符文给，和成装不能放在一起。"""
    places = {i: p for i, p in record.items.items() if i in catalog.items and catalog.items[i].kind in kinds}
    return _rate({(i,): p for i, p in places.items()}, MIN_ITEM_SHARE)


def rate_builds(record: UnitRecord, catalog: Catalog) -> list[ItemRating]:
    """三件套，从好到坏。只看三件都是成装的。"""
    return _rate({b: p for b, p in record.builds.items()
                  if all(i in catalog.items and catalog.items[i].kind in CRAFTED for i in b)}, MIN_BUILD_SHARE)


def _rate(places: Mapping[tuple[str, ...], Place], min_share: float) -> list[ItemRating]:
    total = sum(p.n for p in places.values())
    common = {k: p for k, p in places.items() if p.n >= max(MIN_ITEM_GAMES, min_share * total)}
    mean, strength = _baseline(common.values())  # 也只和常做的比
    rows = [ItemRating(k, p, mean - shrink(p, mean, strength), p.n / total) for k, p in common.items()]
    return sorted(rows, key=lambda r: -r.gain)


# ---------------------------------------------------------------------- 和官方推荐阵容对应
def similarity(comp: CompRecord, lineup: Lineup, stats: TftStats) -> float:
    """两套阵容有多像，0 到 1。到处都能见到的弈子权重低，独有的弈子权重高。"""
    def weight(uid: str) -> float:
        record = stats.units.get(uid)
        share = record.place.n / max(1, stats.boards) if record else 0.01
        return math.log(1 / min(0.9, max(0.005, share)))

    mine = {u.unit: u.share * weight(u.unit) for u in comp.units}
    theirs = {s.unit: weight(s.unit) for s in lineup.final}
    dot = sum(v * theirs[u] for u, v in mine.items() if u in theirs)
    norm = math.sqrt(sum(v * v for v in mine.values()) * sum(v * v for v in theirs.values()))
    return dot / norm if norm else 0.0


def _shares_carry(comp: CompRecord, lineup: Lineup) -> bool:
    holders = {s.unit for s in lineup.final if s.carry or len(s.items) >= 2}
    return bool(holders & set(comp.carries))


def closest_lineup(comp: CompRecord, catalog: Catalog, stats: TftStats) -> Lineup | None:
    scored = [(similarity(comp, l, stats), l) for l in catalog.lineups if _shares_carry(comp, l)]
    best = max(scored, key=lambda x: x[0], default=None)
    return best[1] if best and best[0] >= LINEUP_MATCH else None


def lineup_results(ratings: list[CompRating], catalog: Catalog, stats: TftStats) -> dict[str, CompRating]:
    """每套官方推荐阵容在外服高分段最接近哪一套、表现怎么样。找不到相近的不列。"""
    out = {}
    for lineup in catalog.lineups:
        scored = [(similarity(r.comp, lineup, stats), r) for r in ratings if _shares_carry(r.comp, lineup)]
        best = max(scored, key=lambda x: x[0], default=None)
        if best and best[0] >= LINEUP_MATCH:
            out[lineup.id] = best[1]
    return out
