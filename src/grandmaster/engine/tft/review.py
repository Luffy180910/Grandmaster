"""自己的云顶对局：每局打的哪套阵容、选了什么海克斯、金币等级血量怎么走，哪些海克斯自己拿了名次好。

一个人的对局很少，单局名次的随机波动又大（标准差约 2.3 名），所以每个海克斯都往自己的平均名次收缩，
并且写明局数。这里只有相关关系：选得多的往往是当时本来就顺的局。
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Mapping, Sequence

from grandmaster.data.tft.details import NOTHING, Details
from grandmaster.data.tft.journal import Game, Offer, Round, Track, stage_order
from grandmaster.data.tft.model import Catalog
from grandmaster.data.tft.shots import Shot
from grandmaster.engine.tft.comps import PLACE_SD, CompRating

EARLY_S, LATE_S = 120, 180  # 两边的时钟对不齐，开局前、结束后多算一点
SAME_COMP = 0.6  # 固定成员上了这么多，才算是这套阵容
PRIOR = 60.0  # 海克斯之间的真实差异约 0.3 名：2.29² ÷ 0.3² ≈ 60 局
ENOUGH = 20  # 少于这么多局时，看不出好坏


@dataclass(frozen=True)
class Review:
    game: Game
    offers: tuple[Offer, ...]
    comp: CompRating | None  # 打的是统计里的哪套阵容
    rounds: tuple[Round, ...] = ()  # 每个回合的金币、等级、血量，没记到时为空
    shots: tuple[Shot, ...] = ()  # 局内通过路飞截下的画面，没截时为空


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


def _span(game: Game, alive: int | None) -> tuple[str, float, float]:
    """(编号, 什么时候开始, 自己什么时候打完)。战绩里的结束时间是整局的，先出局的不用等到那时候。"""
    return game.id, game.start, min(game.end, game.start + alive) if alive else game.end


def _playing(spans: Sequence[tuple[str, float, float]], at: float) -> str:
    """这个时间在打哪一局。

    先出局的人不用等这一局打完就能开下一局，两局的时间会叠在一起，那时在打的是后开的。后开的还没打完时战绩里没有它，
    所以还要看自己是什么时候出局的，不然它的海克斯会先算到上一局头上。
    """
    near = [(start <= at, start, gid) for gid, start, end in spans if start - EARLY_S <= at <= end + LATE_S]
    return max(near)[2] if near else ""


def merge_rounds(tracks: Sequence[Track]) -> tuple[Round, ...]:
    """中途重开过程序的，一局有好几段，合成一段。同一个回合记了两次时，后来的补前面的。"""
    found: dict[str, Round] = {}
    for new in (r for t in sorted(tracks, key=lambda t: t.at) for r in t.rounds):
        old = found.get(new.stage, new)
        peaks = [p for p in (old.peak, new.peak) if p is not None]
        found[new.stage] = Round(new.stage, _newer(old.gold, new.gold), max(peaks, default=None),
                                 _newer(old.level, new.level), _newer(old.hp, new.hp))
    return tuple(sorted(found.values(), key=lambda r: stage_order(r.stage)))


def _newer(old: int | None, new: int | None) -> int | None:
    return old if new is None else new


def reviews(games: Sequence[Game], offers: Sequence[Offer], ratings: Sequence[CompRating], catalog: Catalog,
            tracks: Sequence[Track] = (), details: Mapping[str, Details] | None = None,
            shots: Sequence[Shot] = ()) -> list[Review]:
    """把读屏记下的选择、回合和局内截图按时间配到对局上。对局新的在前。"""
    chosen, played, snapped = {}, {}, {}
    spans = [_span(g, (details or {}).get(g.id, NOTHING).alive) for g in games]
    for o in offers:
        chosen.setdefault(_playing(spans, o.at), []).append(o)
    for t in tracks:
        played.setdefault(_playing(spans, t.end), []).append(t)
    for s in shots:
        snapped.setdefault(_playing(spans, s.at), []).append(s)
    out = []
    for g in games:
        same_set = g.set_no in (0, catalog.set_no)
        out.append(Review(g, tuple(chosen.get(g.id, ())), closest_comp(g, ratings, catalog) if same_set else None,
                          merge_rounds(played.get(g.id, ())), tuple(snapped.get(g.id, ()))))
    return out


def level_ups(rounds: Sequence[Round]) -> list[tuple[int, int]]:
    """升级发生在第几个回合（从 0 数），升到几级。第一次看到的等级不算升级；等级不会降，读低了的不算。"""
    out, now = [], None
    for i, r in enumerate(rounds):
        if r.level is None:
            continue
        if now is not None and r.level > now:
            out.append((i, r.level))
        now = max(r.level, now or 0)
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
        for augment in dict.fromkeys(o.picked for o in r.offers if o.picked):  # 按选的先后，一样好的才不会每次打开换个顺序
            places.setdefault(augment, []).append(r.game.place)
    out = []
    for augment, got in places.items():
        n, avg = len(got), sum(got) / len(got)
        out.append(AugmentRecord(augment, n, avg, (base - avg) * n / (n + PRIOR)))
    return sorted(out, key=lambda a: (-a.gain, -a.games))
