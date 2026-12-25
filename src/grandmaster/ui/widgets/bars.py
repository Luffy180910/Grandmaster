"""表示胜率变化的横条：一排小格子，从零点往左右数。"""

from __future__ import annotations

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QPainter

from grandmaster.ui.theme import Theme
from grandmaster.ui.theme.shapes import CELL_GAP, CELL_W, cells_width, fill, paint_cells

BAR_NUM_W = 60.0  # 横条末端留给数字的宽度


def delta_axis(r: QRectF, deltas: list[float], min_span: float = 4.0, num_w: float = BAR_NUM_W + 8) -> tuple[float, float]:
    """横条的零点位置和每一份的长度。全是正数时零点在最左边，不浪费一半宽度。数字另写一列时 num_w 给 0。"""
    hi = max([0.0, *deltas])
    lo = max([0.0, *(-d for d in deltas)])
    room = r.width() - (num_w if hi else 0) - (num_w if lo else 0) - 2
    per = max(4.0, room) / max(min_span, hi + lo)
    zero = r.left() + 1 + (num_w + lo * per if lo else 0)
    return zero, per


def paint_delta_bar(p: QPainter, t: Theme, r: QRectF, delta: float, zero: float, per: float, color: str = "ink-3",
                    fmt: str = "{:+.1f}%") -> None:
    """从零点向左右伸展，数字写在末端外侧；fmt 是空的就不写数字。color：一屏只有推荐的那条用强调色。"""
    middle = r.center().y()
    fill(p, zero, middle - 9, 1, 18, t.color("line"))
    n = max(1, round(abs(delta) * per / (CELL_W + CELL_GAP))) if delta else 0
    length = cells_width(n) + 3
    paint_cells(p, zero + 3 if delta >= 0 else zero - length + 1, middle, n, t.color(color))
    if not fmt:
        return
    p.setFont(t.font("data", 13))
    p.setPen(t.delta_color(delta))
    if delta >= 0:
        p.drawText(QRectF(zero + length + 7, r.y(), BAR_NUM_W, r.height()), Qt.AlignLeft | Qt.AlignVCenter, fmt.format(delta))
    else:
        p.drawText(QRectF(zero - length - 7 - BAR_NUM_W, r.y(), BAR_NUM_W, r.height()), Qt.AlignRight | Qt.AlignVCenter,
                   fmt.format(delta))
