"""鼠标停在海克斯上显示效果说明：正在选的卡、排行、本局已拿、自己的战绩。"""

import pytest

pytest.importorskip("PySide6")

from grandmaster.data.aram.my_games import MyGame
from grandmaster.geometry import Box, Rect
from grandmaster.vision.matcher import DetectedCard

EFFECT = "获得20%攻击力。"


@pytest.fixture()
def settings(settings, monkeypatch):
    """控制器一建好就会读说明，所以要在它之前换掉。"""
    from grandmaster.services.aram import data_service

    monkeypatch.setattr(data_service, "bundled_augment_texts", lambda: {"patch": "16.99", "texts": {"101": EFFECT}})
    return settings


def test_every_place_explains_the_augment(window, mini_dir):
    w, c = window, window.c
    c.record.store.add([MyGame("1", 1.0, 1, (101, 102), True)], 1.0)
    c.data.load(mini_dir)
    c.coach.set_champion(1)
    c.coach.handle_cards([DetectedCard(a, "", 100, Box(100 + i * 400, 300, 150, 30), "") for i, a in enumerate((101, 102))],
                         Rect(0, 0, 1600, 900))
    known, unknown = (v.toolTip() for v in w.augments.visible_cards())
    assert known.startswith(f"{EFFECT}\n\n本英雄持有时胜率") and unknown.startswith("本英雄持有时胜率")  # 没有说明的只写数字

    w.augments.rarity_seg.buttons["gold"].click()
    ranks = w.augments.rank_list
    tips = {s.augment.id: ranks.tip(i) for i, (s, _) in enumerate(ranks.rows)}
    assert tips[101].startswith(f"金色甲\n{EFFECT}\n\n胜率") and tips[102].startswith("金色乙\n胜率")

    w.augments.cards[0].btn_owned.click()
    assert w.augments.owned_box.itemAt(1).widget().toolTip() == EFFECT

    c.record.changed.emit()
    assert w.record.augments.list.lines[0].tip.startswith(f"金色甲\n{EFFECT}\n\n1 胜 0 负")


def test_linkage_cue_shows_on_card_and_overlay(window):
    """海克斯联动简标同时出现在卡片正文和游戏内叠层徽章上。"""
    from dataclasses import replace

    from grandmaster.data.aram import Augment
    from grandmaster.engine.aram.augments import AugmentScore
    from grandmaster.engine.aram.reroll import CardAdvice, SelectionAdvice
    from grandmaster.ui.ingame.aram.overlay import badges_from_advice

    score = AugmentScore(
        Augment(101, "金色甲", "gold"), 1, 0.56, 0.50, 0.50, 5000, (0.54, 0.58), "S",
        links=("联动「大法师」+4.2%", "联动法术流派"),
    )
    card = CardAdvice(score, True, "pick", 0.0, "直接拿", 0.0)
    advice = SelectionAdvice(1, "gold", False, (card,), 0, 10, 0.0, "推荐拿「金色甲」（S +6.0% · 联动「大法师」+4.2%）", 1)

    window.augments.cards[0].set_card(card)
    assert not window.augments.cards[0].link.isHidden()
    assert window.augments.cards[0].link.text() == "联动「大法师」+4.2% · 联动法术流派"

    badges = badges_from_advice(advice, [DetectedCard(101, "", 100, Box(100, 300, 150, 30), "")])
    assert badges[0].link == "联动「大法师」+4.2%"
    # 无联动时隐藏联动行
    plain = replace(card, score=replace(score, links=()))
    window.augments.cards[0].set_card(plain)
    assert window.augments.cards[0].link.isHidden()
