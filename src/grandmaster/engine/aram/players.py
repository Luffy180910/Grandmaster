"""队友和对手最近打得怎么样。

客户端一次只给一二十局，其中海斗更少，光靠运气胜率就能差出二三十个百分点。所以这里只数局数、胜场和杀人数，
不评分、不排高低，也不说谁强谁弱。
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Iterable, Sequence

from grandmaster.data.aram.players import Played

MARKS = 10  # 最近几局的输赢各画一格


@dataclass(frozen=True)
class Form:
    games: int
    wins: int
    mayhem: bool  # 数的是海斗；最近没打过海斗时，数的是别的模式
    kda: tuple[float, float, float]  # 平均每局杀人、死亡、助攻
    marks: tuple[bool, ...]  # 最近几局的输赢，新的在前
    on_games: int  # 其中用这一局的英雄打的
    on_wins: int


def form(played: Sequence[Played], champion: int = 0) -> Form | None:
    """有海斗就只数海斗。一局都没有时返回 None。played 新的在前。"""
    mayhem = [g for g in played if g.mayhem]
    games = mayhem or list(played)
    if not games:
        return None
    same = [g for g in games if champion and g.champion == champion]
    kda = tuple(sum(values) / len(games) for values in zip(*((g.kills, g.deaths, g.assists) for g in games)))
    return Form(len(games), sum(g.win for g in games), bool(mayhem), kda, tuple(g.win for g in games[:MARKS]),
                len(same), sum(g.win for g in same))


@dataclass(frozen=True)
class Side:
    """一边几个人的海斗对局加在一起。"""

    people: int
    games: int
    wins: int

    @property
    def rate(self) -> float:
        return self.wins / self.games

    @property
    def swing(self) -> float:
        """光靠运气，胜率就能上下差多少（95% 的时候不会超过）。"""
        return 1.96 * 0.5 / math.sqrt(self.games)


def side(forms: Iterable[Form | None]) -> Side | None:
    """只加海斗的：别的模式的胜率和海斗不是一回事。"""
    got = [f for f in forms if f is not None and f.mayhem]
    return Side(len(got), sum(f.games for f in got), sum(f.wins for f in got)) if got else None
