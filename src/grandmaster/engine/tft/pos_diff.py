"""站位优化变动解析与 4×7 己方棋盘透视坐标映射（纯 Python，无 Qt 依赖）。

用于将寻优前后的两份己方站位配对为逐个弈子的移动指引（原格 → 新格），
并提供国服 S19 实测校准的 1280×720 六角格底盘中心坐标，供屏幕实景投影使用。
"""

from __future__ import annotations

from dataclasses import dataclass

from grandmaster.data.tft.model import Catalog
from grandmaster.engine.tft.battle_sim import SimBoard, SimUnit

REF_W, REF_H = 1280.0, 720.0
CENTER_X = 644.0

# 己方 4 行（row 0=前排 .. row 3=后排）在 1280×720 游戏画面里的六角格地面中心
# (hex_y, col_pitch, even_shift_half_hex)，已对照国服 S19 真机截图校验
ALLY_HEX_GEOM: tuple[tuple[float, float, bool], ...] = (
    (296.0, 79.0, True),   # row 0 前排
    (342.0, 82.0, False),  # row 1
    (394.0, 85.5, True),   # row 2
    (454.0, 88.5, False),  # row 3 后排
)


@dataclass(frozen=True)
class PosMove:
    """单个己方弈子在最优站位中的目标格与原位置。"""

    unit_id: str
    unit_name: str
    cost: int
    star: int
    icon: str
    old_row: int
    old_col: int
    new_row: int
    new_col: int
    moved: bool


def ally_hex_720(row: int, col: int) -> tuple[float, float]:
    """返回己方 (row 0..3, col 0..6) 在 1280×720 基准坐标系中的地面中心。"""
    r = max(0, min(3, row))
    c = max(0, min(6, col))
    hy, pitch, shifted = ALLY_HEX_GEOM[r]
    hx = CENTER_X + (c - 3.0 + (0.5 if shifted else 0.0)) * pitch
    return hx, hy


def project_720_to_rect(x720: float, y720: float, width: float, height: float) -> tuple[float, float]:
    """将 1280×720 16:9 坐标映射到任意宽高窗口（自动处理 21:9 柱状黑边或 16:10 顶底黑边）。"""
    if width <= 0 or height <= 0:
        return 0.0, 0.0
    target_aspect = REF_W / REF_H
    aspect = width / height
    if aspect > target_aspect + 1e-3:
        game_h = height
        game_w = height * target_aspect
        ox, oy = (width - game_w) * 0.5, 0.0
    elif aspect < target_aspect - 1e-3:
        game_w = width
        game_h = width / target_aspect
        ox, oy = 0.0, (height - game_h) * 0.5
    else:
        ox, oy, game_w, game_h = 0.0, 0.0, width, height
    return ox + (x720 / REF_W) * game_w, oy + (y720 / REF_H) * game_h


def _sig(u: SimUnit) -> tuple[str, int, tuple[str, ...]]:
    return u.unit_id, u.star, tuple(sorted(u.items))


def compute_pos_moves(catalog: Catalog | None, baseline: SimBoard, target: SimBoard) -> tuple[PosMove, ...]:
    """把原站位与目标站位按弈子签名贪心配对（优先保留原地不动的弈子，再按最短距离配对）。"""
    old_pool: list[SimUnit] = list(baseline.units)
    used_old: set[int] = set()
    matched: list[tuple[SimUnit, SimUnit | None]] = []

    # 第一轮：完全同格同签名的弈子直接视为不动
    remaining_new: list[tuple[int, SimUnit]] = []
    pairs: dict[int, SimUnit] = {}
    for ni, nu in enumerate(target.units):
        sig = _sig(nu)
        hit = next(
            (oi for oi, ou in enumerate(old_pool) if oi not in used_old and _sig(ou) == sig and (ou.row, ou.col) == (nu.row, nu.col)),
            None,
        )
        if hit is not None:
            used_old.add(hit)
            pairs[ni] = old_pool[hit]
        else:
            remaining_new.append((ni, nu))

    # 第二轮：同签名按曼哈顿距离最近配对；找不到同装备签名时退回同 unit_id+star，再退回同 unit_id
    for matcher in (
        lambda ou, nu: _sig(ou) == _sig(nu),
        lambda ou, nu: (ou.unit_id, ou.star) == (nu.unit_id, nu.star),
        lambda ou, nu: ou.unit_id == nu.unit_id,
    ):
        still: list[tuple[int, SimUnit]] = []
        for ni, nu in remaining_new:
            cands = [
                (abs(ou.row - nu.row) + abs(ou.col - nu.col), oi)
                for oi, ou in enumerate(old_pool)
                if oi not in used_old and matcher(ou, nu)
            ]
            if cands:
                cands.sort()
                oi = cands[0][1]
                used_old.add(oi)
                pairs[ni] = old_pool[oi]
            else:
                still.append((ni, nu))
        remaining_new = still

    for ni, nu in enumerate(target.units):
        matched.append((nu, pairs.get(ni)))

    out: list[PosMove] = []
    for nu, ou in matched:
        u = catalog.unit(nu.unit_id) if catalog is not None else None
        old_r = ou.row if ou is not None else nu.row
        old_c = ou.col if ou is not None else nu.col
        moved = (old_r, old_c) != (nu.row, nu.col)
        out.append(PosMove(
            unit_id=nu.unit_id,
            unit_name=u.name if u is not None else nu.unit_id,
            cost=u.cost if u is not None else 1,
            star=nu.star,
            icon=u.icon if u is not None else "",
            old_row=old_r,
            old_col=old_c,
            new_row=nu.row,
            new_col=nu.col,
            moved=moved,
        ))
    return tuple(out)
