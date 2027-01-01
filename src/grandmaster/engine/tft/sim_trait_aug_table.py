"""云顶 S19 全量羁绊与战力强化符文的参数化静态规则表。"""

from __future__ import annotations

from grandmaster.engine.tft.sim_stats import zero_stats


def _bp(cnt: int, team: dict | None = None, self_st: dict | None = None, eff: list[dict] | None = None) -> dict:
    return {
        "count": cnt,
        "team_stats": zero_stats(**(team or {})),
        "trait_unit_stats": zero_stats(**(self_st or {})),
        "effects": list(eff or ()),
    }


def s19_trait_breakpoints(tk: str) -> list[dict] | None:
    """S19 全量 49 羁绊精确战斗数值与动态效果表。"""
    table: dict[str, list[dict]] = {
        "daarcanist": [
            _bp(2, {"ap": 12.0}, {"ap": 8.0}),
            _bp(4, {"ap": 18.0}, {"ap": 32.0}),
            _bp(6, {"ap": 35.0}, {"ap": 45.0}),
        ],
        "dabodyguard": [
            _bp(2, {"armor": 15.0, "mr": 15.0}, {"armor": 22.0, "mr": 22.0}),
            _bp(4, {"armor": 15.0, "mr": 15.0}, {"armor": 55.0, "mr": 55.0}),
            _bp(6, {"armor": 15.0, "mr": 15.0}, {"armor": 105.0, "mr": 105.0}),
        ],
        "dachoreographer": [
            _bp(2, eff=[{"kind": "row_split_shield_amp", "front_shield": 150.0, "back_amp": 0.06, "trait_multiplier": 2.0}]),
            _bp(3, eff=[{"kind": "row_split_shield_amp", "front_shield": 225.0, "back_amp": 0.09, "trait_multiplier": 2.0}]),
            _bp(4, eff=[{"kind": "row_split_shield_amp", "front_shield": 375.0, "back_amp": 0.13, "trait_multiplier": 2.0}]),
            _bp(5, eff=[{"kind": "row_split_shield_amp", "front_shield": 550.0, "back_amp": 0.18, "trait_multiplier": 2.0}]),
        ],
        "dacollab": [
            _bp(3, self_st={"ad_pct": 0.12, "ap": 12.0}),
            _bp(5, self_st={"ad_pct": 0.22, "ap": 22.0}),
        ],
        "daencore": [
            _bp(2, eff=[{"kind": "repeat_cast", "ratio": 0.25}]),
            _bp(4, eff=[{"kind": "repeat_cast", "ratio": 0.50}]),
        ],
        "dafrontman": [
            _bp(2, {"max_hp": 100.0}, {"hp_pct": 0.15}, [{"kind": "first_cast_hp_surge", "extra_hp_pct": 0.10}]),
            _bp(4, {"max_hp": 100.0}, {"hp_pct": 0.22}, [{"kind": "first_cast_hp_surge", "extra_hp_pct": 0.18}]),
            _bp(6, {"max_hp": 100.0}, {"hp_pct": 0.35}, [{"kind": "first_cast_hp_surge", "extra_hp_pct": 0.25}]),
        ],
        "dahitmaker": [
            _bp(2, self_st={"ad_pct": 0.12}, eff=[{"kind": "top_geared_bonus", "top_n": 1, "bonus_ad_pct": 0.20}]),
            _bp(4, self_st={"ad_pct": 0.15}, eff=[{"kind": "top_geared_bonus", "top_n": 2, "bonus_ad_pct": 0.25}]),
        ],
        "dajuggernaut": [
            _bp(2, eff=[{"kind": "missing_hp_durability", "base": 0.18, "max": 0.25}]),
            _bp(4, eff=[{"kind": "missing_hp_durability", "base": 0.28, "max": 0.35}]),
            _bp(6, eff=[{"kind": "missing_hp_durability", "base": 0.35, "max": 0.48}]),
        ],
        "damanager": [
            _bp(2, self_st={"hp_pct": 0.15, "mana_regen": 1.5}),
            _bp(3, self_st={"hp_pct": 0.18, "mana_regen": 2.0}),
            _bp(4, self_st={"hp_pct": 0.25, "mana_regen": 3.0}),
        ],
        "damosher": [
            _bp(2, eff=[{"kind": "missing_hp_as_vamp", "base_as": 0.20, "base_vamp": 0.08}]),
            _bp(4, eff=[{"kind": "missing_hp_as_vamp", "base_as": 0.35, "base_vamp": 0.10}]),
            _bp(6, eff=[{"kind": "missing_hp_as_vamp", "base_as": 0.55, "base_vamp": 0.12}]),
        ],
        "daprodigy": [
            _bp(2, {"mana_regen": 1.0}, {"mana_regen": 1.0}),
            _bp(3, {"mana_regen": 1.0}, {"mana_regen": 2.0}),
            _bp(4, {"mana_regen": 1.0}, {"mana_regen": 4.0}),
            _bp(5, {"mana_regen": 1.0}, {"mana_regen": 5.0}, [{"kind": "unique_mechanic", "tag": "prodigy_5"}]),
        ],
        "darenegade": [
            _bp(2, self_st={"spell_crit": True, "crit_chance": 0.15, "crit_damage": 0.12}),
            _bp(3, self_st={"spell_crit": True, "crit_chance": 0.20, "crit_damage": 0.16}),
            _bp(4, self_st={"spell_crit": True, "crit_chance": 0.25, "crit_damage": 0.20}),
            _bp(5, self_st={"spell_crit": True, "crit_chance": 0.35, "crit_damage": 0.22, "durability": 0.10}),
        ],
        "daswiftstriker": [
            _bp(2, {"attack_speed_pct": 0.10}, eff=[{"kind": "periodic_as_stack", "interval_s": 2.0, "as_per_stack": 0.05, "max_stacks": 5}]),
            _bp(3, {"attack_speed_pct": 0.10}, eff=[{"kind": "periodic_as_stack", "interval_s": 2.0, "as_per_stack": 0.08, "max_stacks": 5}]),
            _bp(4, {"attack_speed_pct": 0.10}, eff=[{"kind": "periodic_as_stack", "interval_s": 2.0, "as_per_stack": 0.12, "max_stacks": 5}]),
            _bp(5, {"attack_speed_pct": 0.10}, eff=[{"kind": "periodic_as_stack", "interval_s": 2.0, "as_per_stack": 0.22, "max_stacks": 5}]),
        ],
        "datrickshot": [
            _bp(2, eff=[{"kind": "bounce_shots", "bounces": 1, "damage_ratio": 0.22}]),
            _bp(3, eff=[{"kind": "bounce_shots", "bounces": 1, "damage_ratio": 0.30}]),
            _bp(4, eff=[{"kind": "bounce_shots", "bounces": 2, "damage_ratio": 0.30}]),
        ],
        "daglitterbomb": [
            _bp(2, self_st={"max_hp": 100.0, "attack_speed_pct": 0.10}),
            _bp(3, self_st={"max_hp": 150.0, "attack_speed_pct": 0.15}),
            _bp(4, self_st={"max_hp": 200.0, "attack_speed_pct": 0.20}),
            _bp(5, self_st={"max_hp": 350.0, "attack_speed_pct": 0.33}),
        ],
        "daheartsteel": [
            _bp(1, eff=[{"kind": "heartsteel_synergy", "self_extra_mul": 1.0}]),
            _bp(3, eff=[{"kind": "heartsteel_synergy", "self_extra_mul": 1.25}]),
            _bp(5, eff=[{"kind": "heartsteel_synergy", "self_extra_mul": 1.60}]),
            _bp(7, eff=[{"kind": "heartsteel_synergy", "self_extra_mul": 2.40}]),
        ],
        "daheavenscale": [
            _bp(2, {"ad_pct": 0.14, "ap": 14.0, "armor": 14.0, "mr": 14.0}),
            _bp(3, {"ad_pct": 0.16, "ap": 16.0, "armor": 16.0, "mr": 16.0}, {"ad_pct": 0.08, "ap": 8.0}),
            _bp(4, {"ad_pct": 0.20, "ap": 20.0, "armor": 20.0, "mr": 20.0}, {"damage_amp": 0.12}),
        ],
        "daillbeats": [
            _bp(2, {"ad_pct": 0.06, "ap": 6.0}, {"ad_pct": 0.06, "ap": 6.0, "max_hp": 120.0}),
            _bp(3, {"ad_pct": 0.10, "ap": 10.0}, {"ad_pct": 0.10, "ap": 10.0, "max_hp": 200.0}),
            _bp(4, {"ad_pct": 0.15, "ap": 15.0}, {"ad_pct": 0.20, "ap": 20.0, "max_hp": 320.0}),
        ],
        "daionicspark": [
            _bp(3, self_st={"max_hp": 100.0}, eff=[{"kind": "periodic_team_gift", "interval_s": 4.0, "trait_only": True, "heal_max_hp_pct": 0.02, "bonus_as_pct": 0.07}]),
            _bp(5, self_st={"max_hp": 225.0}, eff=[{"kind": "periodic_team_gift", "interval_s": 4.0, "trait_only": True, "heal_max_hp_pct": 0.03, "bonus_as_pct": 0.10}]),
            _bp(7, self_st={"max_hp": 500.0}, eff=[{"kind": "periodic_team_gift", "interval_s": 4.0, "trait_only": True, "heal_max_hp_pct": 0.05, "bonus_as_pct": 0.15}]),
            _bp(10, self_st={"max_hp": 1200.0}, eff=[{"kind": "periodic_team_gift", "interval_s": 3.0, "trait_only": True, "heal_max_hp_pct": 0.08, "bonus_as_pct": 0.25}]),
        ],
        "dajazz": [
            _bp(2, eff=[{"kind": "per_active_trait_bonus", "hp_pct": 0.01, "damage_amp": 0.01, "trait_multiplier": 1.0}]),
            _bp(3, eff=[{"kind": "per_active_trait_bonus", "hp_pct": 0.015, "damage_amp": 0.015, "trait_multiplier": 1.0}]),
            _bp(4, eff=[{"kind": "per_active_trait_bonus", "hp_pct": 0.015, "damage_amp": 0.015, "trait_multiplier": 1.5}]),
        ],
        "dakda": [
            _bp(3, eff=[{"kind": "kda_songs", "mana_reduce_pct": 0.08}]),
            _bp(5, eff=[{"kind": "kda_songs", "mana_reduce_pct": 0.08, "shield_hp_pct": 0.12}]),
            _bp(7, eff=[{"kind": "kda_songs", "mana_reduce_pct": 0.10, "shield_hp_pct": 0.15, "bonus_as_pct": 0.25}]),
            _bp(10, eff=[{"kind": "kda_songs", "mana_reduce_pct": 0.12, "shield_hp_pct": 0.20, "bonus_as_pct": 0.35, "stun_enemies_s": 0.8}]),
        ],
        "daoceansong": [
            _bp(3, {"ad_pct": 0.08, "ap": 8.0}, eff=[{"kind": "periodic_team_gift", "interval_s": 3.0, "trait_only": True, "heal_max_hp_pct": 0.02, "mana_gain": 4.0}]),
            _bp(5, {"ad_pct": 0.12, "ap": 12.0}, {"attack_speed_pct": 0.15}, [{"kind": "periodic_team_gift", "interval_s": 3.0, "trait_only": False, "heal_max_hp_pct": 0.03, "mana_gain": 6.0}]),
            _bp(7, {"ad_pct": 0.20, "ap": 20.0}, {"attack_speed_pct": 0.25}, [{"kind": "periodic_team_gift", "interval_s": 3.0, "trait_only": False, "heal_max_hp_pct": 0.04, "mana_gain": 8.0}]),
        ],
        "dapentakill": [
            _bp(3, self_st={"ad_pct": 0.12, "ap": 12.0, "max_hp": 120.0}, eff=[{"kind": "combat_mod", "execute_below_pct": 0.10}]),
            _bp(5, self_st={"ad_pct": 0.22, "ap": 22.0, "max_hp": 220.0}, eff=[{"kind": "combat_mod", "execute_below_pct": 0.10}]),
            _bp(7, self_st={"ad_pct": 0.40, "ap": 40.0, "max_hp": 400.0}, eff=[{"kind": "combat_mod", "execute_below_pct": 0.12}]),
        ],
        "darnb": [
            _bp(1, {"durability": 0.06}),
            _bp(2, {"durability": 0.08}, eff=[{"kind": "unique_mechanic", "tag": "rnb_link"}]),
        ],
        "datruedamage": [
            _bp(3, self_st={"bonus_true_damage_pct": 0.25}),
            _bp(5, self_st={"bonus_true_damage_pct": 0.67}),
        ],
        "davirtuosos": [
            _bp(2, self_st={"damage_amp": 0.08}),
            _bp(4, self_st={"damage_amp": 0.20, "omnivamp": 0.06}),
            _bp(6, self_st={"damage_amp": 0.38, "omnivamp": 0.10}),
        ],
        "dademonvision": [
            _bp(3, self_st={"attack_speed_pct": 0.12, "omnivamp": 0.05}),
            _bp(4, self_st={"attack_speed_pct": 0.18, "omnivamp": 0.08}, eff=[{"kind": "combat_mod", "burn_s": 5.0, "wound_s": 5.0}]),
            _bp(5, self_st={"attack_speed_pct": 0.25, "omnivamp": 0.10}, eff=[{"kind": "combat_mod", "burn_s": 8.0, "wound_s": 8.0}]),
            _bp(7, self_st={"attack_speed_pct": 0.45, "omnivamp": 0.18}, eff=[{"kind": "combat_mod", "burn_s": 10.0, "wound_s": 10.0}]),
        ],
        "daedm": [_bp(2, self_st={"damage_amp": 0.15, "attack_speed_pct": 0.15})],
        # 单人专属羁绊
        "daamumuuniquetrait": [_bp(1, eff=[{"kind": "unique_mechanic", "tag": "emo_amumu"}])],
        "dagwenuniquetrait": [_bp(1, eff=[{"kind": "unique_mechanic", "tag": "gwen_mist"}])],
        "dajannauniquetrait": [_bp(1, eff=[{"kind": "unique_mechanic", "tag": "janna_wind"}])],
        "datwistedfateuniquetrait": [_bp(1, eff=[{"kind": "unique_mechanic", "tag": "tango_tf"}])],
        "danunuuniquetrait": [_bp(1, eff=[{"kind": "unique_mechanic", "tag": "disco_nunu"}])],
        "dabaronnashoruniquetrait": [_bp(1, self_st={"cc_immune_s": 99.0, "durability": 0.12})],
        "dadrmundouniquetrait": [_bp(1, {"damage_amp": 0.03}, {"max_hp": 250.0})],
        "dazeriuniquetrait": [_bp(1, self_st={"ad_pct": 0.08})],
        "daalistaruniquetrait": [_bp(1, {"max_hp": 120.0, "attack_speed_pct": 0.08}, {"durability": 0.14, "hp_pct": 0.18})],
        "dagarenuniquetrait": [_bp(1, self_st={"heal_shield_pct": 0.15})],
    }
    return table.get(tk)


def curated_augment_spec(ak: str) -> tuple[dict, list[dict]] | None:
    """S19 战力与站位条件强化符文的精确战斗规格表。"""
    curated: dict[str, tuple[dict, list[dict]]] = {
        "dajeweledlotusi": ({"crit_chance": 0.15, "spell_crit": True}, []),
        "dajeweledlotusii": ({"crit_chance": 0.25, "crit_damage": 0.10, "spell_crit": True}, []),
        "dacelestialblessingi": ({"omnivamp": 0.12}, []),
        "dacelestialblessingii": ({"omnivamp": 0.18}, []),
        "dacelestialblessingiii": ({"omnivamp": 0.25}, []),
        "dapartialascension": (
            {}, [{"kind": "timed_wave", "after_s": 12.0, "team_stats": zero_stats(damage_amp=0.20)}],
        ),
        "daascension": (
            {}, [{"kind": "timed_wave", "after_s": 12.0, "team_stats": zero_stats(damage_amp=0.35)}],
        ),
        "dathedrop": (
            {},
            [{"kind": "timed_wave", "after_s": 12.0, "team_stats": zero_stats(),
              "heal_team_max_hp_pct": 0.12, "enemy_max_hp_true_dmg_pct": 0.08}],
        ),
        "dathedropgold": (
            {},
            [{"kind": "timed_wave", "after_s": 12.0, "team_stats": zero_stats(),
              "heal_team_max_hp_pct": 0.16, "enemy_max_hp_true_dmg_pct": 0.12}],
        ),
        "daarcaneviktory": (
            {},
            [
                {"kind": "timed_wave", "after_s": 8.0, "team_stats": zero_stats(), "stun_enemies_s": 1.5},
                {"kind": "timed_wave", "after_s": 18.0, "team_stats": zero_stats(), "stun_enemies_s": 1.5},
            ],
        ),
        "datonsofstatsi": (
            {"max_hp": 44.0, "ad_pct": 0.04, "ap": 4.0, "armor": 4.0, "mr": 4.0,
             "attack_speed_pct": 0.04, "mana_start": 4.0},
            [],
        ),
        "datonsofstatsii": (
            {"max_hp": 88.0, "ad_pct": 0.08, "ap": 8.0, "armor": 8.0, "mr": 8.0,
             "attack_speed_pct": 0.08, "mana_start": 8.0},
            [],
        ),
        "dagiantandmighty": ({"max_hp": 225.0, "hp_pct": 0.10}, []),
        "dacyberneticimplantsgold": (
            {}, [{"kind": "itemized_condition", "has_items": True, "stats": zero_stats(max_hp=100.0, ad_pct=0.15)}],
        ),
        "dacyberneticuplinkgold": (
            {}, [{"kind": "itemized_condition", "has_items": True, "stats": zero_stats(max_hp=100.0, mana_regen=2.0)}],
        ),
        "damakeshiftarmori": (
            {}, [{"kind": "itemized_condition", "has_items": False, "stats": zero_stats(armor=30.0, mr=30.0)}],
        ),
        "damakeshiftarmorii": (
            {}, [{"kind": "itemized_condition", "has_items": False, "stats": zero_stats(armor=55.0, mr=55.0)}],
        ),
        "daglasscannonsilver": (
            {}, [{"kind": "position_condition", "mode": "back_row", "start_hp_ratio": 0.80,
                  "stats": zero_stats(damage_amp=0.16)}],
        ),
        "daglasscannongold": (
            {}, [{"kind": "position_condition", "mode": "back_row", "start_hp_ratio": 0.80,
                  "stats": zero_stats(damage_amp=0.25)}],
        ),
        "datwinguardians": (
            {}, [{"kind": "position_condition", "mode": "front_two_only",
                  "stats": zero_stats(max_hp=100.0, armor=35.0, mr=35.0)}],
        ),
        "dafindyourcenter": (
            {}, [{"kind": "position_condition", "mode": "front_center",
                  "stats": zero_stats(hp_pct=0.25, damage_amp=0.15)}],
        ),
        "daholdtheline": (
            {}, [{"kind": "position_condition", "mode": "per_front_to_back",
                  "stats": zero_stats(ad_pct=0.11, ap=11.0)}],
        ),
        "daboxinglessons": (
            {}, [{"kind": "position_condition", "mode": "per_front_to_team",
                  "stats": zero_stats(max_hp=30.0)}],
        ),
        "dagrouphugi": (
            {}, [{"kind": "position_condition", "mode": "neighbor_hug", "stats": zero_stats(armor=7.0, mr=7.0)}],
        ),
        "dagrouphugii": (
            {}, [{"kind": "position_condition", "mode": "neighbor_hug", "stats": zero_stats(armor=10.0, mr=10.0)}],
        ),
        "dahealingorbsi": ({}, [{"kind": "on_enemy_death_heal", "heal_amount": 250.0}]),
        "dahealingorbsii": ({}, [{"kind": "on_enemy_death_heal", "heal_amount": 575.0}]),
        "dafocusedfire": (
            {"ad_pct": 0.10},
            [{"kind": "periodic_team_scale", "start_after_s": 0.0, "interval_s": 5.0,
              "max_stacks": 10, "stats": zero_stats(ad_pct=0.04)}],
        ),
        "dathatsthatespresso": (
            {"attack_speed_pct": 0.10},
            [{"kind": "timed_wave", "after_s": 12.0, "team_stats": zero_stats(attack_speed_pct=0.20)}],
        ),
        "dacrymeariver": (
            {"mana_regen": 1.0},
            [{"kind": "timed_wave", "after_s": 12.0, "team_stats": zero_stats(mana_regen=2.0)}],
        ),
        "dabaronslair": (
            {},
            [{"kind": "periodic_team_scale", "start_after_s": 8.0, "interval_s": 1.0,
              "max_stacks": 20, "stats": zero_stats(ad_pct=0.04, ap=4.0)}],
        ),
        "dasoulawakening": (
            {},
            [
                {"kind": "periodic_team_scale", "start_after_s": 0.0, "interval_s": 1.0,
                 "max_stacks": 10, "stats": zero_stats(ad_pct=0.015, ap=1.5)},
                {"kind": "timed_wave", "after_s": 10.0, "team_stats": zero_stats(bonus_true_damage_pct=0.10)},
            ],
        ),
        "daplotarmor": ({"armor": 25.0, "mr": 25.0}, []),
        "dabodyguardtraining": ({"armor": 31.0, "mr": 31.0}, []),
    }
    return curated.get(ak)
