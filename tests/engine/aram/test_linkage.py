"""P2 高级联动单元测试：海克斯 → 流派自动切换、敌方多特征威胁画像与 balance.modifiers 针对装推荐。"""

from __future__ import annotations

from grandmaster.data.aram import Augment, Champion, CoreBuild, Dataset, DatasetMeta, Item, Record
from grandmaster.engine.aram.items import build_advice
from grandmaster.engine.aram.linkage import augment_archetype_weights, enemy_threat_profile


def _make_dataset() -> Dataset:
    meta = DatasetMeta(patch="16.24", mode="aramkit", label="16.24 ARAMKit", snapshot_at="2026-12-25", valid_matches=100000)
    champs = {
        1: Champion(1, "卡莎", "虚空之女", 100000, 52000, roles=("Marksman", "Assassin")),
        10: Champion(10, "索拉卡", "众星之子", 50000, 26000, roles=("Support",), balance={"healing": 0.15}),
        11: Champion(11, "悠米", "魔法猫咪", 50000, 25000, roles=("Support",), balance={"healing": 0.10, "shielding": 0.10}),
        12: Champion(12, "蒙多", "祖安狂人", 50000, 26000, roles=("Tank", "Fighter"), balance={"damageTaken": -0.10, "healing": 0.10}),
        13: Champion(13, "劫", "影流之主", 50000, 25000, roles=("Assassin",), balance={"damageDealt": 0.10}),
        14: Champion(14, "乐芙兰", "诡术妖姬", 50000, 25000, roles=("Assassin", "Mage"), balance={"damageDealt": 0.10, "abilityHaste": 20}),
    }
    augs = {
        1058: Augment(1058, "秘术冲拳", "prismatic", "攻击特效", ("onHit",)),
        2001: Augment(2001, "珠光护手", "prismatic", "技能可以暴击", ("criticalStrike",)),
        2002: Augment(2002, "坦克引擎", "gold", "提升最大生命值", ("health",)),
    }
    items = {
        100: Item(100, "卢登", category="complete_equipment", types=("SpellDamage",), total_cost=2850),
        101: Item(101, "海妖杀手", category="complete_equipment", types=("Damage", "AttackSpeed", "OnHit"), total_cost=3000),
        102: Item(102, "无尽之刃", category="complete_equipment", types=("Damage", "CriticalStrike"), total_cost=3400),
        3033: Item(3033, "凡性的提醒", category="complete_equipment", types=("Damage", "ArmorPenetration", "CriticalStrike"), total_cost=3000),
        3157: Item(3157, "中娅沙漏", category="complete_equipment", types=("Armor", "SpellDamage", "Active"), total_cost=3250),
        3065: Item(3065, "振奋盔甲", category="complete_equipment", types=("Health", "SpellBlock"), total_cost=2700),
    }
    item_stats = {
        1: {3033: Record(10000, 5200), 3157: Record(10000, 5300), 3065: Record(10000, 5100)},
        10: {100: Record(10000, 5200)},
        11: {100: Record(10000, 5100)},
        12: {3065: Record(10000, 5200)},
        13: {102: Record(10000, 5100)},
        14: {100: Record(10000, 5100)},
    }
    item_games = {cid: Record(20000, 10000) for cid in item_stats}
    core_builds = {
        1: [
            CoreBuild((100,), 15000, 7800, 0.45, ordered=True, archetype="AP"),
            CoreBuild((101,), 10000, 5400, 0.30, ordered=True, archetype="特效"),
            CoreBuild((102,), 8000, 4400, 0.25, ordered=True, archetype="暴击"),
        ]
    }
    return Dataset(meta, champs, augs, {}, core_builds=core_builds, items=items, item_stats=item_stats, item_games=item_games)


def test_augment_to_archetype_weights():
    ds = _make_dataset()
    assert augment_archetype_weights(ds.augments[1058], ("Marksman",))["特效"] > 3.0
    assert augment_archetype_weights(ds.augments[2001], ("Marksman",))["暴击"] > 3.0
    assert augment_archetype_weights(ds.augments[2002], ("Tank",))["坦克"] > 1.5


def test_selecting_augment_switches_archetype_route():
    from grandmaster.engine.aram.augments import AugmentModel

    ds = _make_dataset()
    default_adv = build_advice(ds, 1)
    assert default_adv.route_index == 0 and default_adv.routes[0].archetype == "AP"

    onhit_adv = build_advice(ds, 1, owned_augment_ids=[1058])
    assert onhit_adv.route_index == 1 and onhit_adv.routes[1].archetype == "特效"
    assert any("联动「秘术冲拳」" in h and "切换为特效流派" in h for h in onhit_adv.hints)

    crit_adv = build_advice(ds, 1, owned_augment_ids=[2001])
    assert crit_adv.route_index == 2 and crit_adv.routes[2].archetype == "暴击"
    assert any("切换为暴击流派" in h for h in crit_adv.hints)

    # 海克斯评分卡片自带多流派联动简标
    score = AugmentModel(ds).score(1, 1058)
    assert score is not None and "联动特效流派" in score.links


def test_enemy_threat_profile_uses_balance_modifiers_and_promotes_counter_item():
    ds = _make_dataset()
    # 高回复阵容：索拉卡 + 悠米 + 蒙多（均带 healing/shielding 正修正）
    heal_adv = build_advice(ds, 1, enemy_ids=[10, 11, 12])
    assert heal_adv.enemy is not None
    assert "回复" in heal_adv.enemy.label
    assert heal_adv.next_items[0].item_id == 3033  # 凡性的提醒（重伤克回复）
    assert "重伤克回复" in heal_adv.next_items[0].reason

    # 高爆发阵容：劫 + 乐芙兰 + 蒙多（两位刺客带 damageDealt=+10%, abilityHaste=+20）
    burst_prof = enemy_threat_profile(ds, [13, 14, 12], lambda d, c: 0.5)
    assert burst_prof is not None
    assert burst_prof.burst > burst_prof.sustain


def test_archetype_route_tiebreaks_by_win_rate_and_promotes_two_counter_dimensions():
    """流派分数接近时按胜率破平；面对多维威胁（偏法术+高回复）最多前置标注 2 件不同维度针对装。"""
    ds = _make_dataset()
    # 同流派或接近分数两条暴击路线：路线 1 胜率 52%、路线 2 胜率 59%，应选胜率更高者
    ds.core_builds[1] = [
        CoreBuild((100,), 15000, 7800, 0.45, ordered=True, archetype="AP"),
        CoreBuild((102,), 8000, 4160, 0.25, ordered=True, archetype="暴击"),  # 52%
        CoreBuild((101,), 6000, 3540, 0.20, ordered=True, archetype="暴击"),  # 59%
    ]
    crit_adv = build_advice(ds, 1, owned_augment_ids=[2001])
    assert crit_adv.route_index == 2  # 胜率破平

    # 5 法师 + 高回复（3 辅助/法术高回复）：应同时标注重伤(3033)与魔抗(3065)两件不同维度针对装
    adv = build_advice(ds, 1, enemy_ids=[10, 11, 14, 10, 11])
    promoted = [o for o in adv.next_items if o.reason.startswith("优先补")]
    assert len(promoted) == 2
    assert {o.item_id for o in promoted} == {3033, 3065}
