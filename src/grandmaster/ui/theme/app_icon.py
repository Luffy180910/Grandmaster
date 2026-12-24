"""程序图标：六边形。它不跟着界面的样子变，颜色也写死在这里。

图标会写进「海斗助手_ExecutionStub.exe」，这个文件一变，Velopack 就生成不出增量包，大家只能下载几十 MB 的完整包
（AGENTS.md 第 7 节）。非改不可时，改完要运行 packaging/make_icon.py，并且先告诉作者这个代价。
"""

from __future__ import annotations

import math

from PySide6.QtCore import QPointF, Qt
from PySide6.QtGui import QColor, QIcon, QPainter, QPainterPath, QPen, QPixmap

GROUND, RING, FACETS = "#131C27", "#D4A35E", "#58C4DD"
SIZES = (16, 24, 32, 48, 64, 128, 256)


def _points(center: QPointF, radius: float) -> list[QPointF]:
    angles = [math.radians(-90 + 60 * i) for i in range(6)]
    return [QPointF(center.x() + radius * math.cos(a), center.y() + radius * math.sin(a)) for a in angles]


def _hexagon(center: QPointF, radius: float) -> QPainterPath:
    points = _points(center, radius)
    path = QPainterPath(points[0])
    for pt in points[1:]:
        path.lineTo(pt)
    path.closeSubpath()
    return path


def _paint_facets(p: QPainter, center: QPointF, radius: float) -> None:
    """六边形内部的晶面线：中心到三个相间顶点，再连一个内六边形。"""
    color = QColor(FACETS)
    color.setAlpha(200)
    p.setPen(QPen(color, max(1.0, radius / 28)))
    outer, inner = _points(center, radius), _points(center, radius * 0.48)
    for i in (0, 2, 4):
        p.drawLine(inner[i], outer[i])
    for i in (1, 3, 5):
        p.drawLine(center, inner[i])
    p.drawPath(_hexagon(center, radius * 0.48))


def app_icon() -> QIcon:
    icon = QIcon()
    for size in SIZES:
        pm = QPixmap(size, size)
        pm.fill(Qt.transparent)
        p = QPainter(pm)
        p.setRenderHint(QPainter.Antialiasing)
        c = QPointF(size / 2, size / 2)
        r = size / 2 - max(1.0, size / 32)
        p.fillPath(_hexagon(c, r), QColor(GROUND))
        _paint_facets(p, c, r)
        p.setPen(QPen(QColor(RING), max(1.5, size / 22)))
        p.drawPath(_hexagon(c, r))
        p.end()
        icon.addPixmap(pm)
    return icon
