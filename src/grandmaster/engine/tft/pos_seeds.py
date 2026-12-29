"""云顶站位多起点种子、角色约束邻域算子与假想敌热门阵容池构造。"""

from __future__ import annotations

import random
from collections.abc import Sequence

from grandmaster.data.tft.model import Catalog
from grandmaster.data.tft.stats import TftStats
from grandmaster.engine.tft.battle_sim import SimBoard, board_from_units
from grandmaster.engine.tft.comps import rate_comps
from grandmaster.engine.tft.pos_model import (
    BOARD_COLS,
    NEIGHBORS,
    BoardMechanics,
    UnitProfile,
    cell_index,
    local_to_global,
)

Coords = tuple[tuple[int, int], ...]


def place_ordered(
    profiles: Sequence[UnitProfile],
    prefer_map: dict[int, tuple[tuple[int, ...], tuple[int, ...]]],
    default_cols: tuple[int, ...],
) -> Coords:
    """按核心优先级（主坦 → 远程主C → 近战主C → 副坦 → 挂件）依次占格，避免核心被挤走。"""
    coords: list[tuple[int, int] | None] = [None] * len(profiles)
    used: set[tuple[int, int]] = set()
    rank = {"main_tank": 0, "ranged_carry": 1, "melee_carry": 2, "off_tank": 3, "bait": 4}
    order = sorted(range(len(profiles)), key=lambda i: (rank.get(profiles[i].role, 5), -profiles[i].dps))
    for idx in order:
        u = profiles[idx]
        rows, cols = prefer_map.get(idx, (u.allowed_rows, default_cols))
        row_order = (*rows, *(r for r in u.allowed_rows if r not in rows), *(r for r in (0, 1, 2, 3) if r not in u.allowed_rows))
        picked = next(((r, c) for r in row_order for c in cols if (r, c) not in used), None)
        if picked is None:
            picked = next((r, c) for r in range(4) for c in range(BOARD_COLS) if (r, c) not in used)
        used.add(picked)
        coords[idx] = picked
    return tuple(c for c in coords if c is not None)


def generate_seeds(
    original: Coords,
    profiles: Sequence[UnitProfile],
    mechs: BoardMechanics,
) -> list[tuple[str, Coords]]:
    """生成 5 套结构各异的高质量起点阵型（原站位 + 左/右集火 + 单顶聚怪 + 防切/双生守护）。"""
    seeds: list[tuple[str, Coords]] = [("原站位", original)]
    seen = {original}

    def add(name: str, coords: Coords) -> None:
        if coords not in seen:
            seen.add(coords)
            seeds.append((name, coords))

    left_cols, right_cols = (0, 1, 2, 3, 4, 5, 6), (6, 5, 4, 3, 2, 1, 0)
    mid_cols, edge_cols = (3, 2, 4, 1, 5, 0, 6), (0, 6, 1, 5, 2, 4, 3)

    # 1) 左侧同侧集火阵 & 2) 右侧镜像集火阵
    pref_left: dict[int, tuple[tuple[int, ...], tuple[int, ...]]] = {}
    for u in profiles:
        if u.role == "main_tank":
            pref_left[u.index] = ((0,), (2, 1, 3, 0, 4, 5, 6))
        elif u.role == "off_tank":
            pref_left[u.index] = ((0, 1), (1, 0, 3, 2, 4, 5, 6))
        elif u.role == "melee_carry":
            pref_left[u.index] = ((1, 0, 2), left_cols)
        elif u.role == "ranged_carry":
            pref_left[u.index] = ((3, 2), (0, 2, 1, 3, 4, 5, 6))
        else:
            pref_left[u.index] = ((3, 2, 1, 0), right_cols)
    left_seed = place_ordered(profiles, pref_left, left_cols)
    add("左同侧集火", left_seed)
    add("右同侧集火", tuple((r, BOARD_COLS - 1 - c) for r, c in left_seed))

    # 3) 单顶聚怪阵（主坦 (0, 3)，其余前排沉底至第 2 排，远程分站底角）
    pref_solo: dict[int, tuple[tuple[int, ...], tuple[int, ...]]] = {}
    for u in profiles:
        if u.role == "main_tank":
            pref_solo[u.index] = ((0,), mid_cols)
        elif u.role == "off_tank":
            pref_solo[u.index] = ((1, 2), (2, 4, 1, 5, 3, 0, 6))
        elif u.role == "melee_carry":
            pref_solo[u.index] = ((1, 2), (1, 5, 0, 6, 2, 4, 3))
        elif u.role == "ranged_carry":
            pref_solo[u.index] = ((3, 2), edge_cols)
        else:
            pref_solo[u.index] = ((3, 2, 1), (6, 0, 5, 1, 4, 2, 3))
    add("单顶聚怪阵", place_ordered(profiles, pref_solo, mid_cols))

    # 4) 一字防切阵（双生守护时改为精准双前排阵）
    pref_wall: dict[int, tuple[tuple[int, ...], tuple[int, ...]]] = {}
    if mechs.twin_guardians:
        front_kept = 0
        for u in sorted(profiles, key=lambda x: (0 if x.role == "main_tank" else 1 if x.role == "off_tank" else 2, -x.ehp)):
            if front_kept < 2 and u.role in ("main_tank", "off_tank", "melee_carry"):
                pref_wall[u.index] = ((0,), (2, 4, 3, 1, 5, 0, 6))
                front_kept += 1
            else:
                pref_wall[u.index] = ((3, 2), right_cols if u.role == "ranged_carry" else left_cols)
        add("双生守护阵", place_ordered(profiles, pref_wall, mid_cols))
    else:
        for u in profiles:
            if u.role in ("main_tank", "off_tank"):
                pref_wall[u.index] = ((0,), (3, 1, 5, 0, 6, 2, 4))
            elif u.role == "melee_carry":
                pref_wall[u.index] = ((0, 1), (0, 6, 2, 4, 1, 5, 3))
            elif u.role == "ranged_carry":
                pref_wall[u.index] = ((3, 2), (6, 0, 4, 2, 5, 1, 3))
            else:
                pref_wall[u.index] = ((2, 3, 1), edge_cols)
        add("一字防切阵", place_ordered(profiles, pref_wall, mid_cols))
    return seeds


def mutate_layout(cur: Coords, profiles: Sequence[UnitProfile], rng: random.Random) -> Coords:
    """四类角色约束邻域算子：整盘水平镜像（20%）、双子合法交换（35%）、单子滑步/跨格（45%）。"""
    n = len(cur)
    if n == 0:
        return cur
    op = rng.random()
    if op < 0.20:
        return tuple((r, BOARD_COLS - 1 - c) for r, c in cur)

    coords = list(cur)
    if op < 0.55 and n >= 2:
        i = rng.randrange(n)
        j = rng.randrange(n - 1)
        if j >= i:
            j += 1
        ri, ci = coords[i]
        rj, cj = coords[j]
        if rj in profiles[i].allowed_rows and ri in profiles[j].allowed_rows:
            coords[i], coords[j] = (rj, cj), (ri, ci)
            return tuple(coords)

    occupied = set(coords)
    idx = rng.randrange(n)
    u = profiles[idx]
    r0, c0 = coords[idx]
    if rng.random() < 0.85:
        gy, gx = local_to_global("a", r0, c0)
        moves = [
            (ny - 4, nx)
            for nb in NEIGHBORS[cell_index(gy, gx)]
            for ny, nx in (divmod(nb, BOARD_COLS),)
            if ny >= 4 and (ny - 4) in u.allowed_rows and (ny - 4, nx) not in occupied
        ]
        if moves:
            coords[idx] = moves[rng.randrange(len(moves))]
            return tuple(coords)

    free_cells = [(r, c) for r in u.allowed_rows for c in range(BOARD_COLS) if (r, c) not in occupied]
    if free_cells:
        coords[idx] = free_cells[rng.randrange(len(free_cells))]
    return tuple(coords)


def build_meta_opponents(
    catalog: Catalog,
    stats: TftStats | None,
    *,
    ally_count: int = 8,
    top_n: int = 3,
) -> list[tuple[str, SimBoard]]:
    """当敌方盘面为空时，从本地高分段统计取 Top-N 热门成型阵容作为假想敌池。"""
    target_size = max(4, min(9, ally_count))
    opponents: list[tuple[str, SimBoard]] = []
    if stats is not None:
        for rated in rate_comps(stats, catalog):
            ids = [cu.unit for cu in rated.comp.core[:target_size]]
            board = board_from_units(catalog, ids, star=2, items_by_unit=rated.comp.items)
            if board.units:
                opponents.append((rated.name, board))
            if len(opponents) >= top_n:
                break
    if opponents:
        return opponents

    units = sorted(catalog.units.values(), key=lambda u: (-u.cost, u.id))
    front = [u.id for u in units if (u.stats.attack_range or 1) <= 1]
    back = [u.id for u in units if (u.stats.attack_range or 1) >= 2]
    half = max(1, target_size // 2)
    ids1 = front[:half] + back[: target_size - half]
    ids2 = front[1 : 1 + half] + back[1 : 1 + target_size - half] or ids1
    b1 = board_from_units(catalog, ids1[:target_size], star=2)
    b2 = board_from_units(catalog, ids2[:target_size], star=2)
    out = [("标准假想敌 A", b1)]
    if b2.units and b2 != b1:
        out.append(("标准假想敌 B", b2))
    return out
