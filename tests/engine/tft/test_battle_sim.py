"""云顶小局对局胜负预测适配层：v2 规则集导出、羁绊/装备/符文机制、自动摆阵与单局帧级回放验证。"""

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
    replay_available,
    simulate_replay,
)
from tests.data.tft import raw


@pytest.fixture(scope="module")
def catalog():
    return parse_catalog(raw.files())


def test_catalog_to_ruleset_exports_v2_units_items_traits_and_skills(catalog):
    rs = catalog_to_ruleset(catalog)
    assert rs["season"] == catalog.season
    assert len(rs["units"]) == len(catalog.units)
    assert len(rs["items"]) == len(catalog.items)
    assert len(rs["traits"]) == len(catalog.traits)
    ahri = next(u for u in rs["units"] if u["id"] == "DA_Ahri19")
    assert ahri["role"] == "caster"
    assert ahri["skill_v2"] is not None
    ie = next(it for it in rs["items"] if it["id"] == "DA_InfinityEdge")
    assert ie["stats"]["spell_crit"] is True and ie["stats"]["ad_pct"] >= 0.35
    arcanist = next(tr for tr in rs["traits"] if tr["id"] == "DA_Arcanist19")
    assert any(bp["team_stats"]["ap"] > 0 for bp in arcanist["breakpoints"])


def test_board_from_units_places_melee_front_and_ranged_back(catalog):
    ids = list(catalog.units)[:4]
    board = board_from_units(catalog, ids, star=2)
    assert len(board.units) == len(ids)
    coords = {(u.row, u.col) for u in board.units}
    assert len(coords) == len(board.units)
    assert all(0 <= r <= 3 and 0 <= c <= 6 for r, c in coords)


@pytest.mark.skipif(not available(), reason="未安装 tft_sim 模拟内核")
def test_predict_battle_deterministic_unbiased_and_summarizes_traits(catalog):
    ids = ["DA_Leona19", "DA_Ahri19", "DA_Seraphine19"]
    board = board_from_units(catalog, ids, star=2)
    r1 = predict_battle(catalog, board, board, runs=300, seed=123)
    r2 = predict_battle(catalog, board, board, runs=300, seed=123)
    assert r1.win_rate == r2.win_rate and r1.loss_rate == r2.loss_rate
    assert abs(r1.win_rate - 0.5) < 0.12
    assert len(r1.team_a_units) == len(board.units)
    assert any(t.name == "K/DA" and t.active_breakpoint == 3 for t in r1.team_a_traits)
    assert any(t.name == "法师" and t.active_breakpoint == 2 for t in r1.team_a_traits)


@pytest.mark.skipif(not available(), reason="未安装 tft_sim 模拟内核")
def test_higher_star_and_items_and_combat_augments_increase_strength(catalog):
    uid = "DA_Ahri19"
    strong = SimBoard(units=(SimUnit(uid, star=3, row=0, col=3),))
    weak = SimBoard(units=(SimUnit(uid, star=1, row=0, col=3),))
    assert predict_battle(catalog, strong, weak, runs=200, seed=42).win_rate > 0.95

    # 带无尽之刃与纹章激活羁绊显著强于白板镜像
    geared = SimBoard(
        units=(
            SimUnit("DA_Leona19", star=2, row=0, col=3, items=("DA_Arcanist19_Emblem",)),
            SimUnit("DA_Ahri19", star=2, row=3, col=3, items=("DA_InfinityEdge",)),
        ),
    )
    naked = SimBoard(
        units=(
            SimUnit("DA_Leona19", star=2, row=0, col=3),
            SimUnit("DA_Ahri19", star=2, row=3, col=3),
        ),
    )
    res = predict_battle(catalog, geared, naked, runs=300, seed=19)
    assert res.win_rate > 0.75
    assert any(t.name == "法师" and t.count == 2 for t in res.team_a_traits)


@pytest.mark.skipif(not replay_available(), reason="未安装支持帧级回放的 tft_sim v0.2+")
def test_simulate_replay_exports_frames_positions_and_events(catalog):
    team_a = SimBoard((
        SimUnit("DA_Leona19", star=2, row=0, col=2),
        SimUnit("DA_Ahri19", star=2, row=3, col=1, items=("DA_InfinityEdge",)),
    ))
    team_b = SimBoard((
        SimUnit("DA_Seraphine19", star=2, row=3, col=5),
    ))
    pred = predict_battle(catalog, team_a, team_b, runs=100, seed=42)
    rep = simulate_replay(catalog, team_a, team_b, seed=pred.seeds.representative, sample_ticks=2)
    assert rep is not None
    assert rep.winner in ("team_a", "team_b", "draw")
    assert len(rep.units) == 3
    assert len(rep.frames) >= 3
    assert rep.frames[0].tick == 0
    assert all(u.hp > 100 for u in rep.frames[0].units)
    assert any(ev.kind in ("cast", "kill") for ev in rep.key_events)


@pytest.mark.skipif(not available(), reason="未安装 tft_sim 模拟内核")
def test_empty_board_raises(catalog):
    uid = next(iter(catalog.units))
    with pytest.raises(ValueError):
        predict_battle(catalog, SimBoard(), SimBoard(units=(SimUnit(uid),)), runs=10)


def test_s19_calibrated_curated_skills():
    from grandmaster.engine.tft.sim_s19_units import s19_curated_skill_v2

    viego = s19_curated_skill_v2("daviego")
    assert viego and viego["effects"][0]["hits"][0] >= 10
    sett = s19_curated_skill_v2("dasett")
    assert sett and sett["passives"][0]["bonus_max_hp_pct"] == [0.30, 0.30, 0.30]
    senna = s19_curated_skill_v2("dasenna")
    assert senna and senna["nth_cast_every"] == [2, 2, 2]
    samira = s19_curated_skill_v2("dasamira")
    assert samira and samira["effects"][0]["damage_type"] == "physical" and samira["effects"][0]["hits"] == [10, 10, 10]
    gragas = s19_curated_skill_v2("dagragas")
    assert gragas and gragas["effects"][0]["base"][0] >= 350.0 and any(e["kind"] == "empower_attacks" for e in gragas["effects"])
