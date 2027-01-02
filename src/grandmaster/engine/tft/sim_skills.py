"""云顶弈子技能与定位规则生成：解析真实 X/Y/Z 技能数值，并融合赛季专项建模。"""

from __future__ import annotations

import re

from grandmaster.data.tft.model import Unit, match_key
from grandmaster.engine.tft.sim_cdragon import apply_cdragon_unit
from grandmaster.engine.tft.sim_s19_units import dmg, s19_curated_skill_v2

_NUM3 = r"(\d+(?:\.\d+)?)/(\d+(?:\.\d+)?)/(\d+(?:\.\d+)?)"


def map_unit_role(role_text: str) -> str:
    r = role_text or ""
    if "坦克" in r:
        return "tank"
    if "刺客" in r:
        return "assassin"
    if "战士" in r:
        return "fighter"
    if "射手" in r:
        return "marksman"
    if "术师" in r:
        return "caster"
    if "专家" in r:
        return "specialist"
    return "default"


def stars3_hp(vals: tuple[float, ...], cost: int, role: str) -> list[float]:
    if len(vals) >= 3 and vals[0] > 1.0:
        return [float(vals[0]), float(vals[1]), float(vals[2])]
    if vals and vals[0] > 1.0:
        b = float(vals[0])
        return [round(b, 1), round(b * 1.8, 1), round(b * 3.24, 1)]
    base_by_cost = {1: 650.0, 2: 800.0, 3: 1100.0, 4: 1250.0, 5: 1300.0, 7: 1400.0}
    b = base_by_cost.get(cost, 1100.0) + (100.0 if role == "tank" else 0.0)
    return [round(b, 1), round(b * 1.8, 1), round(b * 3.24, 1)]


def stars3_ad(vals: tuple[float, ...], cost: int, cannot_attack: bool = False) -> list[float]:
    if len(vals) >= 3 and (vals[0] > 0.0 or cannot_attack):
        return [float(vals[0]), float(vals[1]), float(vals[2])]
    if vals and vals[0] > 0.0:
        b = float(vals[0])
        return [round(b, 1), round(b * 1.5, 1), round(b * 2.25, 1)]
    b = {1: 45.0, 2: 50.0, 3: 55.0, 4: 60.0, 5: 65.0}.get(cost, 55.0)
    return [b, round(b * 1.5, 1), round(b * 2.25, 1)]


def _f3(m: re.Match, g1: int = 1) -> list[float]:
    return [float(m.group(g1)), float(m.group(g1 + 1)), float(m.group(g1 + 2))]


def _parse_generic_skill_v2(u: Unit) -> tuple[dict | None, dict | None]:
    """从任意弈子的中文技能描述中提取真实 X/Y/Z 数值，同时产出 v2 可组合技能与 v1 兼容模板。"""
    text = u.skill_text or ""
    cost = max(1, min(5, int(u.cost or 1)))
    fallback_scale = (160.0, 240.0, 340.0, 450.0, 650.0)[cost - 1]
    fallback3 = [fallback_scale, round(fallback_scale * 1.5, 1), round(fallback_scale * 2.4, 1)]

    main_text = re.split(r"【(?:心之钢|电子舞曲)】升级", text)[0]
    is_phys = "物理伤害" in main_text and "魔法伤害" not in main_text
    dtype = "physical" if is_phys else "magic"

    passives: list[dict] = []
    effects: list[dict] = []

    if pm := re.search(rf"被动[：:][^。]*?(?:每第?([二三四234])次)?攻击[^。]*?造成\s*{_NUM3}\s*(?:额外)?(物理|魔法|真实)伤害", main_text):
        ev_n = {"二": 2, "三": 3, "四": 4, "2": 2, "3": 3, "4": 4}.get(pm.group(1) or "", 1)
        p_dt = {"物理": "physical", "魔法": "magic", "真实": "true"}[pm.group(5)]
        passives.append({
            "kind": "on_attack", "every_n": ev_n, "damage_type": p_dt,
            "base": [float(pm.group(2)), float(pm.group(3)), float(pm.group(4))],
            "ap_ratio": 1.0 if p_dt == "magic" else 0.0,
            "ad_ratio": 1.0 if p_dt == "physical" else 0.0,
        })

    shield_vals: list[float] | None = None
    if sm := re.search(rf"获得(?:持续\s*(\d+(?:\.\d+)?)\s*秒的)?[（(]?\s*{_NUM3}[^。]*?护盾", main_text):
        dur_t = round(float(sm.group(1) or 4.0) * 30)
        shield_vals = [float(sm.group(2)), float(sm.group(3)), float(sm.group(4))]
        effects.append({"kind": "shield_self", "base": shield_vals, "ap_ratio": 1.0, "duration_ticks": dur_t})
    elif sm2 := re.search(rf"为[^。]*?提供持续\s*(\d+(?:\.\d+)?)\s*秒的\s*{_NUM3}\s*护盾", main_text):
        dur_t = round(float(sm2.group(1) or 4.0) * 30)
        shield_vals = [float(sm2.group(2)), float(sm2.group(3)), float(sm2.group(4))]
        effects.append({"kind": "shield_self", "base": shield_vals, "ap_ratio": 1.0, "duration_ticks": dur_t})
        effects.append({"kind": "shield_allies", "count": [1, 1, 1], "radius": 2, "base": shield_vals, "ap_ratio": 1.0, "duration_ticks": dur_t})

    heal_vals: list[float] | None = None
    if hms := re.search(rf"持续\s*(\d+(?:\.\d+)?)\s*秒[^。]*?每秒(?:治疗|回复)(?:自身)?\s*{_NUM3}\s*生命值", main_text):
        sec = max(1.0, float(hms.group(1)))
        heal_vals = [round(v * sec, 1) for v in _f3(hms, 2)]
        effects.append({"kind": "heal_self", "base": heal_vals, "ap_ratio": 1.0, "missing_hp_scale": 1.0 if "已损失生命值" in main_text else 0.0})
    elif hm := re.search(rf"(?:治疗|回复)(?:自身)?\s*{_NUM3}\s*生命值", main_text):
        heal_vals = _f3(hm, 1)
        effects.append({"kind": "heal_self", "base": heal_vals, "ap_ratio": 1.0, "missing_hp_scale": 1.0 if "已损失生命值" in main_text else 0.0})

    stun3 = [0, 0, 0]
    if cm := re.search(rf"(?:晕眩|击飞)[^。]*?{_NUM3}\s*秒", main_text):
        stun3 = [round(float(cm.group(i)) * 30) for i in (1, 2, 3)]
    elif cm1 := re.search(r"(?:晕眩|击飞)[^。]*?(\d+(?:\.\d+)?)\s*秒", main_text):
        t = round(float(cm1.group(1)) * 30)
        stun3 = [t, t, t]
    elif "短暂击飞" in main_text:
        stun3 = [22, 22, 22]

    active_part = main_text.split("主动：")[-1] if "主动：" in main_text else main_text
    dmgs = list(re.finditer(rf"造成\s*{_NUM3}\s*(物理|魔法|真实)?伤害", active_part))
    if dmgs:
        m0 = dmgs[0]
        d0 = _f3(m0, 1)
        dt0 = {"物理": "physical", "魔法": "magic", "真实": "true"}.get(m0.group(4) or "", dtype)
        hits = [1, 1, 1]
        if hm_cnt := re.search(r"(?:发射|投掷|射出|召唤|猛击[^。]*?)[（(]?\s*(\d+)(?:/(\d+)/(\d+))?(?:[＋+][^）)]*)?[）)]?\s*(?:枚|团|条|发|颗|道|把|块|根|次)", active_part):
            if hm_cnt.group(2):
                hits = [int(hm_cnt.group(1)), int(hm_cnt.group(2)), int(hm_cnt.group(3))]
            else:
                n_h = min(40, max(1, int(hm_cnt.group(1))))
                hits = [n_h, n_h, n_h]

        split = "分摊" in active_part
        target: dict = {"mode": "current"}
        sec_ratio = 1.0
        if "所有敌人" in active_part:
            target = {"mode": "all_enemies"}
        elif nm := re.search(r"(?:相距最近|附近)的?\s*(\d+)\s*(?:名|个)敌人", active_part):
            c = max(1, int(nm.group(1)))
            target = {"mode": "nearest_n", "count": [c, c, c]}
        elif "最远的敌人" in active_part:
            target = {"mode": "farthest", "max_range": 0}
        elif "造成最多伤害的敌人" in active_part:
            target = {"mode": "highest_damage"}
        elif "直线" in active_part or "锥形" in active_part:
            target = {"mode": "line", "length": 3}
            if len(dmgs) >= 2:
                d1 = _f3(dmgs[1], 1)
                if d0[0] > 0 and d1[0] < d0[0]:
                    sec_ratio = round(d1[0] / d0[0], 2)
        elif rm := re.search(r"(?:周围|半径)?\s*(\d+)\s*格(?:范围|区域)?内", active_part):
            rad = max(1, min(3, int(rm.group(1))))
            target = {"mode": "area_around_self", "radius": rad} if (u.stats.attack_range or 1) <= 1 and "目标" not in active_part else {"mode": "area_around_target", "radius": rad}
        elif "邻格的敌人" in active_part:
            if len(dmgs) >= 2:
                d1 = _f3(dmgs[1], 1)
                target = {"mode": "area_around_target", "radius": 1}
                sec_ratio = round(d1[0] / max(1.0, d0[0]), 2) if d1[0] <= d0[0] else 1.0
            else:
                target = {"mode": "area_around_self" if (u.stats.attack_range or 1) <= 1 else "area_around_target", "radius": 1}

        extra_kw: dict[str, object] = {"hits": hits, "split_damage": split, "secondary_ratio": sec_ratio, "stun_ticks": stun3}
        for word, field, val in (("灼烧", "burn_s", 5.0), ("重伤", "wound_s", 5.0), ("魔抗击碎", "shred_s", 4.0),
                                 ("护甲击碎", "sunder_s", 4.0), ("缓速", "chill_s", 4.0), ("弱化", "weaken_s", 4.0),
                                 ("沉醉", "weaken_s", 4.0), ("易损", "vuln_s", 4.0)):
            if word in active_part:
                extra_kw[field] = val
        effects.append(dmg(target, dt0, d0, **extra_kw))
    elif (u.stats.mana_max or 0) > 0 and not effects:
        effects.append(dmg({"mode": "current"}, dtype, fallback3, stun_ticks=stun3))

    primary_dmg = _f3(dmgs[0], 1) if dmgs else list(fallback3)
    v1: dict | None = None
    if (u.stats.mana_max or 0) > 0:
        if shield_vals is not None:
            v1 = {"kind": "self_shield_and_hit", "shield_base": shield_vals, "shield_ap_ratio": 1.0, "shield_duration_ticks": 120, "damage_type": dtype, "damage_base": primary_dmg, "damage_ap_ratio": 1.0}
        elif heal_vals is not None and not dmgs:
            v1 = {"kind": "heal_lowest_ally", "heal_base": heal_vals, "ap_ratio": 1.0}
        elif any(w in active_part for w in ("邻格", "格内", "范围", "所有敌人", "直线", "锥形")):
            v1 = {"kind": "aoe_damage", "damage_type": dtype, "radius": 1, "base": primary_dmg, "ap_ratio": 0.0 if is_phys else 1.0, "ad_ratio": 1.0 if is_phys else 0.0}
        else:
            v1 = {"kind": "single_target_damage", "damage_type": dtype, "base": primary_dmg, "ap_ratio": 0.0 if is_phys else 1.0, "ad_ratio": 1.0 if is_phys else 0.0, "stun_ticks": stun3[1]}

    sv2 = {"passives": passives, "effects": effects} if (passives or effects) else None
    return v1, sv2


def compile_unit(u: Unit, set_no: int | None, cdu=None) -> dict:
    uk = match_key(u.id, set_no)
    role = map_unit_role(u.role)
    v1_skill, parsed_v2 = _parse_generic_skill_v2(u)
    curated_v2 = s19_curated_skill_v2(uk) if set_no == 19 else None
    sv2 = curated_v2 if curated_v2 is not None else parsed_v2
    cannot_attack = bool(sv2 and sv2.get("cannot_attack"))

    mana_max = float(u.stats.mana_max or 0.0)
    if set_no == 19 and uk == "dasmeech":
        mana_max = 40.0

    compiled = {
        "id": u.id,
        "name": u.name,
        "cost": max(1, int(u.cost)),
        "role": role,
        "traits": list(u.traits),
        "health": stars3_hp(u.stats.health, int(u.cost or 1), role),
        "attack": stars3_ad(u.stats.attack, int(u.cost or 1), cannot_attack),
        "armor": float(u.stats.armor or 30.0),
        "magic_resist": float(u.stats.magic_resist or 30.0),
        "attack_speed": float(u.stats.attack_speed or 0.7),
        "attack_range": max(1, int(u.stats.attack_range or 1)),
        "mana_start": min(mana_max, float(u.stats.mana_start or 0.0)),
        "mana_max": mana_max,
        "cast_ticks": 12 if role in ("assassin", "marksman") else 15,
        "skill": v1_skill,
        "skill_v2": sv2,
    }
    if cdu is not None:
        apply_cdragon_unit(compiled, cdu, curated=curated_v2 is not None)
    return compiled
