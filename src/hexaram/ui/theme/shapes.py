"""六边形：路径、棱线、图片填充、档位徽记。"""

from __future__ import annotations

import math

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QBrush, QColor, QFont, QPainter, QPainterPath, QPen, QPixmap, QTransform

from hexaram.ui.theme.theme import Theme


def hex_points(center: QPointF, radius: float, pointy: bool = True) -> list[QPointF]:
    start = -90 if pointy else 0
    return [
        QPointF(center.x() + radius * math.cos(math.radians(start + 60 * i)),
                center.y() + radius * math.sin(math.radians(start + 60 * i)))
        for i in range(6)
    ]


def hex_path(center: QPointF, radius: float, pointy: bool = True) -> QPainterPath:
    pts = hex_points(center, radius, pointy)
    path = QPainterPath(pts[0])
    for pt in pts[1:]:
        path.lineTo(pt)
    path.closeSubpath()
    return path


def paint_facets(p: QPainter, center: QPointF, radius: float, color: QColor, alpha: int = 60) -> None:
    """六边形内部的晶面线：中心到三个相间顶点，再连一个内六边形。"""
    c = QColor(color)
    c.setAlpha(alpha)
    p.setPen(QPen(c, max(1.0, radius / 28)))
    pts = hex_points(center, radius)
    inner = hex_points(center, radius * 0.48)
    for i in (0, 2, 4):
        p.drawLine(inner[i], pts[i])
    for i in (1, 3, 5):
        p.drawLine(center, inner[i])
    p.drawPath(hex_path(center, radius * 0.48))


def fill_with_pixmap(p: QPainter, path: QPainterPath, pm: QPixmap, zoom: float = 1.0) -> None:
    """用图片填满一个形状。用画刷而不是裁剪，边缘才有抗锯齿。zoom 大于 1 时裁掉图片四周的黑边。"""
    box = path.boundingRect()
    side = max(box.width(), box.height()) * zoom
    k = side / max(1.0, min(pm.width(), pm.height()))
    tr = QTransform()
    tr.translate(box.center().x() - pm.width() * k / 2, box.center().y() - pm.height() * k / 2)
    tr.scale(k, k)
    brush = QBrush(pm)
    brush.setTransform(tr)
    p.setRenderHint(QPainter.SmoothPixmapTransform)
    p.fillPath(path, brush)


def paint_tier_badge(p: QPainter, theme: Theme, center: QPointF, radius: float, tier: str) -> None:
    color = theme.tier_color(tier[:1])  # SS 和 S 同色
    fill = QColor(color)
    fill.setAlpha(38)
    p.save()
    p.setRenderHint(QPainter.Antialiasing)
    path = hex_path(center, radius)
    p.fillPath(path, fill)
    p.setPen(QPen(color, max(1.5, radius / 12)))
    p.drawPath(path)
    p.setFont(theme.font("num", int(radius * (1.05 if len(tier) == 1 else 0.8)), QFont.DemiBold))
    p.setPen(color)
    p.drawText(QRectF(center.x() - radius, center.y() - radius, radius * 2, radius * 2), Qt.AlignCenter, tier)
    p.restore()
