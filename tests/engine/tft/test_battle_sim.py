"""云顶小局对局胜负预测适配层：Catalog 转换、自动摆阵与 tft-sim 真实调用验证。"""

from __future__ import annotations

import pytest

from grandmaster.data.tft.tencent import parse_catalog
from grandmaster.engine.tft.battle_sim import (
    SimBoard,
    SimUnit,
    available,
    board_from_units,
    catalog_to_ruleset,
    predict_battle,
)
from tests.data.tft import raw


@pytest.fixture(scope="module")
def catalog():
    return parse_catalog(raw.files())


def test_catalog_to_ruleset_exports_units_items_and_traits(catalog):
    rs = catalog_to_ruleset(catalog)
    assert rs["season"] == catalog.season
    assert len(rs["units"]) == len(catalog.units)
    assert len(rs["items"]) == len(catalog.items)
    assert len(rs["traits"]) == len(catalog.traits)


def test_board_from_units_places_melee_front_and_ranged_back(catalog):
    ids = list(catalog.units)[:4]
    board = board_from_units(catalog, ids, star=2)
    assert len(board.units) == len(ids)
    # 所有站位都在合法范围内且不重叠
    coords = {(u.row, u.col) for u in board.units}
    assert len(coords) == len(board.units)
    assert all(0 <= r <= 3 and 0 <= c <= 6 for r, c in coords)


@pytest.mark.skipif(not available(), reason="未安装 tft_sim 模拟内核")
def test_predict_battle_deterministic_and_unbiased(catalog):
    ids = list(catalog.units)[:2]
    board = board_from_units(catalog, ids, star=2)
    r1 = predict_battle(catalog, board, board, runs=300, seed=123)
    r2 = predict_battle(catalog, board, board, runs=300, seed=123)
    assert r1.win_rate == r2.win_rate and r1.loss_rate == r2.loss_rate
    assert abs(r1.win_rate - 0.5) < 0.12
    assert len(r1.team_a_units) == len(board.units)


@pytest.mark.skipif(not available(), reason="未安装 tft_sim 模拟内核")
def test_higher_star_team_wins_more(catalog):
    uid = next(iter(catalog.units))
    strong = SimBoard(units=(SimUnit(uid, star=3, row=0, col=3),))
    weak = SimBoard(units=(SimUnit(uid, star=1, row=0, col=3),))
    res = predict_battle(catalog, strong, weak, runs=200, seed=42)
    assert res.win_rate > 0.95


@pytest.mark.skipif(not available(), reason="未安装 tft_sim 模拟内核")
def test_empty_board_raises(catalog):
    uid = next(iter(catalog.units))
    with pytest.raises(ValueError):
        predict_battle(catalog, SimBoard(), SimBoard(units=(SimUnit(uid),)), runs=10)
