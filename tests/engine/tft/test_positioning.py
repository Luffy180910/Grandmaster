"""云顶两阶段自动站位引擎测试：even-r 几何、位掩码 BFS、五维启发式、机制约束与两级 CRN 防负优化。"""

from __future__ import annotations

import pytest

from grandmaster.data.tft.model import Augment, Catalog, Item, Unit, UnitStats
from grandmaster.data.tft.tencent import parse_catalog
from grandmaster.engine.tft.battle_sim import BattlePrediction, SimBoard, SimUnit, available, board_from_units
from grandmaster.engine.tft.pos_heuristic import evaluate_layout
from grandmaster.engine.tft.pos_model import (
    BOARD_COLS,
    DIST_TABLE,
    NEIGHBORS,
    BoardMechanics,
    UnitProfile,
    bfs_steps_to_attack,
    cell_index,
    hex_distance,
    local_to_global,
    profile_board,
)
from grandmaster.engine.tft.pos_search import PositioningOptions, optimize_positioning
from tests.data.tft import raw


def _unit_profile(idx: int, role: str, *, rng: int = 1, ehp: float = 1800.0, dps: float = 200.0, **kw) -> UnitProfile:
    return UnitProfile(
        index=idx, unit_id=f"U{idx}", name=f"弈子{idx}", star=2, cost=4, items=(),
        role=role, sim_role="tank" if "tank" in role else "marksman",
        attack_range=rng, ehp=ehp, dps=dps, **kw,
    )


def test_even_r_neighbors_and_distance_match_hex_geometry():
    # 每个邻格与中心点的 even-r 距离必须严格等于 1，且邻接关系对称
    for idx, nbrs in enumerate(NEIGHBORS):
        for nb in nbrs:
            assert DIST_TABLE[idx][nb] == 1
            assert idx in NEIGHBORS[nb]
    # 偶数行 (4, 3) 朝敌方相邻应为 (3, 3) 与 (3, 4)
    assert hex_distance(4, 3, 3, 3) == 1
    assert hex_distance(4, 3, 3, 4) == 1
    assert hex_distance(4, 3, 3, 2) == 2


def test_bfs_detects_detour_and_complete_deadlock():
    start = cell_index(*local_to_global("a", 1, 3))  # (5, 3)
    target = cell_index(*local_to_global("b", 0, 3))  # (3, 3)
    free_steps = bfs_steps_to_attack(start, target, attack_range=1, occupied_mask=(1 << start) | (1 << target))
    assert free_steps == 1

    # 堵住 (5,3) 周围全部 6 个邻格，必须判死锁 (-1)
    blocked = (1 << start) | (1 << target)
    for nb in NEIGHBORS[start]:
        blocked |= 1 << nb
    assert bfs_steps_to_attack(start, target, attack_range=1, occupied_mask=blocked) == -1


def test_heuristic_rewards_line_dodge_farthest_bait_and_positional_mechanics():
    allies = (
        _unit_profile(0, "main_tank", rng=1, ehp=3500.0, dps=80.0, has_gargoyle=True, has_hullcrusher=True),
        _unit_profile(1, "melee_carry", rng=1, ehp=1800.0, dps=360.0),
        _unit_profile(2, "ranged_carry", rng=4, ehp=1100.0, dps=520.0),
        _unit_profile(3, "bait", rng=4, ehp=900.0, dps=90.0),
    )
    enemies = (
        _unit_profile(0, "main_tank", rng=1, ehp=3200.0, dps=90.0),
        _unit_profile(1, "ranged_carry", rng=4, ehp=1000.0, dps=450.0, is_line_threat=True, targets_farthest=True),
    )
    enemy_coords = ((0, 3), (3, 0))  # 旋转 180° 后敌方直线/锁最远 C 位在全局 (0, 6) 右侧
    mechs = BoardMechanics(glass_cannon=True, find_your_center=True)

    # 好阵型：主坦居中 (0,3) 孤立吃破舰者+找到中心；主C放左下角 (3,0) 大列差避开敌方 x=6；挂件放最远格
    # 注：敌方在 (0, 6)，己方最远在 (7, 0) 即 local (3, 0)，所以此处把挂件放 (3, 0) 钓鱼、主C放 (3, 1) 同样远离 x=6
    good = evaluate_layout(((0, 3), (1, 1), (3, 1), (3, 0)), allies, mechs, enemy_coords, enemies)
    # 差阵型：主坦和战士贴在一起破坏破舰者，且主C站 (2, 6) 正吃敌方 x=6 直线威胁又没踩玻璃大炮底排
    bad = evaluate_layout(((0, 2), (0, 3), (2, 6), (3, 5)), allies, mechs, enemy_coords, enemies)

    assert good.safety > bad.safety
    assert good.mech > bad.mech
    assert good.total > bad.total
    assert good.bait_caught_farthest is True
    assert "破舰者孤立触发加成" in good.mech_hits


def test_ranged_bait_stays_in_back_rows():
    # 验证射程 >= 3 的无装低费挂件绝不会被分配前排合法行
    stats = UnitStats((700, 1260, 2268), (50, 75, 112), 25, 25, 0.7, 4, 0, 80)
    tank_stats = UnitStats((1200, 2160, 3888), (60, 90, 135), 50, 50, 0.6, 1, 0, 90)
    cat = Catalog(
        season="2026.S19", patch="16.24", updated="2026-12-28",
        units={
            "T1": Unit("T1", "主坦", 4, (), "坦克", "盾", "护盾", tank_stats),
            "C1": Unit("C1", "主射", 4, (), "射手", "箭", "物理伤害", stats),
            "C2": Unit("C2", "副射", 3, (), "术师", "球", "魔法伤害", stats),
            "C3": Unit("C3", "挂件射", 1, (), "专家", "光", "治疗", UnitStats((500, 900, 1600), (35, 52, 78), 20, 20, 0.6, 4, 0, 100)),
            "T2": Unit("T2", "副坦", 3, (), "坦克", "盾", "护盾", tank_stats),
        },
        traits={}, items={"IE": Item("IE", "无尽", 2, "暴击")}, augments={},
    )
    board = SimBoard((
        SimUnit("T1", 2, 0, 3), SimUnit("T2", 2, 0, 2),
        SimUnit("C1", 2, 3, 0, ("IE",)), SimUnit("C2", 2, 3, 2, ("IE",)), SimUnit("C3", 1, 3, 6),
    ))
    profiles, _, _ = profile_board(cat, board)
    bait = next(u for u in profiles if u.unit_id == "C3")
    assert bait.role == "bait"
    assert bait.allowed_rows == (2, 3)


def test_optimize_positioning_zero_regression_and_blind_meta_pool():
    cat = parse_catalog(raw.files())
    ids = list(cat.units)[:6]
    team_a = board_from_units(cat, ids[:4], star=2)
    team_b = board_from_units(cat, ids[2:6], star=2)
    orig_coords = tuple((u.row, u.col) for u in team_a.units)

    def fake_sim_favoring_baseline(_cat, a: SimBoard, _b: SimBoard, _stage: str, runs: int, _seed: int, _rules: str) -> BattlePrediction:
        is_orig = tuple((u.row, u.col) for u in a.units) == orig_coords
        wr = 0.85 if is_orig else 0.45
        return BattlePrediction(
            runs=runs, elapsed_ms=0.5, win_rate=wr, loss_rate=1.0 - wr, draw_rate=0.0,
            avg_duration_s=15.0, overtime_rate=0.0, team_a_survivors=3.0 if is_orig else 1.0,
            team_b_survivors=0.5 if is_orig else 2.5, expected_damage_to_a=2.0 if is_orig else 8.0,
            expected_damage_to_b=10.0 if is_orig else 4.0, team_a_units=(), team_b_units=(),
        )

    opts = PositioningOptions(sa_iterations=40, top_k=6, crn_stage1_runs=16, crn_stage2_runs=32, seed=7)
    res = optimize_positioning(cat, team_a, team_b, options=opts, sim_fn=fake_sim_favoring_baseline)
    assert res.improved is False
    assert res.best.is_baseline is True
    assert tuple((u.row, u.col) for u in res.best.board.units) == orig_coords
    assert len(res.candidates) >= 1

    # 敌方为空时应自动走假想敌热门阵容池并保持合法无重叠坐标
    blind = optimize_positioning(cat, team_a, None, options=opts, sim_fn=fake_sim_favoring_baseline)
    assert blind.mode == "vs_meta_pool"
    assert len(blind.opponent_labels) >= 1
    for cand in blind.candidates:
        cells = [(u.row, u.col) for u in cand.board.units]
        assert len(cells) == len(set(cells))
        assert all(0 <= r < 4 and 0 <= c < BOARD_COLS for r, c in cells)


@pytest.mark.skipif(not available(), reason="未安装 tft_sim 模拟内核")
def test_optimize_positioning_end_to_end_deterministic_with_tft_sim():
    cat = parse_catalog(raw.files())
    ids = list(cat.units)[:6]
    team_a = board_from_units(cat, ids[:4], star=2)
    team_b = board_from_units(cat, ids[2:6], star=2)
    opts = PositioningOptions(sa_iterations=60, top_k=6, crn_stage1_runs=24, crn_stage2_runs=64, seed=42)
    r1 = optimize_positioning(cat, team_a, team_b, options=opts)
    r2 = optimize_positioning(cat, team_a, team_b, options=opts)
    assert r1.best.win_rate == r2.best.win_rate
    assert [(u.row, u.col) for u in r1.best.board.units] == [(u.row, u.col) for u in r2.best.board.units]
    assert r1.best.composite_score >= r1.baseline.composite_score
