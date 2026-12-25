"""云顶的排行：阵容评级、弈子的装备、全部装备的强度。

所有数字都是「对局结束时的盘面」和名次的相关关系，不是因果：能凑出高费弈子、三星、三件套的，
往往本来就活得久。所以

- 阵容按弈子和主 C 分组，不按有没有三星、几级分，没凑成的对局也算在里面；
- 装备只和同一个弈子的其他装备比，不和没带装备的对局比。
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Iterable, Mapping

from grandmaster.data.tft.model import Catalog, Item
from grandmaster.data.tft.stats import CompRecord, ItemRecord, Place, TftStats, UnitRecord

AVG_PLACE = 4.5  # 一局八个人的平均
PLACE_SD = 2.29  # 1 到 8 名均匀分布的标准差，单局名次的随机波动
# 修正后的名次和这个段位的平均差多少 → 档位。大师以上约等于 4.30 / 4.45 / 4.60 / 4.85；
# 宗师以上平均第 4.20 名、王者第 4.05 名（19.2），用固定的线会几乎全是 S
TIERS = ((-0.20, "S"), (-0.05, "A"), (0.10, "B"), (0.35, "C"))
COMP_PRIOR = 50.0  # 名次向平均收缩的强度（局数），由 19.2 各阵容之间的真实差异估出来
MIN_COMP_GAMES = 200
MIN_ITEM_GAMES = 30
# 只排常做的。少见的装备名次往往特别好，但那是后期顺手挂上去的（19.2 里 3.5% 的泽丽带窃贼手套，平均第 2.9 名），
# 说明的是「已经活到后期」，不是这件装备强
MIN_ITEM_SHARE = 0.05
MIN_BUILD_SHARE = 0.04
CRAFTED = (2,)  # 成装
ITEM_GROUPS = ("crafted", "emblem", "artifact", "radiant")
# 比别的同类装备好多少名 → 档位。19.2 的 36 件普通成装里 S、D 各四件
ITEM_TIERS = ((0.15, "S"), (0.07, "A"), (-0.03, "B"), (-0.10, "C"))


def shrink(place: Place, prior: float, strength: float) -> float:
    """局数少的往先验靠，避免几十局的运气排到最前面。"""
    return (place.n * place.avg + strength * prior) / (place.n + strength)


def tier_of(avg: float, base: float = AVG_PLACE) -> str:
    return next((t for limit, t in TIERS if avg - base <= limit + 1e-9), "D")


def average_place(stats: TftStats) -> float:
    """这个段位的玩家平均第几名。"""
    n = sum(c.place.n for c in stats.comps)
    return sum(c.place.n * c.place.avg for c in stats.comps) / n if n else AVG_PLACE


@dataclass(frozen=True)
class CompRating:
    comp: CompRecord
    name: str
    avg: float  # 修正后的平均名次
    tier: str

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
    """阵容从好到坏。档位和同段位的平均比。"""
    base = average_place(stats)
    rows = []
    for comp in stats.comps:
        if comp.place.n < min_games:
            continue
        avg = shrink(comp.place, base, COMP_PRIOR)
        rows.append(CompRating(comp, comp_name(comp, catalog), avg, tier_of(avg, base)))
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


# ---------------------------------------------------------------------- 全部装备的强度
@dataclass(frozen=True)
class ItemStrength:
    item: str
    gain: float  # 同一个弈子带它，比带别的同类装备好多少名；已经按局数修正
    tier: str
    record: ItemRecord


def item_group(item: Item, catalog: Catalog) -> str:
    """放在哪一组里比；散件和专属装备不排，返回空字符串。"""
    if item.kind == 2:
        parts = [catalog.items[r].id.lower() for r in item.recipe if r in catalog.items]
        special = bool(parts) and all("spatula" in p or "fryingpan" in p for p in parts)
        return "emblem" if special else "crafted"  # 金铲铲合的冠冕多一个人口，和普通成装没法比
    return {5: "emblem", 6: "artifact", 3: "radiant"}.get(item.kind, "")


def rank_items(stats: TftStats, catalog: Catalog) -> dict[str, list[ItemStrength]]:
    """每一组装备从强到弱。

    直接比平均名次不公平：肉装总是前排带，输出装总是主 C 带，比出来的是弈子强不强。所以在每个弈子身上，
    拿带这件的和带其他同类装备的比，再按把握大小合起来。
    """
    groups = {i: g for i, item in catalog.items.items() if (g := item_group(item, catalog))}
    diffs: dict[str, list[tuple[float, float]]] = {}
    for unit in stats.units.values():
        for group in ITEM_GROUPS:
            worn = {i: p for i, p in unit.items.items() if groups.get(i) == group and p.n >= 10}
            games, total = sum(p.n for p in worn.values()), sum(p.n * p.avg for p in worn.values())
            for i, p in worn.items():
                rest = games - p.n
                if rest >= MIN_ITEM_GAMES:
                    weight = p.n * rest / games  # 两边局数都多才可信
                    diffs.setdefault(i, []).append((weight, (total - p.n * p.avg) / rest - p.avg))
    out: dict[str, list[ItemStrength]] = {}
    for group in ITEM_GROUPS:
        rows = {i: (sum(w for w, _ in d), sum(w * g for w, g in d) / sum(w for w, _ in d))
                for i, d in diffs.items() if groups[i] == group and i in stats.items}
        rows = {i: (w, g) for i, (w, g) in rows.items() if w >= MIN_ITEM_GAMES}
        if not rows:
            continue
        # 装备之间真实的差异有多大：观察到的差异减去运气造成的。真实差异越小，局数少的越往 0 靠
        real = max(sum(g * g - PLACE_SD ** 2 / w for w, g in rows.values()) / len(rows), 0.0025)
        ranked = []
        for i, (w, g) in rows.items():
            gain = g * real / (real + PLACE_SD ** 2 / w)
            ranked.append(ItemStrength(i, gain, item_tier(gain), stats.items[i]))
        out[group] = sorted(ranked, key=lambda r: -r.gain)
    return out


def item_tier(gain: float) -> str:
    return next((t for limit, t in ITEM_TIERS if gain >= limit), "D")
