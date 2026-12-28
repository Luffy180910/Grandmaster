"""云顶对局预测页：载入对阵、调整星级/镜像实时刷新胜率。"""

from __future__ import annotations

import pytest

pytest.importorskip("PySide6")

from grandmaster.data.tft.tencent import parse_catalog
from grandmaster.engine.tft.battle_sim import available
from tests.data.tft import raw
from tests.helpers import wait_for


@pytest.mark.skipif(not available(), reason="未安装 tft_sim 模拟内核")
def test_tft_sim_page_predicts_and_updates_live(window):
    window.c.tft.catalog = parse_catalog(raw.files())
    window.set_game_mode("tft")
    page = window.tft_sim
    page.refresh()
    assert wait_for(lambda: window.c.tft_sim.latest is not None, timeout=5.0)
    assert "己方胜率" in page.verdict.main.text()
    before_star = page.team_a[0].star
    page._cycle_star("a", 0)
    assert page.team_a[0].star == (before_star % 3) + 1
    page.clear_boards()
    assert not page.team_a and not page.team_b
