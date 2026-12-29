"""云顶 D 牌概率页：切换费用/等级/预设、实时重算与同步当前对局。"""

from __future__ import annotations

import pytest

pytest.importorskip("PySide6")

from grandmaster.data.tft.journal import Round


def test_tft_roll_odds_page_updates_live_and_syncs_round(window):
    window.set_game_mode("tft")
    page = window.tft_odds
    window.show_page(page)
    assert page.analysis is not None and "期望 " in page.verdict.main.text()

    # 切到 7 级追四费两星，应给出先升 8 级的建议
    page.apply_preset(4, 7, 3, 0, 0, 0, 60)
    assert page.analysis.query.level == 7 and "升 8 级" in page.verdict.sub.text()

    # 模拟对局读屏读到 9 级 80 金币，点「同步当前对局」自动带入
    window.c.journal.rounds.last = Round(stage="5-1", gold=80, peak=80, level=9, hp=72)
    page.sync_live_round()
    assert page.analysis.query.level == 9 and page.analysis.query.budget == 80
