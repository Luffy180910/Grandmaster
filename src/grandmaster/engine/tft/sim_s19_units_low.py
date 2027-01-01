"""S19 低中费（1～3 费）特殊机制弈子的精准 v2 技能定义表。"""

from __future__ import annotations

from collections.abc import Callable


def build_s19_units_low(dmg: Callable[..., dict]) -> dict[str, dict]:
    """返回 S19 低中费弈子的静态技能字典。"""
    return {
        "dagnar": {
            "passives": [{
                "kind": "on_attack", "every_n": 3, "damage_type": "physical",
                "base": [120.0, 180.0, 270.0], "ad_ratio": 1.0, "bonus_as_pct": 0.09,
            }],
            "effects": [],
        },
        "dakennen": {
            "passives": [{
                "kind": "periodic_pulse", "interval_ticks": 30, "radius": 1,
                "damage_type": "magic", "base": [15.0, 22.0, 36.0], "ap_ratio": 1.0,
            }],
            "effects": [],
        },
        "dakobuko": {
            "effects": [{"kind": "heal_self", "base": [336.0, 416.0, 536.0], "ap_ratio": 1.0}],
        },
        "dasett": {
            "passives": [{
                "kind": "high_hp_bonus", "min_max_hp": 0.0,
                "bonus_max_hp_pct": [0.30, 0.30, 0.30],
            }],
            "effects": [
                {"kind": "heal_self", "base": [228.0, 238.0, 248.0], "ap_ratio": 1.0},
                dmg({"mode": "current"}, "physical", [49.0, 74.0, 111.0], hits=[2, 2, 2]),
            ],
        },
        "daolaf": {
            "passives": [
                {"kind": "on_attack", "every_n": 1, "damage_type": "physical",
                 "heal_base": [18.5, 22.5, 31.5]},
                {"kind": "threshold_transform", "revive_on_death": True, "heal_to_full": True,
                 "bonus_as_pct": [1.0, 1.0, 1.0], "drain_hp_pct_per_sec": 0.22},
            ],
            "effects": [],
        },
        "dakatarina": {
            "effects": [
                dmg({"mode": "area_around_self", "radius": 1}, "magic",
                    [120.0, 180.0, 285.0], weaken_s=8.0),
                dmg({"mode": "current"}, "magic", [240.0, 360.0, 610.0]),
            ],
        },
        "dayunara": {
            "effects": [{
                "kind": "empower_attacks", "permanent": True, "damage_type": "physical",
                "bonus_base": [17.0, 26.0, 40.0], "ad_ratio": 1.0,
            }],
        },
        "daashe": {
            "effects": [{
                "kind": "empower_attacks", "count": 6, "bonus_as_pct": 0.50,
                "damage_type": "physical", "bonus_base": [35.0, 53.0, 80.0],
                "ad_ratio": 1.0, "multihit": 3,
            }],
        },
        "daezreal": {
            "nth_cast_every": [3, 3, 3],
            "nth_replace": True,
            "effects": [dmg({"mode": "area_around_target", "radius": 1}, "physical",
                            [230.0, 345.0, 530.0], secondary_ratio=0.33)],
            "nth_effects": [dmg({"mode": "area_around_target", "radius": 2}, "physical",
                                [288.0, 431.0, 663.0], secondary_ratio=0.33)],
        },
        "dagragas": {
            "effects": [
                {"kind": "heal_self", "base": [370.0, 395.0, 420.0], "ap_ratio": 1.0},
                {"kind": "empower_attacks", "count": 4, "damage_type": "magic",
                 "bonus_base": [117.0, 137.0, 157.0], "ap_ratio": 1.0},
            ],
        },
        "danasus": {
            "effects": [{
                "kind": "damage_over_time",
                "target": {"mode": "area_around_self", "radius": 2},
                "duration_s": 5.0, "damage_type": "magic",
                "total_base": [150.0, 225.0, 350.0], "ap_ratio": 1.0,
                "self_heal_per_sec": [100.0, 130.0, 225.0],
            }],
        },
        "daqiyana": {
            "effects": [
                {"kind": "dash", "mode": "safe_step"},
                dmg({"mode": "line", "length": 3}, "physical", [252.0, 378.0, 572.0],
                    secondary_ratio=0.50, heal_pct_of_damage=0.05),
            ],
        },
        "darenekton": {
            "effects": [
                {"kind": "buff_self", "duration_ticks": 0, "bonus_max_hp": [180.0, 230.0, 325.0]},
                dmg({"mode": "area_around_self", "radius": 1}, "physical", [176.0, 221.0, 316.0]),
            ],
        },
        "dasamira": {
            "effects": [dmg({"mode": "current"}, "physical", [35.0, 53.0, 79.0],
                            hits=[10, 10, 10], weaken_s=7.0)],
        },
        "datristana": {
            "effects": [
                dmg({"mode": "nearest_n", "count": [2, 2, 2]}, "physical", [155.0, 230.0, 345.0]),
                dmg({"mode": "current"}, "physical", [310.0, 460.0, 690.0]),
            ],
        },
        "dajax": {
            "effects": [
                dmg({"mode": "current"}, "magic", [200.0, 300.0, 480.0], heal_pct_of_damage=0.20),
                {"kind": "buff_self", "duration_ticks": 0, "bonus_as_pct": [0.15, 0.15, 0.15]},
            ],
        },
        "dakarthus": {
            "effects": [dmg({"mode": "current"}, "magic", [440.0, 660.0, 1000.0],
                            recast_on_kill_ratio=0.70)],
        },
        "dalucian": {
            "effects": [
                {"kind": "dash", "mode": "safe_step"},
                dmg({"mode": "current"}, "physical", [98.0, 147.0, 223.0], hits=[2, 2, 2]),
            ],
        },
        "dalulu": {
            "effects": [{
                "kind": "buff_allies", "count": 1, "duration_ticks": 150,
                "bonus_as_pct": [0.60, 0.70, 0.85],
                "bonus_max_hp": [140.0, 210.0, 320.0],
                "on_hit_magic": [20.0, 30.0, 45.0],
            }],
        },
        "dalux": {
            "effects": [dmg({"mode": "nearest_n", "count": [2, 2, 2]}, "magic",
                            [300.0, 450.0, 675.0], secondary_ratio=0.53, refund_mana_on_kill=8.0)],
        },
        "darenataglasc": {
            "effects": [{
                "kind": "damage_over_time",
                "target": {"mode": "nearest_n", "count": [3, 3, 3]},
                "duration_s": 12.0, "damage_type": "magic",
                "total_base": [260.0, 390.0, 900.0], "ap_ratio": 1.0,
            }],
        },
        "dabriar": {
            "effects": [
                {"kind": "heal_self", "base": [80.0, 120.0, 160.0], "ap_ratio": 1.0},
                {"kind": "dash", "mode": "farthest_in_range"},
                dmg({"mode": "area_around_self", "radius": 1}, "physical", [95.0, 145.0, 230.0]),
                {"kind": "empower_attacks", "count": 3, "bonus_as_pct": 2.0,
                 "damage_type": "physical", "bonus_base": [83.0, 125.0, 210.0], "ad_ratio": 1.0},
            ],
        },
        "dabard": {
            "effects": [dmg({"mode": "line", "length": 4}, "magic",
                            [265.0, 400.0, 690.0], falloff_per_hex=0.25)],
        },
        "dadraven": {
            "effects": [
                dmg({"mode": "current"}, "physical", [155.0, 235.0, 370.0]),
                dmg({"mode": "area_around_target", "radius": 1}, "physical",
                    [140.0, 215.0, 335.0], hits=[3, 3, 3], split_damage=True),
            ],
        },
        "damalzahar": {
            "effects": [
                dmg({"mode": "current"}, "magic", [275.0, 415.0, 660.0]),
                dmg({"mode": "area_around_target", "radius": 1}, "magic",
                    [36.0, 54.0, 86.0], hits=[4, 4, 4], shred_s=4.0),
            ],
        },
        "dasenna": {
            "nth_cast_every": [2, 2, 2],
            "nth_replace": True,
            "effects": [dmg({"mode": "current"}, "physical", [200.0, 300.0, 510.0])],
            "nth_effects": [
                dmg({"mode": "current"}, "physical", [300.0, 450.0, 765.0]),
                {"kind": "buff_self", "duration_ticks": 0, "bonus_amp": 0.08},
            ],
        },
        "daswain": {
            "effects": [
                {"kind": "buff_self", "duration_ticks": 0, "bonus_max_hp": [220.0, 275.0, 400.0]},
                {"kind": "heal_self", "base": [220.0, 275.0, 400.0], "ap_ratio": 1.0},
                {"kind": "damage_over_time", "target": {"mode": "area_around_self", "radius": 1},
                 "duration_s": 6.0, "damage_type": "magic",
                 "total_base": [120.0, 180.0, 288.0], "ap_ratio": 1.0},
            ],
        },
        "dasyndra": {
            "effects": [
                dmg({"mode": "current"}, "magic", [350.0, 525.0, 850.0]),
                dmg({"mode": "farthest", "max_range": 4}, "magic", [110.0, 165.0, 265.0]),
            ],
        },
        "daviego": {
            "effects": [dmg({"mode": "current"}, "physical", [29.0, 45.0, 70.0], hits=[10, 11, 12])],
        },
        "daekko": {
            "effects": [
                {"kind": "heal_self", "base": [125.0, 150.0, 200.0], "ap_ratio": 1.0,
                 "rewind_4s_ratio": 0.35},
                dmg({"mode": "current"}, "magic", [230.0, 345.0, 675.0]),
            ],
        },
        "daevelynn": {
            "passives": [{"kind": "stealth_start", "jump_backline": True,
                          "duration_s": 15.0, "durability": 0.50}],
            "effects": [dmg({"mode": "area_around_target", "radius": 1}, "magic",
                            [230.0, 345.0, 550.0], secondary_ratio=0.40, ignore_resist_pct=0.35)],
        },
        "dakaisa": {
            "passives": [{
                "kind": "on_attack", "every_n": 3, "damage_type": "physical",
                "base": [123.0, 186.0, 300.0], "ad_ratio": 1.0,
            }],
            "effects": [{"kind": "buff_self", "duration_ticks": 0, "bonus_as_pct": [0.15, 0.15, 0.15]}],
        },
        "datibbers": {
            "passives": [{
                "kind": "threshold_transform", "hp_pct": 0.30,
                "bonus_max_hp": [300.0, 500.0, 800.0], "bonus_ad_pct": 1.0,
                "bonus_as_pct": [1.5, 1.5, 1.5],
            }],
            "effects": [{"kind": "shield_self", "base": [550.0, 650.0, 800.0],
                         "ap_ratio": 1.0, "duration_ticks": 120}],
        },
    }
