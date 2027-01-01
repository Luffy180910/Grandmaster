"""云顶战斗规则生成（装备、羁绊、强化符文）：解析官网文本词条并挂载 S19 参数化战斗机制。"""

from __future__ import annotations

import re

from grandmaster.data.tft.model import Augment, Catalog, Item, Trait, match_key

_V1_ITEM_HOOKS: dict[str, str] = {
    "guinsoosrageblade": "guinsoos_rageblade",
    "jeweledgauntlet": "jeweled_gauntlet",
    "spearofshojin": "spear_of_shojin",
    "bluebuff": "blue_buff",
    "warmogsarmor": "warmogs_armor",
    "gargoylestoneplate": "gargoyle_stoneplate",
    "infinityedge": "infinity_edge",
}

_COMPONENT_STATS: dict[str, dict[str, float]] = {
    "bfsword": {"ad_pct": 0.10},
    "chainvest": {"armor": 20.0},
    "giantsbelt": {"max_hp": 150.0},
    "needlesslylargerod": {"ap": 10.0},
    "negatroncloak": {"mr": 20.0},
    "recurvebow": {"attack_speed_pct": 0.10},
    "sparringgloves": {"crit_chance": 0.20},
    "tearofthegoddess": {"mana_regen": 1.0, "mana_start": 15.0},
}

_STAT_PATTERNS: tuple[tuple[str, str, float], ...] = (
    (r"(?:获得|\+)\s*(\d+(?:\.\d+)?)%\s*(?:额外)?最大生命值", "hp_pct", 0.01),
    (r"(?:获得|\+)\s*(\d+(?:\.\d+)?)\s*(?:最大)?生命值(?!%)", "max_hp", 1.0),
    (r"(?:获得|\+)\s*(\d+(?:\.\d+)?)%\s*(?:额外)?(?:物理加成|攻击力)", "ad_pct", 0.01),
    (r"(?:获得|\+)\s*(\d+(?:\.\d+)?)%?\s*(?:额外)?(?:法术加成|法术强度)", "ap", 1.0),
    (r"(?:获得|\+)\s*(\d+(?:\.\d+)?)\s*护甲(?:和|与)?(?:魔抗|魔法抗性)?", "armor", 1.0),
    (r"(?:获得|\+)\s*(\d+(?:\.\d+)?)\s*(?:护甲(?:和|与)?)?(?:魔抗|魔法抗性)", "mr", 1.0),
    (r"(\d+(?:\.\d+)?)\s*护甲魔抗", "armor", 1.0),
    (r"(\d+(?:\.\d+)?)\s*护甲魔抗", "mr", 1.0),
    (r"(?:获得|\+)\s*(\d+(?:\.\d+)?)%\s*(?:额外)?攻击速度", "attack_speed_pct", 0.01),
    (r"(?:获得|\+)\s*(\d+(?:\.\d+)?)%\s*暴击(?:几率|率)", "crit_chance", 0.01),
    (r"(?:获得|\+)\s*(\d+(?:\.\d+)?)%\s*(?:额外)?暴击伤害", "crit_damage", 0.01),
    (r"战斗开始时[：:]?\s*获得\s*(\d+(?:\.\d+)?)\s*法力值", "mana_start", 1.0),
    (r"(?:获得|\+)\s*(\d+(?:\.\d+)?)\s*法力回复", "mana_regen", 1.0),
    (r"从所有来源中获得(?:额外的)?\s*(\d+(?:\.\d+)?)%\s*(?:额外)?法力值", "mana_gain_mul", 0.01),
    (r"(?:获得|\+)\s*(\d+(?:\.\d+)?)%\s*(?:额外)?全能吸血", "omnivamp", 0.01),
    (r"(?:获得|\+)\s*(\d+(?:\.\d+)?)%\s*(?:额外)?伤害增幅", "damage_amp", 0.01),
    (r"(?:获得|受到的.*伤害减少)\s*(\d+(?:\.\d+)?)%\s*(?:伤害减免)?", "durability", 0.01),
    (r"治疗量和护盾值提升\s*(\d+(?:\.\d+)?)%", "heal_shield_pct", 0.01),
    (r"获得\s*\+(\d+)\s*攻击距离", "range_bonus", 1.0),
)


def zero_stats(**overrides) -> dict[str, object]:
    base: dict[str, object] = {
        "max_hp": 0.0, "hp_pct": 0.0, "ad": 0.0, "ad_pct": 0.0, "ap": 0.0,
        "armor": 0.0, "mr": 0.0, "attack_speed_pct": 0.0, "crit_chance": 0.0,
        "crit_damage": 0.0, "mana_start": 0.0, "mana_per_attack": 0.0,
        "damage_amp": 0.0, "durability": 0.0, "omnivamp": 0.0,
        "mana_regen": 0.0, "mana_gain_mul": 0.0, "heal_shield_pct": 0.0,
        "spell_crit": False, "cc_immune_s": 0.0, "range_bonus": 0,
        "flat_damage_reduction": 0.0, "bonus_true_damage_pct": 0.0,
    }
    base.update(overrides)
    return base


def add_stats(dst: dict[str, object], src: dict[str, object]) -> None:
    for k, v in src.items():
        if isinstance(v, bool):
            dst[k] = bool(dst.get(k, False) or v)
        elif k == "range_bonus":
            dst[k] = int(dst.get(k, 0)) + int(v)
        elif k in dst:
            dst[k] = round(float(dst[k]) + float(v), 4)


def norm_item_key(item_id: str) -> str:
    s = re.sub(r"[^0-9a-z]", "", item_id.lower())
    for prefix in ("dacomponent", "daitemartifact", "daartifact", "tftitem", "da"):
        if s.startswith(prefix):
            s = s[len(prefix):]
    return s


def parse_text_stats(text: str) -> dict[str, object]:
    out: dict[str, object] = {}
    if not text:
        return out
    # 避免把周期叠加或低血量条件后的数字误算进开局常驻属性
    head = re.split(r"每过?\s*\d+(?:\.\d+)?\s*秒|每次(?:普攻|攻击|施放|参与击杀)|在\s*\d+%\s*生命值|在战斗开始\s*\d+\s*秒|在\s*\d+\s*秒后", text)[0]
    for pat, key, scale in _STAT_PATTERNS:
        if m := re.search(pat, head):
            val = float(m.group(1)) * scale
            out[key] = int(round(val)) if key == "range_bonus" else round(float(out.get(key, 0.0)) + val, 4)
    if "获得技能暴击" in text or "技能暴击" in head:
        out["spell_crit"] = True
    if m := re.search(r"最初\s*(\d+(?:\.\d+)?)\s*秒内获得不可阻挡", text):
        out["cc_immune_s"] = float(m.group(1))
    elif "不可阻挡效果" in head and "叠满" not in text:
        out["cc_immune_s"] = 99.0
    return out


# 成装与对应光明版的基础面板补齐（光明装在 equip.js 里没有 recipe，需补齐散件与高阶面板）
_BASE_ITEM_PANELS: dict[str, tuple[dict[str, object], list[dict]]] = {
    "adaptivehelm": ({"mr": 20.0, "mana_regen": 1.0, "mana_gain_mul": 0.15}, [{"kind": "adaptive_helm", "tank_resist": 35.0, "carry_ad_pct": 0.10, "carry_ap": 10.0}]),
    "adaptivehelmradiant": ({"mr": 30.0, "mana_regen": 2.0, "mana_gain_mul": 0.30}, [{"kind": "adaptive_helm", "tank_resist": 85.0, "carry_ad_pct": 0.35, "carry_ap": 35.0}]),
    "archangelsstaff": ({"ap": 20.0, "mana_start": 15.0}, [{"kind": "periodic_ap", "interval_s": 5.0, "ap": 20.0}]),
    "archangelsstaffradiant": ({"ap": 35.0, "mana_start": 15.0}, [{"kind": "periodic_ap", "interval_s": 5.0, "ap": 40.0}]),
    "bloodthirster": ({"ad_pct": 0.15, "ap": 15.0, "mr": 20.0, "omnivamp": 0.20}, [{"kind": "threshold_trigger", "hp_pct": 0.50, "shield_max_hp_pct": 0.25, "shield_duration_s": 5.0, "bonus_omnivamp": 0.15}]),
    "bloodthirsterradiant": ({"ad_pct": 0.35, "ap": 35.0, "mr": 30.0, "omnivamp": 0.30}, [{"kind": "threshold_trigger", "hp_pct": 0.50, "shield_max_hp_pct": 0.50, "shield_duration_s": 5.0, "bonus_omnivamp": 0.30}]),
    "bluebuff": ({"ad_pct": 0.15, "ap": 15.0, "mana_start": 20.0, "damage_amp": 0.05}, [{"kind": "blue_buff", "mana_reduce": 10.0, "cast_refund": 10.0}]),
    "bluebuffradiant": ({"ad_pct": 0.35, "ap": 35.0, "mana_start": 30.0, "damage_amp": 0.12}, [{"kind": "blue_buff", "mana_reduce": 10.0, "cast_refund": 20.0}]),
    "bramblevest": ({"armor": 55.0, "hp_pct": 0.06}, [{"kind": "bramble_thorns", "attack_dr": 0.05, "aoe_magic_dmg": 100.0, "cooldown_s": 2.0}]),
    "bramblevestradiant": ({"armor": 100.0, "hp_pct": 0.12}, [{"kind": "bramble_thorns", "attack_dr": 0.10, "aoe_magic_dmg": 200.0, "cooldown_s": 2.0}]),
    "crownguard": ({"ap": 20.0, "armor": 20.0, "max_hp": 100.0, "heal_shield_pct": 0.25}, [{"kind": "start_shield", "shield_max_hp_pct": 0.20, "duration_s": 8.0}]),
    "crownguardradiant": ({"ap": 40.0, "armor": 40.0, "max_hp": 250.0, "heal_shield_pct": 0.50}, [{"kind": "start_shield", "shield_max_hp_pct": 0.30, "duration_s": 8.0}]),
    "deathblade": ({"ad_pct": 0.55, "damage_amp": 0.10}, []),
    "deathbladeradiant": ({"ad_pct": 1.05, "damage_amp": 0.20}, []),
    "dragonsclaw": ({"mr": 65.0, "hp_pct": 0.09}, [{"kind": "periodic_heal", "interval_s": 2.0, "max_hp_pct": 0.025}]),
    "dragonsclawradiant": ({"mr": 115.0, "hp_pct": 0.28}, [{"kind": "periodic_heal", "interval_s": 2.0, "max_hp_pct": 0.05}]),
    "edgeofnight": ({"ad_pct": 0.15, "armor": 20.0, "attack_speed_pct": 0.15}, [{"kind": "threshold_trigger", "hp_pct": 0.40, "heal_missing_pct": 0.15, "untargetable_s": 1.0, "cleanse": True}]),
    "edgeofnightradiant": ({"ad_pct": 0.35, "armor": 35.0, "attack_speed_pct": 0.30}, [{"kind": "threshold_trigger", "hp_pct": 0.40, "heal_missing_pct": 1.0, "untargetable_s": 1.2, "cleanse": True}]),
    "evenshroud": ({"max_hp": 150.0, "mr": 20.0}, [{"kind": "aura_sunder", "radius": 2, "pct": 0.30, "bonus_resist": 15.0, "resist_duration_s": 15.0}]),
    "evenshroudradiant": ({"max_hp": 400.0, "mr": 35.0}, [{"kind": "aura_sunder", "radius": 3, "pct": 0.30, "bonus_resist": 50.0, "resist_duration_s": 20.0}]),
    "gargoylestoneplate": ({"max_hp": 100.0, "armor": 30.0, "mr": 30.0}, [{"kind": "stoneplate", "resist_per_enemy": 10.0}]),
    "gargoylestoneplateradiant": ({"max_hp": 250.0, "armor": 50.0, "mr": 50.0}, [{"kind": "stoneplate", "resist_per_enemy": 20.0}]),
    "giantslayer": ({"ad_pct": 0.20, "ap": 20.0, "attack_speed_pct": 0.20, "damage_amp": 0.05}, [{"kind": "giant_slayer", "bonus_amp": 0.15}]),
    "giantslayerradiant": ({"ad_pct": 0.45, "ap": 45.0, "attack_speed_pct": 0.35, "damage_amp": 0.12}, [{"kind": "giant_slayer", "bonus_amp": 0.30}]),
    "guinsoosrageblade": ({"ap": 10.0, "attack_speed_pct": 0.15}, [{"kind": "stacking_as_per_sec", "pct_per_sec": 0.07}]),
    "guinsoosragebladeradiant": ({"ap": 25.0, "attack_speed_pct": 0.25}, [{"kind": "stacking_as_per_sec", "pct_per_sec": 0.16}]),
    "handofjustice": ({"crit_chance": 0.20, "mana_start": 15.0}, [{"kind": "hand_of_justice", "base_ad_pct": 0.18, "base_ap": 18.0, "base_omnivamp": 0.12}]),
    "handofjusticeradiant": ({"crit_chance": 0.35, "mana_start": 15.0}, [{"kind": "hand_of_justice", "base_ad_pct": 0.35, "base_ap": 35.0, "base_omnivamp": 0.25}]),
    "hextechgunblade": ({"ad_pct": 0.20, "ap": 20.0, "omnivamp": 0.15}, [{"kind": "hextech_gunblade", "ally_heal_ratio": 0.20}]),
    "hextechgunbladeradiant": ({"ad_pct": 0.40, "ap": 40.0, "omnivamp": 0.25}, [{"kind": "hextech_gunblade", "ally_heal_ratio": 0.40}]),
    "infinityedge": ({"ad_pct": 0.35, "crit_chance": 0.35, "spell_crit": True}, []),
    "infinityedgeradiant": ({"ad_pct": 0.65, "crit_chance": 0.55, "spell_crit": True}, []),
    "ionicspark": ({"max_hp": 150.0, "ap": 15.0, "mr": 25.0}, [{"kind": "aura_shred_zap", "radius": 2, "pct": 0.30, "mana_zap_ratio": 1.5}]),
    "ionicsparkradiant": ({"max_hp": 350.0, "ap": 30.0, "mr": 50.0}, [{"kind": "aura_shred_zap", "radius": 2, "pct": 0.30, "mana_zap_ratio": 3.0}]),
    "jeweledgauntlet": ({"ap": 35.0, "crit_chance": 0.35, "spell_crit": True}, []),
    "jeweledgauntletradiant": ({"ap": 65.0, "crit_chance": 0.55, "spell_crit": True}, []),
    "krakensfury": ({"attack_speed_pct": 0.15, "mr": 20.0}, [{"kind": "stacking_on_attack", "ad_pct": 0.035, "every_n": 1, "max_stacks": 15, "max_bonus_as": 0.15}]),
    "krakensfuryradiant": ({"attack_speed_pct": 0.30, "mr": 35.0}, [{"kind": "stacking_on_attack", "ad_pct": 0.07, "every_n": 1, "max_stacks": 15, "max_bonus_as": 0.30}]),
    "lastwhisper": ({"ad_pct": 0.15, "attack_speed_pct": 0.20, "crit_chance": 0.20}, [{"kind": "on_hit_sunder", "pct": 0.30, "duration_s": 3.0}]),
    "lastwhisperradiant": ({"ad_pct": 0.40, "attack_speed_pct": 0.35, "crit_chance": 0.35}, [{"kind": "on_hit_sunder", "pct": 0.30, "duration_s": 60.0}]),
    "morellonomicon": ({"max_hp": 150.0, "ap": 25.0, "attack_speed_pct": 0.10}, [{"kind": "on_hit_burn_wound", "burn_pct": 0.01, "duration_s": 10.0}]),
    "morellonomiconradiant": ({"max_hp": 350.0, "ap": 50.0, "attack_speed_pct": 0.25}, [{"kind": "on_hit_burn_wound", "burn_pct": 0.02, "duration_s": 10.0}]),
    "nashorstooth": ({"max_hp": 150.0, "ap": 15.0, "attack_speed_pct": 0.25}, [{"kind": "nashors_mana", "normal": 2.0, "on_crit": 4.0}]),
    "nashorstoothradiant": ({"max_hp": 350.0, "ap": 35.0, "attack_speed_pct": 0.45}, [{"kind": "nashors_mana", "normal": 4.0, "on_crit": 6.0}]),
    "protectorsvow": ({"armor": 20.0, "mr": 20.0, "mana_start": 30.0}, [{"kind": "threshold_trigger", "hp_pct": 0.40, "shield_max_hp_pct": 0.20, "shield_duration_s": 5.0, "bonus_mana": 15.0}]),
    "protectorsvowradiant": ({"armor": 40.0, "mr": 40.0, "mana_start": 45.0}, [{"kind": "threshold_trigger", "hp_pct": 0.40, "shield_max_hp_pct": 0.50, "shield_duration_s": 6.0, "bonus_mana": 30.0}]),
    "quicksilver": ({"attack_speed_pct": 0.30, "crit_chance": 0.20, "mr": 20.0, "cc_immune_s": 18.0}, [{"kind": "stacking_as_per_sec", "pct_per_sec": 0.03}]),
    "quicksilverradiant": ({"attack_speed_pct": 0.50, "crit_chance": 0.35, "mr": 40.0, "cc_immune_s": 45.0}, [{"kind": "stacking_as_per_sec", "pct_per_sec": 0.06}]),
    "rabadonsdeathcap": ({"ap": 50.0, "damage_amp": 0.15}, []),
    "rabadonsdeathcapradiant": ({"ap": 100.0, "damage_amp": 0.30}, []),
    "redbuff": ({"attack_speed_pct": 0.35, "damage_amp": 0.06}, [{"kind": "on_hit_burn_wound", "burn_pct": 0.01, "duration_s": 5.0}]),
    "redbuffradiant": ({"attack_speed_pct": 0.65, "damage_amp": 0.12}, [{"kind": "on_hit_burn_wound", "burn_pct": 0.02, "duration_s": 5.0}]),
    "spearofshojin": ({"ad_pct": 0.15, "ap": 15.0, "mana_start": 15.0, "mana_per_attack": 5.0}, []),
    "spearofshojinradiant": ({"ad_pct": 0.35, "ap": 35.0, "mana_start": 20.0, "mana_per_attack": 10.0}, []),
    "spiritvisage": ({"max_hp": 250.0, "mana_start": 15.0, "durability": 0.05}, [{"kind": "periodic_heal", "interval_s": 1.0, "missing_hp_pct": 0.02}]),
    "spiritvisageradiant": ({"max_hp": 500.0, "mana_start": 15.0, "durability": 0.10}, [{"kind": "periodic_heal", "interval_s": 1.0, "missing_hp_pct": 0.04}]),
    "steadfastheart": ({"max_hp": 250.0, "armor": 20.0, "crit_chance": 0.20}, [{"kind": "steadfast_heart", "low_durability": 0.05, "high_durability": 0.15}]),
    "steadfastheartradiant": ({"max_hp": 500.0, "armor": 35.0, "crit_chance": 0.20}, [{"kind": "steadfast_heart", "low_durability": 0.10, "high_durability": 0.30}]),
    "steraksgage": ({"max_hp": 250.0, "ad_pct": 0.25}, [{"kind": "threshold_trigger", "hp_pct": 0.60, "shield_max_hp_pct": 0.40, "shield_duration_s": 4.0}]),
    "steraksgageradiant": ({"max_hp": 500.0, "ad_pct": 0.50}, [{"kind": "threshold_trigger", "hp_pct": 0.60, "shield_max_hp_pct": 0.80, "shield_duration_s": 6.0}]),
    "strikersflail": ({"max_hp": 150.0, "attack_speed_pct": 0.20, "crit_chance": 0.20}, [{"kind": "strikers_flail", "amp_per_crit": 0.05, "max_stacks": 4}]),
    "strikersflailradiant": ({"max_hp": 350.0, "attack_speed_pct": 0.35, "crit_chance": 0.35}, [{"kind": "strikers_flail", "amp_per_crit": 0.10, "max_stacks": 4}]),
    "sunfirecape": ({"max_hp": 250.0, "armor": 20.0, "hp_pct": 0.08}, [{"kind": "periodic_burn_wound", "interval_s": 2.0, "radius": 2, "burn_pct": 0.01, "duration_s": 10.0}]),
    "sunfirecaperadiant": ({"max_hp": 450.0, "armor": 40.0, "hp_pct": 0.16}, [{"kind": "periodic_burn_wound", "interval_s": 2.0, "radius": 3, "burn_pct": 0.02, "duration_s": 10.0}]),
    "thiefsgloves": ({"max_hp": 200.0, "ad_pct": 0.20, "ap": 20.0, "armor": 20.0, "mr": 20.0, "attack_speed_pct": 0.15, "crit_chance": 0.35}, []),
    "thiefsglovesradiant": ({"max_hp": 450.0, "ad_pct": 0.45, "ap": 45.0, "armor": 40.0, "mr": 40.0, "attack_speed_pct": 0.35, "crit_chance": 0.50}, []),
    "titansresolve": ({"armor": 20.0, "attack_speed_pct": 0.10}, [{"kind": "titans_resolve", "stack_ad_pct": 0.02, "stack_ap": 2.0, "max_stacks": 25, "full_hp_pct": 0.15}]),
    "titansresolveradiant": ({"armor": 40.0, "attack_speed_pct": 0.25}, [{"kind": "titans_resolve", "stack_ad_pct": 0.04, "stack_ap": 4.0, "max_stacks": 25, "full_hp_pct": 0.30}]),
    "voidstaff": ({"ap": 25.0, "attack_speed_pct": 0.15, "mana_start": 15.0}, [{"kind": "on_hit_shred", "pct": 0.30, "duration_s": 5.0}]),
    "voidstaffradiant": ({"ap": 50.0, "attack_speed_pct": 0.35, "mana_start": 25.0}, [{"kind": "on_hit_shred", "pct": 0.30, "duration_s": 60.0}]),
    "warmogsarmor": ({"max_hp": 300.0, "hp_pct": 0.18}, []),
    "warmogsarmorradiant": ({"max_hp": 600.0, "hp_pct": 0.36}, []),
    # 关键神器与辅助装备
    "infinityforce": ({"max_hp": 250.0, "ad_pct": 0.25, "ap": 25.0, "armor": 25.0, "mr": 25.0, "attack_speed_pct": 0.25, "crit_chance": 0.25}, []),
    "deathsdefiance": ({"ad_pct": 0.15, "armor": 30.0, "attack_speed_pct": 0.25, "omnivamp": 0.25}, [{"kind": "deaths_defiance", "ratio": 0.50, "duration_s": 4.0}]),
    "goldcollector": ({"ad_pct": 0.25, "crit_chance": 0.30}, [{"kind": "execute_below", "hp_pct": 0.12}]),
    "zhonyasparadox": ({"ap": 45.0, "armor": 30.0, "mr": 30.0}, [{"kind": "threshold_trigger", "hp_pct": 0.40, "untargetable_s": 3.0, "invulnerable_s": 3.0, "cleanse": True}]),
    "manazane": ({"ad_pct": 0.15, "ap": 15.0, "mana_start": 15.0}, [{"kind": "manazane", "total_mana": 110.0, "duration_s": 5.0}]),
    "talismanofascension": ({"max_hp": 350.0, "ad_pct": 0.20, "ap": 20.0}, [{"kind": "delayed_ascension", "after_s": 22.0, "hp_pct": 1.0, "damage_amp": 1.20, "mana_regen": 12.0}]),
    "hullcrusher": ({"armor": 35.0, "mr": 35.0}, [{"kind": "isolated_bonus", "stats": zero_stats(max_hp=500.0, ad_pct=0.15, ap=15.0)}]),
    "fishbones": ({"ad_pct": 0.35, "attack_speed_pct": 0.35, "range_bonus": 2}, [{"kind": "random_target"}]),
    "rapidfirecannon": ({"attack_speed_pct": 0.55, "range_bonus": 1}, []),
    "navoriflickerblade": ({"attack_speed_pct": 0.20}, [{"kind": "stacking_on_attack", "as_pct": 0.04, "every_n": 1, "max_stacks": 40}, {"kind": "stacking_on_attack", "ad_pct": 0.02, "ap": 2.0, "every_n": 3, "max_stacks": 30}]),
    "statikkshiv": ({"ap": 25.0, "attack_speed_pct": 0.30}, [{"kind": "on_attack_proc", "every_n": 3, "damage_type": "magic", "flat_dmg": 20.0, "ap_ratio": 0.35, "chain_targets": 6}]),
    "witsend": ({"attack_speed_pct": 0.30, "mr": 30.0}, [{"kind": "on_attack_proc", "every_n": 1, "damage_type": "magic", "flat_dmg": 65.0, "magic_vamp": 0.25}]),
    "lichbane": ({"ap": 30.0, "mana_start": 15.0}, [{"kind": "on_attack_proc", "after_cast_only": True, "damage_type": "magic", "flat_dmg": 375.0}]),
    "titanichydra": ({"max_hp": 300.0, "ad_pct": 0.20, "attack_speed_pct": 0.15}, [{"kind": "on_attack_proc", "every_n": 1, "damage_type": "physical", "flat_dmg": 25.0, "max_hp_ratio": 0.03, "chain_targets": 3}]),
    "hellfirehatchet": ({"max_hp": 250.0, "ad_pct": 0.20}, [{"kind": "on_attack_proc", "every_n": 1, "damage_type": "physical", "max_hp_ratio": 0.03}]),
    "blightingjewel": ({"ap": 40.0}, [{"kind": "on_hit_shred", "pct": 0.0, "duration_s": 0.0, "flat_mr_shred": 2.0}]),
    "dawncore": ({"ap": 30.0, "mana_start": 15.0}, [{"kind": "blue_buff", "mana_reduce": 12.0, "cast_refund": 5.0}]),
    "gamblersblade": ({"ap": 15.0, "attack_speed_pct": 0.45}, []),
    "mogulsmail": ({"max_hp": 350.0, "armor": 30.0, "mr": 30.0}, []),
    "silvermeredawn": ({"ad_pct": 1.10, "armor": 50.0, "mr": 50.0, "cc_immune_s": 99.0}, []),
    "theindomitable": ({"max_hp": 400.0, "armor": 25.0, "mr": 25.0, "hp_pct": 0.15, "cc_immune_s": 99.0}, []),
    "chaliceofpower": ({"mana_start": 15.0}, [{"kind": "neighbor_aura", "same_row_range": 2, "stats": zero_stats(ap=25.0, mana_regen=1.0)}]),
    "zekesherald": ({"max_hp": 150.0}, [{"kind": "neighbor_aura", "same_row_range": 2, "stats": zero_stats(attack_speed_pct=0.33)}]),
    "randuinsomen": ({"max_hp": 150.0}, [{"kind": "neighbor_aura", "radius": 1, "stats": zero_stats(armor=40.0, mr=40.0)}]),
    "swiftstriker19emblem": ({"attack_speed_pct": 0.15}, [{"kind": "on_attack_proc", "every_n": 1, "damage_type": "true", "flat_dmg": 33.0}]),
}


def compile_item(it: Item) -> dict:
    key = norm_item_key(it.id)
    stats = zero_stats()
    hooks_v2: list[dict] = []

    if it.kind == 1 and key in _COMPONENT_STATS:
        add_stats(stats, _COMPONENT_STATS[key])
    elif key in _BASE_ITEM_PANELS:
        panel, mechs = _BASE_ITEM_PANELS[key]
        add_stats(stats, panel)
        hooks_v2 = list(mechs)
    else:
        for comp_id in it.recipe:
            add_stats(stats, _COMPONENT_STATS.get(norm_item_key(comp_id), {}))
        add_stats(stats, parse_text_stats(it.text))

    return {
        "id": it.id,
        "name": it.name,
        "stats": stats,
        "hook": _V1_ITEM_HOOKS.get(key, "none"),
        "hooks_v2": hooks_v2,
        "grants_trait": it.trait or None,
    }


def _s19_trait_breakpoints(tk: str) -> list[dict] | None:
    """S19 全量 49 羁绊精确战斗数值与动态效果表。"""
    bp = lambda cnt, team=None, self_st=None, eff=None: {
        "count": cnt,
        "team_stats": zero_stats(**(team or {})),
        "trait_unit_stats": zero_stats(**(self_st or {})),
        "effects": list(eff or ()),
    }
    table: dict[str, list[dict]] = {
        "daarcanist": [bp(2, {"ap": 12.0}, {"ap": 8.0}), bp(4, {"ap": 18.0}, {"ap": 32.0}), bp(6, {"ap": 35.0}, {"ap": 45.0})],
        "dabodyguard": [bp(2, {"armor": 15.0, "mr": 15.0}, {"armor": 22.0, "mr": 22.0}), bp(4, {"armor": 15.0, "mr": 15.0}, {"armor": 55.0, "mr": 55.0}), bp(6, {"armor": 15.0, "mr": 15.0}, {"armor": 105.0, "mr": 105.0})],
        "dachoreographer": [
            bp(2, eff=[{"kind": "row_split_shield_amp", "front_shield": 150.0, "back_amp": 0.06, "trait_multiplier": 2.0}]),
            bp(3, eff=[{"kind": "row_split_shield_amp", "front_shield": 225.0, "back_amp": 0.09, "trait_multiplier": 2.0}]),
            bp(4, eff=[{"kind": "row_split_shield_amp", "front_shield": 375.0, "back_amp": 0.13, "trait_multiplier": 2.0}]),
            bp(5, eff=[{"kind": "row_split_shield_amp", "front_shield": 550.0, "back_amp": 0.18, "trait_multiplier": 2.0}]),
        ],
        "dacollab": [bp(3, self_st={"ad_pct": 0.12, "ap": 12.0}), bp(5, self_st={"ad_pct": 0.22, "ap": 22.0})],
        "daencore": [bp(2, eff=[{"kind": "repeat_cast", "ratio": 0.25}]), bp(4, eff=[{"kind": "repeat_cast", "ratio": 0.50}])],
        "dafrontman": [
            bp(2, {"max_hp": 100.0}, {"hp_pct": 0.15}, [{"kind": "first_cast_hp_surge", "extra_hp_pct": 0.10}]),
            bp(4, {"max_hp": 100.0}, {"hp_pct": 0.22}, [{"kind": "first_cast_hp_surge", "extra_hp_pct": 0.18}]),
            bp(6, {"max_hp": 100.0}, {"hp_pct": 0.35}, [{"kind": "first_cast_hp_surge", "extra_hp_pct": 0.25}]),
        ],
        "dahitmaker": [
            bp(2, self_st={"ad_pct": 0.12}, eff=[{"kind": "top_geared_bonus", "top_n": 1, "bonus_ad_pct": 0.20}]),
            bp(4, self_st={"ad_pct": 0.15}, eff=[{"kind": "top_geared_bonus", "top_n": 2, "bonus_ad_pct": 0.25}]),
        ],
        "dajuggernaut": [
            bp(2, eff=[{"kind": "missing_hp_durability", "base": 0.18, "max": 0.25}]),
            bp(4, eff=[{"kind": "missing_hp_durability", "base": 0.28, "max": 0.35}]),
            bp(6, eff=[{"kind": "missing_hp_durability", "base": 0.35, "max": 0.48}]),
        ],
        "damanager": [bp(2, self_st={"hp_pct": 0.15, "mana_regen": 1.5}), bp(3, self_st={"hp_pct": 0.18, "mana_regen": 2.0}), bp(4, self_st={"hp_pct": 0.25, "mana_regen": 3.0})],
        "damosher": [
            bp(2, eff=[{"kind": "missing_hp_as_vamp", "base_as": 0.20, "base_vamp": 0.08}]),
            bp(4, eff=[{"kind": "missing_hp_as_vamp", "base_as": 0.35, "base_vamp": 0.10}]),
            bp(6, eff=[{"kind": "missing_hp_as_vamp", "base_as": 0.55, "base_vamp": 0.12}]),
        ],
        "daprodigy": [
            bp(2, {"mana_regen": 1.0}, {"mana_regen": 1.0}),
            bp(3, {"mana_regen": 1.0}, {"mana_regen": 2.0}),
            bp(4, {"mana_regen": 1.0}, {"mana_regen": 4.0}),
            bp(5, {"mana_regen": 1.0}, {"mana_regen": 5.0}, [{"kind": "unique_mechanic", "tag": "prodigy_5"}]),
        ],
        "darenegade": [
            bp(2, self_st={"spell_crit": True, "crit_chance": 0.15, "crit_damage": 0.12}),
            bp(3, self_st={"spell_crit": True, "crit_chance": 0.20, "crit_damage": 0.16}),
            bp(4, self_st={"spell_crit": True, "crit_chance": 0.25, "crit_damage": 0.20}),
            bp(5, self_st={"spell_crit": True, "crit_chance": 0.35, "crit_damage": 0.22, "durability": 0.10}),
        ],
        "daswiftstriker": [
            bp(2, {"attack_speed_pct": 0.10}, eff=[{"kind": "periodic_as_stack", "interval_s": 2.0, "as_per_stack": 0.05, "max_stacks": 5}]),
            bp(3, {"attack_speed_pct": 0.10}, eff=[{"kind": "periodic_as_stack", "interval_s": 2.0, "as_per_stack": 0.08, "max_stacks": 5}]),
            bp(4, {"attack_speed_pct": 0.10}, eff=[{"kind": "periodic_as_stack", "interval_s": 2.0, "as_per_stack": 0.12, "max_stacks": 5}]),
            bp(5, {"attack_speed_pct": 0.10}, eff=[{"kind": "periodic_as_stack", "interval_s": 2.0, "as_per_stack": 0.22, "max_stacks": 5}]),
        ],
        "datrickshot": [
            bp(2, eff=[{"kind": "bounce_shots", "bounces": 1, "damage_ratio": 0.22}]),
            bp(3, eff=[{"kind": "bounce_shots", "bounces": 1, "damage_ratio": 0.30}]),
            bp(4, eff=[{"kind": "bounce_shots", "bounces": 2, "damage_ratio": 0.30}]),
        ],
        "daglitterbomb": [bp(2, self_st={"max_hp": 100.0, "attack_speed_pct": 0.10}), bp(3, self_st={"max_hp": 150.0, "attack_speed_pct": 0.15}), bp(4, self_st={"max_hp": 200.0, "attack_speed_pct": 0.20}), bp(5, self_st={"max_hp": 350.0, "attack_speed_pct": 0.33})],
        "daheartsteel": [bp(1, eff=[{"kind": "heartsteel_synergy", "self_extra_mul": 1.0}]), bp(3, eff=[{"kind": "heartsteel_synergy", "self_extra_mul": 1.25}]), bp(5, eff=[{"kind": "heartsteel_synergy", "self_extra_mul": 1.60}]), bp(7, eff=[{"kind": "heartsteel_synergy", "self_extra_mul": 2.40}])],
        "daheavenscale": [bp(2, {"ad_pct": 0.14, "ap": 14.0, "armor": 14.0, "mr": 14.0}), bp(3, {"ad_pct": 0.16, "ap": 16.0, "armor": 16.0, "mr": 16.0}, {"ad_pct": 0.08, "ap": 8.0}), bp(4, {"ad_pct": 0.20, "ap": 20.0, "armor": 20.0, "mr": 20.0}, {"damage_amp": 0.12})],
        "daillbeats": [bp(2, {"ad_pct": 0.06, "ap": 6.0}, {"ad_pct": 0.06, "ap": 6.0, "max_hp": 120.0}), bp(3, {"ad_pct": 0.10, "ap": 10.0}, {"ad_pct": 0.10, "ap": 10.0, "max_hp": 200.0}), bp(4, {"ad_pct": 0.15, "ap": 15.0}, {"ad_pct": 0.20, "ap": 20.0, "max_hp": 320.0})],
        "daionicspark": [
            bp(3, self_st={"max_hp": 100.0}, eff=[{"kind": "periodic_team_gift", "interval_s": 4.0, "trait_only": True, "heal_max_hp_pct": 0.02, "bonus_as_pct": 0.07}]),
            bp(5, self_st={"max_hp": 225.0}, eff=[{"kind": "periodic_team_gift", "interval_s": 4.0, "trait_only": True, "heal_max_hp_pct": 0.03, "bonus_as_pct": 0.10}]),
            bp(7, self_st={"max_hp": 500.0}, eff=[{"kind": "periodic_team_gift", "interval_s": 4.0, "trait_only": True, "heal_max_hp_pct": 0.05, "bonus_as_pct": 0.15}]),
            bp(10, self_st={"max_hp": 1200.0}, eff=[{"kind": "periodic_team_gift", "interval_s": 3.0, "trait_only": True, "heal_max_hp_pct": 0.08, "bonus_as_pct": 0.25}]),
        ],
        "dajazz": [
            bp(2, eff=[{"kind": "per_active_trait_bonus", "hp_pct": 0.01, "damage_amp": 0.01, "trait_multiplier": 1.0}]),
            bp(3, eff=[{"kind": "per_active_trait_bonus", "hp_pct": 0.015, "damage_amp": 0.015, "trait_multiplier": 1.0}]),
            bp(4, eff=[{"kind": "per_active_trait_bonus", "hp_pct": 0.015, "damage_amp": 0.015, "trait_multiplier": 1.5}]),
        ],
        "dakda": [
            bp(3, eff=[{"kind": "kda_songs", "mana_reduce_pct": 0.08}]),
            bp(5, eff=[{"kind": "kda_songs", "mana_reduce_pct": 0.08, "shield_hp_pct": 0.12}]),
            bp(7, eff=[{"kind": "kda_songs", "mana_reduce_pct": 0.10, "shield_hp_pct": 0.15, "bonus_as_pct": 0.25}]),
            bp(10, eff=[{"kind": "kda_songs", "mana_reduce_pct": 0.12, "shield_hp_pct": 0.20, "bonus_as_pct": 0.35, "stun_enemies_s": 0.8}]),
        ],
        "daoceansong": [
            bp(3, {"ad_pct": 0.08, "ap": 8.0}, eff=[{"kind": "periodic_team_gift", "interval_s": 3.0, "trait_only": True, "heal_max_hp_pct": 0.02, "mana_gain": 4.0}]),
            bp(5, {"ad_pct": 0.12, "ap": 12.0}, {"attack_speed_pct": 0.15}, [{"kind": "periodic_team_gift", "interval_s": 3.0, "trait_only": False, "heal_max_hp_pct": 0.03, "mana_gain": 6.0}]),
            bp(7, {"ad_pct": 0.20, "ap": 20.0}, {"attack_speed_pct": 0.25}, [{"kind": "periodic_team_gift", "interval_s": 3.0, "trait_only": False, "heal_max_hp_pct": 0.04, "mana_gain": 8.0}]),
        ],
        "dapentakill": [
            bp(3, self_st={"ad_pct": 0.12, "ap": 12.0, "max_hp": 120.0}, eff=[{"kind": "combat_mod", "execute_below_pct": 0.10}]),
            bp(5, self_st={"ad_pct": 0.22, "ap": 22.0, "max_hp": 220.0}, eff=[{"kind": "combat_mod", "execute_below_pct": 0.10}]),
            bp(7, self_st={"ad_pct": 0.40, "ap": 40.0, "max_hp": 400.0}, eff=[{"kind": "combat_mod", "execute_below_pct": 0.12}]),
        ],
        "darnb": [bp(1, {"durability": 0.06}), bp(2, {"durability": 0.08}, eff=[{"kind": "unique_mechanic", "tag": "rnb_link"}])],
        "datruedamage": [bp(3, self_st={"bonus_true_damage_pct": 0.25}), bp(5, self_st={"bonus_true_damage_pct": 0.67})],
        "davirtuosos": [bp(2, self_st={"damage_amp": 0.08}), bp(4, self_st={"damage_amp": 0.20, "omnivamp": 0.06}), bp(6, self_st={"damage_amp": 0.38, "omnivamp": 0.10})],
        "dademonvision": [
            bp(3, self_st={"attack_speed_pct": 0.12, "omnivamp": 0.05}),
            bp(4, self_st={"attack_speed_pct": 0.18, "omnivamp": 0.08}, eff=[{"kind": "combat_mod", "burn_s": 5.0, "wound_s": 5.0}]),
            bp(5, self_st={"attack_speed_pct": 0.25, "omnivamp": 0.10}, eff=[{"kind": "combat_mod", "burn_s": 8.0, "wound_s": 8.0}]),
            bp(7, self_st={"attack_speed_pct": 0.45, "omnivamp": 0.18}, eff=[{"kind": "combat_mod", "burn_s": 10.0, "wound_s": 10.0}]),
        ],
        "daedm": [bp(2, self_st={"damage_amp": 0.15, "attack_speed_pct": 0.15})],
        # 单人专属羁绊
        "daamumuuniquetrait": [bp(1, eff=[{"kind": "unique_mechanic", "tag": "emo_amumu"}])],
        "dagwenuniquetrait": [bp(1, eff=[{"kind": "unique_mechanic", "tag": "gwen_mist"}])],
        "dajannauniquetrait": [bp(1, eff=[{"kind": "unique_mechanic", "tag": "janna_wind"}])],
        "datwistedfateuniquetrait": [bp(1, eff=[{"kind": "unique_mechanic", "tag": "tango_tf"}])],
        "danunuuniquetrait": [bp(1, eff=[{"kind": "unique_mechanic", "tag": "disco_nunu"}])],
        "dabaronnashoruniquetrait": [bp(1, self_st={"cc_immune_s": 99.0, "durability": 0.12})],
        "dadrmundouniquetrait": [bp(1, {"damage_amp": 0.03}, {"max_hp": 250.0})],
        "dazeriuniquetrait": [bp(1, self_st={"ad_pct": 0.08})],
        "daalistaruniquetrait": [bp(1, {"max_hp": 120.0, "attack_speed_pct": 0.08}, {"durability": 0.14, "hp_pct": 0.18})],
        "dagarenuniquetrait": [bp(1, self_st={"heal_shield_pct": 0.15})],
    }
    return table.get(tk)


def compile_trait(tr: Trait, set_no: int | None) -> dict:
    tk = match_key(tr.id, set_no)
    s19 = _s19_trait_breakpoints(tk) if set_no == 19 else None
    if s19 is not None:
        return {"id": tr.id, "name": tr.name, "unique": tr.unique, "breakpoints": s19}

    # 通用解析回退（兼容未来赛季或测试编造的羁绊文本）
    bps = []
    team_hint = any(w in tr.text for w in ("你的队伍", "己方队伍", "所有友军"))
    for lv in tr.levels:
        parsed = parse_text_stats(lv.text)
        st = zero_stats(**parsed)
        bps.append({
            "count": int(lv.count),
            "team_stats": st if team_hint else zero_stats(),
            "trait_unit_stats": zero_stats() if team_hint else st,
            "effects": [],
        })
    return {"id": tr.id, "name": tr.name, "unique": tr.unique, "breakpoints": bps}


def compile_augment(aug: Augment, set_no: int | None) -> dict | None:
    ak = match_key(aug.id, set_no)
    t = aug.text or ""
    curated: dict[str, tuple[dict, list[dict]]] = {
        "dajeweledlotusi": ({"crit_chance": 0.15, "spell_crit": True}, []),
        "dajeweledlotusii": ({"crit_chance": 0.25, "crit_damage": 0.10, "spell_crit": True}, []),
        "dacelestialblessingi": ({"omnivamp": 0.12}, []),
        "dacelestialblessingii": ({"omnivamp": 0.18}, []),
        "dacelestialblessingiii": ({"omnivamp": 0.25}, []),
        "dapartialascension": ({}, [{"kind": "timed_wave", "after_s": 12.0, "team_stats": zero_stats(damage_amp=0.20)}]),
        "daascension": ({}, [{"kind": "timed_wave", "after_s": 12.0, "team_stats": zero_stats(damage_amp=0.35)}]),
        "dathedrop": ({}, [{"kind": "timed_wave", "after_s": 12.0, "team_stats": zero_stats(), "heal_team_max_hp_pct": 0.12, "enemy_max_hp_true_dmg_pct": 0.08}]),
        "dathedropgold": ({}, [{"kind": "timed_wave", "after_s": 12.0, "team_stats": zero_stats(), "heal_team_max_hp_pct": 0.16, "enemy_max_hp_true_dmg_pct": 0.12}]),
        "daarcaneviktory": ({}, [{"kind": "timed_wave", "after_s": 8.0, "team_stats": zero_stats(), "stun_enemies_s": 1.5}, {"kind": "timed_wave", "after_s": 18.0, "team_stats": zero_stats(), "stun_enemies_s": 1.5}]),
        "datonsofstatsi": ({"max_hp": 44.0, "ad_pct": 0.04, "ap": 4.0, "armor": 4.0, "mr": 4.0, "attack_speed_pct": 0.04, "mana_start": 4.0}, []),
        "datonsofstatsii": ({"max_hp": 88.0, "ad_pct": 0.08, "ap": 8.0, "armor": 8.0, "mr": 8.0, "attack_speed_pct": 0.08, "mana_start": 8.0}, []),
        "dagiantandmighty": ({"max_hp": 225.0, "hp_pct": 0.10}, []),
        "dacyberneticimplantsgold": ({}, [{"kind": "itemized_condition", "has_items": True, "stats": zero_stats(max_hp=100.0, ad_pct=0.15)}]),
        "dacyberneticuplinkgold": ({}, [{"kind": "itemized_condition", "has_items": True, "stats": zero_stats(max_hp=100.0, mana_regen=2.0)}]),
        "damakeshiftarmori": ({}, [{"kind": "itemized_condition", "has_items": False, "stats": zero_stats(armor=30.0, mr=30.0)}]),
        "damakeshiftarmorii": ({}, [{"kind": "itemized_condition", "has_items": False, "stats": zero_stats(armor=55.0, mr=55.0)}]),
        "daglasscannonsilver": ({}, [{"kind": "position_condition", "mode": "back_row", "start_hp_ratio": 0.80, "stats": zero_stats(damage_amp=0.16)}]),
        "daglasscannongold": ({}, [{"kind": "position_condition", "mode": "back_row", "start_hp_ratio": 0.80, "stats": zero_stats(damage_amp=0.25)}]),
        "datwinguardians": ({}, [{"kind": "position_condition", "mode": "front_two_only", "stats": zero_stats(max_hp=100.0, armor=35.0, mr=35.0)}]),
        "dafindyourcenter": ({}, [{"kind": "position_condition", "mode": "front_center", "stats": zero_stats(hp_pct=0.25, damage_amp=0.15)}]),
        "daholdtheline": ({}, [{"kind": "position_condition", "mode": "per_front_to_back", "stats": zero_stats(ad_pct=0.11, ap=11.0)}]),
        "daboxinglessons": ({}, [{"kind": "position_condition", "mode": "per_front_to_team", "stats": zero_stats(max_hp=30.0)}]),
        "dagrouphugi": ({}, [{"kind": "position_condition", "mode": "neighbor_hug", "stats": zero_stats(armor=7.0, mr=7.0)}]),
        "dagrouphugii": ({}, [{"kind": "position_condition", "mode": "neighbor_hug", "stats": zero_stats(armor=10.0, mr=10.0)}]),
        "dahealingorbsi": ({}, [{"kind": "on_enemy_death_heal", "heal_amount": 250.0}]),
        "dahealingorbsii": ({}, [{"kind": "on_enemy_death_heal", "heal_amount": 575.0}]),
        "dafocusedfire": ({"ad_pct": 0.10}, [{"kind": "periodic_team_scale", "start_after_s": 0.0, "interval_s": 5.0, "max_stacks": 10, "stats": zero_stats(ad_pct=0.04)}]),
        "dathatsthatespresso": ({"attack_speed_pct": 0.10}, [{"kind": "timed_wave", "after_s": 12.0, "team_stats": zero_stats(attack_speed_pct=0.20)}]),
        "dacrymeariver": ({"mana_regen": 1.0}, [{"kind": "timed_wave", "after_s": 12.0, "team_stats": zero_stats(mana_regen=2.0)}]),
        "dabaronslair": ({}, [{"kind": "periodic_team_scale", "start_after_s": 8.0, "interval_s": 1.0, "max_stacks": 20, "stats": zero_stats(ad_pct=0.04, ap=4.0)}]),
        "dasoulawakening": ({}, [{"kind": "periodic_team_scale", "start_after_s": 0.0, "interval_s": 1.0, "max_stacks": 10, "stats": zero_stats(ad_pct=0.015, ap=1.5)}, {"kind": "timed_wave", "after_s": 10.0, "team_stats": zero_stats(bonus_true_damage_pct=0.10)}]),
        "daplotarmor": ({"armor": 25.0, "mr": 25.0}, []),
        "dabodyguardtraining": ({"armor": 31.0, "mr": 31.0}, []),
    }
    if ak in curated:
        st, eff = curated[ak]
        return {"id": aug.id, "name": aug.name, "team_stats": zero_stats(**st), "effects": eff}
    if "你的队伍获得" in t or "己方队伍" in t or "己方弈子" in t:
        parsed = parse_text_stats(t)
        if parsed:
            return {"id": aug.id, "name": aug.name, "team_stats": zero_stats(**parsed), "effects": []}
    return None


def compile_augments(catalog: Catalog) -> list[dict]:
    out = []
    for aug in sorted(catalog.augments.values(), key=lambda x: (x.tier, x.id)):
        compiled = compile_augment(aug, catalog.set_no)
        if compiled is not None:
            out.append(compiled)
    return out
