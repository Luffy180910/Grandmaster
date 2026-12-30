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

# 针对装 ID 集合（来自 ARAMKit items.json）
ANTI_HEAL_ITEMS = frozenset({3033, 3075, 3165, 3011, 6609, 3916})
ANTI_TANK_ITEMS = frozenset({3036, 3033, 3135, 3071, 6694, 6653, 3153, 4645})
ANTI_BURST_ITEMS = frozenset({3157, 3156, 3026, 3102, 3053, 3190, 3065, 4401})
ANTI_DPS_ITEMS = frozenset({3110, 3143, 3075, 3047, 6333})
ANTI_CC_ITEMS = frozenset({3111, 3139, 6035, 3102, 3053})
ANTI_SHIELD_ITEMS = frozenset({6695})

SWITCH_THRESHOLD = 1.8  # 海克斯流派加权分达到此阈值时允许切换推荐流派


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
            f"对面法术伤害为主（约 {pct}%）"
            if self.lean == "magic"
            else f"对面物理伤害为主（法术约 {pct}%）"
            if self.lean == "physical"
            else f"对面物理、法术都有（法术约 {pct}%）"
        )
        top = self.top_threats()
        return f"{base}，重点注意{'/'.join(top)}" if top else base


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

    def key(idx: int) -> tuple[int, float, int]:
        r = routes[idx]
        owned_cnt = sum(i.owned for i in r.items)
        a_score = arch_scores.get(r.archetype, 0.0) if r.archetype else 0.0
        return (owned_cnt, a_score if a_score >= SWITCH_THRESHOLD else 0.0, -idx)

    best = max(range(len(routes)), key=key)
    default_idx = max(range(len(routes)), key=lambda idx: (sum(i.owned for i in routes[idx].items), -idx))
    chosen_arch = routes[best].archetype
    if best != default_idx and chosen_arch and arch_scores.get(chosen_arch, 0.0) >= SWITCH_THRESHOLD:
        src = "、".join(drivers.get(chosen_arch, [])[:2])
        reason = f"因已选「{src}」，切换为{chosen_arch}流派" if src else f"根据已选海克斯，切换为{chosen_arch}流派"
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
    """用多特征威胁画像对候选装备重排，将最契合的防装/针对装提到首位并附带理由。"""
    if threat is None or not options:
        return options
    scored: list[tuple[float, str, object]] = []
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
            scored.append((score + max(-0.5, min(0.5, o.delta_pp / 10.0)), "、".join(tags[:2]), o))
    if not scored:
        return options
    scored.sort(key=lambda x: x[0], reverse=True)
    _, why, best = scored[0]
    reason = f"{threat.label}（{why}）"
    return [replace(best, reason=reason), *(o for o in options if o is not best)]
