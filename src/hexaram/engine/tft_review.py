"""自己的云顶对局：每局打的哪套阵容、选了什么海克斯，哪些海克斯自己拿了名次好。

一个人的对局很少，单局名次的随机波动又大（标准差约 2.3 名），所以每个海克斯都往自己的平均名次收缩，
并且写明局数。这里只有相关关系：选得多的往往是当时本来就顺的局。
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Sequence

from hexaram.data.tft.journal import Game, Offer
from hexaram.data.tft.model import Catalog
from hexaram.engine.tft import PLACE_SD, CompRating

EARLY_S, LATE_S = 120, 180  # 两边的时钟对不齐，开局前、结束后多算一点
SAME_COMP = 0.6  # 固定成员上了这么多，才算是这套阵容
PRIOR = 60.0  # 海克斯之间的真实差异约 0.3 名：2.29² ÷ 0.3² ≈ 60 局
ENOUGH = 20  # 少于这么多局时，看不出好坏


@dataclass(frozen=True)
class Review:
    game: Game
    offers: tuple[Offer, ...]
    comp: CompRating | None  # 打的是统计里的哪套阵容


@dataclass(frozen=True)
class Record:
    games: int
    avg: float
    top4: float
    win: float

    @property
    def margin(self) -> float:
        return 1.96 * PLACE_SD / math.sqrt(max(1, self.games))


@dataclass(frozen=True)
class AugmentRecord:
    augment: str
    games: int
    avg: float
    gain: float  # 比自己平均好多少名，已经按局数收缩；正数是更好

    @property
    def enough(self) -> bool:
        return self.games >= ENOUGH


def closest_comp(game: Game, ratings: Sequence[CompRating], catalog: Catalog) -> CompRating | None:
    mine = {u.id for p in game.pieces if (u := catalog.unit(p.unit))}
    best, score = None, (SAME_COMP - 1e-9, 0)
    for r in ratings:
        core = {u.unit for u in r.comp.core} | set(r.comp.carries[:1])
        if not core or r.comp.carries[0] not in mine:
            continue
        s = (len(core & mine) / len(core), r.comp.place.n)
        if s > score:
            best, score = r, s
    return best


def reviews(games: Sequence[Game], offers: Sequence[Offer], ratings: Sequence[CompRating], catalog: Catalog) -> list[Review]:
    """把读屏记下的选择按时间配到对局上。对局新的在前。"""
    out = []
    for g in games:
        mine = tuple(o for o in offers if g.start - EARLY_S <= o.at <= g.end + LATE_S)
        same_set = g.set_no in (0, catalog.set_no)
        out.append(Review(g, mine, closest_comp(g, ratings, catalog) if same_set else None))
    return out


def record(games: Sequence[Game]) -> Record | None:
    n = len(games)
    if not n:
        return None
    places = [g.place for g in games]
    return Record(n, sum(places) / n, sum(p <= 4 for p in places) / n, places.count(1) / n)


def augment_records(rows: Sequence[Review], set_no: int | None) -> list[AugmentRecord]:
    """选过的海克斯，从好到坏。只算这个赛季的，同一局选了两次一样的只算一次。"""
    rows = [r for r in rows if r.game.set_no in (0, set_no) and any(o.picked for o in r.offers)]
    if not rows:
        return []
    base = sum(r.game.place for r in rows) / len(rows)
    places: dict[str, list[int]] = {}
    for r in rows:
        for augment in {o.picked for o in r.offers if o.picked}:
            places.setdefault(augment, []).append(r.game.place)
    out = []
    for augment, got in places.items():
        n, avg = len(got), sum(got) / len(got)
        out.append(AugmentRecord(augment, n, avg, (base - avg) * n / (n + PRIOR)))
    return sorted(out, key=lambda a: (-a.gain, -a.games))
