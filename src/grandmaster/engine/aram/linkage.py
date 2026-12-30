"""P2 高级联动：海克斯 → 流派自动切换，以及结合敌方角色与大乱斗平衡修正的多特征针对出装。

所有规则均基于 ARAMKit ``resources-zh-CN.zip`` 中的真实字段：
- 海克斯结构化 ``tooltip`` 语义标签（``onHit``, ``criticalStrike``, ``abilityPower``, ``health`` 等）与英雄 ``roles``；
- 敌方英雄 ``roles`` 与 ``balance.modifiers``（``damageDealt``, ``damageTaken``, ``healing``, ``shielding``,
  ``abilityHaste``, ``attackSpeed``, ``tenacity``）。
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass, replace

from grandmaster.data.aram import Augment, Dataset

# 海克斯 tooltip 语义标签 → 中文流派标签权重（与 ARCHETYPE_LABELS 对齐）
_SEMANTIC_ARCHETYPES: dict[str, tuple[tuple[str, float], ...]] = {
    "criticalStrike": (("暴击", 3.0), ("AD", 1.0)),
    "onHit": (("特效", 3.0), ("AD", 0.6)),
    "attackSpeed": (("特效", 1.8), ("暴击", 1.2), ("AD", 0.6)),
    "armorPenetration": (("穿甲", 3.0), ("AD", 1.0)),
    "attackDamage": (("AD", 1.2), ("战士", 1.0), ("穿甲", 0.6)),
    "physicalDamage": (("AD", 0.8), ("穿甲", 0.6)),
    "abilityPower": (("AP", 2.0), ("混伤", 0.6)),
    "magicPenetration": (("AP", 2.8),),
    "magicDamage": (("AP", 0.8),),
    "health": (("坦克", 1.8), ("战士", 1.0)),
    "armor": (("坦克", 2.2), ("战士", 0.8)),
    "magicResist": (("坦克", 2.2), ("战士", 0.8)),
    "heal": (("功能", 2.0), ("战士", 0.6)),
    "shield": (("功能", 2.0), ("坦克", 0.8)),
    "lifeSteal": (("战士", 1.4), ("AD", 1.0), ("暴击", 0.8)),
    "omnivamp": (("战士", 1.5), ("混伤", 0.8)),
    "abilityHaste": (("功能", 1.0), ("AP", 0.8), ("战士", 0.6)),
}

# 文本关键词兜底（部分海克斯只在中文文本中描述机制，未打 semantic 标签）
_TEXT_ARCHETYPES: tuple[tuple[str, tuple[tuple[str, float], ...]], ...] = (
    ("暴击", (("暴击", 2.5),)),
    ("攻击特效", (("特效", 2.5),)),
    ("穿甲", (("穿甲", 2.5),)),
    ("护甲穿透", (("穿甲", 2.0),)),
    ("法术强度", (("AP", 1.5),)),
    ("治疗效果", (("功能", 1.8),)),
    ("护盾", (("功能", 1.5), ("坦克", 0.5))),
    ("最大生命值", (("坦克", 1.4), ("战士", 0.6))),
)

# 英雄定位 → 流派先验（仅用于微小打破平局，不压过海克斯本身信号）
_ROLE_ARCHETYPE_PRIOR: dict[str, tuple[str, ...]] = {
    "Marksman": ("暴击", "特效", "AD"),
    "Mage": ("AP",),
    "Assassin": ("穿甲", "AP"),
    "Fighter": ("战士", "AD"),
    "Tank": ("坦克",),
    "Support": ("功能", "AP"),
}

# 敌方英雄定位基础威胁向量: (爆发, 持续输出, 回复/护盾, 坦度, 控制)
_ROLE_THREATS: dict[str, tuple[float, float, float, float, float]] = {
    "Assassin": (1.0, 0.2, 0.1, 0.1, 0.2),
    "Mage": (0.8, 0.4, 0.1, 0.1, 0.6),
    "Marksman": (0.3, 1.0, 0.2, 0.1, 0.1),
    "Fighter": (0.4, 0.8, 0.6, 0.6, 0.4),
    "Tank": (0.2, 0.3, 0.4, 1.0, 0.9),
    "Support": (0.1, 0.2, 1.0, 0.3, 0.8),
}

# 针对装 ID 集合（来自 ARAMKit 16.24 items.json，已清理大乱斗移除/禁出旧 ID）
ANTI_HEAL_ITEMS = frozenset({3033, 3075, 3165, 6609, 3916})
ANTI_TANK_ITEMS = frozenset({3036, 3033, 3135, 3071, 6694, 6653, 3153, 4645})
ANTI_BURST_ITEMS = frozenset({3157, 3156, 3102, 3053, 3190, 3065, 4401})
ANTI_DPS_ITEMS = frozenset({3110, 3143, 3075, 3047, 6333})
ANTI_CC_ITEMS = frozenset({3111, 3139, 3102, 3053})
ANTI_SHIELD_ITEMS = frozenset({6695})

SWITCH_THRESHOLD = 1.8  # 海克斯流派加权分达到此阈值时允许切换推荐流派
SWITCH_TIE_EPS = 0.5  # 海克斯给两个流派打分接近时，用路线胜率打破平局
SKILL_ALT_MIN_GAMES = 1000
SKILL_ALT_MIN_PICK = 0.10
SKILL_ALT_MIN_DIFF_PP = 1.5
MAGIC_LEAN = 0.60  # 对面法术伤害占比高于这个算偏法术
PHYSICAL_LEAN = 0.40  # 低于这个算偏物理
DAMAGE_TYPES = ("Damage", "CriticalStrike", "AttackSpeed", "ArmorPenetration", "OnHit")


@dataclass(frozen=True)
class EnemyProfile:
    magic_share: float  # 对面伤害里法术的比例（0~1），按对面英雄常做的装备估算
    known: int  # 认出来几个对面英雄

    @property
    def lean(self) -> str:
        return "magic" if self.magic_share >= MAGIC_LEAN else "physical" if self.magic_share <= PHYSICAL_LEAN else "mixed"

    @property
    def label(self) -> str:
        pct = round(self.magic_share * 100)
        if self.lean == "magic":
            return f"对面法术伤害为主（约 {pct}%）"
        if self.lean == "physical":
            return f"对面物理伤害为主（法术约 {pct}%）"
        return f"对面物理、法术都有（法术约 {pct}%）"


def magic_ratio(dataset: Dataset, champion_id: int) -> float | None:
    """这个英雄的伤害偏法术的程度：常做装备里法强装和物理输出装的局数比例。"""
    ap = ad = 0
    for iid, rec in dataset.item_stats.get(int(champion_id), {}).items():
        it = dataset.items.get(iid)
        if it is None:
            continue
        if "SpellDamage" in it.types:
            ap += rec.games
        elif any(t in it.types for t in DAMAGE_TYPES):
            ad += rec.games
    return ap / (ap + ad) if ap + ad else None


def enemy_profile(dataset: Dataset, enemy_ids: Iterable[int]) -> EnemyProfile | None:
    ratios = [r for r in (magic_ratio(dataset, cid) for cid in enemy_ids) if r is not None]
    return EnemyProfile(sum(ratios) / len(ratios), len(ratios)) if len(ratios) >= 3 else None


@dataclass(frozen=True)
class SkillAdvice:
    """技能主加点建议：最常见加点 + 当次选加点显著高胜率时的备选提示。"""

    primary: str
    primary_pick: float
    primary_wr: float
    alt: str = ""
    alt_pick: float = 0.0
    alt_wr: float = 0.0
    diff_pp: float = 0.0

    @property
    def text(self) -> str:
        if self.alt:
            return f"加点：{self.primary} · 高胜率备选 {self.alt}（+{self.diff_pp:.1f}%）"
        return f"加点：{self.primary}"


def skill_advice(dataset: Dataset, champion_id: int) -> SkillAdvice | None:
    """提取主加点及显著高胜率的次选加点分支（占比 >= 10% 且胜率高 >= 1.5pp）。"""
    rows = dataset.skill_orders.get(int(champion_id))
    if not rows:
        return None
    by_pick = sorted(rows, key=lambda s: s.pick, reverse=True)
    primary = by_pick[0]
    p_wr = primary.win_rate if primary.win_rate is not None else 0.5
    alts = [
        s for s in by_pick[1:]
        if s.games >= SKILL_ALT_MIN_GAMES
        and s.pick >= SKILL_ALT_MIN_PICK
        and s.win_rate is not None
        and (s.win_rate - p_wr) * 100.0 >= SKILL_ALT_MIN_DIFF_PP
    ]
    if alts:
        best = max(alts, key=lambda s: s.win_rate or 0.0)
        b_wr = best.win_rate or 0.5
        return SkillAdvice(primary.order, primary.pick, p_wr, best.order, best.pick, b_wr, (b_wr - p_wr) * 100.0)
    return SkillAdvice(primary.order, primary.pick, p_wr)


@dataclass(frozen=True)
class EnemyThreatProfile:
    """敌方多特征威胁画像（0~1 归一化，结合定位与大乱斗 balance.modifiers）。"""

    magic_share: float
    burst: float
    sustained: float
    sustain: float
    tankiness: float
    cc: float
    known: int

    @property
    def lean(self) -> str:
        if self.magic_share >= 0.60:
            return "magic"
        if self.magic_share <= 0.40:
            return "physical"
        return "mixed"

    def top_threats(self, threshold: float = 0.52) -> tuple[str, ...]:
        axes = (
            ("爆发", self.burst),
            ("持续输出", self.sustained),
            ("回复", self.sustain),
            ("坦度", self.tankiness),
            ("控制", self.cc),
        )
        return tuple(name for name, val in sorted(axes, key=lambda x: x[1], reverse=True) if val >= threshold)[:2]

    @property
    def label(self) -> str:
        pct = round(self.magic_share * 100)
        base = (
            f"敌方偏法术（{pct}%）"
            if self.lean == "magic"
            else f"敌方偏物理（法术 {pct}%）"
            if self.lean == "physical"
            else f"敌方混伤（法术 {pct}%）"
        )
        top = self.top_threats()
        return f"{base} · 注意{'/'.join(top)}" if top else base


def augment_archetype_weights(augment: Augment, roles: tuple[str, ...] = ()) -> dict[str, float]:
    """根据海克斯的结构化 semantic 标签、文本关键词和英雄定位计算流派权重。"""
    weights: dict[str, float] = {}
    for tag in augment.tags:
        for arch, w in _SEMANTIC_ARCHETYPES.get(tag, ()):
            weights[arch] = weights.get(arch, 0.0) + w
    if augment.text:
        for kw, targets in _TEXT_ARCHETYPES:
            if kw in augment.text:
                for arch, w in targets:
                    weights[arch] = weights.get(arch, 0.0) + w * 0.5
    if weights:
        for role in roles:
            for arch in _ROLE_ARCHETYPE_PRIOR.get(role, ()):
                if arch in weights:
                    weights[arch] += 0.25
    return weights


def pick_archetype_route(
    routes: tuple,
    dataset: Dataset,
    champion_id: int,
    owned_augment_ids: set[int],
) -> tuple[int, str]:
    """结合已购装备重合度与已选海克斯的流派权重挑选推荐路线，返回 (route_index, 切换说明)。"""
    if not routes:
        return 0, ""
    champ = dataset.champions.get(champion_id)
    roles = champ.roles if champ else ()
    arch_scores: dict[str, float] = {}
    drivers: dict[str, list[str]] = {}
    for aid in sorted(owned_augment_ids):
        aug = dataset.augments.get(aid)
        if aug is None:
            continue
        w = augment_archetype_weights(aug, roles)
        for arch, val in w.items():
            arch_scores[arch] = arch_scores.get(arch, 0.0) + val
            if val >= 1.5:
                drivers.setdefault(arch, []).append(aug.name)

    owned_counts = [sum(i.owned for i in r.items) for r in routes]
    max_owned = max(owned_counts)
    candidates = [idx for idx, c in enumerate(owned_counts) if c == max_owned]
    matched = {
        idx: (arch_scores.get(routes[idx].archetype, 0.0) if routes[idx].archetype else 0.0)
        for idx in candidates
    }
    top_score = max(matched.values())
    if top_score >= SWITCH_THRESHOLD:
        near = [idx for idx in candidates if matched[idx] >= SWITCH_THRESHOLD and top_score - matched[idx] <= SWITCH_TIE_EPS]
        best = max(near, key=lambda idx: (routes[idx].win_rate or 0.0, matched[idx], -idx))
    else:
        best = candidates[0]
    default_idx = candidates[0]
    chosen_arch = routes[best].archetype
    if best != default_idx and chosen_arch and arch_scores.get(chosen_arch, 0.0) >= SWITCH_THRESHOLD:
        src = "、".join(drivers.get(chosen_arch, [])[:2])
        reason = f"联动「{src}」→ 切换为{chosen_arch}流派" if src else f"海克斯联动 → 切换为{chosen_arch}流派"
        return best, reason
    return best, ""


def enemy_threat_profile(
    dataset: Dataset,
    enemy_ids: Iterable[int],
    magic_ratio_fn,
) -> EnemyThreatProfile | None:
    """结合敌方英雄定位（roles）、大乱斗平衡修正（balance.modifiers）与出装法伤比例计算多特征画像。"""
    ratios: list[float] = []
    burst = sustained = sustain = tankiness = cc = 0.0
    known = 0
    for cid in enemy_ids:
        champ = dataset.champions.get(int(cid))
        r = magic_ratio_fn(dataset, int(cid))
        if r is not None:
            ratios.append(r)
        if champ is None or (not champ.roles and r is None):
            continue
        known += 1
        roles = champ.roles or ()
        if roles:
            vecs = [_ROLE_THREATS[role] for role in roles if role in _ROLE_THREATS]
            b, s, h, t, c = (sum(col) / len(vecs) for col in zip(*vecs)) if vecs else (0.3, 0.3, 0.2, 0.2, 0.3)
        else:
            b = s = h = t = c = 0.3
        # 按大乱斗 balance.modifiers 缩放威胁权重
        bal = champ.balance or {}
        dmg_dealt = float(bal.get("damageDealt", 0.0))
        dmg_taken = float(bal.get("damageTaken", 0.0))
        healing = float(bal.get("healing", 0.0))
        shielding = float(bal.get("shielding", 0.0))
        atk_spd = float(bal.get("attackSpeed", 0.0))
        haste = float(bal.get("abilityHaste", 0.0))
        b *= max(0.7, 1.0 + dmg_dealt * 2.0 + haste * 0.005)
        s *= max(0.7, 1.0 + dmg_dealt * 1.5 + atk_spd * 2.0)
        h *= max(0.7, 1.0 + (healing + shielding) * 2.0)
        t *= max(0.7, 1.0 - dmg_taken * 2.0)
        c *= max(0.7, 1.0 + haste * 0.008)
        burst += b
        sustained += s
        sustain += h
        tankiness += t
        cc += c
    if known < 3 or not ratios:
        return None
    clamp = lambda x: max(0.0, min(1.0, x / known))
    magic_share = (sum(ratios) / len(ratios)) if len(ratios) >= 2 else 0.5
    return EnemyThreatProfile(
        magic_share=magic_share,
        burst=clamp(burst),
        sustained=clamp(sustained),
        sustain=clamp(sustain),
        tankiness=clamp(tankiness),
        cc=clamp(cc),
        known=known,
    )


def rank_counter_options(options: list, threat: EnemyThreatProfile | None, dataset: Dataset) -> list:
    """用多特征威胁画像对候选装备重排，最多前置并标注 2 件覆盖不同威胁维度的针对装。"""
    if threat is None or not options:
        return options
    scored: list[tuple[float, tuple[str, ...], object]] = []
    for o in options:
        it = dataset.items.get(o.item_id)
        if it is None:
            continue
        score = 0.0
        tags: list[str] = []
        if threat.lean == "magic" and "SpellBlock" in it.types:
            score += 2.0
            tags.append("魔抗")
        elif threat.lean == "physical" and "Armor" in it.types:
            score += 2.0
            tags.append("护甲")
        if threat.sustain >= 0.55 and o.item_id in ANTI_HEAL_ITEMS:
            score += 2.2 * threat.sustain
            tags.append("重伤克回复")
        if threat.sustain >= 0.55 and o.item_id in ANTI_SHIELD_ITEMS:
            score += 2.0 * threat.sustain
            tags.append("破盾")
        if threat.tankiness >= 0.55 and o.item_id in ANTI_TANK_ITEMS:
            score += 1.8 * threat.tankiness
            tags.append("打坦")
        if threat.burst >= 0.58 and o.item_id in ANTI_BURST_ITEMS:
            score += 1.6 * threat.burst
            tags.append("防爆发")
        if threat.sustained >= 0.58 and o.item_id in ANTI_DPS_ITEMS:
            score += 1.6 * threat.sustained
            tags.append("抗持续输出")
        if threat.cc >= 0.58 and o.item_id in ANTI_CC_ITEMS:
            score += 1.5 * threat.cc
            tags.append("韧性/解控")
        if score > 0:
            scored.append((score + max(-0.5, min(0.5, o.delta_pp / 10.0)), tuple(tags), o))
    if not scored:
        return options
    scored.sort(key=lambda x: x[0], reverse=True)
    picked: list[tuple[object, str]] = []
    covered: set[str] = set()
    for sc, tags, opt in scored:
        new_tags = [t for t in tags if t not in covered]
        if not picked or (len(picked) < 2 and sc >= 1.2 and new_tags):
            show_tags = tags[:2] if not picked else new_tags[:2]
            picked.append((opt, f"优先补：{'、'.join(show_tags)}"))
            covered.update(show_tags)
        if len(picked) >= 2:
            break
    picked_ids = {id(opt) for opt, _ in picked}
    return [*(replace(opt, reason=why) for opt, why in picked), *(o for o in options if id(o) not in picked_ids)]
