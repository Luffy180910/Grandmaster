"""CommunityDragon 结构化数值裁剪、模拟器自动校准与温度缩放概率校准单元测试。"""

from __future__ import annotations

import json

from grandmaster.data.tft.cdragon import (
    CDragonAugment,
    CDragonData,
    CDragonItem,
    CDragonTrait,
    CDragonTraitEffect,
    CDragonUnit,
    load_cdragon,
    parse_cdragon,
    trim_cdragon_payload,
    with_cdragon,
)
from grandmaster.data.tft.model import Augment, Catalog, Item, Trait, TraitLevel, Unit, UnitStats
from grandmaster.engine.tft.augments import augment_group
from grandmaster.engine.tft.battle_sim import catalog_to_ruleset
from grandmaster.engine.tft.sim_calibration import (
    calibrate_prob,
    evaluate_predictions,
    fit_temperature,
    leave_one_game_out_cv,
)
from grandmaster.engine.tft.sim_cdragon import (
    apply_cdragon_trait,
    apply_cdragon_unit,
    compile_cdragon_augment,
    parse_cdragon_item_stats,
)


def _sample_catalog() -> Catalog:
    st = UnitStats((600.0, 1080.0, 1944.0), (50.0, 75.0, 113.0), 65.0, 65.0, 0.7, 1, 20.0, 80.0)
    return Catalog(
        season="2026.S19",
        patch="16.24",
        updated="2027-01-01",
        units={
            "DA_TestTank19": Unit("DA_TestTank19", "测试坦克", 2, ("DA_Arcanist19",), "坦克", "猛击", "造成 100/150/225 魔法伤害并晕眩 1.5 秒", st),
        },
        traits={
            "DA_Arcanist19": Trait("DA_Arcanist19", "法师", "job", "", (TraitLevel(2, ""), TraitLevel(4, ""))),
        },
        items={
            "DA_BlueBuff": Item("DA_BlueBuff", "蓝霸符", 2, "", (), ""),
            "DA_Emblem_Arcanist": Item("DA_Emblem_Arcanist", "法师纹章", 5, "", (), "DA_Arcanist19"),
        },
        augments={
            "DA_PartialAscension": Augment("DA_PartialAscension", "部分飞升", 1, "在战斗开始 12 秒后，你的队伍获得 20% 伤害增幅。", ""),
            "DA_CommonTime": Augment("DA_CommonTime", "四分之四拍", 1, "立刻获得 4 金币、4 玩家生命值和 4 次刷新。", ""),
            "DA_Flexible": Augment("DA_Flexible", "灵活摇摆", 3, "你的队伍每携带一个纹章，就会获得 18 生命值。", ""),
            "DA_HitTheFloor": Augment("DA_HitTheFloor", "冲进舞池", 2, "友军每在舞池中停留 1 秒获得 2.5% 双攻。", ""),
        },
    )


def test_trim_parse_and_load_cdragon_roundtrip(tmp_path):
    raw = {
        "setData": [
            {
                "number": 19,
                "mutator": "TFTSet19",
                "champions": [{
                    "apiName": "DA_TestTank19",
                    "stats": {"hp": 900, "damage": 60, "armor": 60, "magicResist": 60, "attackSpeed": 0.65, "range": 1, "mana": 80, "initialMana": 30},
                    "ability": {"variables": [{"name": "APDamage", "value": [0, 140, 210, 320]}, {"name": "StunDuration", "value": [0, 2.0, 2.0, 2.5]}]},
                }],
                "traits": [{
                    "apiName": "DA_Arcanist19",
                    "effects": [
                        {"minUnits": 2, "maxUnits": 3, "style": 1, "variables": {"NonArcanistAP": 0.12, "ArcanistAP": 0.25}},
                        {"minUnits": 4, "maxUnits": 5, "style": 3, "variables": {"NonArcanistAP": 0.18, "ArcanistAP": 0.50}},
                        {"minUnits": 4, "maxUnits": 9, "style": 5, "variables": {"NonArcanistAP": 0.99, "ArcanistAP": 0.99}},  # 重复档位应被过滤
                    ],
                }],
                "items": ["DA_BlueBuff", "DA_Emblem_Arcanist"],
                "augments": ["DA_PartialAscension", "DA_CommonTime", "DA_Flexible", "DA_HitTheFloor"],
            }
        ],
        "items": [
            {"apiName": "DA_BlueBuff", "statLine": "%i:scaleManaRegen% +@ManaRegen@ %i:scaleAP% +@AP*100@%", "effects": {"ManaRegen": 6, "AP": 0.15}, "tags": []},
            {"apiName": "DA_Emblem_Arcanist", "statLine": "", "effects": {"EmblemHealth": 150, "EmblemAP": 0.15}, "tags": []},
            {"apiName": "DA_PartialAscension", "tier": "Silver", "desc": "在战斗开始@ActivationDelay@秒后，你的队伍获得@DamageAmp*100@%伤害增幅。", "effects": {"ActivationDelay": 12, "DamageAmp": 0.2}, "tags": ["Augment.Variant.Ascension"]},
            {"apiName": "DA_CommonTime", "tier": "Silver", "desc": "获得@Gold@金币、@Health@玩家生命值。", "effects": {"Gold": 4, "Health": 4}, "tags": ["Augment.Category.Economic"]},
            {"apiName": "DA_Flexible", "tier": "Prismatic", "desc": "你的队伍每携带一个纹章，就会获得@Health@生命值。", "effects": {"Health": 18}, "tags": ["Augment.Category.GrantsEmblem"]},
            {"apiName": "DA_HitTheFloor", "tier": "Gold", "desc": "友军每停留1秒获得双攻。", "effects": {"IntervalSeconds": 1, "AttackDamageAndAbilityPowerPerSecond": 0.025}, "tags": []},
        ],
    }
    trimmed = trim_cdragon_payload(raw, 19, version="16.24")
    assert trimmed is not None
    p = tmp_path / "cdragon.json"
    p.write_text(json.dumps(trimmed, ensure_ascii=False), encoding="utf-8")
    cd = load_cdragon(p, expected_set=19)
    assert cd is not None and cd.version == "16.24"
    assert cd.unit("DA_19_TestTank") is not None  # 跨写法 match_key 查找
    assert load_cdragon(p, expected_set=18) is None

    # 端到端校验规则编译与海克斯官方标签分组
    cat = with_cdragon(_sample_catalog(), cd)
    rs = catalog_to_ruleset(cat)
    u = rs["units"][0]
    assert u["armor"] == 60.0 and u["magic_resist"] == 60.0 and u["health"][0] == 900.0
    assert u["skill_v2"]["effects"][0]["base"] == [140.0, 210.0, 320.0]
    assert u["skill_v2"]["effects"][0]["stun_ticks"] == [60, 60, 75]

    it_map = {i["id"]: i["stats"] for i in rs["items"]}
    assert it_map["DA_BlueBuff"]["mana_regen"] == 6.0 and it_map["DA_BlueBuff"]["ap"] == 15.0
    assert it_map["DA_Emblem_Arcanist"]["max_hp"] == 150.0 and it_map["DA_Emblem_Arcanist"]["ap"] == 15.0

    tr = rs["traits"][0]
    assert tr["breakpoints"][0]["team_stats"]["ap"] == 12.0
    assert tr["breakpoints"][0]["trait_unit_stats"]["ap"] == 13.0  # 25 - 12，修正旧表 +8 漂移
    assert tr["breakpoints"][1]["team_stats"]["ap"] == 18.0  # 重复档位 0.99 不会覆盖

    aug_map = {a["id"]: a for a in rs["augments"]}
    assert "DA_PartialAscension" in aug_map and aug_map["DA_PartialAscension"]["effects"][0]["kind"] == "timed_wave"
    assert "DA_HitTheFloor" in aug_map and aug_map["DA_HitTheFloor"]["effects"][0]["kind"] == "periodic_team_scale"
    assert "DA_Flexible" in aug_map and aug_map["DA_Flexible"]["team_stats"]["max_hp"] == 36.0
    assert "DA_CommonTime" not in aug_map  # 玩家生命值/经济海克斯绝不误当战斗血量

    assert augment_group(cat.augments["DA_CommonTime"], cat) == "gold"
    assert augment_group(cat.augments["DA_Flexible"], cat) == "emblem"


def test_parse_item_stats_and_augment_tactician_hp_guard():
    cdi = CDragonItem("DA_Test", "%i:scaleHealth% +@HealthMax@ %i:scaleAS% +@ASMinusOne*100@% %i:scaleCrit% +@Crit*100@%", {"HealthMax": 250, "ASMinusOne": 0.15, "Crit": 0.2})
    got = parse_cdragon_item_stats(cdi)
    assert got == {"max_hp": 250.0, "attack_speed_pct": 0.15, "crit_chance": 0.2}

    aug = Augment("DA_LowHp", "神力天铸", 3, "当你降至 35 生命值时获得神器。", "")
    cda = CDragonAugment("DA_LowHp", "Prismatic", "当你降至@Health@生命值时获得神器。", {"Health": 35}, ("Augment.Category.GrantsItems",))
    assert compile_cdragon_augment(aug, cda) is None


def test_temperature_scaling_properties_and_logo_cv():
    # 单调性、对称性与 0.5 不动点
    assert abs(calibrate_prob(0.5, 2.8) - 0.5) < 1e-9
    assert abs((calibrate_prob(0.8, 2.8) + calibrate_prob(0.2, 2.8)) - 1.0) < 1e-9
    probs = [0.05, 0.2, 0.4, 0.5, 0.6, 0.8, 0.95]
    cals = [calibrate_prob(p, 2.8) for p in probs]
    assert cals == sorted(cals) and len(set(cals)) == len(probs)
    assert cals[-1] < 0.95 and cals[0] > 0.05  # 消除极端过度自信

    # 过度自信样本上，温度拟合和留一局交叉验证必须显著压低 Brier 与 ECE
    overconfident = [
        ("g1", [(0.98, 1), (0.98, 1), (0.98, 0), (0.02, 0), (0.02, 1)]),
        ("g2", [(0.96, 1), (0.96, 0), (0.96, 1), (0.04, 0), (0.04, 0)]),
        ("g3", [(0.97, 1), (0.97, 1), (0.03, 0), (0.03, 1), (0.97, 0)]),
    ]
    flat = [row for _, rows in overconfident for row in rows]
    fit = fit_temperature(flat)
    assert fit.temperature > 1.5 and fit.calibrated.brier < fit.raw.brier and fit.calibrated.ece < fit.raw.ece

    avg_t, raw_m, cal_m = leave_one_game_out_cv(overconfident)
    assert avg_t > 1.5 and cal_m.brier < raw_m.brier and evaluate_predictions(flat).win_acc == raw_m.win_acc
