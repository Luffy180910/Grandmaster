"""海克斯评分：英雄基线校正 + 贝叶斯收缩 + 分轮次条件评分 + 双卡超额协同。

原始的「英雄 × 海克斯胜率」有两个问题：

1. **英雄混杂**：强势英雄拿什么海克斯胜率都高。所以评分统一用相对本英雄基线的差值
   ``Δ = 校正后胜率 − 本英雄总体胜率``。
2. **小样本**：英雄 × 海克斯有两万多个格子，很多只有几百局。所以先估计每个海克斯在
   「所有英雄内部」的平均效应 e（logit 空间，按局数加权），再以
   ``expit(logit(本英雄基线) + e)`` 为先验做 Beta-Binomial 收缩。
   没有数据的组合直接等于先验，不会出现空白。

当数据集包含分轮次统计（``stage_augments``）或双卡组合（``augment_synergies``）时：
- 按当前轮次 ``round_no`` 切换为轮次内中心化评分，去掉该轮整体的胜率抬高（但不同海克斯在长局里的选择偏差仍然存在）；
- 对已选海克斯 ``owned_ids`` 计算超过独立 logit 叠加预期的正协同加分（数据本身偏向高胜率挑选，发现不了负协同）。
"""

from __future__ import annotations

import re
from collections.abc import Iterable
from dataclasses import dataclass, field, replace

from grandmaster.data.aram import Augment, Dataset
from grandmaster.engine.aram.linkage import SWITCH_THRESHOLD, augment_archetype_weights
from grandmaster.engine.aram.stats import expit, logit, posterior_interval, shrink

# Δ 胜率（百分点）分档阈值，按 ARAMKit 16.24 翻牌卡池分布校准，见 tools/calibrate_aramkit.py
TIER_THRESHOLDS: tuple[tuple[str, float], ...] = (("S", 2.5), ("A", 1.0), ("B", -0.5), ("C", -3.5))
TIER_FALLBACK = "D"
SYNERGY_MIN_GAMES = 1000
SYNERGY_STRENGTH = 6000.0  # 组合表偏向高胜率筛选，采用更强收缩避免数值过度乐观
SYNERGY_MAX_LOGIT = 0.6  # 仅允许正协同加分（该列表并非高频 Top 10，发现不了负协同）
SYNERGY_DISPLAY_MIN_PP = 0.8  # 收缩后协同增幅达到此值才展示联动标
HIGH_HERO_PRIOR_STRENGTH = 1000.0  # high 英雄基线向独立 (all - high) 收缩强度
HIGH_AUG_PRIOR_STRENGTH = 1500.0  # high 海克斯向独立 (all - high) 后验收缩强度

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
    baseline: float  # 本英雄总体胜率（或该轮次基线胜率，收缩后）
    prior: float  # 先验：本英雄基线 + 全英雄平均效应
    games: int
    interval: tuple[float, float]
    tier: str
    rank: int = 0  # 本英雄同稀有度内的名次（1 = 最好）
    rank_total: int = 0
    unreliable: str = ""  # 数据口径有偏差的原因（例如任务型海克斯）
    available: bool = True  # False：该英雄几乎没有这个海克斯的记录，大概率不在其卡池
    reasons: tuple[str, ...] = field(default=())
    links: tuple[str, ...] = field(default=())  # 联动简标：双卡协同、流派适配、核心装升级

    @property
    def delta(self) -> float:
        return self.win_rate - self.baseline

    @property
    def delta_pp(self) -> float:
        return self.delta * 100.0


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
        high_strength: float = HIGH_AUG_PRIOR_STRENGTH,
    ) -> None:
        self.ds = dataset
        self.strength = strength
        self._champion_strength = champion_strength
        self._effect_smoothing = effect_smoothing
        self._effect_strength = effect_strength
        self._high_strength = high_strength
        self.availability_min_games = availability_min_games
        self.availability_ratio = availability_ratio
        total_games = sum(c.games for c in dataset.champions.values())
        total_wins = sum(c.wins for c in dataset.champions.values())
        self.global_rate = total_wins / total_games if total_games else 0.5
        self.baselines = {
            cid: shrink(c.wins, c.games, self.global_rate, champion_strength) for cid, c in dataset.champions.items()
        }
        self.effects = self._augment_effects(effect_smoothing, effect_strength)
        self._rest_aug_delta: dict[int, dict[int, float]] = {}
        if dataset.band == "high" and dataset.overall_champion_augments is not dataset.champion_augments:
            self._init_high_hierarchy()
        # 数据太稀疏的英雄（可用组合很少）不做卡池过滤，避免把所有海克斯都判成「不在卡池」
        self._filter_pool: set[int] = {
            cid for cid in dataset.overall_champions if self._count_available(cid) >= pool_filter_min
        }
        self._ranking_cache: dict[tuple[int, str, int | None], list[AugmentScore]] = {}
        self._stage_baselines: dict[int, dict[int, float]] = {}
        self._stage_effects: dict[int, dict[int, float]] = {}
        self._synergy_index: dict[int, dict[tuple[int, int], tuple[int, int]]] = {
            cid: {s.pair: (s.games, s.wins) for s in syns} for cid, syns in dataset.augment_synergies.items()
        }
        self._aug_items_index: dict[int, dict[int, list]] = {}
        for cid, links in dataset.augment_items.items():
            by_aug: dict[int, list] = {}
            for lk in links:
                by_aug.setdefault(lk.augment_id, []).append(lk)
            self._aug_items_index[cid] = by_aug

    def _init_high_hierarchy(self) -> None:
        """high 分段以独立的 rest = all - high 后验作分层先验，降低冷门组合方差。"""
        rest_c: dict[int, tuple[int, int]] = {}
        for cid, ca in self.ds.overall_champions.items():
            ch = self.ds.champions.get(cid)
            g = max(0, ca.games - (ch.games if ch else 0))
            w = max(0, min(g, ca.wins - (ch.wins if ch else 0)))
            if g > 0:
                rest_c[cid] = (g, w)
        if not rest_c:
            return
        rg = sum(g for g, _ in rest_c.values())
        rw = sum(w for _, w in rest_c.values())
        r_glob = rw / rg if rg else 0.5
        r_base = {cid: shrink(w, g, r_glob, self._champion_strength) for cid, (g, w) in rest_c.items()}
        for cid, ch in self.ds.champions.items():
            if cid in r_base:
                self.baselines[cid] = shrink(ch.wins, ch.games, r_base[cid], HIGH_HERO_PRIOR_STRENGTH)
        num: dict[int, float] = {}
        den: dict[int, int] = {}
        rest_rows: dict[int, dict[int, tuple[int, int]]] = {}
        for cid, row_a in self.ds.overall_champion_augments.items():
            if cid not in r_base:
                continue
            row_h = self.ds.champion_augments.get(cid, {})
            lb = logit(r_base[cid])
            r_row: dict[int, tuple[int, int]] = {}
            for aid, ra in row_a.items():
                rh = row_h.get(aid)
                g = max(0, ra.games - (rh.games if rh else 0))
                w = max(0, min(g, ra.wins - (rh.wins if rh else 0)))
                if g <= 0:
                    continue
                r_row[aid] = (g, w)
                p = shrink(w, g, r_base[cid], self._effect_smoothing)
                num[aid] = num.get(aid, 0.0) + g * (logit(p) - lb)
                den[aid] = den.get(aid, 0) + g
            if r_row:
                rest_rows[cid] = r_row
        r_eff = {aid: t / (den[aid] + self._effect_strength) for aid, t in num.items()}
        for cid, r_row in rest_rows.items():
            lb = logit(r_base[cid])
            self._rest_aug_delta[cid] = {
                aid: logit(shrink(w, g, expit(lb + r_eff.get(aid, 0.0)), self.strength)) - lb
                for aid, (g, w) in r_row.items()
            }

    # ------------------------------------------------------------------ 模型
    def _augment_effects(self, smoothing: float, strength: float) -> dict[int, float]:
        """每个海克斯的全英雄平均效应：各英雄的提升按局数平均，局数少的往 0 收缩。"""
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
        return {aid: total / (den[aid] + strength) for aid, total in num.items()}

    def _ensure_stage(self, round_no: int) -> None:
        """按轮次懒加载该轮的英雄基线与全英雄平均效应，抵消第 4 轮提前结束局选择偏差。"""
        if round_no in self._stage_baselines:
            return
        bases: dict[int, float] = {}
        num: dict[int, float] = {}
        den: dict[int, int] = {}
        for cid, stages in self.ds.stage_augments.items():
            row = stages.get(round_no)
            if not row:
                continue
            tot_g = sum(r.games for r in row.values())
            tot_w = sum(r.wins for r in row.values())
            base = shrink(tot_w, tot_g, self.baseline(cid), self._champion_strength) if tot_g else self.baseline(cid)
            bases[cid] = base
            lb = logit(base)
            for aid, rec in row.items():
                if rec.games <= 0:
                    continue
                p = shrink(rec.wins, rec.games, base, self._effect_smoothing)
                num[aid] = num.get(aid, 0.0) + rec.games * (logit(p) - lb)
                den[aid] = den.get(aid, 0) + rec.games
        self._stage_baselines[round_no] = bases
        self._stage_effects[round_no] = {aid: total / (den[aid] + self._effect_strength) for aid, total in num.items()}

    def baseline(self, champion_id: int, round_no: int | None = None) -> float:
        cid = int(champion_id)
        if round_no is not None and self.ds.stage_augments:
            self._ensure_stage(int(round_no))
            if cid in self._stage_baselines.get(int(round_no), {}):
                return self._stage_baselines[int(round_no)][cid]
        return self.baselines.get(cid, self.global_rate)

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

    def synergy_bonus(self, champion_id: int, augment_id: int, owned_ids: Iterable[int]) -> tuple[float, tuple[str, ...], tuple[str, ...]]:
        """计算候选海克斯与已选海克斯的 logit 超额正协同，返回 ``(logit_bonus, 详细理由, 简短联动标)``。

        注意：ARAMKit 的 ``augmentCombinations`` 并非按场次排序的高频 Top 10，而是偏向高胜率挑出的子集，
        因此只能用于给正协同加分（发现不了负协同），且数值经过较强收缩以防偏乐观。
        """
        cid, aid = int(champion_id), int(augment_id)
        pairs = self._synergy_index.get(cid)
        if not pairs:
            return 0.0, (), ()
        row = self.ds.champion_augments.get(cid) or {}
        base = self.baseline(cid)
        lb = logit(base)
        cand_rec = row.get(aid)
        if not cand_rec or cand_rec.games < SYNERGY_MIN_GAMES:
            return 0.0, (), ()
        p_cand = shrink(cand_rec.wins, cand_rec.games, base, self.strength)

        total_excess = 0.0
        notes: list[str] = []
        links: list[str] = []
        for oid in sorted({int(x) for x in owned_ids if int(x) != aid}):
            key = (aid, oid) if aid < oid else (oid, aid)
            syn = pairs.get(key)
            own_rec = row.get(oid)
            if not syn or syn[0] < SYNERGY_MIN_GAMES or not own_rec or own_rec.games < SYNERGY_MIN_GAMES:
                continue
            games, wins = syn
            p_own = shrink(own_rec.wins, own_rec.games, base, self.strength)
            pred_logit = logit(p_cand) + logit(p_own) - lb
            obs_wr = wins / games
            raw_excess = logit(obs_wr) - pred_logit
            if raw_excess <= 0.0:
                continue  # 仅给正协同加分
            shrunk = raw_excess * (games / (games + SYNERGY_STRENGTH))
            clamped = min(SYNERGY_MAX_LOGIT, shrunk)
            total_excess += clamped
            shrunk_pp = (expit(pred_logit + clamped) - expit(pred_logit)) * 100.0
            if shrunk_pp >= SYNERGY_DISPLAY_MIN_PP:
                oname = self.ds.augments[oid].name if oid in self.ds.augments else f"#{oid}"
                notes.append(f"联动「{oname}」正协同 +{shrunk_pp:.1f}%（组合胜率 {obs_wr:.1%}）")
                links.append(f"联动「{oname}」+{shrunk_pp:.1f}%")
        return min(SYNERGY_MAX_LOGIT, total_excess), tuple(notes), tuple(links)

    def score(
        self,
        champion_id: int,
        augment_id: int,
        with_rank: bool = True,
        round_no: int | None = None,
        owned_ids: Iterable[int] = (),
    ) -> AugmentScore | None:
        champion_id, augment_id = int(champion_id), int(augment_id)
        aug = self.ds.augments.get(augment_id)
        if aug is None:
            return None
        base_score: AugmentScore | None = None
        if with_rank:
            for s in self.ranking(champion_id, aug.rarity, round_no=round_no):
                if s.augment.id == augment_id:
                    base_score = s
                    break
        if base_score is None:
            base_score = self._score(champion_id, aug, round_no=round_no)
        owned = tuple(int(x) for x in owned_ids)
        if not owned:
            return base_score
        bonus, syn_notes, syn_links = self.synergy_bonus(champion_id, augment_id, owned)
        if bonus == 0.0 and not syn_notes:
            return base_score
        new_wr = expit(logit(base_score.win_rate) + bonus)
        new_delta_pp = (new_wr - base_score.baseline) * 100.0
        return replace(
            base_score,
            win_rate=new_wr,
            tier=tier_for(new_delta_pp),
            reasons=(*syn_notes, *base_score.reasons),
            links=(*syn_links, *base_score.links),
        )

    def _score(self, champion_id: int, aug: Augment, round_no: int | None = None) -> AugmentScore:
        stage_row = (
            self.ds.stage_augments.get(champion_id, {}).get(int(round_no))
            if round_no is not None and self.ds.stage_augments
            else None
        )
        if stage_row is not None:
            self._ensure_stage(int(round_no))
            base = self.baseline(champion_id, round_no=round_no)
            effect = self._stage_effects.get(int(round_no), {}).get(aug.id, self.effects.get(aug.id, 0.0))
            rec = stage_row.get(aug.id)
        else:
            base = self.baseline(champion_id)
            effect = self.effects.get(aug.id, 0.0)
            rec = self.ds.champion_augments.get(champion_id, {}).get(aug.id)

        rest_delta = self._rest_aug_delta.get(champion_id, {}).get(aug.id)
        if rest_delta is not None:
            prior = expit(logit(base) + rest_delta)
            eff_strength = self._high_strength
        else:
            prior = expit(logit(base) + effect)
            eff_strength = self.strength
        games = rec.games if rec else 0
        wins = rec.wins if rec else 0
        post = shrink(wins, games, prior, eff_strength)
        interval = posterior_interval(wins, games, prior, eff_strength)
        delta_pp = (post - base) * 100.0

        available = self.is_available(champion_id, aug.id)
        reasons: list[str] = []
        stage_tag = f"第 {round_no} 轮" if stage_row is not None else ""
        if not available:
            reasons.append("该英雄几乎没有这个海克斯的记录，可能不在其卡池")
        elif games >= self.ds.meta.low_sample_threshold:
            reasons.append(f"本英雄{stage_tag}持有时胜率 {wins / games:.1%}（{_fmt_games(games)}局）")
        elif games > 0:
            reasons.append(f"本英雄{stage_tag}样本少（{games} 局），部分参考全英雄平均效应")
        else:
            reasons.append(f"本英雄{stage_tag}无样本，按全英雄平均效应估计")
        reasons.append(f"全英雄{stage_tag}校正效应 {(prior - base) * 100:+.1f}%")
        links: list[str] = []
        upgrade_item = self.upgrade_item_name(aug)
        if upgrade_item and self._in_core_builds(champion_id, upgrade_item):
            reasons.append(f"核心出装含「{upgrade_item}」")
            links.append(f"联动出装「{upgrade_item}」")
        for lk in self._aug_items_index.get(champion_id, {}).get(aug.id, ())[:1]:
            iname = self.ds.item_name(lk.item_id)
            if iname != upgrade_item:
                reasons.append(f"专属联动出装「{iname}」（协同 +{lk.synergy_delta * 100:.1f}%）")
                links.append(f"联动出装「{iname}」")
        if arch := self._matched_archetype(champion_id, aug):
            links.append(f"联动{arch}流派")

        return AugmentScore(
            augment=aug,
            champion_id=champion_id,
            win_rate=post,
            baseline=base,
            prior=prior,
            games=games,
            interval=interval,
            tier=tier_for(delta_pp),
            unreliable=self.ds.meta.excluded_augments.get(aug.id, ""),
            available=available,
            reasons=tuple(reasons),
            links=tuple(links),
        )

    def ranking(self, champion_id: int, rarity: str | None = None, round_no: int | None = None) -> list[AugmentScore]:
        """本英雄卡池内的海克斯排名（按 Δ 降序），rarity 为 None 时包含全部稀有度。"""
        stage_key = int(round_no) if round_no is not None and self.ds.stage_augments else None
        key = (int(champion_id), rarity or "*", stage_key)
        cached = self._ranking_cache.get(key)
        if cached is not None:
            return cached
        augs = [
            a
            for a in self.ds.augments.values()
            if (rarity is None or a.rarity == rarity) and self.is_available(champion_id, a.id)
        ]
        scores = sorted((self._score(int(champion_id), a, round_no=stage_key) for a in augs), key=lambda s: s.delta, reverse=True)
        total = len(scores)
        ranked = [replace(s, rank=i + 1, rank_total=total) for i, s in enumerate(scores)]
        self._ranking_cache[key] = ranked
        return ranked

    def pool(
        self,
        champion_id: int,
        rarity: str,
        exclude: set[int] | frozenset[int] = frozenset(),
        round_no: int | None = None,
    ) -> list[AugmentScore]:
        """重随时可能出现的同稀有度海克斯（排除当前卡、已拥有和口径有偏差的）。"""
        excluded = set(exclude) | set(self.ds.meta.excluded_augments)
        return [s for s in self.ranking(champion_id, rarity, round_no=round_no) if s.augment.id not in excluded]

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

    def _matched_archetype(self, champion_id: int, aug: Augment) -> str:
        """多流派英雄拿到强指向海克斯时返回对应流派名（如「特效」「暴击」），供卡片与叠层提示联动。"""
        archs = {r.archetype for r in self.ds.core_builds.get(champion_id, []) if r.archetype}
        if len(archs) < 2:
            return ""
        champ = self.ds.champions.get(champion_id)
        weights = augment_archetype_weights(aug, champ.roles if champ else ())
        hits = [(w, a) for a, w in weights.items() if a in archs and w >= SWITCH_THRESHOLD]
        return max(hits)[1] if hits else ""


def _fmt_games(n: int) -> str:
    if n >= 10000:
        return f"{n / 10000:.1f}万"
    return str(n)
