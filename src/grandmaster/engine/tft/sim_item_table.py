"""云顶成装、光明装、神器与辅助装备的基础面板及 v2 机制静态配置表。"""

from __future__ import annotations

from grandmaster.engine.tft.sim_stats import zero_stats

V1_ITEM_HOOKS: dict[str, str] = {
    "guinsoosrageblade": "guinsoos_rageblade",
    "jeweledgauntlet": "jeweled_gauntlet",
    "spearofshojin": "spear_of_shojin",
    "bluebuff": "blue_buff",
    "warmogsarmor": "warmogs_armor",
    "gargoylestoneplate": "gargoyle_stoneplate",
    "infinityedge": "infinity_edge",
}

# 成装与对应光明版的基础面板补齐（光明装在 equip.js 里没有 recipe，需补齐散件与高阶面板）
BASE_ITEM_PANELS: dict[str, tuple[dict[str, object], list[dict]]] = {
    "adaptivehelm": (
        {"mr": 20.0, "mana_regen": 1.0, "mana_gain_mul": 0.15},
        [{"kind": "adaptive_helm", "tank_resist": 35.0, "carry_ad_pct": 0.10, "carry_ap": 10.0}],
    ),
    "adaptivehelmradiant": (
        {"mr": 30.0, "mana_regen": 2.0, "mana_gain_mul": 0.30},
        [{"kind": "adaptive_helm", "tank_resist": 85.0, "carry_ad_pct": 0.35, "carry_ap": 35.0}],
    ),
    "archangelsstaff": (
        {"ap": 20.0, "mana_start": 15.0},
        [{"kind": "periodic_ap", "interval_s": 5.0, "ap": 20.0}],
    ),
    "archangelsstaffradiant": (
        {"ap": 35.0, "mana_start": 15.0},
        [{"kind": "periodic_ap", "interval_s": 5.0, "ap": 40.0}],
    ),
    "bloodthirster": (
        {"ad_pct": 0.15, "ap": 15.0, "mr": 20.0, "omnivamp": 0.20},
        [{"kind": "threshold_trigger", "hp_pct": 0.50, "shield_max_hp_pct": 0.25,
          "shield_duration_s": 5.0, "bonus_omnivamp": 0.15}],
    ),
    "bloodthirsterradiant": (
        {"ad_pct": 0.35, "ap": 35.0, "mr": 30.0, "omnivamp": 0.30},
        [{"kind": "threshold_trigger", "hp_pct": 0.50, "shield_max_hp_pct": 0.50,
          "shield_duration_s": 5.0, "bonus_omnivamp": 0.30}],
    ),
    "bluebuff": (
        {"ad_pct": 0.15, "ap": 15.0, "mana_start": 20.0, "damage_amp": 0.05},
        [{"kind": "blue_buff", "mana_reduce": 10.0, "cast_refund": 10.0}],
    ),
    "bluebuffradiant": (
        {"ad_pct": 0.35, "ap": 35.0, "mana_start": 30.0, "damage_amp": 0.12},
        [{"kind": "blue_buff", "mana_reduce": 10.0, "cast_refund": 20.0}],
    ),
    "bramblevest": (
        {"armor": 55.0, "hp_pct": 0.06},
        [{"kind": "bramble_thorns", "attack_dr": 0.05, "aoe_magic_dmg": 100.0, "cooldown_s": 2.0}],
    ),
    "bramblevestradiant": (
        {"armor": 100.0, "hp_pct": 0.12},
        [{"kind": "bramble_thorns", "attack_dr": 0.10, "aoe_magic_dmg": 200.0, "cooldown_s": 2.0}],
    ),
    "crownguard": (
        {"ap": 20.0, "armor": 20.0, "max_hp": 100.0, "heal_shield_pct": 0.25},
        [{"kind": "start_shield", "shield_max_hp_pct": 0.20, "duration_s": 8.0}],
    ),
    "crownguardradiant": (
        {"ap": 40.0, "armor": 40.0, "max_hp": 250.0, "heal_shield_pct": 0.50},
        [{"kind": "start_shield", "shield_max_hp_pct": 0.30, "duration_s": 8.0}],
    ),
    "deathblade": ({"ad_pct": 0.55, "damage_amp": 0.10}, []),
    "deathbladeradiant": ({"ad_pct": 1.05, "damage_amp": 0.20}, []),
    "dragonsclaw": (
        {"mr": 65.0, "hp_pct": 0.09},
        [{"kind": "periodic_heal", "interval_s": 2.0, "max_hp_pct": 0.025}],
    ),
    "dragonsclawradiant": (
        {"mr": 115.0, "hp_pct": 0.28},
        [{"kind": "periodic_heal", "interval_s": 2.0, "max_hp_pct": 0.05}],
    ),
    "edgeofnight": (
        {"ad_pct": 0.15, "armor": 20.0, "attack_speed_pct": 0.15},
        [{"kind": "threshold_trigger", "hp_pct": 0.40, "heal_missing_pct": 0.15,
          "untargetable_s": 1.0, "cleanse": True}],
    ),
    "edgeofnightradiant": (
        {"ad_pct": 0.35, "armor": 35.0, "attack_speed_pct": 0.30},
        [{"kind": "threshold_trigger", "hp_pct": 0.40, "heal_missing_pct": 1.0,
          "untargetable_s": 1.2, "cleanse": True}],
    ),
    "evenshroud": (
        {"max_hp": 150.0, "mr": 20.0},
        [{"kind": "aura_sunder", "radius": 2, "pct": 0.30, "bonus_resist": 15.0, "resist_duration_s": 15.0}],
    ),
    "evenshroudradiant": (
        {"max_hp": 400.0, "mr": 35.0},
        [{"kind": "aura_sunder", "radius": 3, "pct": 0.30, "bonus_resist": 50.0, "resist_duration_s": 20.0}],
    ),
    "gargoylestoneplate": (
        {"max_hp": 100.0, "armor": 30.0, "mr": 30.0},
        [{"kind": "stoneplate", "resist_per_enemy": 10.0}],
    ),
    "gargoylestoneplateradiant": (
        {"max_hp": 250.0, "armor": 50.0, "mr": 50.0},
        [{"kind": "stoneplate", "resist_per_enemy": 20.0}],
    ),
    "giantslayer": (
        {"ad_pct": 0.20, "ap": 20.0, "attack_speed_pct": 0.20, "damage_amp": 0.05},
        [{"kind": "giant_slayer", "bonus_amp": 0.15}],
    ),
    "giantslayerradiant": (
        {"ad_pct": 0.45, "ap": 45.0, "attack_speed_pct": 0.35, "damage_amp": 0.12},
        [{"kind": "giant_slayer", "bonus_amp": 0.30}],
    ),
    "guinsoosrageblade": (
        {"ap": 10.0, "attack_speed_pct": 0.15},
        [{"kind": "stacking_as_per_sec", "pct_per_sec": 0.07}],
    ),
    "guinsoosragebladeradiant": (
        {"ap": 25.0, "attack_speed_pct": 0.25},
        [{"kind": "stacking_as_per_sec", "pct_per_sec": 0.16}],
    ),
    "handofjustice": (
        {"crit_chance": 0.20, "mana_start": 15.0},
        [{"kind": "hand_of_justice", "base_ad_pct": 0.18, "base_ap": 18.0, "base_omnivamp": 0.12}],
    ),
    "handofjusticeradiant": (
        {"crit_chance": 0.35, "mana_start": 15.0},
        [{"kind": "hand_of_justice", "base_ad_pct": 0.35, "base_ap": 35.0, "base_omnivamp": 0.25}],
    ),
    "hextechgunblade": (
        {"ad_pct": 0.20, "ap": 20.0, "omnivamp": 0.15},
        [{"kind": "hextech_gunblade", "ally_heal_ratio": 0.20}],
    ),
    "hextechgunbladeradiant": (
        {"ad_pct": 0.40, "ap": 40.0, "omnivamp": 0.25},
        [{"kind": "hextech_gunblade", "ally_heal_ratio": 0.40}],
    ),
    "infinityedge": ({"ad_pct": 0.35, "crit_chance": 0.35, "spell_crit": True}, []),
    "infinityedgeradiant": ({"ad_pct": 0.65, "crit_chance": 0.55, "spell_crit": True}, []),
    "ionicspark": (
        {"max_hp": 150.0, "ap": 15.0, "mr": 25.0},
        [{"kind": "aura_shred_zap", "radius": 2, "pct": 0.30, "mana_zap_ratio": 1.5}],
    ),
    "ionicsparkradiant": (
        {"max_hp": 350.0, "ap": 30.0, "mr": 50.0},
        [{"kind": "aura_shred_zap", "radius": 2, "pct": 0.30, "mana_zap_ratio": 3.0}],
    ),
    "jeweledgauntlet": ({"ap": 35.0, "crit_chance": 0.35, "spell_crit": True}, []),
    "jeweledgauntletradiant": ({"ap": 65.0, "crit_chance": 0.55, "spell_crit": True}, []),
    "krakensfury": (
        {"attack_speed_pct": 0.15, "mr": 20.0},
        [{"kind": "stacking_on_attack", "ad_pct": 0.035, "every_n": 1, "max_stacks": 15, "max_bonus_as": 0.15}],
    ),
    "krakensfuryradiant": (
        {"attack_speed_pct": 0.30, "mr": 35.0},
        [{"kind": "stacking_on_attack", "ad_pct": 0.07, "every_n": 1, "max_stacks": 15, "max_bonus_as": 0.30}],
    ),
    "lastwhisper": (
        {"ad_pct": 0.15, "attack_speed_pct": 0.20, "crit_chance": 0.20},
        [{"kind": "on_hit_sunder", "pct": 0.30, "duration_s": 3.0}],
    ),
    "lastwhisperradiant": (
        {"ad_pct": 0.40, "attack_speed_pct": 0.35, "crit_chance": 0.35},
        [{"kind": "on_hit_sunder", "pct": 0.30, "duration_s": 60.0}],
    ),
    "morellonomicon": (
        {"max_hp": 150.0, "ap": 25.0, "attack_speed_pct": 0.10},
        [{"kind": "on_hit_burn_wound", "burn_pct": 0.01, "duration_s": 10.0}],
    ),
    "morellonomiconradiant": (
        {"max_hp": 350.0, "ap": 50.0, "attack_speed_pct": 0.25},
        [{"kind": "on_hit_burn_wound", "burn_pct": 0.02, "duration_s": 10.0}],
    ),
    "nashorstooth": (
        {"max_hp": 150.0, "ap": 15.0, "attack_speed_pct": 0.25},
        [{"kind": "nashors_mana", "normal": 2.0, "on_crit": 4.0}],
    ),
    "nashorstoothradiant": (
        {"max_hp": 350.0, "ap": 35.0, "attack_speed_pct": 0.45},
        [{"kind": "nashors_mana", "normal": 4.0, "on_crit": 6.0}],
    ),
    "protectorsvow": (
        {"armor": 20.0, "mr": 20.0, "mana_start": 30.0},
        [{"kind": "threshold_trigger", "hp_pct": 0.40, "shield_max_hp_pct": 0.20,
          "shield_duration_s": 5.0, "bonus_mana": 15.0}],
    ),
    "protectorsvowradiant": (
        {"armor": 40.0, "mr": 40.0, "mana_start": 45.0},
        [{"kind": "threshold_trigger", "hp_pct": 0.40, "shield_max_hp_pct": 0.50,
          "shield_duration_s": 6.0, "bonus_mana": 30.0}],
    ),
    "quicksilver": (
        {"attack_speed_pct": 0.30, "crit_chance": 0.20, "mr": 20.0, "cc_immune_s": 18.0},
        [{"kind": "stacking_as_per_sec", "pct_per_sec": 0.03}],
    ),
    "quicksilverradiant": (
        {"attack_speed_pct": 0.50, "crit_chance": 0.35, "mr": 40.0, "cc_immune_s": 45.0},
        [{"kind": "stacking_as_per_sec", "pct_per_sec": 0.06}],
    ),
    "rabadonsdeathcap": ({"ap": 50.0, "damage_amp": 0.15}, []),
    "rabadonsdeathcapradiant": ({"ap": 100.0, "damage_amp": 0.30}, []),
    "redbuff": (
        {"attack_speed_pct": 0.35, "damage_amp": 0.06},
        [{"kind": "on_hit_burn_wound", "burn_pct": 0.01, "duration_s": 5.0}],
    ),
    "redbuffradiant": (
        {"attack_speed_pct": 0.65, "damage_amp": 0.12},
        [{"kind": "on_hit_burn_wound", "burn_pct": 0.02, "duration_s": 5.0}],
    ),
    "spearofshojin": ({"ad_pct": 0.15, "ap": 15.0, "mana_start": 15.0, "mana_per_attack": 5.0}, []),
    "spearofshojinradiant": ({"ad_pct": 0.35, "ap": 35.0, "mana_start": 20.0, "mana_per_attack": 10.0}, []),
    "spiritvisage": (
        {"max_hp": 250.0, "mana_start": 15.0, "durability": 0.05},
        [{"kind": "periodic_heal", "interval_s": 1.0, "missing_hp_pct": 0.02}],
    ),
    "spiritvisageradiant": (
        {"max_hp": 500.0, "mana_start": 15.0, "durability": 0.10},
        [{"kind": "periodic_heal", "interval_s": 1.0, "missing_hp_pct": 0.04}],
    ),
    "steadfastheart": (
        {"max_hp": 250.0, "armor": 20.0, "crit_chance": 0.20},
        [{"kind": "steadfast_heart", "low_durability": 0.05, "high_durability": 0.15}],
    ),
    "steadfastheartradiant": (
        {"max_hp": 500.0, "armor": 35.0, "crit_chance": 0.20},
        [{"kind": "steadfast_heart", "low_durability": 0.10, "high_durability": 0.30}],
    ),
    "steraksgage": (
        {"max_hp": 250.0, "ad_pct": 0.25},
        [{"kind": "threshold_trigger", "hp_pct": 0.60, "shield_max_hp_pct": 0.40, "shield_duration_s": 4.0}],
    ),
    "steraksgageradiant": (
        {"max_hp": 500.0, "ad_pct": 0.50},
        [{"kind": "threshold_trigger", "hp_pct": 0.60, "shield_max_hp_pct": 0.80, "shield_duration_s": 6.0}],
    ),
    "strikersflail": (
        {"max_hp": 150.0, "attack_speed_pct": 0.20, "crit_chance": 0.20},
        [{"kind": "strikers_flail", "amp_per_crit": 0.05, "max_stacks": 4}],
    ),
    "strikersflailradiant": (
        {"max_hp": 350.0, "attack_speed_pct": 0.35, "crit_chance": 0.35},
        [{"kind": "strikers_flail", "amp_per_crit": 0.10, "max_stacks": 4}],
    ),
    "sunfirecape": (
        {"max_hp": 250.0, "armor": 20.0, "hp_pct": 0.08},
        [{"kind": "periodic_burn_wound", "interval_s": 2.0, "radius": 2, "burn_pct": 0.01, "duration_s": 10.0}],
    ),
    "sunfirecaperadiant": (
        {"max_hp": 450.0, "armor": 40.0, "hp_pct": 0.16},
        [{"kind": "periodic_burn_wound", "interval_s": 2.0, "radius": 3, "burn_pct": 0.02, "duration_s": 10.0}],
    ),
    "thiefsgloves": (
        {"max_hp": 200.0, "ad_pct": 0.20, "ap": 20.0, "armor": 20.0, "mr": 20.0,
         "attack_speed_pct": 0.15, "crit_chance": 0.35},
        [],
    ),
    "thiefsglovesradiant": (
        {"max_hp": 450.0, "ad_pct": 0.45, "ap": 45.0, "armor": 40.0, "mr": 40.0,
         "attack_speed_pct": 0.35, "crit_chance": 0.50},
        [],
    ),
    "titansresolve": (
        {"armor": 20.0, "attack_speed_pct": 0.10},
        [{"kind": "titans_resolve", "stack_ad_pct": 0.02, "stack_ap": 2.0, "max_stacks": 25, "full_hp_pct": 0.15}],
    ),
    "titansresolveradiant": (
        {"armor": 40.0, "attack_speed_pct": 0.25},
        [{"kind": "titans_resolve", "stack_ad_pct": 0.04, "stack_ap": 4.0, "max_stacks": 25, "full_hp_pct": 0.30}],
    ),
    "voidstaff": (
        {"ap": 25.0, "attack_speed_pct": 0.15, "mana_start": 15.0},
        [{"kind": "on_hit_shred", "pct": 0.30, "duration_s": 5.0}],
    ),
    "voidstaffradiant": (
        {"ap": 50.0, "attack_speed_pct": 0.35, "mana_start": 25.0},
        [{"kind": "on_hit_shred", "pct": 0.30, "duration_s": 60.0}],
    ),
    "warmogsarmor": ({"max_hp": 300.0, "hp_pct": 0.18}, []),
    "warmogsarmorradiant": ({"max_hp": 600.0, "hp_pct": 0.36}, []),
    # 关键神器与辅助装备
    "infinityforce": (
        {"max_hp": 250.0, "ad_pct": 0.25, "ap": 25.0, "armor": 25.0, "mr": 25.0,
         "attack_speed_pct": 0.25, "crit_chance": 0.25},
        [],
    ),
    "deathsdefiance": (
        {"ad_pct": 0.15, "armor": 30.0, "attack_speed_pct": 0.25, "omnivamp": 0.25},
        [{"kind": "deaths_defiance", "ratio": 0.50, "duration_s": 4.0}],
    ),
    "goldcollector": (
        {"ad_pct": 0.25, "crit_chance": 0.30},
        [{"kind": "execute_below", "hp_pct": 0.12}],
    ),
    "zhonyasparadox": (
        {"ap": 45.0, "armor": 30.0, "mr": 30.0},
        [{"kind": "threshold_trigger", "hp_pct": 0.40, "untargetable_s": 3.0,
          "invulnerable_s": 3.0, "cleanse": True}],
    ),
    "manazane": (
        {"ad_pct": 0.15, "ap": 15.0, "mana_start": 15.0},
        [{"kind": "manazane", "total_mana": 110.0, "duration_s": 5.0}],
    ),
    "talismanofascension": (
        {"max_hp": 350.0, "ad_pct": 0.20, "ap": 20.0},
        [{"kind": "delayed_ascension", "after_s": 22.0, "hp_pct": 1.0,
          "damage_amp": 1.20, "mana_regen": 12.0}],
    ),
    "hullcrusher": (
        {"armor": 35.0, "mr": 35.0},
        [{"kind": "isolated_bonus", "stats": zero_stats(max_hp=500.0, ad_pct=0.15, ap=15.0)}],
    ),
    "fishbones": (
        {"ad_pct": 0.35, "attack_speed_pct": 0.35, "range_bonus": 2},
        [{"kind": "random_target"}],
    ),
    "rapidfirecannon": ({"attack_speed_pct": 0.55, "range_bonus": 1}, []),
    "navoriflickerblade": (
        {"attack_speed_pct": 0.20},
        [
            {"kind": "stacking_on_attack", "as_pct": 0.04, "every_n": 1, "max_stacks": 40},
            {"kind": "stacking_on_attack", "ad_pct": 0.02, "ap": 2.0, "every_n": 3, "max_stacks": 30},
        ],
    ),
    "statikkshiv": (
        {"ap": 25.0, "attack_speed_pct": 0.30},
        [{"kind": "on_attack_proc", "every_n": 3, "damage_type": "magic",
          "flat_dmg": 20.0, "ap_ratio": 0.35, "chain_targets": 6}],
    ),
    "witsend": (
        {"attack_speed_pct": 0.30, "mr": 30.0},
        [{"kind": "on_attack_proc", "every_n": 1, "damage_type": "magic",
          "flat_dmg": 65.0, "magic_vamp": 0.25}],
    ),
    "lichbane": (
        {"ap": 30.0, "mana_start": 15.0},
        [{"kind": "on_attack_proc", "after_cast_only": True, "damage_type": "magic", "flat_dmg": 375.0}],
    ),
    "titanichydra": (
        {"max_hp": 300.0, "ad_pct": 0.20, "attack_speed_pct": 0.15},
        [{"kind": "on_attack_proc", "every_n": 1, "damage_type": "physical",
          "flat_dmg": 25.0, "max_hp_ratio": 0.03, "chain_targets": 3}],
    ),
    "hellfirehatchet": (
        {"max_hp": 250.0, "ad_pct": 0.20},
        [{"kind": "on_attack_proc", "every_n": 1, "damage_type": "physical", "max_hp_ratio": 0.03}],
    ),
    "blightingjewel": (
        {"ap": 40.0},
        [{"kind": "on_hit_shred", "pct": 0.0, "duration_s": 0.0, "flat_mr_shred": 2.0}],
    ),
    "dawncore": (
        {"ap": 30.0, "mana_start": 15.0},
        [{"kind": "blue_buff", "mana_reduce": 12.0, "cast_refund": 5.0}],
    ),
    "gamblersblade": ({"ap": 15.0, "attack_speed_pct": 0.45}, []),
    "mogulsmail": ({"max_hp": 350.0, "armor": 30.0, "mr": 30.0}, []),
    "silvermeredawn": ({"ad_pct": 1.10, "armor": 50.0, "mr": 50.0, "cc_immune_s": 99.0}, []),
    "theindomitable": ({"max_hp": 400.0, "armor": 25.0, "mr": 25.0, "hp_pct": 0.15, "cc_immune_s": 99.0}, []),
    "chaliceofpower": (
        {"mana_start": 15.0},
        [{"kind": "neighbor_aura", "same_row_range": 2, "stats": zero_stats(ap=25.0, mana_regen=1.0)}],
    ),
    "zekesherald": (
        {"max_hp": 150.0},
        [{"kind": "neighbor_aura", "same_row_range": 2, "stats": zero_stats(attack_speed_pct=0.33)}],
    ),
    "randuinsomen": (
        {"max_hp": 150.0},
        [{"kind": "neighbor_aura", "radius": 1, "stats": zero_stats(armor=40.0, mr=40.0)}],
    ),
    "swiftstriker19emblem": (
        {"attack_speed_pct": 0.15},
        [{"kind": "on_attack_proc", "every_n": 1, "damage_type": "true", "flat_dmg": 33.0}],
    ),
}
