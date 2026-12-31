"""云顶棋盘装备乘区、前排有效生命值（EHP）与团队功能闭环体检引擎。

纯 Python 标准库与规则编译层实现，不依赖 Qt：
- 输出弈子：按「基础面板 × 攻速/启动 × 伤害增幅 × 暴击期望」四个独立乘区拆解，识别同乘区溢出稀释；
- 前排弈子：计算物理/魔法有效生命值 EHP = HP × (1 + 抗性/100) / (1 - 减伤) 及护盾续航折算，比较补血与补双抗的边际收益；
- 团队闭环：自动检测己方主坦承伤、主 C 乘区、主输出对应的物理破甲/法术削抗、以及重伤减疗覆盖情况。
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

from grandmaster.data.tft.model import Catalog
from grandmaster.engine.tft.battle_sim import SimBoard, SimUnit
from grandmaster.engine.tft.pos_model import UnitProfile, profile_board
from grandmaster.engine.tft.sim_items_traits import compile_item
from grandmaster.engine.tft.sim_skills import compile_unit

_SHRED_KINDS = {"aura_shred_zap", "on_hit_shred"}
_SUNDER_KINDS = {"aura_sunder", "on_hit_sunder"}
_WOUND_KINDS = {"periodic_burn_wound", "on_hit_burn_wound"}


@dataclass(frozen=True)
class UnitAudit:
    """单个弈子的装备乘区与有效生命值体检结果。"""

    index: int
    unit_id: str
    name: str
    star: int
    role: str  # main_tank | off_tank | melee_carry | ranged_carry | bait
    damage_kind: str  # ad | ap | hybrid
    item_count: int
    # 输出四乘区系数（基线均为 1.0 起）
    power_mul: float  # 基础攻击/法强乘区
    tempo_mul: float  # 攻速/回蓝启动乘区
    amp_mul: float  # 伤害增幅乘区
    crit_mul: float  # 暴击期望乘区
    spell_crit: bool
    # 前排有效生命值
    max_hp: float
    armor: float
    mr: float
    ehp_phys: float
    ehp_magic: float
    ehp_avg: float
    sustain_ehp: float  # 护盾与周期回血折算
    # 诊断结论
    status: str  # ok | warn
    headline: str
    detail: str


@dataclass(frozen=True)
class ClosureCheck:
    """团队最小战斗闭环的一项检查结果。"""

    key: str  # tank | carry | shred | wound
    title: str
    status: str  # ok | warn | miss
    summary: str
    detail: str = ""


@dataclass(frozen=True)
class BoardAudit:
    """己方整块棋盘的装备乘区、EHP 与功能闭环体检汇总。"""

    checks: tuple[ClosureCheck, ...]
    units: tuple[UnitAudit, ...]
    primary_carry: UnitAudit | None
    primary_tank: UnitAudit | None
    damage_focus: str  # ad | ap | hybrid
    ok_count: int
    summary: str


def _damage_kind(cu, compiled_unit: dict, sim_role: str) -> str:
    skill = compiled_unit.get("skill_v2") or {}
    ap_scale = ad_scale = 0.0
    for act in skill.get("effects") or ():
        dt = act.get("damage_type")
        if dt == "magic":
            ap_scale += 1.0
        elif dt == "physical":
            ad_scale += 1.0
    if sim_role == "marksman":
        ad_scale += 1.5
    elif sim_role == "caster":
        ap_scale += 1.5
    if cu is not None:
        role_txt = cu.role or ""
        skill_txt = cu.skill_text or ""
        if "物理" in role_txt or ("物理伤害" in skill_txt and "魔法伤害" not in skill_txt):
            ad_scale += 1.0
        elif "法术" in role_txt or ("魔法伤害" in skill_txt and "物理伤害" not in skill_txt):
            ap_scale += 1.0
    if ap_scale > ad_scale and ap_scale > 0:
        return "ap"
    if ad_scale > ap_scale and ad_scale > 0:
        return "ad"
    return "hybrid"


def _accumulate_unit_stats(
    catalog: Catalog,
    unit: SimUnit,
    compiled_unit: dict,
    is_tank: bool,
) -> tuple[dict[str, float | bool], float, list[str], list[str], list[str]]:
    """汇总弈子基础属性与三件装备属性/机制折算，同时记录携带的破甲、削魔抗、重伤装备名。"""
    star_idx = max(0, min(2, unit.star - 1))
    hp_vals = compiled_unit.get("health") or [800.0, 1440.0, 2592.0]
    ad_vals = compiled_unit.get("attack") or [50.0, 75.0, 112.5]
    base_hp = float(hp_vals[star_idx])
    base_ad = float(ad_vals[star_idx])
    base_armor = float(compiled_unit.get("armor", 35.0))
    base_mr = float(compiled_unit.get("magic_resist", 35.0))
    base_as = float(compiled_unit.get("attack_speed", 0.75))
    max_mana = float(compiled_unit.get("mana_max", 80.0))

    st: dict[str, float | bool] = {
        "max_hp": base_hp, "hp_pct": 0.0, "ad": base_ad, "ad_pct": 0.0, "ap": 0.0,
        "armor": base_armor, "mr": base_mr, "attack_speed_pct": 0.0,
        "crit_chance": 0.25, "crit_damage": 0.40, "damage_amp": 0.0, "durability": 0.0,
        "omnivamp": 0.0, "mana_start": 0.0, "mana_per_attack": 0.0, "mana_regen": 0.0,
        "mana_gain_mul": 0.0, "heal_shield_pct": 0.0, "spell_crit": False,
        "cast_tempo_bonus": 0.0,
    }
    sustain_ratio = 0.0
    sunder_items: list[str] = []
    shred_items: list[str] = []
    wound_items: list[str] = []

    for item_id in unit.items:
        it = catalog.item(item_id)
        if it is None:
            continue
        ci = compile_item(it)
        ist = ci["stats"]
        for k in ("max_hp", "hp_pct", "ad", "ad_pct", "ap", "armor", "mr", "attack_speed_pct",
                  "crit_chance", "crit_damage", "damage_amp", "durability", "omnivamp",
                  "mana_start", "mana_per_attack", "mana_regen", "mana_gain_mul", "heal_shield_pct"):
            st[k] = float(st[k]) + float(ist.get(k, 0.0))
        if ist.get("spell_crit"):
            st["spell_crit"] = True

        for h in ci["hooks_v2"]:
            kind = h.get("kind", "")
            if kind in _SUNDER_KINDS:
                sunder_items.append(it.name)
            elif kind in _SHRED_KINDS:
                shred_items.append(it.name)
            elif kind in _WOUND_KINDS:
                wound_items.append(it.name)
            elif kind == "stoneplate":
                bonus = float(h.get("resist_per_enemy", 10.0)) * (3.0 if is_tank else 1.0)
                st["armor"] = float(st["armor"]) + bonus
                st["mr"] = float(st["mr"]) + bonus
            elif kind == "adaptive_helm":
                if is_tank:
                    r = float(h.get("tank_resist", 35.0))
                    st["armor"] = float(st["armor"]) + r
                    st["mr"] = float(st["mr"]) + r
                else:
                    st["ad_pct"] = float(st["ad_pct"]) + float(h.get("carry_ad_pct", 0.10))
                    st["ap"] = float(st["ap"]) + float(h.get("carry_ap", 10.0))
            elif kind == "stacking_as_per_sec":
                st["attack_speed_pct"] = float(st["attack_speed_pct"]) + float(h.get("pct_per_sec", 0.07)) * 8.0
            elif kind == "periodic_ap":
                st["ap"] = float(st["ap"]) + float(h.get("ap", 20.0)) * 2.0
            elif kind == "giant_slayer":
                st["damage_amp"] = float(st["damage_amp"]) + float(h.get("bonus_amp", 0.15)) * 0.7
            elif kind == "strikers_flail":
                st["damage_amp"] = float(st["damage_amp"]) + float(h.get("amp_per_crit", 0.05)) * 2.5
            elif kind == "blue_buff":
                st["cast_tempo_bonus"] = float(st["cast_tempo_bonus"]) + 0.25
            elif kind == "nashors_mana":
                st["cast_tempo_bonus"] = float(st["cast_tempo_bonus"]) + 0.18
            elif kind == "manazane":
                st["cast_tempo_bonus"] = float(st["cast_tempo_bonus"]) + 0.35
            elif kind == "titans_resolve":
                st["ad_pct"] = float(st["ad_pct"]) + float(h.get("stack_ad_pct", 0.02)) * 15.0
                st["ap"] = float(st["ap"]) + float(h.get("stack_ap", 2.0)) * 15.0
                st["hp_pct"] = float(st["hp_pct"]) + float(h.get("full_hp_pct", 0.15)) * 0.5
            elif kind == "hand_of_justice":
                st["ad_pct"] = float(st["ad_pct"]) + float(h.get("base_ad_pct", 0.18)) * 1.25
                st["ap"] = float(st["ap"]) + float(h.get("base_ap", 18.0)) * 1.25
                st["omnivamp"] = float(st["omnivamp"]) + float(h.get("base_omnivamp", 0.12)) * 1.25
            elif kind == "start_shield":
                sustain_ratio += float(h.get("shield_max_hp_pct", 0.20))
            elif kind == "threshold_trigger":
                sustain_ratio += float(h.get("shield_max_hp_pct", 0.0)) + float(h.get("heal_missing_pct", 0.0)) * 0.5
            elif kind == "periodic_heal":
                sustain_ratio += float(h.get("max_hp_pct", 0.0)) * 4.0 + float(h.get("missing_hp_pct", 0.0)) * 3.0
            elif kind == "steadfast_heart":
                st["durability"] = float(st["durability"]) + float(h.get("high_durability", 0.15)) * 0.75

    # 青龙刀 / 回蓝属性也折算进启动频率乘区
    if max_mana > 0:
        mana_accel = (
            float(st["mana_per_attack"]) / 10.0 * 0.55
            + float(st["mana_regen"]) * 0.06
            + float(st["mana_gain_mul"]) * 0.6
            + float(st["mana_start"]) / max(40.0, max_mana) * 0.25
        )
        st["cast_tempo_bonus"] = float(st["cast_tempo_bonus"]) + mana_accel
    st["base_as"] = base_as
    return st, sustain_ratio, sunder_items, shred_items, wound_items


def _audit_unit(catalog: Catalog, unit: SimUnit, prof: UnitProfile) -> tuple[UnitAudit, list[str], list[str], list[str]]:
    cu = catalog.unit(unit.unit_id)
    compiled = compile_unit(cu, catalog.set_no) if cu is not None else {}
    is_tank = prof.role in ("main_tank", "off_tank")
    dmg_kind = _damage_kind(cu, compiled, prof.sim_role)
    st, sustain_ratio, sunders, shreds, wounds = _accumulate_unit_stats(catalog, unit, compiled, is_tank)

    # 技能自带破抗 / 重伤也纳入团队闭环
    skill = compiled.get("skill_v2") or {}
    for act in skill.get("effects") or ():
        eff = act.get("status") or act.get("kind") or ""
        if "sunder" in str(eff):
            sunders.append(f"{prof.name}技能")
        if "shred" in str(eff):
            shreds.append(f"{prof.name}技能")
        if "wound" in str(eff) or "burn" in str(eff):
            wounds.append(f"{prof.name}技能")

    hp = float(st["max_hp"]) * (1.0 + float(st["hp_pct"]))
    armor = max(0.0, float(st["armor"]))
    mr = max(0.0, float(st["mr"]))
    dur = min(0.65, max(0.0, float(st["durability"])))
    ehp_phys = hp * (1.0 + armor / 100.0) / (1.0 - dur)
    ehp_magic = hp * (1.0 + mr / 100.0) / (1.0 - dur)
    ehp_avg = (ehp_phys + ehp_magic) / 2.0
    sustain_ehp = ehp_avg * (sustain_ratio * (1.0 + float(st["heal_shield_pct"])) + float(st["omnivamp"]) * 0.5)

    # 四独立乘区（输出视角）
    ad_mul = 1.0 + float(st["ad_pct"])
    ap_mul = (100.0 + float(st["ap"])) / 100.0
    power_mul = ap_mul if dmg_kind == "ap" else (ad_mul if dmg_kind == "ad" else (ad_mul + ap_mul) / 2.0)
    as_bonus = float(st["attack_speed_pct"])
    tempo_mul = 1.0 + (as_bonus * 0.45 + float(st["cast_tempo_bonus"]) if dmg_kind == "ap" else as_bonus + float(st["cast_tempo_bonus"]) * 0.45)
    amp_mul = 1.0 + float(st["damage_amp"])
    crit_c = min(1.0, max(0.0, float(st["crit_chance"])))
    crit_d = 0.40 + float(st["crit_damage"]) - 0.40 + 0.40  # 1.40 基础暴伤 + 额外暴伤
    extra_cd = max(0.0, float(st["crit_chance"]) - 1.0) * 0.5
    raw_crit = 1.0 + crit_c * (crit_d + extra_cd)
    spell_crit = bool(st["spell_crit"])
    # 法系没开技能暴击时，暴击只作用在普攻端，按 35% 权重折算
    crit_mul = raw_crit if (dmg_kind == "ad" or spell_crit) else (1.0 + (raw_crit - 1.0) * 0.35)

    status, headline, detail = _diagnose_unit(
        prof, dmg_kind, len(unit.items), is_tank,
        hp, armor, mr, dur, ehp_avg, sustain_ehp,
        power_mul, tempo_mul, amp_mul, crit_mul, spell_crit,
    )
    audit = UnitAudit(
        index=prof.index, unit_id=prof.unit_id, name=prof.name, star=prof.star,
        role=prof.role, damage_kind=dmg_kind, item_count=len(unit.items),
        power_mul=round(power_mul, 2), tempo_mul=round(tempo_mul, 2),
        amp_mul=round(amp_mul, 2), crit_mul=round(crit_mul, 2), spell_crit=spell_crit,
        max_hp=round(hp, 0), armor=round(armor, 0), mr=round(mr, 0),
        ehp_phys=round(ehp_phys, 0), ehp_magic=round(ehp_magic, 0),
        ehp_avg=round(ehp_avg, 0), sustain_ehp=round(sustain_ehp, 0),
        status=status, headline=headline, detail=detail,
    )
    return audit, sunders, shreds, wounds


def _diagnose_unit(
    prof: UnitProfile, dmg_kind: str, item_count: int, is_tank: bool,
    hp: float, armor: float, mr: float, dur: float, ehp_avg: float, sustain_ehp: float,
    power_mul: float, tempo_mul: float, amp_mul: float, crit_mul: float, spell_crit: bool,
) -> tuple[str, str, str]:
    if is_tank:
        res_avg = (armor + mr) / 2.0
        # 等预算比较 1 件标准血量装（+500 HP）与 1 件标准双抗装（+35 双抗）的 EHP 边际收益
        gain_hp = 500.0 * (1.0 + res_avg / 100.0) / (1.0 - dur)
        gain_res = hp * 0.35 / (1.0 - dur)
        sustain_tag = f" · 护盾续航 +{sustain_ehp:,.0f}" if sustain_ehp >= 250 else ""
        detail = f"有效血量 {ehp_avg:,.0f}（物 {hp * (1 + armor / 100) / (1 - dur):,.0f} / 魔 {hp * (1 + mr / 100) / (1 - dur):,.0f}）{sustain_tag}"
        if item_count == 0:
            return "warn", "未配防御装", detail
        if item_count >= 2 and gain_res > gain_hp * 1.32:
            return "warn", "双抗偏低，补护甲魔抗收益高于堆血", detail
        if item_count >= 2 and gain_hp > gain_res * 1.32:
            return "warn", "基础血量偏薄，补血量或护盾收益更高", detail
        if abs(armor - mr) >= 55 and item_count >= 2:
            weak = "魔抗" if mr < armor else "护甲"
            return "warn", f"单抗偏科，{weak}明显偏低", detail
        return "ok", "血量与双抗较均衡", detail

    # 输出位四乘区诊断
    kind_name = {"ap": "法强", "ad": "攻击"}.get(dmg_kind, "面板")
    total_mul = power_mul * tempo_mul * amp_mul * crit_mul
    detail = f"{kind_name}×{power_mul:.2f} · 启动×{tempo_mul:.2f} · 增伤×{amp_mul:.2f} · 暴击×{crit_mul:.2f}"
    if item_count == 0:
        return "warn", "未配输出装", detail
    if item_count == 1:
        return "ok", f"已配 1 件装（综合 ×{total_mul:.2f}）", detail

    # 检查是否单乘区严重堆叠而其余乘区空缺
    weak_others = sum(1 for v in (tempo_mul, amp_mul, crit_mul) if v <= 1.12)
    if power_mul >= 1.65 and weak_others >= 2:
        return "warn", f"{kind_name}乘区偏重，缺少启动或暴击增伤乘区", detail
    if tempo_mul >= 1.75 and power_mul <= 1.20 and amp_mul <= 1.08:
        return "warn", "攻速启动偏重，补面板或增伤乘区收益更高", detail
    if dmg_kind == "ap" and crit_mul <= 1.12 and not spell_crit and item_count >= 3 and amp_mul <= 1.08:
        return "warn", "缺少法爆或增伤乘区，技能爆发受限", detail
    if dmg_kind == "ad" and crit_mul <= 1.15 and amp_mul <= 1.08 and item_count >= 3:
        return "warn", "缺少暴击或增伤乘区，后期打肉偏慢", detail
    return "ok", f"乘区较均衡（综合 ×{total_mul:.2f}）", detail


def audit_board(catalog: Catalog, board: SimBoard) -> BoardAudit:
    """对己方棋盘做装备乘区、前排 EHP 与团队功能闭环体检。"""
    if not board.units:
        empty = (
            ClosureCheck("tank", "主坦承伤", "miss", "尚未上阵弈子"),
            ClosureCheck("carry", "主 C 乘区", "miss", "尚未上阵弈子"),
            ClosureCheck("shred", "团队破抗", "miss", "尚未上阵弈子"),
            ClosureCheck("wound", "重伤减疗", "miss", "尚未上阵弈子"),
        )
        return BoardAudit(empty, (), None, None, "hybrid", 0, "请先添加己方弈子以查看装备与闭环体检")

    profiles, _mechs, _arch = profile_board(catalog, board)
    audits: list[UnitAudit] = []
    sunders: list[str] = []
    shreds: list[str] = []
    wounds: list[str] = []
    for unit, prof in zip(board.units, profiles):
        ua, su, sh, wo = _audit_unit(catalog, unit, prof)
        audits.append(ua)
        sunders.extend(su)
        shreds.extend(sh)
        wounds.extend(wo)

    carries = [a for a in audits if a.role in ("ranged_carry", "melee_carry")]
    tanks = [a for a in audits if a.role in ("main_tank", "off_tank")]
    primary_carry = max(carries or audits, key=lambda a: (a.item_count, a.star, a.power_mul * a.tempo_mul * a.amp_mul * a.crit_mul))
    primary_tank = max(tanks, key=lambda a: (a.role == "main_tank", a.item_count, a.ehp_avg)) if tanks else None

    # 判断己方主伤害类型（以主 C 与带装输出位为主）
    ad_w = sum(1 + a.item_count for a in (carries or [primary_carry]) if a.damage_kind == "ad")
    ap_w = sum(1 + a.item_count for a in (carries or [primary_carry]) if a.damage_kind == "ap")
    dmg_focus = "ad" if ad_w > ap_w else ("ap" if ap_w > ad_w else "hybrid")

    # 1. 主坦闭环
    if primary_tank is None:
        c_tank = ClosureCheck("tank", "主坦承伤", "miss", "缺少前排主坦", "阵型无专职前排，后排容易开局吃火")
    elif primary_tank.item_count == 0:
        c_tank = ClosureCheck("tank", "主坦承伤", "warn", f"{primary_tank.name} 未配防御装", primary_tank.detail)
    else:
        c_tank = ClosureCheck(
            "tank", "主坦承伤", primary_tank.status,
            f"{primary_tank.star}★ {primary_tank.name} · {primary_tank.headline}",
            primary_tank.detail,
        )

    # 2. 主 C 闭环
    c_carry = ClosureCheck(
        "carry", "主 C 乘区", primary_carry.status,
        f"{primary_carry.star}★ {primary_carry.name} · {primary_carry.headline}",
        primary_carry.detail,
    )

    # 3. 破抗闭环（按主伤害类型核对）
    uniq_su = list(dict.fromkeys(sunders))
    uniq_sh = list(dict.fromkeys(shreds))
    if dmg_focus == "ad":
        if uniq_su:
            c_shred = ClosureCheck("shred", "团队破抗", "ok", f"已带破甲（{'、'.join(uniq_su[:2])}）")
        else:
            c_shred = ClosureCheck("shred", "团队破抗", "miss", "缺物理破甲", "主输出偏物理，建议补轻语或薄暮法袍")
    elif dmg_focus == "ap":
        if uniq_sh:
            c_shred = ClosureCheck("shred", "团队破抗", "ok", f"已带削魔抗（{'、'.join(uniq_sh[:2])}）")
        else:
            c_shred = ClosureCheck("shred", "团队破抗", "miss", "缺法术削抗", "主输出偏法术，建议补离子火花或虚空之杖")
    else:
        both = uniq_su + uniq_sh
        if uniq_su and uniq_sh:
            c_shred = ClosureCheck("shred", "团队破抗", "ok", f"双抗皆有削弱（{'、'.join(both[:2])}）")
        elif both:
            c_shred = ClosureCheck("shred", "团队破抗", "ok", f"已带破抗（{'、'.join(both[:2])}）")
        else:
            c_shred = ClosureCheck("shred", "团队破抗", "miss", "缺少削抗装", "建议按主 C 补轻语/薄暮或离子/虚空杖")

    # 4. 重伤减疗闭环
    uniq_wo = list(dict.fromkeys(wounds))
    if uniq_wo:
        c_wound = ClosureCheck("wound", "重伤减疗", "ok", f"已带重伤（{'、'.join(uniq_wo[:2])}）")
    else:
        c_wound = ClosureCheck("wound", "重伤减疗", "miss", "缺少重伤减疗", "面对回复/护盾前排建议补日炎、鬼书或红霸符")

    checks = (c_tank, c_carry, c_shred, c_wound)
    ok_count = sum(1 for c in checks if c.status == "ok")
    missing = [c.title.replace("团队", "") for c in checks if c.status != "ok"]
    summary = "最小战斗闭环齐全（4/4）" if ok_count == 4 else f"闭环 {ok_count}/4 · 待补：{'、'.join(missing)}"
    return BoardAudit(checks, tuple(audits), primary_carry, primary_tank, dmg_focus, ok_count, summary)
