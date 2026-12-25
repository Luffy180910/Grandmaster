"""自己的海斗战绩：每个英雄、每个海克斯打了几局、赢了几局，旁边放上大家的胜率作参考。

一个人的对局很少：20 局的胜率，光靠运气就能上下差二十多个百分点。所以这里只数数，不评档位、不说好坏，
局数不够的标出来。
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Iterable, Sequence

from grandmaster.data.aram.my_games import MyGame
from grandmaster.engine.aram.augments import AugmentModel

ENOUGH = 20  # 不到这么多局的，胜率高低多半是运气


@dataclass(frozen=True)
class Tally:
    id: int  # 英雄或海克斯的编号，合计是 0
    games: int
    wins: int
    usual: float | None  # 同样的英雄（拿同样的海克斯），大家的胜率

    @property
    def rate(self) -> float:
        return self.wins / self.games

    @property
    def enough(self) -> bool:
        return self.games >= ENOUGH

    @property
    def swing(self) -> float:
        """光靠运气，胜率就能上下差多少（95% 的时候不会超过）。"""
        return 1.96 * 0.5 / math.sqrt(self.games)


def _tally(rows: Iterable[tuple[int, MyGame, float | None]]) -> list[Tally]:
    """按编号合起来，打得多的在前。"""
    groups: dict[int, list[tuple[bool, float | None]]] = {}
    for key, game, usual in rows:
        groups.setdefault(key, []).append((game.win, usual))
    out = []
    for key, got in groups.items():
        usual = [u for _, u in got if u is not None]
        out.append(Tally(key, len(got), sum(win for win, _ in got), sum(usual) / len(usual) if usual else None))
    return sorted(out, key=lambda t: (-t.games, -t.wins, t.id))


def _champion_rate(model: AugmentModel | None, game: MyGame) -> float | None:
    return model.baselines.get(game.champion) if model is not None else None


def total(games: Sequence[MyGame], model: AugmentModel | None) -> Tally | None:
    rows = _tally((0, g, _champion_rate(model, g)) for g in games)
    return rows[0] if rows else None


def by_champion(games: Sequence[MyGame], model: AugmentModel | None) -> list[Tally]:
    return _tally((g.champion, g, _champion_rate(model, g)) for g in games)


def by_augment(games: Sequence[MyGame], model: AugmentModel | None) -> list[Tally]:
    """海克斯在不同英雄身上差很多，所以和「自己用过的那些英雄拿它」的胜率比，不和它的总胜率比。"""

    def usual(game: MyGame, augment: int) -> float | None:
        score = model.score(game.champion, augment, with_rank=False) if model is not None else None
        return score.win_rate if score is not None else None

    return _tally((a, g, usual(g, a)) for g in games for a in g.augments)
