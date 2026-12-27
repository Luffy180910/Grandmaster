"""海克斯评分：英雄基线校正 + 贝叶斯收缩。

原始的「英雄 × 海克斯胜率」有两个问题：

1. **英雄混杂**：强势英雄拿什么海克斯胜率都高。所以评分统一用相对本英雄基线的差值
   ``Δ = 校正后胜率 − 本英雄总体胜率``。
2. **小样本**：英雄 × 海克斯有两万多个格子，很多只有几百局。所以先估计每个海克斯在
   「所有英雄内部」的平均效应 e（logit 空间，按局数加权），再以
   ``expit(logit(本英雄基线) + e)`` 为先验做 Beta-Binomial 收缩。
   没有数据的组合直接等于先验，不会出现空白。

注意：数据统计的是「对局结束时持有」，任务型、后期才给的海克斯会受对局时长影响，
这里的 Δ 仍是相关关系，不是因果效应（见 README「统计口径」）。
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field, replace

from grandmaster.data.aram.dataset import Augment, Dataset
from grandmaster.engine.aram.stats import expit, logit, posterior_interval, shrink

# Δ 胜率（百分点）分档阈值，按 16.24 国服数据的分布校准，见 tests/test_real_data.py
TIER_THRESHOLDS: tuple[tuple[str, float], ...] = (("S", 3.5), ("A", 1.5), ("B", 0.0), ("C", -3.5))
TIER_FALLBACK = "D"

UPGRADE_PREFIX = re.compile(r"^(升级|質變|质变)[:：]\s*")


def tier_for(delta_pp: float) -> str:
    for tier, threshold in TIER_THRESHOLDS:
        if delta_pp >= threshold:
            return tier
    return TIER_FALLBACK


@dataclass(frozen=True)
class AugmentScore:
    augment: Augment
    champion_id: int
    win_rate: float  # 收缩后的胜率
    baseline: float  # 本英雄总体胜率（收缩后）
    prior: float  # 先验：本英雄基线 + 全英雄平均效应
    games: int
    raw_win_rate: float | None
    interval: tuple[float, float]
    tier: str
    rank: int = 0  # 本英雄同稀有度内的名次（1 = 最好）
    rank_total: int = 0
    unreliable: str = ""  # 数据口径有偏差的原因（例如任务型海克斯）
    available: bool = True  # False：该英雄几乎没有这个海克斯的记录，大概率不在其卡池
    reasons: tuple[str, ...] = field(default=())

    @property
    def delta(self) -> float:
        return self.win_rate - self.baseline

    @property
    def delta_pp(self) -> float:
        return self.delta * 100.0

    @property
    def effect_pp(self) -> float:
        return (self.prior - self.baseline) * 100.0


class AugmentModel:
    def __init__(
        self,
        dataset: Dataset,
        strength: float = 300.0,
        champion_strength: float = 2000.0,
        effect_smoothing: float = 30.0,
        effect_strength: float = 3000.0,
        availability_min_games: int = 30,
        availability_ratio: float = 1e-4,
        pool_filter_min: int = 30,
    ) -> None:
        """
        :param strength: 英雄 × 海克斯收缩强度（等效局数）。
        :param champion_strength: 英雄基线向全局胜率收缩的强度。
        :param effect_smoothing: 计算全英雄平均效应时，单个格子向本英雄基线的轻度平滑。
        :param effect_strength: 全英雄平均效应向 0 收缩的强度（按该海克斯总局数）。
        :param availability_min_games / availability_ratio: 英雄 × 海克斯的局数低于
            ``max(min_games, 英雄局数 × ratio)`` 时视为「不在该英雄卡池」。数据里这类格子
            通常只有 1~5 局（来自随机授予海克斯的效果），真实可选的组合一般有上千局。
        :param pool_filter_min: 某英雄达标的组合少于这个数时认为数据太稀疏，不做卡池过滤。
        """
        self.ds = dataset
        self.strength = strength
        self.availability_min_games = availability_min_games
        self.availability_ratio = availability_ratio
        total_games = sum(c.games for c in dataset.champions.values())
        total_wins = sum(c.wins for c in dataset.champions.values())
        self.global_rate = total_wins / total_games if total_games else 0.5
        self.baselines = {
            cid: shrink(c.wins, c.games, self.global_rate, champion_strength) for cid, c in dataset.champions.items()
        }
        self.effects, self.effect_games = self._augment_effects(effect_smoothing, effect_strength)
        # 数据太稀疏的英雄（可用组合很少）不做卡池过滤，避免把所有海克斯都判成「不在卡池」
        self._filter_pool: set[int] = {
            cid for cid in dataset.overall_champions if self._count_available(cid) >= pool_filter_min
        }
        self._ranking_cache: dict[tuple[int, str], list[AugmentScore]] = {}

    # ------------------------------------------------------------------ 模型
    def _augment_effects(self, smoothing: float, strength: float) -> tuple[dict[int, float], dict[int, int]]:
        num: dict[int, float] = {}
        den: dict[int, int] = {}
        for cid, row in self.ds.champion_augments.items():
            base = self.baselines.get(cid, self.global_rate)
            lb = logit(base)
            for aid, rec in row.items():
                if rec.games <= 0:
                    continue
                p = shrink(rec.wins, rec.games, base, smoothing)
                num[aid] = num.get(aid, 0.0) + rec.games * (logit(p) - lb)
                den[aid] = den.get(aid, 0) + rec.games
        effects = {aid: (num[aid] / den[aid]) * den[aid] / (den[aid] + strength) for aid in num}
        return effects, den

    def baseline(self, champion_id: int) -> float:
        return self.baselines.get(int(champion_id), self.global_rate)

    def _availability_threshold(self, champion_id: int) -> float:
        champ = self.ds.overall_champions.get(int(champion_id))
        return max(self.availability_min_games, (champ.games if champ else 0) * self.availability_ratio)

    def _count_available(self, champion_id: int) -> int:
        row = self.ds.overall_champion_augments.get(int(champion_id)) or {}
        t = self._availability_threshold(champion_id)
        return sum(1 for rec in row.values() if rec.games >= t)

    def is_available(self, champion_id: int, augment_id: int) -> bool:
        if int(champion_id) not in self._filter_pool:
            return True  # 没有该英雄的数据或数据太少时不做过滤
        rec = (self.ds.overall_champion_augments.get(int(champion_id)) or {}).get(int(augment_id))
        return (rec.games if rec else 0) >= self._availability_threshold(champion_id)

    def score(self, champion_id: int, augment_id: int, with_rank: bool = True) -> AugmentScore | None:
        champion_id, augment_id = int(champion_id), int(augment_id)
        aug = self.ds.augments.get(augment_id)
        if aug is None:
            return None
        if with_rank:
            for s in self.ranking(champion_id, aug.rarity):
                if s.augment.id == augment_id:
                    return s
        return self._score(champion_id, aug)  # 不在卡池的海克斯没有名次

    def _score(self, champion_id: int, aug: Augment) -> AugmentScore:
        base = self.baseline(champion_id)
        effect = self.effects.get(aug.id, 0.0)
        prior = expit(logit(base) + effect)
        rec = self.ds.champion_augments.get(champion_id, {}).get(aug.id)
        games = rec.games if rec else 0
        wins = rec.wins if rec else 0
        post = shrink(wins, games, prior, self.strength)
        interval = posterior_interval(wins, games, prior, self.strength)
        delta_pp = (post - base) * 100.0

        available = self.is_available(champion_id, aug.id)
        reasons: list[str] = []
        if not available:
            reasons.append("该英雄几乎没有这个海克斯的记录，可能不在其卡池")
        elif games >= self.ds.meta.low_sample_threshold:
            reasons.append(f"本英雄持有时胜率 {wins / games:.1%}（{_fmt_games(games)}局）")
        elif games > 0:
            reasons.append(f"本英雄样本少（{games} 局），部分参考全英雄平均效应")
        else:
            reasons.append("本英雄无样本，按全英雄平均效应估计")
        reasons.append(f"全英雄校正效应 {(prior - base) * 100:+.1f}%")
        upgrade_item = self.upgrade_item_name(aug)
        if upgrade_item and self._in_core_builds(champion_id, upgrade_item):
            reasons.append(f"核心出装含「{upgrade_item}」")

        return AugmentScore(
            augment=aug,
            champion_id=champion_id,
            win_rate=post,
            baseline=base,
            prior=prior,
            games=games,
            raw_win_rate=(wins / games) if games else None,
            interval=interval,
            tier=tier_for(delta_pp),
            unreliable=self.ds.meta.excluded_augments.get(aug.id, ""),
            available=available,
            reasons=tuple(reasons),
        )

    def ranking(self, champion_id: int, rarity: str | None = None) -> list[AugmentScore]:
        """本英雄卡池内的海克斯排名（按 Δ 降序），rarity 为 None 时包含全部稀有度。"""
        key = (int(champion_id), rarity or "*")
        cached = self._ranking_cache.get(key)
        if cached is not None:
            return cached
        augs = [
            a
            for a in self.ds.augments.values()
            if (rarity is None or a.rarity == rarity) and self.is_available(champion_id, a.id)
        ]
        scores = sorted((self._score(int(champion_id), a) for a in augs), key=lambda s: s.delta, reverse=True)
        total = len(scores)
        ranked = [replace(s, rank=i + 1, rank_total=total) for i, s in enumerate(scores)]
        self._ranking_cache[key] = ranked
        return ranked

    def pool(self, champion_id: int, rarity: str, exclude: set[int] | frozenset[int] = frozenset()) -> list[AugmentScore]:
        """重随时可能出现的同稀有度海克斯（排除当前卡、已拥有和口径有偏差的）。"""
        excluded = set(exclude) | set(self.ds.meta.excluded_augments)
        return [s for s in self.ranking(champion_id, rarity) if s.augment.id not in excluded]

    # ------------------------------------------------------------------ 出装联动
    def upgrade_item_name(self, aug: Augment) -> str | None:
        """「升级：中娅」→ 对应装备全名（找不到返回 None）。"""
        if not aug.name.startswith("升级"):
            return None
        stem = UPGRADE_PREFIX.sub("", aug.name).strip()
        if not stem:
            return None
        candidates = [it for it in self.ds.items.values() if stem in it.name and it.category == "complete_equipment"]
        if not candidates:
            candidates = [it for it in self.ds.items.values() if stem in it.name]
        if not candidates:
            return None
        return min(candidates, key=lambda it: len(it.name)).name

    def _in_core_builds(self, champion_id: int, item_name: str) -> bool:
        for route in self.ds.core_builds.get(champion_id, []):
            if any(self.ds.item_name(i) == item_name for i in route.items):
                return True
        return False


def _fmt_games(n: int) -> str:
    if n >= 10000:
        return f"{n / 10000:.1f}万"
    return str(n)
