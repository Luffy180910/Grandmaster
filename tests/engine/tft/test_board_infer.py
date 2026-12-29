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


def test_visual_confident_locks_duplicate_units_and_flags_uncertain_slots(catalog):
    """高置信视觉槽位直接锁定（支持场上多个同名弈子），低置信槽位标为待确认并带 Top-3 候选。"""
    ids = list(catalog.units)[:4]
    slots_b = [
        RawSlot(0, 2, 2, visual=((ids[0], 0.72), (ids[1], 0.30)), visual_confident=True),
        RawSlot(0, 4, 2, visual=((ids[0], 0.69), (ids[2], 0.31)), visual_confident=True),
        RawSlot(3, 1, 1, visual=((ids[3], 0.38), (ids[1], 0.35)), visual_confident=False),
    ]
    inferred = infer_match(catalog, None, stage="6-1", slots_a=[], slots_b=slots_b)
    assert [u.unit_id for u in inferred.team_b.units[:2]] == [ids[0], ids[0]]
    assert inferred.meta_b[0].confident is True and inferred.meta_b[1].confident is True
    assert inferred.meta_b[2].confident is False and len(inferred.meta_b[2].candidates) == 3
    assert inferred.meta_b[2].candidates[0][0] == ids[3]


def test_scouting_enemy_uses_left_traits_with_visual_priors(catalog):
    """侦查对手棋盘（仅敌方槽位 + 左侧羁绊）时，左侧羁绊也能与视觉分数一起求解对手弈子。"""
    u = next(iter(catalog.units.values()))
    tr = catalog.trait(u.traits[0])
    assert tr is not None
    slot = RawSlot(1, 2, 2, visual=((u.id, 0.45),), visual_confident=False)
    inferred = infer_match(catalog, None, stage="4-2", slots_a=[], slots_b=[slot], raw_traits=[(tr.name, 1)])
    assert inferred.team_b.units[0].unit_id == u.id
