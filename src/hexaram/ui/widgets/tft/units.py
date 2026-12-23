"""弈子：带费用颜色的六边形头像，和按费用分组的弈子墙。"""

from __future__ import annotations

import math
import re
from dataclasses import dataclass

from PySide6.QtCore import QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QFontMetrics, QPainter, QPainterPath, QPen

from hexaram.data.tft import Catalog, Unit
from hexaram.ui.icons import IconCache
from hexaram.ui.theme import Theme
from hexaram.ui.widgets.icons import paint_hex_icon, paint_item_icon
from hexaram.ui.widgets.wall import HexWall

NAME_TOP = 0.26  # 名字那条深色从六边形中心往下多少（半径的比例）开始


@dataclass(frozen=True)
class UnitCell:
    unit: Unit
    star: int = 0  # 0：不画星
    items: tuple[str, ...] = ()
    faded: bool = False  # 可换的成员
    lead: bool = False  # 主 C：在阵容行里画得大一些


def unit_tip(catalog: Catalog, cell: UnitCell) -> str:
    """悬停提示：完整名字、费用、带的装备。"""
    names = "、".join(catalog.items[i].name for i in cell.items if i in catalog.items)
    lines = [f"{cell.unit.name}（{cell.unit.cost} 费）", names, "可以换" if cell.faded else ""]
    return "\n".join(x for x in lines if x)


def short_name(name: str) -> str:
    """头像上只放得下四个字左右：去掉姓氏和括号里的说明，完整名字在悬停提示里。"""
    return re.split(r"[·（(]", name)[0]


def paint_name(p: QPainter, t: Theme, c: QPointF, r: float, name: str) -> None:
    """头像下半截压一条深色写名字。云顶每个赛季都换皮肤，光看头像不好认。"""
    half, top = r * math.sqrt(3) / 2, c.y() + r * NAME_TOP
    band = QPainterPath(QPointF(c.x() - half, top))
    for x, y in ((half, NAME_TOP), (half, 0.5), (0, 1), (-half, 0.5)):
        band.lineTo(c.x() + x, c.y() + r * y)
    band.closeSubpath()
    shade = t.on_image("deck")
    shade.setAlpha(205)
    p.fillPath(band, shade)
    font = t.font("ui", max(9, round(r * 0.37)))
    p.setFont(font)
    p.setPen(t.on_image("chalk"))
    p.drawText(QRectF(c.x() - half, top, 2 * half, r * 0.42), Qt.AlignCenter,
               QFontMetrics(font).elidedText(short_name(name), Qt.ElideRight, int(2 * half - 3)))


def paint_stars(p: QPainter, t: Theme, c: QPointF, r: float) -> None:
    """三星标记，压在头像顶端；外面描一圈底色，在图片上也看得清。"""
    size, step = 4.6, 9.5
    path = QPainterPath()
    for k in (-1, 0, 1):
        points = []
        for i in range(10):
            a, d = math.radians(-90 + 36 * i), size if i % 2 == 0 else size * 0.45
            points.append(QPointF(c.x() + k * step + d * math.cos(a), c.y() - r + d * math.sin(a)))
        path.moveTo(points[0])
        for pt in points[1:]:
            path.lineTo(pt)
        path.closeSubpath()
    p.strokePath(path, QPen(t.color("panel"), 3.2, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
    p.fillPath(path, t.color("brass"))


def paint_unit(p: QPainter, t: Theme, icons: IconCache | None, catalog: Catalog, c: QPointF, r: float, cell: UnitCell,
               item_px: float = 12.0, named: bool = False) -> None:
    """六边形头像，边框是费用的颜色；上面是三星标记，下面是装备。"""
    p.save()
    p.setOpacity(0.42 if cell.faded else 1.0)
    paint_hex_icon(p, t, icons, cell.unit.icon, c, r, cell.unit.name, t.cost_color(cell.unit.cost), 2.0, zoom=1.08)
    if named:
        paint_name(p, t, c, r, cell.unit.name)
    if cell.star >= 3:  # 只标三星，两星是常态
        paint_stars(p, t, c, r)
    step = item_px + 1.5
    x = c.x() - (len(cell.items) * step - 1.5) / 2
    for i in cell.items:
        item = catalog.items.get(i)
        if item is not None:
            paint_item_icon(p, t, icons, QRectF(x, c.y() + r * 0.74, item_px, item_px), item.name, item.icon, False, 3)
        x += step
    p.restore()


@dataclass(frozen=True)
class WallUnit:
    """弈子墙的一格，字段名和英雄墙的一致，直接复用它的排版和键盘操作。"""

    id: str
    name: str
    title: str  # 羁绊，搜索时也能按它找
    win_rate: float  # 费用，只用来分组
    games: int
    url: str
    detail: str


class UnitWall(HexWall):
    clicked = Signal(str)
    R = 31.0
    GAP = 7.0  # 每个头像都有费用边框，比英雄墙多留一点空
    LABEL_W = 96
    NOUN = "弈子"

    def groups(self) -> list[tuple[str, list[WallUnit]]]:
        costs = sorted({int(c.win_rate) for c in self.champions})
        return [(f"{k} 费", [c for c in self.champions if int(c.win_rate) == k]) for k in costs]

    def icon_url(self, champ: WallUnit) -> str:
        return champ.url

    def tip(self, champ: WallUnit) -> str:
        return f"{champ.name}  {champ.title}" + (f"\n{champ.detail}" if champ.detail else "")

    def ring(self, champ: WallUnit) -> QColor:
        return self.theme.cost_color(int(champ.win_rate))

    def paint_over(self, p: QPainter, champ: WallUnit, center: QPointF) -> None:
        paint_name(p, self.theme, center, self.R, champ.name)
