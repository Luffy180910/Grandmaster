"""云顶自动站位命令行入口：``grandmaster tft pos --a 弈子列表 [--b 敌方列表]``。"""

from __future__ import annotations

from grandmaster.data.tft.model import Catalog
from grandmaster.data.tft.stats import TftStats
from grandmaster.engine.tft.battle_sim import SimBoard, board_from_units
from grandmaster.engine.tft.pos_search import PositioningOptions, optimize_positioning


def _resolve_units(catalog: Catalog, spec: str) -> list[str]:
    ids: list[str] = []
    for raw in (p.strip() for p in spec.split(",") if p.strip()):
        found = catalog.unit(raw) or (catalog.units_named(raw)[0] if catalog.units_named(raw) else None)
        if found is None:
            raise SystemExit(f"找不到弈子「{raw}」")
        ids.append(found.id)
    return ids


def _format_half_board(catalog: Catalog, board: SimBoard) -> str:
    grid = [["  ·  " for _ in range(7)] for _ in range(4)]
    for u in board.units:
        if 0 <= u.row < 4 and 0 <= u.col < 7:
            found = catalog.unit(u.unit_id)
            name = (found.name if found else u.unit_id)[:3]
            grid[u.row][u.col] = f"{name:<3}★{u.star}"
    lines = []
    for r in range(4):
        indent = "  " if (r % 2 == 0) else ""
        lines.append(f"  第{r + 1}排 {indent}" + " | ".join(grid[r]))
    return "\n".join(lines)


def cmd_pos(args, catalog: Catalog, stats: TftStats | None) -> int:
    team_a = board_from_units(catalog, _resolve_units(catalog, args.a), star=args.star)
    team_b = board_from_units(catalog, _resolve_units(catalog, args.b), star=args.star) if args.b else None
    opts = PositioningOptions(stage=args.stage, seed=args.seed, skip_mc=bool(args.heuristic_only))
    res = optimize_positioning(catalog, team_a, team_b, stats=stats, options=opts)

    mode_txt = "1v1 对位" if res.mode == "vs_enemy" else f"热门阵容池（{' / '.join(res.opponent_labels)}）"
    print(f"自动站位 [{mode_txt}] · 形态={res.archetype} · 耗时 {res.elapsed_ms:.1f} ms（探索 {res.evaluated_layouts} 套阵型）")
    print(f"原站位：胜率 {res.baseline.win_rate:.1%} · 净血量差 {res.baseline.expected_damage_diff:+.1f} · 启发式 {res.baseline.heuristic_score:.1f}")
    if res.improved:
        print(f"推荐（{res.best.label}）：胜率 {res.best.win_rate:.1%} ({res.best.win_delta:+.1%}) · "
              f"净血量差 {res.best.expected_damage_diff:+.1f} ({res.best.damage_delta:+.1f})")
        print(f"要点：{res.best.reason}")
    else:
        print("结论：当前原站位已是最优，未发现更高胜率的调整。")

    print("\n推荐己方 4×7 站位（第 1 排最前，第 4 排最底）：")
    print(_format_half_board(catalog, res.best.board))

    if res.candidates:
        print("\n候选方案对比：")
        for c in res.candidates:
            print(f"  {c.label}  胜率 {c.win_rate:.1%} ({c.win_delta:+.1%})  净血量 {c.expected_damage_diff:+.1f}  | {c.reason}")
    return 0
