"""弈子：带费用颜色的六边形头像，和按费用分组的弈子墙。"""

from __future__ import annotations

from dataclasses import dataclass

from PySide6.QtCore import QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QPainter

from hexaram.data.tft import Catalog, Unit
from hexaram.ui.icons import IconCache
from hexaram.ui.theme import Theme
from hexaram.ui.widgets.icons import paint_hex_icon, paint_item_icon
from hexaram.ui.widgets.wall import HexWall


@dataclass(frozen=True)
class UnitCell:
    unit: Unit
    star: int = 0  # 0：不画星
    items: tuple[str, ...] = ()
    faded: bool = False  # 可换的成员


def paint_unit(p: QPainter, t: Theme, icons: IconCache | None, catalog: Catalog, c: QPointF, r: float, cell: UnitCell) -> None:
    """六边形头像，边框是费用的颜色；上面是星级，下面是装备。"""
    p.save()
    p.setOpacity(0.42 if cell.faded else 1.0)
    color = t.cost_color(cell.unit.cost)
    paint_hex_icon(p, t, icons, cell.unit.icon, c, r, cell.unit.name, color, 2.0, zoom=1.08)
    if cell.star >= 3:  # 只标三星，两星是常态
        p.setFont(t.font("ui", 10))
        p.setPen(t.color("brass"))
        p.drawText(QRectF(c.x() - r, c.y() - r - 14, 2 * r, 12), Qt.AlignCenter, "★★★")
    size = r * 0.62
    x = c.x() - (len(cell.items) * (size + 1.5) - 1.5) / 2
    for i in cell.items:
        item = catalog.items.get(i)
        if item is not None:
            paint_item_icon(p, t, icons, QRectF(x, c.y() + r - size * 0.35, size, size), item.name, item.icon, False, 3)
        x += size + 1.5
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
    LABEL_W = 72
    NOUN = "弈子"

    def groups(self) -> list[tuple[str, list[WallUnit]]]:
        costs = sorted({int(c.win_rate) for c in self.champions})
        return [(f"{k} 费", [c for c in self.champions if int(c.win_rate) == k]) for k in costs]

    def icon_url(self, champ: WallUnit) -> str:
        return champ.url

    def tip(self, champ: WallUnit) -> str:
        return f"{champ.name}  {champ.title}" + (f"\n{champ.detail}" if champ.detail else "")

    def ring(self, champ: WallUnit):
        return self.theme.cost_color(int(champ.win_rate))
