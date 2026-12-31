"""云顶对局预测与战斗可视化页：8×7 棋盘挪位、三装备编排、回放播放/跳帧与读屏纠错入库。"""

from __future__ import annotations

import pytest

pytest.importorskip("PySide6")

from grandmaster.data.tft.tencent import parse_catalog
from grandmaster.engine.tft.battle_sim import available, replay_available
from tests.data.tft import raw
from tests.helpers import wait_for


@pytest.mark.skipif(not available(), reason="未安装 tft_sim 模拟内核")
def test_tft_sim_page_predicts_edits_board_and_plays_replay(window):
    catalog = parse_catalog(raw.files())
    window.c.tft.catalog = catalog
    window.set_game_mode("tft")
    page = window.tft_sim
    page.refresh()
    assert wait_for(lambda: window.c.tft_sim.latest is not None, timeout=5.0)
    assert "己方胜率" in page.verdict.main.text()

    # 1) 三装备编排与升星
    before_star = page.team_a[0].star
    page._cycle_star("a", 0)
    assert page.team_a[0].star == (before_star % 3) + 1
    page._set_unit_items("a", 0, ("DA_InfinityEdge", "DA_Arcanist19_Emblem"))
    assert page.team_a[0].items == ("DA_InfinityEdge", "DA_Arcanist19_Emblem")

    # 2) 8×7 棋盘点选切换目标（不误换位）、拖拽互换、空位挪动与原地快速修改
    u0, u1 = page.team_a[0], page.team_a[1]
    page.selected = ("a", 0)
    page._on_board_cell_clicked("a", u1.row, u1.col)
    assert page.selected == ("a", 1)
    assert (page.team_a[0].row, page.team_a[0].col) == (u0.row, u0.col)  # 点另一棋子只切选中，不误换位

    page._on_board_cell_dragged("a", u0.row, u0.col, "a", u1.row, u1.col)
    assert (page.team_a[0].row, page.team_a[0].col) == (u1.row, u1.col)
    assert (page.team_a[1].row, page.team_a[1].col) == (u0.row, u0.col)

    page.selected = ("a", 0)
    empty_col = next(c for c in range(7) if all((u.row, u.col) != (2, c) for u in page.team_a))
    page._on_board_cell_clicked("a", 2, empty_col)
    assert (page.team_a[0].row, page.team_a[0].col) == (2, empty_col) and page.team_a[0].unit_id == u0.unit_id

    alt_uid = next(uid for uid in catalog.units if uid != page.team_a[0].unit_id)
    page._change_unit("a", 0, alt_uid)
    page._set_unit_star("a", 0, 3)
    assert page.team_a[0].unit_id == alt_uid and page.team_a[0].star == 3

    before_n = len(page.team_a)
    page._duplicate_unit("a", 0)
    assert len(page.team_a) == before_n + 1 and page.team_a[-1].unit_id == alt_uid

    empty_b = next(c for c in range(7) if all((u.row, u.col) != (3, c) for u in page.team_b))
    page.selected = None
    page._on_board_cell_clicked("b", 3, empty_b)
    assert page.target_cell == ("b", 3, empty_b)
    page._place_at_cell("b", alt_uid, 2, 3, empty_b, "")
    assert any((u.row, u.col, u.unit_id) == (3, empty_b, alt_uid) for u in page.team_b)

    # 3) 可视化回放帧步进、拖动跳帧与切回布阵
    if replay_available():
        assert wait_for(lambda: page.replay_panel.replay is not None, timeout=5.0)
        panel = page.replay_panel
        panel.seek_frame(min(2, len(panel.replay.frames) - 1))
        assert panel.canvas.in_replay_view is True
        assert not panel.canvas.grab().toImage().isNull()
        panel.step_by(1)
        panel.exit_replay()
        assert panel.canvas.in_replay_view is False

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


@pytest.mark.skipif(not available(), reason="未安装 tft_sim 模拟内核")
def test_tft_sim_page_optimize_positions_and_restore_baseline(window):
    catalog = parse_catalog(raw.files())
    window.c.tft.catalog = catalog
    window.set_game_mode("tft")
    page = window.tft_sim
    page.refresh()
    assert wait_for(lambda: window.c.tft_sim.latest is not None, timeout=5.0)

    orig_coords = [(u.row, u.col) for u in page.team_a]
    page.optimize_positions()
    assert wait_for(lambda: page.pos_bar.tabs is not None, timeout=6.0)
    assert "base" in page.pos_bar.tabs.buttons

    # 切回原站位必须完整还原初始坐标；手动改盘面后自动清空过期方案条
    page.pos_bar.tabs.set_current("base")
    page.pos_bar._on_tab_changed("base")
    assert [(u.row, u.col) for u in page.team_a] == orig_coords

    page._cycle_star("a", 0)
    assert page.pos_bar.tabs is None


def test_tft_sim_audit_panel_and_three_scout_slots(window, monkeypatch):
    from grandmaster.engine.tft.battle_sim import SimBoard, SimUnit
    from grandmaster.engine.tft.board_infer import InferredMatch

    catalog = parse_catalog(raw.files())
    window.c.tft.catalog = catalog
    window.set_game_mode("tft")
    page = window.tft_sim
    ids = list(catalog.units)[:4]
    page.team_a = [SimUnit(ids[0], star=2, row=0, col=3), SimUnit(ids[1], star=2, row=3, col=0)]
    page.meta_a = [None, None]
    page._after_edit(predict=False)
    assert page.audit_panel.latest is not None and len(page.audit_panel.latest.checks) == 4

    # 连续通过 enemy_next 扫描 3 家对手，依次填入对手一、对手二、对手三
    for k in range(3):
        m = InferredMatch("4-2", SimBoard((SimUnit(ids[k % len(ids)], star=2, row=0, col=k),)), SimBoard(), False, False)
        page._on_scanned(m, "enemy_next", f"已识别对手{k + 1}")
        assert page.scout.active == k
        assert len(page.scout.slots[k].units) == 1

    assert len(page.scout.filled_boards()) == 3
    page.select_scout_slot(0)
    assert page.scout.active == 0 and page.team_b[0].col == 0

    # 多对手侦查池已满 3 家时，点击优化站位自动传入 opponents 侦查池
    captured = []
    monkeypatch.setattr(window.c.tft_sim.pos, "optimize", lambda ta, tb=None, **kw: captured.append((ta, tb, kw)))
    page.optimize_positions()
    assert len(captured) == 1 and len(captured[0][2]["opponents"]) == 3

    page.clear_current_scout()
    assert len(page.scout.slots[0].units) == 0 and len(page.scout.filled_boards()) == 2
