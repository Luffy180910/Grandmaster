"""CommunityDragon 结构化数值自动校准引擎：驱动 94 弈子、50 羁绊、172 装备与全量战力海克斯精准编译。

纯 Python、零 Qt；只产出 ``tft-sim 0.2`` Rust 内核原生支持的标准面板字段与效果类型。
当 ``Catalog.cdragon`` 为空时零开销跳过，保证向后兼容与离线容错。
"""

from __future__ import annotations

import re
from typing import Mapping

from grandmaster.data.tft.cdragon import CDragonAugment, CDragonItem, CDragonTrait, CDragonUnit
from grandmaster.data.tft.model import Augment
from grandmaster.engine.tft.sim_stats import zero_stats

_STATLINE_TOKEN = re.compile(r"%i:(scale[A-Za-z]+)%(?:&nbsp;|\s)*\+?@([^@]+)@(%?)")

_SCALE_TO_STAT: dict[str, tuple[str, bool]] = {
    # scaleIcon -> (sim_stats_key, is_ratio_0_to_1)
    "scaleHealth": ("max_hp", False),
    "scaleArmor": ("armor", False),
    "scaleMR": ("mr", False),
    "scaleAD": ("ad_pct", True),
    "scaleAP": ("ap", False),
    "scaleAS": ("attack_speed_pct", True),
    "scaleCrit": ("crit_chance", True),
    "scaleMana": ("mana_start", False),
    "scaleManaRegen": ("mana_regen", False),
    "scaleSV": ("omnivamp", True),
    "scaleOmnivamp": ("omnivamp", True),
    "scaleDA": ("damage_amp", True),
    "scaleDR": ("durability", True),
}

_EMBLEM_KEY_MAP: dict[str, tuple[str, bool]] = {
    "EmblemHealth": ("max_hp", False),
    "EmblemArmor": ("armor", False),
    "EmblemMR": ("mr", False),
    "EmblemAD": ("ad_pct", True),
    "EmblemAP": ("ap", False),
    "EmblemAS": ("attack_speed_pct", True),
    "EmblemCritChance": ("crit_chance", True),
    "EmblemManaRegen": ("mana_regen", False),
    "EmblemOmnivamp": ("omnivamp", True),
    "EmblemDA": ("damage_amp", True),
    "EmblemDR": ("durability", True),
}

_DMG_VAR_PRIORITY = (
    "APDamage", "ADDamage", "DamageAP", "DamageAD", "Damage",
    "MagicDamage", "PhysicalDamage", "BaseDamage", "PrimaryDamageAP",
    "SpellDamageAP", "PrimaryDamage", "AbilityDamage",
)
_SHIELD_VAR_PRIORITY = ("ShieldAP", "ShieldAmount", "Shield", "BaseShield", "ShieldValue")
_HEAL_VAR_PRIORITY = ("HealAP", "HealAmount", "APHeal", "Heal", "BaseHeal")
_STUN_VAR_PRIORITY = ("StunDuration", "KnockupDuration", "CCDuration")


def _eval_expr(expr: str, effects: Mapping[str, float]) -> float | None:
    """计算 CDragon ``statLine`` 里的简单变量表达式（如 ``AD%*100``、``ASMinusOne*100``）。"""
    expr = expr.strip()
    mul = 1.0
    if "*" in expr:
        var_name, factor = expr.split("*", 1)
        try:
            mul = float(factor.strip())
        except ValueError:
            return None
        expr = var_name.strip()
    val = effects.get(expr)
    if val is None:
        return None
    return float(val) * mul


def parse_cdragon_item_stats(cdi: CDragonItem) -> dict[str, float]:
    """从 CDragon 装备的 ``statLine`` 与 ``effects`` 精确解析实时版本的基础属性面板。"""
    out: dict[str, float] = {}
    ef = cdi.effects
    for m in _STATLINE_TOKEN.finditer(cdi.stat_line):
        icon, expr, pct_mark = m.group(1), m.group(2), m.group(3)
        mapped = _SCALE_TO_STAT.get(icon)
        if mapped is None:
            continue
        key, is_ratio = mapped
        val = _eval_expr(expr, ef)
        if val is None or val <= 0.0:
            continue
        if is_ratio:
            val = val / 100.0 if (pct_mark == "%" or abs(val) > 2.0) else val
        elif key == "ap" and abs(val) <= 2.5 and not pct_mark:
            val *= 100.0
        out[key] = round(out.get(key, 0.0) + val, 4)

    if not out:
        for ek, (key, is_ratio) in _EMBLEM_KEY_MAP.items():
            val = ef.get(ek)
            if val is None or val <= 0.0:
                continue
            if is_ratio and abs(val) > 2.0:
                val /= 100.0
            elif key == "ap" and abs(val) <= 2.5:
                val *= 100.0
            out[key] = round(out.get(key, 0.0) + val, 4)
    return out


def _pick_var3(variables: Mapping[str, tuple[float, ...]], names: tuple[str, ...]) -> list[float] | None:
    for name in names:
        vals = variables.get(name)
        if not vals:
            continue
        if len(vals) >= 4 and vals[1] > 0.0:
            return [round(float(vals[1]), 2), round(float(vals[2]), 2), round(float(vals[3]), 2)]
        if len(vals) >= 3 and vals[0] > 0.0:
            return [round(float(vals[0]), 2), round(float(vals[1]), 2), round(float(vals[2]), 2)]
    return None


def apply_cdragon_unit(compiled: dict, cdu: CDragonUnit, *, curated: bool) -> None:
    """用 CDragon 实机面板与结构化 ``ability.variables`` 原地校准编译后的弈子规则。"""
    st = cdu.stats
    cannot_attack = bool((compiled.get("skill_v2") or {}).get("cannot_attack"))
    if (hp := st.get("hp", 0.0)) > 1.0:
        compiled["health"] = [round(hp, 1), round(hp * 1.8, 1), round(hp * 3.24, 1)]
    if (ad := st.get("damage", 0.0)) > 0.0 and not cannot_attack:
        compiled["attack"] = [round(ad, 1), round(ad * 1.5, 1), round(ad * 2.25, 1)]
    if (armor := st.get("armor", 0.0)) > 0.0:
        compiled["armor"] = round(armor, 1)
    if (mr := st.get("magicResist", 0.0)) > 0.0:
        compiled["magic_resist"] = round(mr, 1)
    if (aspd := st.get("attackSpeed", 0.0)) > 0.0:
        compiled["attack_speed"] = round(aspd, 3)
    if (rng := st.get("range", 0.0)) >= 1.0:
        compiled["attack_range"] = int(round(rng))
    if (mana := st.get("mana", 0.0)) >= 10.0:
        compiled["mana_max"] = round(mana, 1)
        init_m = float(st.get("initialMana", compiled["mana_start"]))
        compiled["mana_start"] = min(compiled["mana_max"], max(0.0, round(init_m, 1)))

    sv2 = compiled.get("skill_v2")
    if not isinstance(sv2, dict) or not cdu.variables:
        return
    effects = sv2.get("effects")
    if not isinstance(effects, list) or not effects:
        return

    # 晕眩/击飞控制时长对全部弈子统一校准
    stun3 = _pick_var3(cdu.variables, _STUN_VAR_PRIORITY)
    if stun3 is not None:
        stun_ticks = [round(s * 30.0) for s in stun3]
        for eff in effects:
            if eff.get("kind") == "damage" and any(eff.get("stun_ticks") or ()):
                eff["stun_ticks"] = stun_ticks
                break

    if curated:
        return  # 手工精调的多段/变身机制保留原结构，只校准面板与控制时长

    # 通用解析弈子：优先以 CDragon 结构化 1★/2★/3★ 变量替换正则抽取数值
    dmg3 = _pick_var3(cdu.variables, _DMG_VAR_PRIORITY)
    if dmg3 is not None:
        for eff in effects:
            if eff.get("kind") == "damage":
                if eff.get("damage_type") == "physical" and dmg3[0] <= 12.0:
                    eff["ad_ratio"] = dmg3[0]
                else:
                    eff["base"] = dmg3
                break
    shield3 = _pick_var3(cdu.variables, _SHIELD_VAR_PRIORITY)
    if shield3 is not None:
        for eff in effects:
            if eff.get("kind") in ("shield_self", "shield_allies") and shield3[0] >= 50.0:
                eff["base"] = shield3
                break
    heal3 = _pick_var3(cdu.variables, _HEAL_VAR_PRIORITY)
    if heal3 is not None:
        for eff in effects:
            if eff.get("kind") in ("heal_self", "heal_lowest_ally") and heal3[0] >= 40.0:
                eff["base"] = heal3
                break


def _as_ratio(val: float) -> float:
    if val >= 1.0 and val <= 2.5:
        return round(val - 1.0, 4)
    return round(val / 100.0 if abs(val) > 2.5 else val, 4)


def _as_points(val: float) -> float:
    return round(val * 100.0 if 0.0 < abs(val) <= 2.5 else val, 2)


def apply_cdragon_trait(compiled: dict, cdt: CDragonTrait) -> None:
    """按档位人数对齐 CDragon 羁绊变量，自动修正热补丁后的基础属性漂移。"""
    by_min: dict[int, Mapping[str, float]] = {}
    for eff in cdt.effects:
        if eff.min_units > 0 and eff.min_units not in by_min:
            by_min[eff.min_units] = eff.variables

    for bp in compiled.get("breakpoints") or ():
        v = by_min.get(int(bp.get("count") or 0))
        if not v:
            continue
        team = bp["team_stats"]
        self_st = bp["trait_unit_stats"]
        # 法师（全队 AP + 羁绊额外 AP）
        if "NonArcanistAP" in v and "ArcanistAP" in v:
            t_ap = _as_points(v["NonArcanistAP"])
            a_ap = _as_points(v["ArcanistAP"])
            team["ap"] = t_ap
            self_st["ap"] = round(max(0.0, a_ap - t_ap), 2)
        # 护卫（全队双抗 + 羁绊额外双抗）
        if "TeamArmor" in v and "Armor" in v:
            team["armor"] = round(v["TeamArmor"], 1)
            self_st["armor"] = round(max(0.0, v["Armor"] - v["TeamArmor"]), 1)
        if "TeamMR" in v and "MR" in v:
            team["mr"] = round(v["TeamMR"], 1)
            self_st["mr"] = round(max(0.0, v["MR"] - v["TeamMR"]), 1)
        # 通用显式全队/专属属性校准（只在原表已有非零项时同步，不破坏动态特效机制）
        for vk, sk, conv in (
            ("Health", "max_hp", lambda x: round(x, 1)),
            ("BonusHealth", "max_hp", lambda x: round(x, 1)),
            ("AttackSpeed", "attack_speed_pct", _as_ratio),
            ("DamageAmp", "damage_amp", _as_ratio),
            ("Omnivamp", "omnivamp", _as_ratio),
        ):
            if vk in v and v[vk] > 0.0:
                val = conv(v[vk])
                if self_st.get(sk, 0.0) > 0.0:
                    self_st[sk] = val
                elif team.get(sk, 0.0) > 0.0:
                    team[sk] = val


def _extract_aug_stats(ef: Mapping[str, float], desc: str, *, allow_hp: bool) -> dict[str, float]:
    """从 CDragon 海克斯 ``effects`` 提取标准战斗属性加成（自动跳过玩家小小英雄血量）。"""
    st: dict[str, float] = {}
    if allow_hp:
        for k in ("Health", "BonusHealth", "TeamHealth", "FlatHealth", "FlatHP", "HealthMaxAdd", "BonusHealthPerBelt"):
            if (v := ef.get(k)) is not None and 10.0 <= v <= 1200.0:
                st["max_hp"] = round(v, 1)
                break
        for k in ("PercentHealth", "HealthPercentMinusOne", "HealthPercent", "BonusHealthPercent"):
            if (v := ef.get(k)) is not None and 0.01 <= v <= 0.60:
                st["hp_pct"] = round(v, 4)
                break
    for k in ("ADAP", "BonusADAP", "BaseBonusPercent", "ArrivalAttackDamage"):
        if (v := ef.get(k)) is not None and v > 0.0:
            st["ad_pct"] = _as_ratio(v)
            st["ap"] = _as_points(v)
            break
    if "ad_pct" not in st:
        for k in ("AD", "AttackDamage", "BonusAD", "ADPercent", "AttackDamagePercent"):
            if (v := ef.get(k)) is not None and v > 0.0:
                st["ad_pct"] = _as_ratio(v)
                break
    if "ap" not in st:
        for k in ("AP", "AbilityPower", "BonusAP", "AbilityPowerPercent"):
            if (v := ef.get(k)) is not None and v > 0.0:
                st["ap"] = _as_points(v)
                break
    for k in ("AttackSpeedMinusOne", "AttackSpeedPercentMinusOne", "AttackSpeed", "BonusAS", "AS"):
        if (v := ef.get(k)) is not None and v > 0.0:
            r = _as_ratio(v)
            if 0.01 <= r <= 1.0:
                st["attack_speed_pct"] = r
                break
    for k in ("Resists", "ArmorAndMR", "BonusResists"):
        if (v := ef.get(k)) is not None and 1.0 <= v <= 120.0:
            st["armor"] = round(v, 1)
            st["mr"] = round(v, 1)
            break
    if "armor" not in st:
        for k in ("Armor", "ArmorInstant", "BonusArmor"):
            if (v := ef.get(k)) is not None and 1.0 <= v <= 120.0:
                st["armor"] = round(v, 1)
                break
    if "mr" not in st:
        for k in ("MR", "MagicResist", "MagicResistInstant", "BonusMR"):
            if (v := ef.get(k)) is not None and 1.0 <= v <= 120.0:
                st["mr"] = round(v, 1)
                break
    for k in ("DamageAmp", "DamageAmpPercent", "BonusDamageAmp"):
        if (v := ef.get(k)) is not None and v > 0.0:
            r = _as_ratio(v)
            if 0.01 <= r <= 0.80:
                st["damage_amp"] = r
                break
    for k in ("Durability", "BonusDurability", "IncomingDamageInverted"):
        if (v := ef.get(k)) is not None and v > 0.0:
            r = _as_ratio(v)
            if 0.01 <= r <= 0.50:
                st["durability"] = r
                break
    for k in ("Omnivamp", "BonusOmnivamp", "Vamp"):
        if (v := ef.get(k)) is not None and v > 0.0:
            r = _as_ratio(v)
            if 0.01 <= r <= 0.60:
                st["omnivamp"] = r
                break
    for k in ("CritChance", "CriticalStrikeChance", "BonusCritChance"):
        if (v := ef.get(k)) is not None and v > 0.0:
            r = _as_ratio(v)
            if 0.01 <= r <= 0.80:
                st["crit_chance"] = r
                break
    for k in ("Mana", "StartingMana", "InitialMana"):
        if (v := ef.get(k)) is not None and 1.0 <= v <= 60.0 and "法力" in desc:
            st["mana_start"] = round(v, 1)
            break
    for k in ("ManaRegen", "ManaPerSecond"):
        if (v := ef.get(k)) is not None and 0.5 <= v <= 15.0:
            st["mana_regen"] = round(v, 2)
            break
    return st


def compile_cdragon_augment(aug: Augment, cda: CDragonAugment) -> dict | None:
    """将 CDragon 结构化海克斯自动编译为 ``tft-sim 0.2`` 原生海克斯规则（跳开纯经济/刷新/小小英雄血量）。"""
    ef = cda.effects
    if not ef:
        return None
    tags = set(cda.tags)
    desc = cda.desc or aug.text or ""
    if any(t in tags for t in ("Augment.Category.Economic", "Augment.Category.Reroll")) and "你的队伍" not in desc:
        return None

    allow_hp = ("玩家生命值" not in desc) and ("小小英雄" not in desc) and ("降至" not in desc)
    # 1. 延迟爆发（飞升类：ActivationDelay + DamageAmp / AttackSpeed）
    if "ActivationDelay" in ef and ef["ActivationDelay"] > 0.0:
        wave_st = _extract_aug_stats(ef, desc, allow_hp=allow_hp)
        if wave_st:
            return {
                "id": aug.id,
                "name": aug.name,
                "team_stats": zero_stats(),
                "effects": [{"kind": "timed_wave", "after_s": round(ef["ActivationDelay"], 1), "team_stats": zero_stats(**wave_st)}],
            }

    # 2. 周期叠层（Timer / IntervalSeconds + StackAD / StackAP / StackAS / AttackDamageAndAbilityPowerPerSecond）
    interval = ef.get("Timer") or ef.get("IntervalSeconds") or 0.0
    if interval > 0.0:
        step: dict[str, float] = {}
        if (v := ef.get("AttackDamageAndAbilityPowerPerSecond")) is not None and v > 0:
            step["ad_pct"] = _as_ratio(v)
            step["ap"] = _as_points(v)
        if (v := ef.get("StackAD")) is not None and v > 0:
            step["ad_pct"] = _as_ratio(v)
        if (v := ef.get("StackAP")) is not None and v > 0:
            step["ap"] = _as_points(v)
        if (v := ef.get("StackAS")) is not None and v > 0:
            step["attack_speed_pct"] = _as_ratio(v)
        if step:
            base_st = _extract_aug_stats(ef, desc, allow_hp=allow_hp)
            return {
                "id": aug.id,
                "name": aug.name,
                "team_stats": zero_stats(**base_st),
                "effects": [{"kind": "periodic_team_scale", "start_after_s": 0.0, "interval_s": round(interval, 1), "max_stacks": 10, "stats": zero_stats(**step)}],
            }

    # 3. 站位条件海克斯（后排/前排/邻格）
    if "Augment.Category.Positioning.Line" in tags:
        pos_st = _extract_aug_stats(ef, desc, allow_hp=allow_hp)
        if pos_st:
            mode = "back_row" if "后排" in desc else "per_front_to_team"
            eff_item: dict[str, object] = {"kind": "position_condition", "mode": mode, "stats": zero_stats(**pos_st)}
            if (shp := ef.get("StartingHP_Gold") or ef.get("StartingHP")) is not None and 0.3 <= shp < 1.0:
                eff_item["start_hp_ratio"] = round(shp, 2)
            return {"id": aug.id, "name": aug.name, "team_stats": zero_stats(), "effects": [eff_item]}

    if "Augment.Category.Positioning.Pair" in tags or "Augment.Category.Positioning.Clump" in tags:
        pos_st = _extract_aug_stats(ef, desc, allow_hp=allow_hp)
        if pos_st:
            return {
                "id": aug.id,
                "name": aug.name,
                "team_stats": zero_stats(),
                "effects": [{"kind": "position_condition", "mode": "neighbor_hug", "stats": zero_stats(**pos_st)}],
            }

    # 4. 装备件数/纹章件数或羁绊数量折算型战斗海克斯（按中后期均值保守折算，避免漏算战力）
    raw_st = _extract_aug_stats(ef, desc, allow_hp=allow_hp)
    if not raw_st:
        return None
    if "每携带1件装备" in desc or "每携带一件装备" in desc or "每有1件装备" in desc:
        raw_st = {k: round(v * 6.0, 4) for k, v in raw_st.items()}
    elif "每携带一个纹章" in desc or "每携带1个纹章" in desc:
        raw_st = {k: round(v * 2.0, 4) for k, v in raw_st.items()}
    elif "每有1名拥有相同羁绊" in desc or "每激活1个" in desc:
        raw_st = {k: round(v * 3.0, 4) for k, v in raw_st.items()}
    elif not any(w in desc for w in ("你的队伍", "己方队伍", "己方弈子", "你的弈子", "所有友军", "你的战士", "你的法师", "你的前排", "你的后排", "1至4费", "3费弈子")):
        # 仅给单个特定单位或装备携带者生效的数值，折算为全队等效 0.35 权重防过度放大
        if any(w in desc for w in ("携带", "最强大", "冠军格", "【")):
            raw_st = {k: round(v * 0.35, 4) for k, v in raw_st.items()}
        else:
            return None
    return {"id": aug.id, "name": aug.name, "team_stats": zero_stats(**raw_st), "effects": []}
