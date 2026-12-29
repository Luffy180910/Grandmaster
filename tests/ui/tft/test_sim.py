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


def test_tft_sim_uncertain_slot_confirm_updates_unit_and_teaches_gallery(window, monkeypatch):
    from grandmaster.engine.tft.battle_sim import SimBoard, SimUnit
    from grandmaster.engine.tft.board_infer import InferredMatch, SlotMeta

    catalog = parse_catalog(raw.files())
    window.c.tft.catalog = catalog
    window.set_game_mode("tft")
    page = window.tft_sim
    ids = list(catalog.units)[:3]
    confirmed = []
    monkeypatch.setattr(window.c.tft_sim, "confirm_unit", lambda side, r, c, uid: confirmed.append((side, r, c, uid)) or True)

    match = InferredMatch(
        stage="4-2",
        team_a=SimBoard((SimUnit(ids[0], star=2, row=0, col=3),)),
        team_b=SimBoard(),
        exact_a=False,
        exact_b=False,
        meta_a=(SlotMeta(confident=False, source="visual_low", score=0.40, candidates=((ids[1], 0.40), (ids[2], 0.35))),),
    )
    page._on_scanned(match, "auto", "已识别")
    assert page.meta_a[0] is not None and page.meta_a[0].confident is False

    page._confirm_slot("a", 0, ids[1])
    assert page.team_a[0].unit_id == ids[1]
    assert page.meta_a[0] is not None and page.meta_a[0].confident is True
    assert confirmed == [("a", 0, 3, ids[1])]
