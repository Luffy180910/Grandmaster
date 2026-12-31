"""装备乘区、前排 EHP、团队功能闭环体检与潜在 3 对手侦查池站位寻优测试。"""

from __future__ import annotations

from grandmaster.data.tft.model import Catalog, Item, Unit, UnitStats
from grandmaster.engine.tft.battle_sim import SimBoard, SimUnit
from grandmaster.engine.tft.board_audit import audit_board
from grandmaster.engine.tft.pos_search import PositioningOptions, optimize_positioning


def _mini_catalog() -> Catalog:
    units = {
        "u_tank": Unit(
            "u_tank", "盖伦", 4, ("护卫",), "坦克", "勇气", "获得护盾",
            UnitStats((1100.0, 1980.0, 3564.0), (60.0, 90.0, 135.0), 60.0, 60.0, 0.65, 1, 30.0, 90.0),
        ),
        "u_ap": Unit(
            "u_ap", "阿狸", 4, ("法师",), "术师", "欺诈宝珠", "造成魔法伤害",
            UnitStats((750.0, 1350.0, 2430.0), (50.0, 75.0, 112.5), 30.0, 30.0, 0.75, 4, 0.0, 60.0),
        ),
        "u_ad": Unit(
            "u_ad", "金克丝", 4, ("枪手",), "射手", "超究极死神飞弹", "造成物理伤害",
            UnitStats((750.0, 1350.0, 2430.0), (75.0, 112.5, 168.75), 30.0, 30.0, 0.85, 4, 0.0, 60.0),
        ),
    }
    items = {
        "DA_RabadonsDeathcap": Item("DA_RabadonsDeathcap", "灭世者的死亡之帽", 2, "+50 法术强度"),
        "DA_SpearOfShojin": Item("DA_SpearOfShojin", "朔极之矛", 2, "普攻回蓝"),
        "DA_JeweledGauntlet": Item("DA_JeweledGauntlet", "珠光护手", 2, "技能暴击"),
        "DA_IonicSpark": Item("DA_IonicSpark", "离子火花", 2, "削魔抗"),
        "DA_LastWhisper": Item("DA_LastWhisper", "最后的轻语", 2, "破甲"),
        "DA_SunfireCape": Item("DA_SunfireCape", "日炎斗篷", 2, "灼烧重伤"),
        "DA_WarmogsArmor": Item("DA_WarmogsArmor", "狂徒铠甲", 2, "生命值"),
        "DA_GargoyleStoneplate": Item("DA_GargoyleStoneplate", "石像鬼石板甲", 2, "双抗"),
    }
    return Catalog("S19", "19.2", "2026-12-30", units, {}, items, {})


def test_carry_multiplier_dilution_vs_balanced_and_closure():
    cat = _mini_catalog()
    # 1) 双大帽：法强乘区堆叠严重且缺启动/暴击，且缺削抗与重伤
    overstacked = SimBoard((
        SimUnit("u_tank", star=2, row=0, col=3, items=("DA_WarmogsArmor", "DA_WarmogsArmor")),
        SimUnit("u_ap", star=2, row=3, col=0, items=("DA_RabadonsDeathcap", "DA_RabadonsDeathcap")),
    ))
    a1 = audit_board(cat, overstacked)
    by_key = {c.key: c for c in a1.checks}
    assert by_key["tank"].status == "warn" and "双抗偏低" in by_key["tank"].summary
    assert by_key["carry"].status == "warn" and "乘区偏重" in by_key["carry"].summary
    assert by_key["shred"].status == "miss" and "法术削抗" in by_key["shred"].summary
    assert by_key["wound"].status == "miss"
    assert a1.ok_count == 0

    # 2) 均衡闭环：主坦 狂徒+石像鬼+日炎，主 C 青龙刀+法爆+离子
    closed = SimBoard((
        SimUnit("u_tank", star=2, row=0, col=3, items=("DA_WarmogsArmor", "DA_GargoyleStoneplate", "DA_SunfireCape")),
        SimUnit("u_ap", star=2, row=3, col=0, items=("DA_SpearOfShojin", "DA_JeweledGauntlet", "DA_IonicSpark")),
    ))
    a2 = audit_board(cat, closed)
    by_key2 = {c.key: c for c in a2.checks}
    assert by_key2["tank"].status == "ok"
    assert by_key2["carry"].status == "ok"
    assert by_key2["shred"].status == "ok" and "离子火花" in by_key2["shred"].summary
    assert by_key2["wound"].status == "ok" and "日炎斗篷" in by_key2["wound"].summary
    assert a2.ok_count == 4


def test_ad_closure_checks_physical_sunder():
    cat = _mini_catalog()
    board = SimBoard((
        SimUnit("u_tank", star=2, row=0, col=3, items=("DA_GargoyleStoneplate",)),
        SimUnit("u_ad", star=2, row=3, col=6, items=("DA_LastWhisper",)),
    ))
    res = audit_board(cat, board)
    by_key = {c.key: c for c in res.checks}
    assert res.damage_focus == "ad"
    assert by_key["shred"].status == "ok" and "最后的轻语" in by_key["shred"].summary


def test_optimize_positioning_supports_three_opponent_scout_pool():
    cat = _mini_catalog()
    ally = SimBoard((SimUnit("u_tank", star=2, row=1, col=0), SimUnit("u_ap", star=2, row=2, col=3)))
    opps = [
        ("对手一", SimBoard((SimUnit("u_tank", star=2, row=0, col=1), SimUnit("u_ad", star=2, row=3, col=0)))),
        ("对手二", SimBoard((SimUnit("u_tank", star=2, row=0, col=5), SimUnit("u_ap", star=2, row=3, col=6)))),
        ("对手三", SimBoard((SimUnit("u_tank", star=2, row=0, col=3), SimUnit("u_ad", star=2, row=3, col=3)))),
    ]
    res = optimize_positioning(
        cat, ally, opponents=opps,
        options=PositioningOptions(sa_iterations=30, skip_mc=True),
    )
    assert res.mode == "vs_scout_pool"
    assert res.opponent_labels == ("对手一", "对手二", "对手三")
    assert len(res.candidates) >= 1
