"""画控件用的几样东西：细线、方框、图片、档位、折角、箭头、小格子。全部直角。"""

from __future__ import annotations

from math import ceil

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QPainter, QPainterPath, QPen, QPixmap

from grandmaster.ui.theme.theme import Theme

CELL_W, CELL_H, CELL_GAP = 5, 10, 2  # 小格子：一格多宽、多高，隔多少
PIP = 3  # 弈子头像下面表示费用的方点
METER, METER_STEP = 16, 4  # 占几成：一共多少细格子，隔多远一格
METER_W = METER * METER_STEP - 1
HAIR = 2  # 不超过这么粗的算细线
ARROWS = {"down": ((-4, -2), (0, 2), (4, -2)), "up": ((-4, 2), (0, -2), (4, 2)), "right": ((-5, 0), (5, 0)),
          "out": ((-3.5, 3.5), (3.5, -3.5))}
HEADS = {"right": ((1, -4), (5, 0), (1, 4)), "out": ((-2, -3.5), (3.5, -3.5), (3.5, 2))}


def block(p: QPainter, x: float, y: float, w: float, h: float, color: QColor) -> None:
    """填一个长方形，不做抗锯齿，边缘才不会糊。紧挨着的两块中间不会漏缝。"""
    smooth = p.testRenderHint(QPainter.Antialiasing)
    p.setRenderHint(QPainter.Antialiasing, False)
    p.fillRect(QRectF(x, y, w, h), color)
    p.setRenderHint(QPainter.Antialiasing, smooth)


def _near(v: float) -> int:
    return int(v + 0.5)


def _hair(size: float, scale: float) -> int:
    """细线在屏幕上画几个像素。统一往细里取。"""
    return max(1, int(size * scale + 0.01))


def fill(p: QPainter, x: float, y: float, w: float, h: float, color: QColor) -> None:
    """填一个长方形。屏幕缩放是 125%、150% 时，细线不管落在哪儿都一样粗，不会有的一像素、有的两像素。"""
    at = p.deviceTransform()
    scale = at.m11()
    if scale != int(scale) and w <= HAIR:
        x, w = (ceil(x * scale + at.dx() - 0.01) - at.dx()) / scale, _hair(w, scale) / scale
    if scale != int(scale) and h <= HAIR:
        y, h = (ceil(y * scale + at.dy() - 0.01) - at.dy()) / scale, _hair(h, scale) / scale
    block(p, x, y, w, h, color)


def frame(p: QPainter, box: QRectF, color: QColor, width: int = 1) -> None:
    """方框，画在 box 里面。四条边不重叠，半透明的颜色在角上才不会变深。"""
    at = p.deviceTransform()
    scale, dx, dy = at.m11(), at.dx(), at.dy()  # 按屏幕的像素算，四条边才一样粗、正好接上
    left, right = _near(box.left() * scale + dx), _near(box.right() * scale + dx)
    top, bottom = _near(box.top() * scale + dy), _near(box.bottom() * scale + dy)
    k = _hair(width, scale)
    for x, y, w, h in ((left, top, right - left, k), (left, bottom - k, right - left, k),
                       (left, top + k, k, bottom - top - 2 * k), (right - k, top + k, k, bottom - top - 2 * k)):
        block(p, (x - dx) / scale, (y - dy) / scale, w / scale, h / scale, color)


def paint_focus(p: QPainter, theme: Theme, box: QRectF) -> None:
    """键盘焦点或鼠标指着：一像素的墨框，和内容隔开一点。"""
    frame(p, box.adjusted(-3, -3, 3, 3), theme.color("ink"))


def paint_row_focus(p: QPainter, theme: Theme, w: float, h: float) -> None:
    """列表里占满一整行的：键盘焦点画成上下两条墨线。文字紧贴左边，框住会压到字。"""
    for y in (0, h - 1):
        fill(p, 0, y, w, 1, theme.color("ink"))


def paint_picture(p: QPainter, box: QRectF, pm: QPixmap, zoom: float = 1.0) -> None:
    """用图片填满一个方块，只留中间。zoom 大于 1 时裁掉图片四周的黑边。"""
    side = min(pm.width(), pm.height()) / zoom
    p.setRenderHint(QPainter.SmoothPixmapTransform)
    p.drawPixmap(box, pm, QRectF((pm.width() - side) / 2, (pm.height() - side) / 2, side, side))


def paint_tier(p: QPainter, theme: Theme, box: QRectF, tier: str) -> None:
    """档位。不用颜色分，越好墨越重：S 是实心的，A 是墨框，往下越来越淡。"""
    solid, edge, ink = {"S": (True, "invert", "bg"), "A": (False, "ink", "ink"), "B": (False, "ink-3", "ink-2"),
                        "C": (False, "line", "fig-cap-ink")}.get(tier[:1], (False, "line-soft", "fig-cap-ink"))
    if solid:
        fill(p, box.x(), box.y(), box.width(), box.height(), theme.color(edge))
    else:
        frame(p, box, theme.color(edge))
    p.setFont(theme.font("data", round(box.height() * (0.58 if len(tier) == 1 else 0.44))))
    p.setPen(theme.color(ink))
    p.drawText(box, Qt.AlignCenter, tier)


def paint_elbow(p: QPainter, color: QColor, x: float, middle: float) -> None:
    """目录里每一行前面的折角。"""
    fill(p, x, middle - 6, 1, 7, color)
    fill(p, x + 1, middle, 5, 1, color)


def paint_arrow(p: QPainter, center: QPointF, to: str, color: QColor) -> None:
    """控件里的细线箭头：down、up（展开和收起）、right（提交）、out（到外面的网站）。"""
    p.save()
    p.setRenderHint(QPainter.Antialiasing)
    p.setPen(QPen(color, 1.4, Qt.SolidLine, Qt.SquareCap, Qt.MiterJoin))
    p.setBrush(Qt.NoBrush)
    for points in (ARROWS[to], HEADS.get(to)):
        if points:
            path = QPainterPath(center + QPointF(*points[0]))
            for at in points[1:]:
                path.lineTo(center + QPointF(*at))
            p.drawPath(path)
    p.restore()


def paint_pips(p: QPainter, x: float, y: float, n: int, color: QColor) -> None:
    """很小的方点，几个就是几费。每个一样大、隔得一样远。"""
    at = p.deviceTransform()
    scale = at.m11()
    size, step = max(1, int(PIP * scale)), max(2, round((PIP + 1) * scale))
    left, top = _near(x * scale + at.dx()), _near(y * scale + at.dy())
    for i in range(n):
        block(p, (left + i * step - at.dx()) / scale, (top - at.dy()) / scale, size / scale, size / scale, color)


def paint_meter(p: QPainter, theme: Theme, x: float, middle: float, share: float, color: str) -> None:
    """占几成：一排细格子，填到哪儿就是多少。没填的画得很淡，看得出满格在哪。"""
    full = round(min(1.0, share) * METER)
    for i in range(METER):
        fill(p, x + i * METER_STEP, middle - 4, METER_STEP - 1, 8, theme.color(color if i < full else "line-soft"))


def cells_width(n: int) -> int:
    """n 个小格子一共多宽。"""
    return max(0, n * (CELL_W + CELL_GAP) - CELL_GAP)


def paint_cells(p: QPainter, x: float, middle: float, n: int, color: QColor) -> None:
    """一排小格子，从 x 往右画 n 个。"""
    for i in range(n):
        fill(p, x + i * (CELL_W + CELL_GAP), middle - CELL_H / 2, CELL_W, CELL_H, color)
