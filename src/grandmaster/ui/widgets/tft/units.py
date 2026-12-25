"""弈子：方形头像，和按费用分组的弈子墙。"""

from __future__ import annotations

import re
from dataclasses import dataclass

from PySide6.QtCore import QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QFontMetrics, QPainter

from grandmaster.data.tft import Catalog, Unit
from grandmaster.ui.icons import IconCache
from grandmaster.ui.theme import Theme
from grandmaster.ui.theme.pixels import paint_stars
from grandmaster.ui.theme.shapes import paint_pips
from grandmaster.ui.widgets.icons import paint_icon, paint_item_icon
from grandmaster.ui.widgets.wall import Wall

FACE_ZOOM = 1.08
FADED = 0.4  # 可换的弈子画得多淡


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
    """头像下面只放得下四个字左右：去掉姓氏和括号里的说明，完整名字在悬停提示里。"""
    return re.split(r"[·（(]", name)[0]


def paint_unit(p: QPainter, t: Theme, icons: IconCache | None, catalog: Catalog, box: QRectF, cell: UnitCell,
               item_px: int = 12) -> None:
    """头像；上边压着三星标记，下面先是费用，再是装备。"""
    before = p.opacity()
    p.setOpacity(before * (FADED if cell.faded else 1.0))
    paint_icon(p, t, icons, cell.unit.icon, box, cell.unit.name, FACE_ZOOM)
    if cell.star >= 3:  # 只标三星，两星是常态
        paint_stars(p, t, QPointF(box.center().x(), box.top()))
    paint_pips(p, box.x(), box.bottom() + 3, cell.unit.cost, t.color("ink-3"))
    step = item_px + 2
    x = int(box.center().x() - (len(cell.items) * step - 2) / 2)  # 从整数的地方开始排，几件之间才一样宽
    for i in cell.items:
        item = catalog.items.get(i)
        if item is not None:
            paint_item_icon(p, t, icons, QRectF(x, box.bottom() + 9, item_px, item_px), item.name, item.icon)
        x += step
    p.setOpacity(before)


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


class UnitWall(Wall):
    """云顶每个赛季都换皮肤，光看头像不好认，所以每个头像下面写名字。"""

    clicked = Signal(str)
    SIZE = 56
    GAP = 11
    NAME_H = 20
    NOUN = "弈子"

    def groups(self) -> list[tuple[str, list[WallUnit]]]:
        costs = sorted({int(c.win_rate) for c in self.champions})
        return [(f"{k} 费", [c for c in self.champions if int(c.win_rate) == k]) for k in costs]

    def icon_url(self, champ: WallUnit) -> str:
        return champ.url

    def tip(self, champ: WallUnit) -> str:
        return f"{champ.name}  {champ.title}" + (f"\n{champ.detail}" if champ.detail else "")

    def paint_under(self, p: QPainter, champ: WallUnit, box: QRectF) -> None:
        paint_name(p, self.theme, box, champ.name, self.GAP)


def paint_name(p: QPainter, t: Theme, box: QRectF, name: str, spare: int = 4) -> None:
    """头像正下方的名字。spare：比头像宽出多少还不会碰到旁边的。"""
    room = QRectF(box.x() - spare / 2 + 1, box.bottom() + 4, box.width() + spare - 2, 16)
    p.setFont(t.font("small"))
    p.setPen(t.color("ink-2"))
    p.drawText(room, Qt.AlignHCenter | Qt.AlignVCenter,
               QFontMetrics(p.font()).elidedText(short_name(name), Qt.ElideRight, int(room.width())))
