"""云顶棋盘推断测试：伤害面板 2D 头像、左侧羁绊反推与兜底分配均产生合法 SimBoard。"""

from __future__ import annotations

import pytest

from grandmaster.data.tft.tencent import parse_catalog
from grandmaster.engine.tft.board_infer import RawPanelUnit, RawSlot, infer_match
from tests.data.tft import raw


@pytest.fixture(scope="module")
def catalog():
    return parse_catalog(raw.files())


def test_infer_match_prefers_damage_panel_units(catalog):
    ids = list(catalog.units)[:2]
    slots_a = [RawSlot(0, 3, 2), RawSlot(3, 0, 1)]
    panel = [RawPanelUnit(ids[0], 2), RawPanelUnit(ids[1], 1)]
    inferred = infer_match(catalog, None, stage="4-2", slots_a=slots_a, slots_b=[RawSlot(0, 3, 2)], panel_units=panel)
    assert inferred.exact_a is True
    assert {u.unit_id for u in inferred.team_a.units} == set(ids)
    assert len(inferred.team_b.units) == 1


def test_infer_match_solves_from_traits(catalog):
    u = next(iter(catalog.units.values()))
    tr = catalog.trait(u.traits[0])
    assert tr is not None
    inferred = infer_match(catalog, None, stage="3-2", slots_a=[RawSlot(0, 3, 2)], slots_b=[], raw_traits=[(tr.name, 1)])
    assert len(inferred.team_a.units) == 1
    picked = catalog.unit(inferred.team_a.units[0].unit_id)
    assert picked is not None and tr.id in picked.traits
