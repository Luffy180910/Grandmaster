"""云顶两阶段自动站位搜索引擎：多起点约束模拟退火 + 核心偏移多样性过滤 + 两级 CRN 蒙特卡洛终审。"""

from __future__ import annotations

import math
import random
import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass

from grandmaster.data.tft.model import Catalog
from grandmaster.data.tft.stats import TftStats
from grandmaster.engine.tft.battle_sim import (
    BattlePrediction,
    SimBoard,
    SimUnit,
    available,
    catalog_ruleset_json,
    predict_battle,
)
from grandmaster.engine.tft.pos_heuristic import (
    ARCHETYPE_WEIGHTS,
    HeuristicBreakdown,
    evaluate_layout,
    explain_improvement,
)
from grandmaster.engine.tft.pos_model import (
    DIST_TABLE,
    BoardMechanics,
    UnitProfile,
    cell_index,
    local_to_global,
    profile_board,
)
from grandmaster.engine.tft.pos_seeds import Coords, build_meta_opponents, generate_seeds, mutate_layout

SimFn = Callable[[Catalog, SimBoard, SimBoard, str, int, int, str], BattlePrediction]
ProgressFn = Callable[[SimBoard, float, str], None]
_LABELS = ("方案一", "方案二", "方案三", "方案四", "方案五")


@dataclass(frozen=True)
class PositioningOptions:
    stage: str = "4-2"
    sa_iterations: int = 180
    top_k: int = 12
    finalists_k: int = 3
    crn_stage1_runs: int = 64
    crn_stage2_runs: int = 256
    seed: int = 1337
    damage_weight: float = 0.005
    weights_override: tuple[float, float, float, float, float] | None = None
    skip_mc: bool = False


@dataclass(frozen=True)
class PositioningCandidate:
    label: str
    board: SimBoard
    win_rate: float
    expected_damage_diff: float
    survivor_diff: float
    composite_score: float
    heuristic_score: float
    win_delta: float
    damage_delta: float
    reason: str
    is_baseline: bool = False
    opponent_win_rates: tuple[tuple[str, float], ...] = ()


@dataclass(frozen=True)
class PositioningResult:
    baseline: PositioningCandidate
    candidates: tuple[PositioningCandidate, ...]
    best: PositioningCandidate
    improved: bool
    archetype: str
    mode: str  # "vs_enemy" | "vs_scout_pool" | "vs_meta_pool"
    opponent_labels: tuple[str, ...]
    elapsed_ms: float
    evaluated_layouts: int


def _apply_coords(board: SimBoard, coords: Sequence[tuple[int, int]]) -> SimBoard:
    units = tuple(SimUnit(u.unit_id, star=u.star, row=r, col=c, items=u.items) for u, (r, c) in zip(board.units, coords))
    return SimBoard(units=units, augments=board.augments)


def _coords_of(board: SimBoard) -> Coords:
    return tuple((u.row, u.col) for u in board.units)


def _eval_multi_opponent(
    ally_coords: Coords,
    ally_profiles: Sequence[UnitProfile],
    ally_mechs: BoardMechanics,
    opponents: Sequence[tuple[str, Coords, tuple[UnitProfile, ...]]],
    weights: tuple[float, float, float, float, float],
) -> tuple[float, HeuristicBreakdown]:
    total = 0.0
    first_bd: HeuristicBreakdown | None = None
    for _, e_coords, e_profs in opponents:
        bd = evaluate_layout(ally_coords, ally_profiles, ally_mechs, e_coords, e_profs, weights)
        total += bd.total
        if first_bd is None:
            first_bd = bd
    avg = total / max(1, len(opponents))
    assert first_bd is not None
    return avg, HeuristicBreakdown(**{**first_bd.__dict__, "total": avg})


def _is_diverse(cand: Coords, selected: Sequence[Coords], mc_idx: int, mt_idx: int | None, strict: bool) -> bool:
    n = len(cand)
    min_ham = max(3, n // 2) if strict else min(2, n)
    mc_cell = cell_index(*local_to_global("a", *cand[mc_idx]))
    mt_cell = cell_index(*local_to_global("a", *cand[mt_idx])) if mt_idx is not None else -1
    for prev in selected:
        ham = sum(1 for a, b in zip(cand, prev) if a != b)
        if ham == 0 or (not strict and ham < min_ham):
            return False
        if strict:
            mc_shift = DIST_TABLE[mc_cell][cell_index(*local_to_global("a", *prev[mc_idx]))]
            mt_shift = DIST_TABLE[mt_cell][cell_index(*local_to_global("a", *prev[mt_idx]))] if mt_idx is not None else 0
            if mc_shift < 2 and mt_shift < 2 and ham < min_ham:
                return False
    return True


def _select_diverse_top_k(
    pool: dict[Coords, tuple[float, HeuristicBreakdown]],
    baseline: Coords,
    top_k: int,
    mc_idx: int,
    mt_idx: int | None,
) -> list[tuple[Coords, float, HeuristicBreakdown]]:
    ranked = sorted(((c, sc, bd) for c, (sc, bd) in pool.items() if c != baseline), key=lambda x: -x[1])
    picked: list[tuple[Coords, float, HeuristicBreakdown]] = []
    chosen: list[Coords] = [baseline]
    for strict in (True, False):
        for item in ranked:
            if len(picked) >= top_k:
                break
            if item[0] not in chosen and _is_diverse(item[0], chosen, mc_idx, mt_idx, strict):
                picked.append(item)
                chosen.append(item[0])
    return picked


def _eval_crn(
    catalog: Catalog,
    ally_board: SimBoard,
    enemy_boards: Sequence[SimBoard],
    stage: str,
    total_runs: int,
    seed: int,
    ruleset_json: str,
    damage_weight: float,
    sim_fn: SimFn,
    opp_labels: Sequence[str] = (),
) -> tuple[float, float, float, float, tuple[tuple[str, float], ...]]:
    n_opp = len(enemy_boards)
    per_opp = max(12, total_runs // max(1, n_opp))
    wr_s = dmg_s = surv_s = 0.0
    per_rates: list[tuple[str, float]] = []
    for idx, eb in enumerate(enemy_boards):
        pred = sim_fn(catalog, ally_board, eb, stage, per_opp, seed + idx * 997, ruleset_json)
        eff_wr = pred.win_rate + 0.5 * pred.draw_rate
        wr_s += eff_wr
        dmg_s += pred.expected_damage_to_b - pred.expected_damage_to_a
        surv_s += pred.team_a_survivors - pred.team_b_survivors
        lbl = opp_labels[idx] if idx < len(opp_labels) else f"对手{idx + 1}"
        per_rates.append((lbl, eff_wr))
    wr, dmg, surv = wr_s / n_opp, dmg_s / n_opp, surv_s / n_opp
    return wr, dmg, surv, wr + damage_weight * dmg, tuple(per_rates)


def _default_sim(
    catalog: Catalog, team_a: SimBoard, team_b: SimBoard, stage: str, runs: int, seed: int, ruleset_json: str,
) -> BattlePrediction:
    return predict_battle(catalog, team_a, team_b, stage=stage, runs=runs, seed=seed, ruleset_json=ruleset_json)


def optimize_positioning(
    catalog: Catalog,
    team_a: SimBoard,
    team_b: SimBoard | None = None,
    *,
    opponents: Sequence[tuple[str, SimBoard]] | None = None,
    stats: TftStats | None = None,
    options: PositioningOptions | None = None,
    ruleset_json: str | None = None,
    sim_fn: SimFn | None = None,
    on_progress: ProgressFn | None = None,
) -> PositioningResult:
    """运行两阶段自动站位寻优，返回原站位基准、Top-3 多样化候选方案与最优结果。

    - 若传入非空 ``opponents``（潜在侦查对手池，如 2~3 名对手），对全部对手做综合期望胜率寻优（``vs_scout_pool``）；
    - 否则若 ``team_b`` 非空，对位当前敌方（``vs_enemy``）；
    - 都为空时自动对阵当前段位热门阵容池（``vs_meta_pool``）。
    """
    if not team_a.units:
        raise ValueError("己方至少需要上阵 1 名弈子才能优化站位")

    t0 = time.perf_counter()
    opts = options or PositioningOptions()
    ally_profs, ally_mechs, archetype = profile_board(catalog, team_a)
    weights = opts.weights_override or ARCHETYPE_WEIGHTS.get(archetype, ARCHETYPE_WEIGHTS["balanced"])

    valid_pool = [(name, b) for name, b in (opponents or ()) if b.units]
    if len(valid_pool) >= 2:
        mode, raw_opps = "vs_scout_pool", valid_pool
    elif len(valid_pool) == 1:
        mode, raw_opps = "vs_enemy", valid_pool
    elif team_b is not None and team_b.units:
        mode, raw_opps = "vs_enemy", [("当前敌方", team_b)]
    else:
        mode = "vs_meta_pool"
        raw_opps = build_meta_opponents(catalog, stats, ally_count=len(team_a.units), top_n=3)

    opp_labels = tuple(name for name, _ in raw_opps)
    opp_boards = [b for _, b in raw_opps]
    opp_compiled = [(name, _coords_of(b), profile_board(catalog, b)[0]) for name, b in raw_opps]

    base_coords = _coords_of(team_a)
    base_h, base_bd = _eval_multi_opponent(base_coords, ally_profs, ally_mechs, opp_compiled, weights)
    pool: dict[Coords, tuple[float, HeuristicBreakdown]] = {base_coords: (base_h, base_bd)}

    # --- Phase 1: 多起点约束模拟退火 ---
    rng = random.Random(opts.seed)
    evaluated, best_h, emitted = 1, base_h, 0
    for seed_name, start_coords in generate_seeds(base_coords, ally_profs, ally_mechs):
        cur = start_coords
        cur_sc, cur_bd = pool.get(cur) or _eval_multi_opponent(cur, ally_profs, ally_mechs, opp_compiled, weights)
        if cur not in pool:
            pool[cur] = (cur_sc, cur_bd)
            evaluated += 1
        if cur_sc > best_h + 1.0 and on_progress is not None and emitted < 5:
            best_h, emitted = cur_sc, emitted + 1
            on_progress(_apply_coords(team_a, cur), cur_sc, f"探索{seed_name}")

        temp = 16.0
        for _ in range(opts.sa_iterations):
            cand = mutate_layout(cur, ally_profs, rng)
            if cand != cur:
                if cand in pool:
                    nxt_sc, nxt_bd = pool[cand]
                else:
                    nxt_sc, nxt_bd = _eval_multi_opponent(cand, ally_profs, ally_mechs, opp_compiled, weights)
                    evaluated += 1
                delta = nxt_sc - cur_sc
                if delta > 0.0 or (temp > 1e-4 and math.exp(max(-40.0, delta / temp)) > rng.random()):
                    cur, cur_sc, cur_bd = cand, nxt_sc, nxt_bd
                    pool.setdefault(cur, (cur_sc, cur_bd))
                    if cur_sc > best_h + 3.0 and on_progress is not None and emitted < 6:
                        best_h, emitted = cur_sc, emitted + 1
                        on_progress(_apply_coords(team_a, cur), cur_sc, "微调聚怪与寻路通道")
            temp *= 0.985

    diverse = _select_diverse_top_k(pool, base_coords, opts.top_k, base_bd.main_carry_idx, base_bd.main_tank_idx)
    use_mc = (not opts.skip_mc) and (sim_fn is not None or available())
    if not use_mc:
        base_c = PositioningCandidate("原站位", team_a, 0.0, 0.0, 0.0, base_h, base_h, 0.0, 0.0, "当前原站位基准", True)
        top_c = tuple(
            PositioningCandidate(
                _LABELS[i] if i < len(_LABELS) else f"方案{i + 1}", _apply_coords(team_a, c),
                0.0, 0.0, 0.0, sc, sc, 0.0, 0.0, explain_improvement(base_bd, bd, ally_profs, base_coords, c),
            )
            for i, (c, sc, bd) in enumerate(diverse[: opts.finalists_k])
        )
        best = top_c[0] if (top_c and top_c[0].heuristic_score > base_h + 1e-6) else base_c
        return PositioningResult(base_c, top_c, best, not best.is_baseline, archetype, mode, opp_labels, (time.perf_counter() - t0) * 1000.0, evaluated)

    # --- Phase 2: 两级 CRN 蒙特卡洛终审（零负优化原站位同种子保底） ---
    runner = sim_fn or _default_sim
    rules = ruleset_json if ruleset_json is not None else catalog_ruleset_json(catalog)
    if on_progress is not None and diverse:
        on_progress(_apply_coords(team_a, diverse[0][0]), diverse[0][1], "蒙特卡洛实战终审")

    stage1 = [
        (coords, h_sc, bd, _eval_crn(catalog, _apply_coords(team_a, coords), opp_boards, opts.stage, opts.crn_stage1_runs, opts.seed, rules, opts.damage_weight, runner)[3])
        for coords, h_sc, bd in diverse
    ]
    stage1.sort(key=lambda x: (-x[3], -x[1]))
    promoted = stage1[: max(1, opts.finalists_k)]

    s2_seed = opts.seed + 7919
    b_wr, b_dmg, b_surv, b_comp, b_rates = _eval_crn(
        catalog, team_a, opp_boards, opts.stage, opts.crn_stage2_runs, s2_seed, rules, opts.damage_weight, runner, opp_labels,
    )
    base_c = PositioningCandidate("原站位", team_a, b_wr, b_dmg, b_surv, b_comp, base_h, 0.0, 0.0, "当前原站位基准", True, b_rates)

    stage2 = [
        (coords, h_sc, bd, *_eval_crn(catalog, _apply_coords(team_a, coords), opp_boards, opts.stage, opts.crn_stage2_runs, s2_seed, rules, opts.damage_weight, runner, opp_labels))
        for coords, h_sc, bd, _ in promoted
    ]
    stage2.sort(key=lambda x: (-x[6], -x[3], -x[1]))

    final_c = tuple(
        PositioningCandidate(
            _LABELS[i] if i < len(_LABELS) else f"方案{i + 1}", _apply_coords(team_a, c),
            wr, dmg, surv, comp, h_sc, wr - b_wr, dmg - b_dmg,
            explain_improvement(base_bd, bd, ally_profs, base_coords, c), False, rates,
        )
        for i, (c, h_sc, bd, wr, dmg, surv, comp, rates) in enumerate(stage2)
    )
    best = final_c[0] if (final_c and final_c[0].composite_score > base_c.composite_score + 5e-4) else base_c
    return PositioningResult(base_c, final_c, best, not best.is_baseline, archetype, mode, opp_labels, (time.perf_counter() - t0) * 1000.0, evaluated)
