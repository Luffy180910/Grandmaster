"""云顶实时预测与单局回放服务：后台线程计算并通过信号回到主线程。"""

from __future__ import annotations

import pytest

pytest.importorskip("PySide6")

from grandmaster.data.tft.tencent import parse_catalog
from grandmaster.engine.tft.battle_sim import SimBoard, available, board_from_units, replay_available
from tests.data.tft import raw
from tests.helpers import wait_for


@pytest.mark.skipif(not available(), reason="未安装 tft_sim 模拟内核")
def test_simulator_emits_prediction_and_replay_on_main_thread(controller):
    catalog = parse_catalog(raw.files())
    controller.tft.catalog = catalog
    board = board_from_units(catalog, list(catalog.units)[:2], star=2)

    got, replays = [], []
    controller.tft_sim.predicted.connect(got.append)
    controller.tft_sim.replayChanged.connect(lambda rep, mode: replays.append((rep, mode)))
    controller.tft_sim.predict(board, board, runs=200, seed=7)
    assert wait_for(lambda: bool(got) and bool(replays), timeout=5.0)
    assert got[0].runs == 200
    assert controller.tft_sim.latest is got[0]
    if replay_available():
        assert replays[0][0] is not None and replays[0][1] == "representative"
        replays.clear()
        controller.tft_sim.request_replay("team_a")
        assert wait_for(lambda: bool(replays), timeout=5.0)
        assert replays[0][0] is not None


def test_simulator_reports_error_when_board_empty(controller):
    controller.tft.catalog = parse_catalog(raw.files())
    errors = []
    controller.tft_sim.failed.connect(errors.append)
    controller.tft_sim.predict(SimBoard(), SimBoard(), runs=100)
    assert errors
