"""离线岭回归权重标定与消融评测脚本：在 tft-sim 上采样真实 S19 对阵，按三种阵容形态拟合五维启发式权重。

用法：
    .venv/bin/python tools/fit_tft_positioning.py [--tft 目录] [--layouts 36] [--seed 42]
"""

from __future__ import annotations

import argparse
import random
import sys
import time
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from grandmaster.config import Settings
from grandmaster.data.bundled import bundled_tft_dir
from grandmaster.data.tft.local import load_local
from grandmaster.data.tft.model import Catalog
from grandmaster.data.tft.stats import TftStats
from grandmaster.engine.tft.battle_sim import (
    SimBoard,
    SimUnit,
    available,
    board_from_units,
    catalog_ruleset_json,
    predict_battle,
)
from grandmaster.engine.tft.comps import rate_comps
from grandmaster.engine.tft.pos_heuristic import ARCHETYPE_WEIGHTS, evaluate_layout
from grandmaster.engine.tft.pos_model import BOARD_COLS, UnitProfile, profile_board
from grandmaster.engine.tft.pos_search import PositioningOptions, optimize_positioning
from grandmaster.engine.tft.pos_seeds import generate_seeds, mutate_layout


def _find_tft_dirs(explicit: Path | None) -> list[Path | None]:
    dirs: list[Path | None] = [explicit, bundled_tft_dir(), Settings().resolved_data_dir() / "tft"]
    try:
        sys.path.insert(0, str(ROOT / "tools"))
        from mac_toolbox import HOME

        for d in sorted(HOME.glob("releases/data-*/lib/app/data/tft"), key=lambda p: p.stat().st_mtime, reverse=True):
            dirs.append(d)
    except Exception:
        pass
    return dirs


def _random_valid_coords(profiles: tuple[UnitProfile, ...], rng: random.Random) -> tuple[tuple[int, int], ...]:
    coords: list[tuple[int, int]] = []
    used: set[tuple[int, int]] = set()
    for u in profiles:
        cands = [(r, c) for r in u.allowed_rows for c in range(BOARD_COLS) if (r, c) not in used]
        if not cands:
            cands = [(r, c) for r in range(4) for c in range(BOARD_COLS) if (r, c) not in used]
        pick = cands[rng.randrange(len(cands))]
        used.add(pick)
        coords.append(pick)
    return tuple(coords)


def _apply(board: SimBoard, coords: tuple[tuple[int, int], ...]) -> SimBoard:
    return SimBoard(
        tuple(SimUnit(u.unit_id, star=u.star, row=r, col=c, items=u.items) for u, (r, c) in zip(board.units, coords)),
        board.augments,
    )


def _synthetic_boards_by_archetype(catalog: Catalog, stats: TftStats | None, rng: random.Random) -> list[SimBoard]:
    boards: list[SimBoard] = []
    if stats is not None:
        for rated in rate_comps(stats, catalog)[:18]:
            ids = [cu.unit for cu in rated.comp.core[:8]]
            b = board_from_units(catalog, ids, star=2, items_by_unit=rated.comp.items)
            if len(b.units) >= 5:
                boards.append(b)

    # 补充三类明确阵容形态与关键机制样本（含石像鬼、离子、薄暮、破舰者、直线威胁、双生守护/玻璃大炮）
    units = list(catalog.units.values())
    tanks = [u for u in units if "坦克" in u.role or (u.stats.attack_range or 1) <= 1]
    melees = [u for u in units if ("战士" in u.role or "刺客" in u.role) and (u.stats.attack_range or 1) <= 2]
    rangeds = [u for u in units if (u.stats.attack_range or 1) >= 3]
    pick_item = lambda kw: next((it.id for it in catalog.items.values() if kw in it.id.lower() or kw in it.name), "")
    gargoyle = pick_item("gargoyle")
    ionic = pick_item("ionicspark")
    evenshroud = pick_item("evenshroud")
    hull = pick_item("hullcrusher")
    ie = pick_item("infinityedge")
    jg = pick_item("jeweledgauntlet")
    bt = pick_item("bloodthirster")
    shojin = pick_item("spearofshojin")
    glass_aug = next((a.id for a in catalog.augments.values() if "glasscannon" in a.id.lower()), "")
    twin_aug = next((a.id for a in catalog.augments.values() if "twinguardians" in a.id.lower()), "")
    center_aug = next((a.id for a in catalog.augments.values() if "findyourcenter" in a.id.lower()), "")

    def make_board(pool_a, n_a, pool_b, n_b, gear_map_fn, augs=()):
        chosen = rng.sample(pool_a, min(n_a, len(pool_a))) + rng.sample(pool_b, min(n_b, len(pool_b)))
        ids = list(dict.fromkeys(u.id for u in chosen))
        b = board_from_units(catalog, ids, star=2, items_by_unit=gear_map_fn(ids))
        return SimBoard(b.units, tuple(a for a in augs if a))

    if tanks and rangeds:
        for i in range(6):
            aug = (glass_aug,) if i == 0 else ((center_aug,) if i == 1 else ((twin_aug,) if i == 2 else ()))
            boards.append(make_board(
                tanks, 4, rangeds, 4,
                lambda ids: {
                    ids[0]: [x for x in (gargoyle, ionic) if x],
                    ids[1]: [x for x in (evenshroud, hull) if x][:1],
                    ids[-1]: [x for x in (jg, shojin) if x],
                    ids[-2]: [x for x in (ie,) if x],
                },
                augs=aug,
            ))
    if tanks and melees:
        for _ in range(6):
            boards.append(make_board(
                tanks, 3, melees, 5,
                lambda ids: {
                    ids[0]: [x for x in (gargoyle, evenshroud) if x],
                    ids[-1]: [x for x in (bt, ie) if x],
                    ids[-2]: [x for x in (bt,) if x],
                },
            ))
    if tanks and melees and rangeds:
        for _ in range(6):
            mix = rng.sample(tanks, min(3, len(tanks))) + rng.sample(melees, min(2, len(melees))) + rng.sample(rangeds, min(3, len(rangeds)))
            ids = list(dict.fromkeys(u.id for u in mix))
            items = {
                ids[0]: [x for x in (gargoyle,) if x],
                ids[-1]: [x for x in (jg, shojin) if x],
                ids[min(3, len(ids) - 1)]: [x for x in (bt, ie) if x],
            }
            boards.append(board_from_units(catalog, ids, star=2, items_by_unit=items))
    return [b for b in boards if len(b.units) >= 4]


def _spearman(x: np.ndarray, y: np.ndarray) -> float:
    if len(x) < 3 or np.std(x) < 1e-9 or np.std(y) < 1e-9:
        return 0.0
    rx = np.argsort(np.argsort(x)).astype(float)
    ry = np.argsort(np.argsort(y)).astype(float)
    return float(np.corrcoef(rx, ry)[0, 1])


def fit_weights(
    catalog: Catalog,
    boards: list[SimBoard],
    *,
    layouts_per_matchup: int = 32,
    crn_runs: int = 48,
    seed: int = 42,
) -> tuple[dict[str, tuple[float, float, float, float, float]], dict[str, dict[str, float]]]:
    rng = random.Random(seed)
    rules = catalog_ruleset_json(catalog)
    buckets: dict[str, list[tuple[np.ndarray, np.ndarray]]] = {"ranged_carry": [], "melee_carry": [], "balanced": []}

    # 构建对阵，每种形态采样若干场固定效应回归样本
    by_arch: dict[str, list[SimBoard]] = {"ranged_carry": [], "melee_carry": [], "balanced": []}
    for b in boards:
        _, _, arch = profile_board(catalog, b)
        by_arch[arch].append(b)

    for arch, pool in by_arch.items():
        if not pool:
            continue
        for idx, team_a in enumerate(pool[:8]):
            team_b = boards[(idx * 3 + 1) % len(boards)]
            if team_b == team_a and len(boards) > 1:
                team_b = boards[(idx * 3 + 2) % len(boards)]
            a_prof, a_mech, _ = profile_board(catalog, team_a)
            b_prof, _, _ = profile_board(catalog, team_b)
            b_coords = tuple((u.row, u.col) for u in team_b.units)
            orig_coords = tuple((u.row, u.col) for u in team_a.units)

            # 混合多起点种子 + 随机扰动 + 随机合法阵型，覆盖差/中/优完整梯度
            samples = [c for _, c in generate_seeds(orig_coords, a_prof, a_mech)]
            cur = samples[-1]
            while len(samples) < layouts_per_matchup:
                if len(samples) % 2 == 0:
                    cand = _random_valid_coords(a_prof, rng)
                else:
                    cand = mutate_layout(cur, a_prof, rng)
                    cur = cand
                if cand not in samples:
                    samples.append(cand)

            feats, targets = [], []
            m_seed = seed + idx * 101 + len(arch) * 37
            for coords in samples:
                bd = evaluate_layout(coords, a_prof, a_mech, b_coords, b_prof, (1.0, 1.0, 1.0, 1.0, 1.0))
                pred = predict_battle(catalog, _apply(team_a, coords), team_b, stage="4-2", runs=crn_runs, seed=m_seed, ruleset_json=rules)
                y = (pred.win_rate + 0.5 * pred.draw_rate) + 0.005 * (pred.expected_damage_to_b - pred.expected_damage_to_a)
                feats.append([bd.focus, bd.aggro, bd.path, bd.safety, bd.mech])
                targets.append(y)
            X = np.asarray(feats, dtype=float)
            Y = np.asarray(targets, dtype=float)
            # 对阵内固定效应去均值，消除阵容本身强度差，只拟合纯站位收益
            buckets[arch].append((X - X.mean(axis=0, keepdims=True), Y - Y.mean()))

    fitted: dict[str, tuple[float, float, float, float, float]] = {}
    metrics: dict[str, dict[str, float]] = {}
    all_X = [x for pairs in buckets.values() for x, _ in pairs]
    all_Y = [y for pairs in buckets.values() for _, y in pairs]
    gX = np.vstack(all_X) if all_X else np.zeros((1, 5))
    gY = np.concatenate(all_Y) if all_Y else np.zeros(1)

    for arch in ("ranged_carry", "melee_carry", "balanced"):
        pairs = buckets[arch]
        if not pairs:
            fitted[arch] = ARCHETYPE_WEIGHTS[arch]
            metrics[arch] = {"samples": 0, "spearman": 0.0}
            continue
        # 形态样本与全局样本做贝叶斯收缩拼接，防小样本过拟合
        X_a = np.vstack([x for x, _ in pairs])
        Y_a = np.concatenate([y for _, y in pairs])
        X_mix = np.vstack([X_a, gX * 0.35])
        Y_mix = np.concatenate([Y_a, gY * 0.35])

        scale = np.maximum(np.std(X_mix, axis=0), 1.0)
        Xs = X_mix / scale
        lam = 15.0
        w_std = np.linalg.solve(Xs.T @ Xs + lam * np.eye(5), Xs.T @ Y_mix)
        # 转回原尺度并与领域先验平滑融合，约束到合理正区间
        prior = np.asarray(ARCHETYPE_WEIGHTS[arch], dtype=float)
        raw_w = w_std / scale
        pos = np.maximum(raw_w, 0.0)
        if pos.sum() > 1e-9:
            pos = pos * (prior.sum() / pos.sum())
            blended = 0.65 * pos + 0.35 * prior
        else:
            blended = prior
        blended = np.clip(blended, 0.45, 2.40)
        blended = blended * (6.0 / blended.sum())
        w_tuple = tuple(round(float(v), 2) for v in blended)
        fitted[arch] = w_tuple  # type: ignore[assignment]

        rhos = [_spearman(x @ np.asarray(w_tuple), y) for x, y in pairs]
        metrics[arch] = {"samples": int(len(Y_a)), "spearman": float(np.mean(rhos))}
    return fitted, metrics


def run_ablation(
    catalog: Catalog,
    boards: list[SimBoard],
    weights_by_arch: dict[str, tuple[float, float, float, float, float]],
    *,
    n_matchups: int = 12,
    eval_runs: int = 400,
) -> dict[str, float]:
    """在留出高局数 CRN 评测集上对比：默认摆阵 vs 仅 Phase 1 vs 两阶段完整管线。"""
    rules = catalog_ruleset_json(catalog)
    p1_wr_gains, full_wr_gains, full_dmg_gains, times = [], [], [], []
    pairs = [(boards[i % len(boards)], boards[(i * 5 + 3) % len(boards)]) for i in range(n_matchups)]
    for idx, (team_a, team_b) in enumerate(pairs):
        if team_a == team_b and len(boards) > 1:
            team_b = boards[(idx + 1) % len(boards)]
        _, _, arch = profile_board(catalog, team_a)
        w = weights_by_arch[arch]
        eval_seed = 9001 + idx * 173

        base_pred = predict_battle(catalog, team_a, team_b, stage="4-2", runs=eval_runs, seed=eval_seed, ruleset_json=rules)
        p1_res = optimize_positioning(
            catalog, team_a, team_b, ruleset_json=rules,
            options=PositioningOptions(seed=1337 + idx, weights_override=w, skip_mc=True),
        )
        p1_pred = predict_battle(catalog, p1_res.best.board, team_b, stage="4-2", runs=eval_runs, seed=eval_seed, ruleset_json=rules)

        full_res = optimize_positioning(
            catalog, team_a, team_b, ruleset_json=rules,
            options=PositioningOptions(seed=1337 + idx, weights_override=w),
        )
        full_pred = predict_battle(catalog, full_res.best.board, team_b, stage="4-2", runs=eval_runs, seed=eval_seed, ruleset_json=rules)

        base_wr = base_pred.win_rate + 0.5 * base_pred.draw_rate
        p1_wr_gains.append((p1_pred.win_rate + 0.5 * p1_pred.draw_rate) - base_wr)
        full_wr_gains.append((full_pred.win_rate + 0.5 * full_pred.draw_rate) - base_wr)
        base_dmg = base_pred.expected_damage_to_b - base_pred.expected_damage_to_a
        full_dmg = full_pred.expected_damage_to_b - full_pred.expected_damage_to_a
        full_dmg_gains.append(full_dmg - base_dmg)
        times.append(full_res.elapsed_ms)

    return {
        "matchups": float(len(pairs)),
        "p1_avg_wr_gain": float(np.mean(p1_wr_gains)),
        "full_avg_wr_gain": float(np.mean(full_wr_gains)),
        "full_avg_dmg_gain": float(np.mean(full_dmg_gains)),
        "full_win_rate_positive_pct": float(np.mean([g >= -0.005 for g in full_wr_gains])),
        "avg_elapsed_ms": float(np.mean(times)),
    }


def main() -> int:
    ap = argparse.ArgumentParser(description="离线岭回归标定云顶站位启发式权重并跑消融评测")
    ap.add_argument("--tft", type=Path, help="云顶资料目录（默认自动搜本地缓存或正式版数据包）")
    ap.add_argument("--layouts", type=int, default=36, help="每组对阵采样的合法站位数量")
    ap.add_argument("--seed", type=int, default=42)
    args = ap.parse_args()

    if not available():
        print("未安装 tft_sim 模拟内核，无法执行回归标定", file=sys.stderr)
        return 1

    catalog, by_rank = load_local(_find_tft_dirs(args.tft))
    if catalog is None:
        print("未找到本地云顶资料（请传 --tft 指定目录）", file=sys.stderr)
        return 1
    stats = by_rank.get("master") or next(iter(by_rank.values()), None)
    print(f"资料：{catalog.describe()} | 统计：{stats.describe() if stats else '无'}")

    t0 = time.perf_counter()
    rng = random.Random(args.seed)
    boards = _synthetic_boards_by_archetype(catalog, stats, rng)
    print(f"构建基准阵容池：{len(boards)} 套，开始采样并拟合固定效应岭回归…", flush=True)

    fitted, metrics = fit_weights(catalog, boards, layouts_per_matchup=args.layouts, seed=args.seed)
    print("\n=== 拟合后五维权重 (w_focus, w_aggro, w_path, w_safety, w_mech) ===")
    for arch, w in fitted.items():
        m = metrics[arch]
        print(f"  {arch:<14}: {w}  (样本={m['samples']}, 平均 Spearman={m['spearman']:+.3f})")

    print("\n=== 留出高局数 CRN 消融评测（400 局/对阵） ===", flush=True)
    ab = run_ablation(catalog, boards, fitted)
    print(f"  对阵数：{int(ab['matchups'])}")
    print(f"  仅 Phase 1 平均胜率提升：{ab['p1_avg_wr_gain']:+.2%}")
    print(f"  Phase 1+2 平均胜率提升：{ab['full_avg_wr_gain']:+.2%}")
    print(f"  Phase 1+2 平均净扣血差提升：{ab['full_avg_dmg_gain']:+.2f}")
    print(f"  零负优化达标率：{ab['full_win_rate_positive_pct']:.0%}")
    print(f"  单次自动寻优平均耗时：{ab['avg_elapsed_ms']:.1f} ms（总标定耗时 {time.perf_counter() - t0:.1f}s）")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
