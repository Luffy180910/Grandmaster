"""选人阶段建议：替补席换人与骰子重随。

大乱斗选人规则（2026 年）：随机分配英雄；可以和共享替补席交换；有重随点数时可以掷骰子，
旧英雄会进入替补席（在被队友拿走前还能换回来）。

评分用英雄的收缩胜率（向全局平均收缩，避免冷门英雄的小样本噪声）。
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Iterable

from grandmaster.data.aram import Dataset
from grandmaster.engine.aram.stats import expected_max, posterior_interval, shrink


@dataclass(frozen=True)
class ChampionOption:
    champion_id: int
    name: str
    source: str  # current | bench | teammate
    win_rate: float  # 收缩后
    games: int
    delta_pp: float  # 相对当前英雄
    interval: tuple[float, float]
    recommended: bool = False


@dataclass(frozen=True)
class ChampSelectAdvice:
    current: ChampionOption | None
    bench: tuple[ChampionOption, ...]  # 按胜率降序
    teammates: tuple[ChampionOption, ...]
    best_swap: ChampionOption | None
    reroll_gain_pp: float | None  # 假设旧英雄还能换回：E[max(当前, X)] − 当前
    reroll_mean_pp: float | None  # 假设换不回：E[X] − 当前
    summary: str


class ChampionAdvisor:
    def __init__(self, dataset: Dataset, strength: float = 2000.0) -> None:
        self.ds = dataset
        self.strength = strength
        total_games = sum(c.games for c in dataset.champions.values())
        total_wins = sum(c.wins for c in dataset.champions.values())
        self.global_rate = total_wins / total_games if total_games else 0.5

    def rate(self, champion_id: int) -> float:
        c = self.ds.champions.get(int(champion_id))
        if c is None:
            return self.global_rate
        return shrink(c.wins, c.games, self.global_rate, self.strength)

    def tier_list(self) -> list[tuple[int, float]]:
        return sorted(((cid, self.rate(cid)) for cid in self.ds.champions), key=lambda x: x[1], reverse=True)

    def _option(self, cid: int, source: str, ref: float) -> ChampionOption:
        c = self.ds.champions.get(cid)
        games = c.games if c else 0
        wins = c.wins if c else 0
        wr = self.rate(cid)
        return ChampionOption(
            champion_id=cid,
            name=self.ds.champion_name(cid),
            source=source,
            win_rate=wr,
            games=games,
            delta_pp=(wr - ref) * 100.0,
            interval=posterior_interval(wins, games, self.global_rate, self.strength),
        )

    def advise(
        self,
        current_id: int | None,
        bench_ids: Iterable[int] = (),
        teammate_ids: Iterable[int] = (),
        rerolls_remaining: int | None = None,
        reroll_pool_ids: Iterable[int] | None = None,
        threshold_pp: float = 1.0,
    ) -> ChampSelectAdvice:
        bench_ids = [int(c) for c in bench_ids if c]
        teammate_ids = [int(c) for c in teammate_ids if c]
        ref = self.rate(current_id) if current_id else self.global_rate

        current = self._option(int(current_id), "current", ref) if current_id else None
        bench, mates = (sorted((self._option(c, source, ref) for c in ids), key=lambda o: o.win_rate, reverse=True)
                        for ids, source in ((bench_ids, "bench"), (teammate_ids, "teammate")))
        best_swap = None
        if bench and current and bench[0].delta_pp >= threshold_pp:
            best_swap = bench[0]
            bench[0] = replace(bench[0], recommended=True)

        reroll_gain = reroll_mean = None
        if current and (rerolls_remaining is None or rerolls_remaining > 0):
            reroll_gain, reroll_mean = self._reroll(ref, {int(current_id), *bench_ids, *teammate_ids}, reroll_pool_ids)

        if current is None:
            summary = "等待分配英雄"
        elif best_swap:
            summary = f"建议换「{best_swap.name}」（胜率 {best_swap.delta_pp:+.1f}%）"
        elif reroll_mean is not None and reroll_mean > threshold_pp and rerolls_remaining:
            summary = f"当前英雄偏弱，可以掷骰子（平均 {reroll_mean:+.1f}%）"
        else:
            summary = f"保持「{current.name}」"
        return ChampSelectAdvice(current, tuple(bench), tuple(mates), best_swap, reroll_gain, reroll_mean, summary)

    def _reroll(self, ref: float, in_game: set[int], pool_ids: Iterable[int] | None) -> tuple[float | None, float | None]:
        """掷一次骰子比现在的英雄好多少：还能换回来的话、换不回来的话。in_game：这一局已经有人用的，掷不到。"""
        ids = self.ds.champions if pool_ids is None else pool_ids
        pool = [self.rate(c) for c in ids if int(c) not in in_game and int(c) in self.ds.champions]
        if not pool:
            return None, None
        return (expected_max(ref, pool) - ref) * 100.0, (sum(pool) / len(pool) - ref) * 100.0
