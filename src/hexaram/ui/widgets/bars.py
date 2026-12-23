"""表示胜率变化的横条。"""

from __future__ import annotations

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QFont, QPainter, QPainterPath, QPen

from hexaram.ui.theme import Theme

BAR_NUM_W = 60.0  # 横条末端留给数字的宽度


def delta_axis(r: QRectF, deltas: list[float], min_span: float = 4.0, num_w: float = BAR_NUM_W + 8) -> tuple[float, float]:
    """横条的零点位置和每一份的长度。全是正数时零点在最左边，不浪费一半宽度。数字另写一列时 num_w 给 0。"""
    hi = max([0.0, *deltas])
    lo = max([0.0, *(-d for d in deltas)])
    room = r.width() - (num_w if hi else 0) - (num_w if lo else 0) - 2
    per = max(4.0, room) / max(min_span, hi + lo)
    zero = r.left() + 1 + (num_w + lo * per if lo else 0)
    return zero, per


def paint_delta_bar(p: QPainter, t: Theme, r: QRectF, delta: float, zero: float, per: float, alpha: int = 255,
                    fmt: str = "{:+.1f}%") -> None:
    """从零点向左右伸展的横条，数字写在条的末端外侧；fmt 是空的就不写数字。"""
    cy = r.center().y()
    p.setPen(QPen(t.color("line"), 1))
    p.drawLine(QPointF(zero, cy - 9), QPointF(zero, cy + 9))
    color = t.delta_color(delta)
    color.setAlpha(alpha)
    length = abs(delta) * per
    path = QPainterPath()
    path.addRoundedRect(QRectF(zero + 1 if delta >= 0 else zero - 1 - length, cy - 4, max(1.5, length), 8), 2, 2)
    p.fillPath(path, color)
    if not fmt:
        return
    p.setFont(t.font("num", 13, QFont.DemiBold))
    p.setPen(color)
    if delta >= 0:
        p.drawText(QRectF(zero + length + 7, r.y(), BAR_NUM_W, r.height()), Qt.AlignLeft | Qt.AlignVCenter, fmt.format(delta))
    else:
        p.drawText(QRectF(zero - length - 7 - BAR_NUM_W, r.y(), BAR_NUM_W, r.height()), Qt.AlignRight | Qt.AlignVCenter,
                   fmt.format(delta))
