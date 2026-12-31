"""S19 核心特殊机制弈子的精准 v2 技能定义（多段、叠层、变身、强化普攻、第 N 次爆发与无蓝被动）。"""

from __future__ import annotations


def dmg(target: dict, dtype: str, base: list[float], **kw) -> dict:
    is_phys = dtype == "physical"
    out = {
        "kind": "damage",
        "target": target,
        "damage_type": dtype,
        "base": base,
        "ap_ratio": kw.pop("ap_ratio", 0.0 if is_phys else 1.0),
        "ad_ratio": kw.pop("ad_ratio", 1.0 if is_phys else 0.0),
    }
    out.update(kw)
    return out


def s19_curated_skill_v2(uk: str) -> dict | None:
    """按归一化弈子键返回 S19 精确 v2 技能表；普通单段技能返回 None 走自动 X/Y/Z 文本解析。"""
    cur: dict[str, dict] = {
        "dagnar": {"passives": [{"kind": "on_attack", "every_n": 3, "damage_type": "physical", "base": [120.0, 180.0, 270.0], "ad_ratio": 1.0, "bonus_as_pct": 0.09}], "effects": []},
        "dakennen": {"passives": [{"kind": "periodic_pulse", "interval_ticks": 30, "radius": 1, "damage_type": "magic", "base": [15.0, 22.0, 36.0], "ap_ratio": 1.0}], "effects": []},
        "dakobuko": {"effects": [{"kind": "heal_self", "base": [336.0, 416.0, 536.0], "ap_ratio": 1.0}]},
        "dasett": {
            "passives": [{"kind": "high_hp_bonus", "min_max_hp": 0.0, "bonus_max_hp_pct": [0.30, 0.30, 0.30]}],
            "effects": [
                {"kind": "heal_self", "base": [228.0, 238.0, 248.0], "ap_ratio": 1.0},
                dmg({"mode": "current"}, "physical", [49.0, 74.0, 111.0], hits=[2, 2, 2]),
            ],
        },
        "daolaf": {"passives": [
            {"kind": "on_attack", "every_n": 1, "damage_type": "physical", "heal_base": [18.5, 22.5, 31.5]},
            {"kind": "threshold_transform", "revive_on_death": True, "heal_to_full": True, "bonus_as_pct": [1.0, 1.0, 1.0], "drain_hp_pct_per_sec": 0.22},
        ], "effects": []},
        "dakatarina": {"effects": [
            dmg({"mode": "area_around_self", "radius": 1}, "magic", [120.0, 180.0, 285.0], weaken_s=8.0),
            dmg({"mode": "current"}, "magic", [240.0, 360.0, 610.0]),
        ]},
        "dayunara": {"effects": [{"kind": "empower_attacks", "permanent": True, "damage_type": "physical", "bonus_base": [17.0, 26.0, 40.0], "ad_ratio": 1.0}]},
        "daashe": {"effects": [{"kind": "empower_attacks", "count": 6, "bonus_as_pct": 0.50, "damage_type": "physical", "bonus_base": [35.0, 53.0, 80.0], "ad_ratio": 1.0, "multihit": 3}]},
        "daezreal": {
            "nth_cast_every": [3, 3, 3], "nth_replace": True,
            "effects": [dmg({"mode": "area_around_target", "radius": 1}, "physical", [230.0, 345.0, 530.0], secondary_ratio=0.33)],
            "nth_effects": [dmg({"mode": "area_around_target", "radius": 2}, "physical", [288.0, 431.0, 663.0], secondary_ratio=0.33)],
        },
        "dagragas": {"effects": [
            {"kind": "heal_self", "base": [370.0, 395.0, 420.0], "ap_ratio": 1.0},
            {"kind": "empower_attacks", "count": 4, "damage_type": "magic", "bonus_base": [117.0, 137.0, 157.0], "ap_ratio": 1.0},
        ]},
        "danasus": {"effects": [{"kind": "damage_over_time", "target": {"mode": "area_around_self", "radius": 2}, "duration_s": 5.0, "damage_type": "magic", "total_base": [150.0, 225.0, 350.0], "ap_ratio": 1.0, "self_heal_per_sec": [100.0, 130.0, 225.0]}]},
        "daqiyana": {"effects": [
            {"kind": "dash", "mode": "safe_step"},
            dmg({"mode": "line", "length": 3}, "physical", [252.0, 378.0, 572.0], secondary_ratio=0.50, heal_pct_of_damage=0.05),
        ]},
        "darenekton": {"effects": [
            {"kind": "buff_self", "duration_ticks": 0, "bonus_max_hp": [180.0, 230.0, 325.0]},
            dmg({"mode": "area_around_self", "radius": 1}, "physical", [176.0, 221.0, 316.0]),
        ]},
        "dasamira": {"effects": [dmg({"mode": "current"}, "physical", [35.0, 53.0, 79.0], hits=[10, 10, 10], weaken_s=7.0)]},
        "datristana": {"effects": [
            dmg({"mode": "nearest_n", "count": [2, 2, 2]}, "physical", [155.0, 230.0, 345.0]),
            dmg({"mode": "current"}, "physical", [310.0, 460.0, 690.0]),
        ]},
        "dajax": {"effects": [
            dmg({"mode": "current"}, "magic", [200.0, 300.0, 480.0], heal_pct_of_damage=0.20),
            {"kind": "buff_self", "duration_ticks": 0, "bonus_as_pct": [0.15, 0.15, 0.15]},
        ]},
        "dakarthus": {"effects": [dmg({"mode": "current"}, "magic", [440.0, 660.0, 1000.0], recast_on_kill_ratio=0.70)]},
        "dalucian": {"effects": [{"kind": "dash", "mode": "safe_step"}, dmg({"mode": "current"}, "physical", [98.0, 147.0, 223.0], hits=[2, 2, 2])]},
        "dalulu": {"effects": [{"kind": "buff_allies", "count": 1, "duration_ticks": 150, "bonus_as_pct": [0.60, 0.70, 0.85], "bonus_max_hp": [140.0, 210.0, 320.0], "on_hit_magic": [20.0, 30.0, 45.0]}]},
        "dalux": {"effects": [dmg({"mode": "nearest_n", "count": [2, 2, 2]}, "magic", [300.0, 450.0, 675.0], secondary_ratio=0.53, refund_mana_on_kill=8.0)]},
        "darenataglasc": {"effects": [{"kind": "damage_over_time", "target": {"mode": "nearest_n", "count": [3, 3, 3]}, "duration_s": 12.0, "damage_type": "magic", "total_base": [260.0, 390.0, 900.0], "ap_ratio": 1.0}]},
        "dabriar": {"effects": [
            {"kind": "heal_self", "base": [80.0, 120.0, 160.0], "ap_ratio": 1.0},
            {"kind": "dash", "mode": "farthest_in_range"},
            dmg({"mode": "area_around_self", "radius": 1}, "physical", [95.0, 145.0, 230.0]),
            {"kind": "empower_attacks", "count": 3, "bonus_as_pct": 2.0, "damage_type": "physical", "bonus_base": [83.0, 125.0, 210.0], "ad_ratio": 1.0},
        ]},
        "dabard": {"effects": [dmg({"mode": "line", "length": 4}, "magic", [265.0, 400.0, 690.0], falloff_per_hex=0.25)]},
        "dadraven": {"effects": [
            dmg({"mode": "current"}, "physical", [155.0, 235.0, 370.0]),
            dmg({"mode": "area_around_target", "radius": 1}, "physical", [140.0, 215.0, 335.0], hits=[3, 3, 3], split_damage=True),
        ]},
        "damalzahar": {"effects": [
            dmg({"mode": "current"}, "magic", [275.0, 415.0, 660.0]),
            dmg({"mode": "area_around_target", "radius": 1}, "magic", [36.0, 54.0, 86.0], hits=[4, 4, 4], shred_s=4.0),
        ]},
        "dasenna": {
            "nth_cast_every": [2, 2, 2], "nth_replace": True,
            "effects": [dmg({"mode": "current"}, "physical", [200.0, 300.0, 510.0])],
            "nth_effects": [
                dmg({"mode": "current"}, "physical", [300.0, 450.0, 765.0]),
                {"kind": "buff_self", "duration_ticks": 0, "bonus_amp": 0.08},
            ],
        },
        "daswain": {"effects": [
            {"kind": "buff_self", "duration_ticks": 0, "bonus_max_hp": [220.0, 275.0, 400.0]},
            {"kind": "heal_self", "base": [220.0, 275.0, 400.0], "ap_ratio": 1.0},
            {"kind": "damage_over_time", "target": {"mode": "area_around_self", "radius": 1}, "duration_s": 6.0, "damage_type": "magic", "total_base": [120.0, 180.0, 288.0], "ap_ratio": 1.0},
        ]},
        "dasyndra": {"effects": [
            dmg({"mode": "current"}, "magic", [350.0, 525.0, 850.0]),
            dmg({"mode": "farthest", "max_range": 4}, "magic", [110.0, 165.0, 265.0]),
        ]},
        "daviego": {"effects": [dmg({"mode": "current"}, "physical", [29.0, 45.0, 70.0], hits=[10, 11, 12])]},
        "daekko": {"effects": [
            {"kind": "heal_self", "base": [125.0, 150.0, 200.0], "ap_ratio": 1.0, "rewind_4s_ratio": 0.35},
            dmg({"mode": "current"}, "magic", [230.0, 345.0, 675.0]),
        ]},
        "daevelynn": {
            "passives": [{"kind": "stealth_start", "jump_backline": True, "duration_s": 15.0, "durability": 0.50}],
            "effects": [dmg({"mode": "area_around_target", "radius": 1}, "magic", [230.0, 345.0, 550.0], secondary_ratio=0.40, ignore_resist_pct=0.35)],
        },
        "dakaisa": {
            "passives": [{"kind": "on_attack", "every_n": 3, "damage_type": "physical", "base": [123.0, 186.0, 300.0], "ad_ratio": 1.0}],
            "effects": [{"kind": "buff_self", "duration_ticks": 0, "bonus_as_pct": [0.15, 0.15, 0.15]}],
        },
        "datibbers": {
            "passives": [{"kind": "threshold_transform", "hp_pct": 0.30, "bonus_max_hp": [300.0, 500.0, 800.0], "bonus_ad_pct": 1.0, "bonus_as_pct": [1.5, 1.5, 1.5]}],
            "effects": [{"kind": "shield_self", "base": [550.0, 650.0, 800.0], "ap_ratio": 1.0, "duration_ticks": 120}],
        },
        "daahri": {
            "initial_stacks": 6, "stack_per_cast": [2, 2, 4], "max_stacks": 14,
            "effects": [dmg({"mode": "area_around_target", "radius": 1}, "magic", [32.0, 48.0, 420.0], add_cast_stacks=True, secondary_ratio=0.35)],
        },
        "daalistar": {"effects": [
            {"kind": "heal_self", "base": [285.0, 320.0, 2000.0], "ap_ratio": 1.0, "missing_hp_scale": 1.0},
            dmg({"mode": "area_around_target", "radius": 2}, "magic", [100.0, 150.0, 2500.0], stun_ticks=[45, 53, 240]),
        ]},
        "daalune": {"effects": [
            dmg({"mode": "current"}, "magic", [315.0, 475.0, 2250.0]),
            dmg({"mode": "area_around_target", "radius": 2}, "magic", [340.0, 510.0, 2750.0], split_damage=True),
        ]},
        "daaurora": {"effects": [dmg({"mode": "highest_hp_n", "count": 2}, "magic", [340.0, 510.0, 2000.0]), dmg({"mode": "line", "length": 4}, "magic", [95.0, 145.0, 1500.0])]},
        "dagraves": {"effects": [
            {"kind": "dash", "mode": "behind_target"},
            {"kind": "empower_attacks", "count": 3, "bonus_as_pct": 1.25, "damage_type": "physical", "bonus_base": [47.0, 70.0, 360.0], "ad_ratio": 1.0, "multihit": 5, "cleave_radius": 1, "cleave_base": [90.0, 135.0, 600.0]},
        ]},
        "dagaren": {"effects": [
            {"kind": "heal_self", "base": [531.0, 591.0, 1656.0], "ap_ratio": 1.0},
            dmg({"mode": "line", "length": 3}, "physical", [70.0, 105.0, 1500.0], weaken_s=4.0),
        ]},
        "dathresh": {"effects": [
            {"kind": "heal_self", "base": [340.0, 475.0, 1500.0], "ap_ratio": 1.0},
            {"kind": "buff_self", "duration_ticks": 90, "durability": [0.15, 0.15, 0.15], "bonus_max_hp": [150.0, 225.0, 3000.0]},
            {"kind": "damage_over_time", "target": {"mode": "nearest_n", "count": [3, 3, 3]}, "duration_s": 3.0, "damage_type": "magic", "total_base": [150.0, 225.0, 3000.0], "ap_ratio": 1.0},
        ]},
        "dawukong": {"effects": [
            {"kind": "heal_self", "base": [508.0, 608.0, 2108.0], "ap_ratio": 1.0},
            {"kind": "buff_self", "duration_ticks": 0, "durability": [0.06, 0.06, 0.15]},
            dmg({"mode": "area_around_self", "radius": 2}, "physical", [60.0, 90.0, 5000.0], hits=[3, 3, 3], split_damage=True),
        ]},
        "dayorick": {"effects": [
            {"kind": "heal_self", "base": [579.0, 669.0, 1604.0], "ap_ratio": 1.0},
            {"kind": "damage_over_time", "target": {"mode": "area_around_self", "radius": 2}, "duration_s": 4.0, "damage_type": "magic", "total_base": [100.0, 160.0, 5000.0], "ap_ratio": 1.0},
            dmg({"mode": "area_around_self", "radius": 2}, "magic", [100.0, 150.0, 2400.0], chill_s=4.0),
        ]},
        "dazac": {"effects": [
            {"kind": "buff_self", "duration_ticks": 60, "durability": [0.15, 0.15, 0.50]},
            {"kind": "heal_self", "base": [631.0, 681.0, 1656.0], "ap_ratio": 1.0},
            dmg({"mode": "area_around_self", "radius": 1}, "magic", [250.0, 375.0, 3500.0], stun_ticks=[22, 22, 22]),
        ]},
        "dajhin": {
            "passives": [
                {"kind": "convert_bonus_as_to_ad", "ratio": 0.80},
                {"kind": "on_attack", "every_n": 1, "damage_type": "physical", "base": [25.0, 38.0, 124.0], "ad_ratio": 1.0},
            ],
            "effects": [dmg({"mode": "line", "length": 5}, "physical", [190.0, 285.0, 1200.0], secondary_ratio=0.45)],
        },
        "dajinx": {"effects": [dmg({"mode": "nearest_n", "count": [3, 3, 5]}, "physical", [51.0, 77.0, 380.0], hits=[16, 16, 20], hits_per_35_bonus_as=True, split_damage=True)]},
        "dakayle": {
            "passives": [{"kind": "on_attack", "every_n": 1, "damage_type": "magic", "base": [45.0, 67.0, 500.0], "ap_ratio": 1.0}],
            "effects": [
                {"kind": "buff_self", "duration_ticks": 135, "bonus_as_pct": [0.80, 0.80, 1.20], "range_bonus": 4},
                dmg({"mode": "area_around_target", "radius": 2}, "magic", [315.0, 474.0, 3440.0]),
            ],
        },
        "daleona": {"effects": [
            {"kind": "shield_self", "base": [625.0, 775.0, 1500.0], "ap_ratio": 1.0, "duration_ticks": 120},
            dmg({"mode": "nearest_n", "count": [3, 3, 6]}, "magic", [50.0, 75.0, 1500.0], hits=[7, 7, 25], split_damage=True, flat_mr_shred=4.0),
        ]},
        "dalocke": {
            "passives": [{"kind": "on_attack", "every_n": 1, "damage_type": "magic", "base": [50.0, 75.0, 500.0], "ap_ratio": 1.0}],
            "effects": [
                dmg({"mode": "farthest", "max_range": 4}, "magic", [45.0, 66.0, 1200.0], vuln_s=6.0),
                {"kind": "dash", "mode": "farthest_in_range"},
                dmg({"mode": "current"}, "magic", [145.0, 215.0, 2500.0]),
            ],
        },
        "damel": {"effects": [dmg({"mode": "nearest_n", "count": [3, 3, 3]}, "magic", [19.0, 29.0, 200.0], hits=[30, 30, 60], split_damage=True)]},
        "dashyvana": {
            "passives": [{"kind": "threshold_transform", "hp_pct": 0.70, "bonus_max_hp": [250.0, 450.0, 2000.0], "bonus_as_pct": [1.5, 1.5, 2.5], "third_attack_aoe": [100.0, 150.0, 3000.0]}],
            "effects": [{"kind": "shield_self", "base": [350.0, 400.0, 1000.0], "ap_ratio": 1.0, "max_hp_ratio": 0.10, "duration_ticks": 120}],
        },
        "davayne": {"effects": [{"kind": "empower_attacks", "count": 3, "bonus_as_pct": 0.25, "damage_type": "physical", "bonus_base": [175.0, 265.0, 2400.0], "ad_ratio": 1.0, "target_max_hp_true_pct": [0.015, 0.025, 0.20]}]},
        "daxayah": {"effects": [dmg({"mode": "current"}, "physical", [26.0, 40.0, 166.0], hits=[30, 30, 60], flat_armor_shred=1.0)]},
        "dayasuo": {
            "nth_cast_every": [3, 3, 3], "nth_replace": True,
            "effects": [dmg({"mode": "line", "length": 2}, "physical", [180.0, 270.0, 1400.0])],
            "nth_effects": [
                dmg({"mode": "current"}, "physical", [400.0, 600.0, 2500.0], stun_ticks=[35, 35, 60]),
                dmg({"mode": "area_around_target", "radius": 1}, "physical", [210.0, 315.0, 2200.0]),
            ],
        },
        "dayone": {"effects": [
            dmg({"mode": "nearest_n", "count": [3, 3, 4]}, "physical", [42.0, 63.0, 350.0], hits=[10, 10, 30], split_damage=True),
            dmg({"mode": "current"}, "physical", [235.0, 350.0, 1500.0]),
        ]},
        "dayuumi": {
            "nth_cast_every": [5, 5, 2], "nth_replace": False,
            "effects": [dmg({"mode": "current"}, "magic", [200.0, 300.0, 1500.0], flat_mr_shred=2.0)],
            "nth_effects": [dmg({"mode": "nearest_n", "count": [4, 4, 6]}, "magic", [450.0, 675.0, 3375.0], split_damage=True)],
        },
        "daakalikda": {
            "nth_cast_every": [3, 3, 1], "nth_replace": False,
            "effects": [{"kind": "dash", "mode": "best_cluster"}, dmg({"mode": "line", "length": 4}, "physical", [140.0, 210.0, 5999.0], vuln_s=6.0)],
            "nth_effects": [dmg({"mode": "all_enemies"}, "physical", [260.0, 390.0, 19496.0])],
        },
        "daakalitruedamage": {"effects": [
            {"kind": "buff_self", "duration_ticks": 30, "durability": [0.30, 0.30, 0.80], "untargetable_ticks": 20},
            dmg({"mode": "current"}, "magic", [550.0, 835.0, 9999.0], bonus_vs_tank_pct=0.50),
            {"kind": "dash", "mode": "behind_target"},
            dmg({"mode": "area_around_target", "radius": 2}, "magic", [560.0, 875.0, 9999.0], split_damage=True),
        ]},
        "daaphelios": {
            "passives": [{"kind": "on_attack", "every_n": 1, "damage_type": "physical", "base": [45.0, 70.0, 1500.0], "ad_ratio": 1.0}],
            "effects": [
                dmg({"mode": "nearest_n", "count": [3, 3, 6]}, "physical", [375.0, 565.0, 8300.0]),
                dmg({"mode": "area_around_target", "radius": 2}, "physical", [180.0, 270.0, 8300.0]),
                {"kind": "buff_self", "duration_ticks": 120, "bonus_as_pct": [0.75, 0.75, 3.0]},
            ],
        },
        "dadrmundo": {
            "passives": [{"kind": "high_hp_bonus", "min_max_hp": 3000.0, "bonus_max_hp_pct": [0.25, 0.25, 3.0], "on_hit_magic": [89.0, 114.0, 2300.0]}],
            "effects": [
                {"kind": "heal_self", "base": [606.0, 706.0, 4300.0], "ap_ratio": 1.0},
                {"kind": "damage_over_time", "target": {"mode": "area_around_self", "radius": 2}, "duration_s": 5.0, "damage_type": "magic", "total_base": [125.0, 145.0, 510.0], "ap_ratio": 1.0},
            ],
        },
        "dagwen": {
            "passives": [{"kind": "on_attack", "every_n": 1, "damage_type": "magic", "base": [60.0, 90.0, 1000.0], "ap_ratio": 1.0, "cleave_radius": 1, "cleave_base": [22.0, 35.0, 500.0]}],
            "effects": [
                {"kind": "dash", "mode": "safe_step"},
                dmg({"mode": "line", "length": 3}, "magic", [90.0, 135.0, 4000.0]),
                dmg({"mode": "line", "length": 3}, "magic", [870.0, 1375.0, 8000.0], split_damage=True, refund_mana_if_single=50.0),
            ],
        },
        "dajanna": {
            "nth_cast_every": [4, 4, 1], "nth_replace": False,
            "effects": [dmg({"mode": "nearest_n", "count": [3, 3, 8]}, "magic", [155.0, 250.0, 9999.0])],
            "nth_effects": [{"kind": "damage_over_time", "target": {"mode": "all_enemies"}, "duration_s": 15.0, "damage_type": "magic", "total_base": [1300.0, 2000.0, 9000.0], "ap_ratio": 1.0}],
        },
        "daleesin": {
            "nth_cast_every": [3, 3, 1], "nth_replace": False,
            "effects": [dmg({"mode": "area_around_target", "radius": 1}, "physical", [290.0, 459.0, 14256.0], secondary_ratio=0.45, stun_ticks=[25, 25, 240])],
            "nth_effects": [dmg({"mode": "current"}, "true", [960.0, 1530.0, 23760.0])],
        },
        "damissfortune": {"effects": [dmg({"mode": "chain_bounce", "bounces": 11}, "physical", [165.0, 250.0, 2245.0], falloff_per_hex=0.12)]},
        "damordekaiser": {"effects": [
            {"kind": "buff_self", "duration_ticks": 0, "omnivamp": 0.20, "range_bonus": 1, "durability": [0.15, 0.15, 0.50]},
            dmg({"mode": "line", "length": 3}, "magic", [125.0, 188.0, 1000.0]),
            {"kind": "empower_attacks", "permanent": True, "damage_type": "magic", "bonus_base": [315.0, 500.0, 3000.0], "ap_ratio": 1.0, "cleave_radius": 2, "cleave_base": [70.0, 105.0, 1500.0]},
        ]},
        "danidalee": {"effects": [
            {"kind": "heal_self", "base": [220.0, 330.0, 1500.0], "ap_ratio": 1.0},
            dmg({"mode": "nearest_n", "count": [3, 3, 8]}, "magic", [260.0, 390.0, 6000.0]),
        ]},
        "danunu": {
            "passives": [{"kind": "periodic_pulse", "interval_ticks": 30, "radius": 2, "damage_type": "magic", "base": [120.0, 180.0, 1500.0], "ap_ratio": 1.0, "scale_per_cast": [0.30, 0.30, 2.0], "mana_gain": [10.0, 10.0, 40.0]}],
            "effects": [{"kind": "shield_self", "base": [220.0, 320.0, 1500.0], "ap_ratio": 1.0, "duration_ticks": 90}],
        },
        "dapyke": {
            "passives": [{"kind": "execute_trigger", "threshold_pct": [0.10, 0.10, 0.93], "base": [400.0, 600.0, 9999.0]}],
            "effects": [dmg({"mode": "area_around_target", "radius": 1}, "physical", [300.0, 470.0, 8000.0], secondary_ratio=0.30, execute_below_pct=[0.10, 0.10, 0.93])],
        },
        "darell": {
            "passives": [
                {"kind": "threshold_transform", "hp_pct": 0.50, "heal_to_full": True, "mana_max_delta": -45.0},
                {"kind": "on_attack", "every_n": 3, "damage_type": "magic", "armor_mr_ratio": 0.90},
            ],
            "effects": [
                {"kind": "shield_self", "base": [650.0, 800.0, 2000.0], "ap_ratio": 1.0, "duration_ticks": 120},
                dmg({"mode": "area_around_target", "radius": 2}, "magic", [312.0, 468.0, 39000.0], split_damage=True),
            ],
        },
        "dataliyah": {
            "nth_cast_every": [3, 3, 1], "nth_replace": True,
            "effects": [dmg({"mode": "current"}, "magic", [200.0, 300.0, 2000.0], hits=[3, 3, 3])],
            "nth_effects": [
                {"kind": "dash", "mode": "safe_step"},
                dmg({"mode": "line", "length": 4}, "magic", [220.0, 330.0, 2000.0], target_max_hp_pct=[0.04, 0.05, 0.50], stun_ticks=[24, 24, 90]),
            ],
        },
        "dateemo": {
            "passives": [{"kind": "on_attack", "every_n": 1, "damage_type": "magic", "base": [35.0, 55.0, 600.0], "ap_ratio": 1.0}],
            "effects": [
                dmg({"mode": "area_around_target", "radius": 3}, "magic", [460.0, 725.0, 13337.0], falloff_per_hex=0.20),
                {"kind": "damage_over_time", "target": {"mode": "area_around_target", "radius": 2}, "duration_s": 10.0, "damage_type": "magic", "total_base": [120.0, 180.0, 1500.0], "ap_ratio": 1.0},
            ],
        },
        "datwistedfate": {"effects": [{"kind": "empower_attacks", "count": 5, "bonus_as_pct": 1.0, "damage_type": "magic", "bonus_base": [125.0, 190.0, 2000.0], "ap_ratio": 1.0, "cleave_radius": 2, "cleave_base": [30.0, 45.0, 1000.0]}]},
        "davi": {"effects": [
            {"kind": "shield_self", "base": [300.0, 400.0, 2500.0], "ap_ratio": 1.0, "duration_ticks": 90},
            {"kind": "shield_allies", "count": [2, 2, 10], "radius": 2, "base": [125.0, 165.0, 215.0], "ap_ratio": 1.0, "duration_ticks": 90},
            dmg({"mode": "current"}, "physical", [130.0, 200.0, 8000.0], hits=[5, 5, 40]),
            dmg({"mode": "area_around_target", "radius": 2}, "physical", [175.0, 275.0, 2500.0]),
        ]},
        "davladimir": {
            "nth_cast_every": [5, 5, 1], "nth_replace": False,
            "effects": [
                {"kind": "buff_self", "duration_ticks": 60, "omnivamp": 0.15},
                dmg({"mode": "nearest_n", "count": [3, 3, 6]}, "magic", [110.0, 165.0, 1500.0], weaken_s=3.0, heal_pct_of_damage=0.30),
            ],
            "nth_effects": [dmg({"mode": "all_enemies"}, "magic", [400.0, 640.0, 9999.0], heal_pct_of_damage=0.30)],
        },
        "dazeri": {"effects": [
            {"kind": "dash", "mode": "safe_step"},
            dmg({"mode": "line", "length": 4}, "physical", [155.0, 235.0, 1500.0], hits=[6, 6, 8], ignore_resist_pct=0.35),
        ]},
        "dabaronnashor": {"effects": [
            dmg({"mode": "all_enemies"}, "physical", [550.0, 825.0, 2475.0], split_damage=True, stun_ticks=[30, 30, 60]),
            dmg({"mode": "all_enemies"}, "magic", [650.0, 1000.0, 3000.0], split_damage=True),
            dmg({"mode": "nearest_n", "count": [4, 4, 8]}, "physical", [35.0, 55.0, 250.0], hits=[16, 16, 32], split_damage=True),
        ]},
        "darakan": {"effects": [
            {"kind": "dash", "mode": "best_cluster"},
            dmg({"mode": "area_around_self", "radius": 2}, "magic", [125.0, 210.0, 2400.0], hits=[8, 8, 32], split_damage=True, stun_ticks=[24, 24, 60]),
        ]},
        "dasmeech": {"effects": [
            {"kind": "shield_self", "base": [250.0, 325.0, 40000.0], "ap_ratio": 1.0, "duration_ticks": 90},
            dmg({"mode": "area_around_self", "radius": 2}, "physical", [225.0, 350.0, 6600.0]),
            dmg({"mode": "current"}, "physical", [240.0, 365.0, 3200.0], hits=[4, 4, 6]),
        ]},
        "dasona": {
            "cannot_attack": True,
            "passives": [
                {"kind": "convert_bonus_ad_as_to_ap"},
                {"kind": "periodic_pulse", "interval_ticks": 90, "target_count": 3, "damage_type": "magic", "base": [120.0, 180.0, 1000.0], "ap_ratio": 1.0, "shield_allies": [60.0, 95.0, 9999.0], "shield_count": 2, "shield_duration_ticks": 90, "mana_gain": [35.0, 35.0, 120.0]},
            ],
            "effects": [
                dmg({"mode": "all_enemies"}, "magic", [1750.0, 2750.0, 99999.0], split_damage=True, stun_ticks=[60, 60, 300]),
                {"kind": "shield_allies", "count": [10, 10, 10], "base": [300.0, 650.0, 99999.0], "ap_ratio": 1.0, "split_total": True, "duration_ticks": 150},
            ],
        },
    }
    return cur.get(uk)
