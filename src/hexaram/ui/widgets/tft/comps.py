"""阵容：列表里的一行，和点开以后的固定成员、谁带什么、可以换谁。"""

from __future__ import annotations

import math
from dataclasses import dataclass

from PySide6.QtCore import QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QFont, QFontMetrics, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QSizePolicy

from hexaram.data.tft import Catalog
from hexaram.engine.tft import CompRating
from hexaram.ui.icons import IconCache
from hexaram.ui.theme import Theme, paint_tier_badge
from hexaram.ui.widgets.gear import wrap_names
from hexaram.ui.widgets.icons import IconWidget, paint_hex_icon, paint_item_icon
from hexaram.ui.widgets.tft.table import CHEVRON, PAD, Column, Columns
from hexaram.ui.widgets.tft.units import UnitCell, paint_unit, short_name, unit_tip

COMP_COLUMNS = (Column("平均名次", 60, "lead"), Column("前四率", 52), Column("第一率", 52, optional=True), Column("选用率", 52))
MAX_UNITS = 10  # 一行最多画几个弈子，多出来的是可换的


@dataclass(frozen=True)
class CompInfo:
    """一行要显示的内容。"""

    key: str
    badge: str  # 档位
    title: str
    sub: str
    cells: tuple[UnitCell, ...]
    values: tuple[str, ...]  # 和 COMP_COLUMNS 一一对应
    tag: str = ""


def comp_info(catalog: Catalog, r: CompRating) -> CompInfo:
    """一套阵容写成一行。主 C 排前面，固定成员在可换的前面，贵的在前面。"""
    units = [u for u in (*r.comp.core, *r.comp.flex) if u.unit in catalog.units]
    core = {u.unit for u in r.comp.core}
    lead = {c: i for i, c in enumerate(r.comp.carries)}
    units.sort(key=lambda u: (lead.get(u.unit, len(lead)), u.unit not in core, -catalog.units[u.unit].cost, -u.share))
    cells = tuple(UnitCell(catalog.units[u.unit], 3 if u.star >= 2.5 else 0, r.comp.items.get(u.unit, ()),
                           u.unit not in core and u.unit not in lead, u.unit in lead)
                  for u in units[:max(MAX_UNITS, len(core | set(lead)))])
    trait = catalog.traits.get(r.comp.trait)
    carries = "、".join(short_name(catalog.units[c].name) for c in r.comp.carries if c in catalog.units)
    p = r.comp.place
    return CompInfo(r.comp.key, r.tier, trait.name if trait else carries, carries if trait else "", cells,
                    (f"{r.avg:.2f}", f"{p.top4:.0%}", f"{p.win:.0%}", f"{r.comp.share:.1%}"), "赌三星" if r.comp.reroll else "")


class CompRow(IconWidget):
    """一套阵容：名字、弈子，右边是数字。主 C 画得大一些，带着装备。点一下展开。"""

    clicked = Signal()
    H, LEAD_W, UNIT_W, UNIT_MIN = 74, 58, 39, 34
    LEAD_R, UNIT_R, NAME_W = 20.0, 16.0, 152

    def __init__(self, theme: Theme, icons: IconCache | None, catalog: Catalog, info: CompInfo, show_badge: bool = False) -> None:
        """show_badge：单独拿出来用、左边没有档位标签时，把档位画在行里，箭头也不画。"""
        super().__init__(theme, icons)
        self.catalog, self.info, self.show_badge = catalog, info, show_badge
        self.columns = Columns(COMP_COLUMNS, tail=PAD if show_badge else CHEVRON)
        self.left = 46 if show_badge else PAD
        self.opened = False
        self.setFixedHeight(self.H)
        self.setMinimumWidth(480)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.setCursor(Qt.PointingHandCursor)
        self.setFocusPolicy(Qt.StrongFocus)
        self.setAccessibleName(f"{info.title} {info.sub}")
        self.setMouseTracking(True)

    def set_opened(self, on: bool) -> None:
        self.opened = on
        self.update()

    # ------------------------------------------------------------------ 交互
    def mousePressEvent(self, event) -> None:  # noqa: N802
        if event.button() == Qt.LeftButton:
            self.clicked.emit()

    def keyPressEvent(self, event) -> None:  # noqa: N802
        if event.key() in (Qt.Key_Return, Qt.Key_Enter, Qt.Key_Space):
            self.clicked.emit()
        else:
            super().keyPressEvent(event)

    def mouseMoveEvent(self, event) -> None:  # noqa: N802
        pos = event.position()
        hit = next((c for c, at, r in self._spots() if math.hypot(at.x() - pos.x(), at.y() - pos.y()) < r), None)
        self.setToolTip(unit_tip(self.catalog, hit) if hit is not None else "")

    def enterEvent(self, event) -> None:  # noqa: N802
        self.update()

    def leaveEvent(self, event) -> None:  # noqa: N802
        self.update()

    # ------------------------------------------------------------------ 绘制
    def _numbers_left(self) -> float:
        return self.columns.place(self.width())[0][1].x()

    def _spots(self) -> list[tuple[UnitCell, QPointF, float]]:
        """每个弈子的中心和半径。地方不够时先不画可换的，再收紧；主 C 不收，不然装备会叠在一起。"""
        x = self.left + self.NAME_W
        cells = list(self.info.cells)
        leads = sum(c.lead for c in cells)
        room = self._numbers_left() - 14 - x - leads * self.LEAD_W
        while len(cells) > leads + 1 and cells[-1].faded and room / (len(cells) - leads) < self.UNIT_MIN:
            cells.pop()
        step = min(self.UNIT_W, room / max(1, len(cells) - leads))
        out = []
        for cell in cells:
            w = self.LEAD_W if cell.lead else step
            out.append((cell, QPointF(x + w / 2, 37), self.LEAD_R if cell.lead else self.UNIT_R))
            x += w
        return out

    def paintEvent(self, event) -> None:  # noqa: N802
        t, info = self.theme, self.info
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        w = self.width()
        hot = self.underMouse() or self.hasFocus()
        if hot and not self.opened:
            bg = QPainterPath()
            bg.addRoundedRect(QRectF(0, 1, w, self.H - 2), 10, 10)
            p.fillPath(bg, t.soft("accent", 20))
        if self.show_badge:
            paint_tier_badge(p, t, QPointF(22, 37), 14, info.badge)
        room = self.NAME_W - 14
        p.setFont(t.font("kai", 18))
        p.setPen(t.color("accent") if self.opened or hot else t.color("chalk"))
        fm = QFontMetrics(p.font())
        title = fm.elidedText(info.title, Qt.ElideRight, room)
        p.drawText(QRectF(self.left, 13, room, 26), Qt.AlignLeft | Qt.AlignVCenter, title)
        p.setFont(t.font("ui", 12))
        p.setPen(t.color("dim"))
        x = self.left + fm.horizontalAdvance(title) + 8
        if info.tag and x + QFontMetrics(p.font()).horizontalAdvance(info.tag) <= self.left + room:
            p.drawText(QRectF(x, 14, room, 26), Qt.AlignLeft | Qt.AlignVCenter, info.tag)
        p.setPen(t.color("fog"))
        p.drawText(QRectF(self.left, 38, room, 20), Qt.AlignLeft | Qt.AlignVCenter,
                   QFontMetrics(p.font()).elidedText(info.sub, Qt.ElideRight, room))
        for cell, at, r in self._spots():
            paint_unit(p, t, self.icons, self.catalog, at, r, cell, 16.0 if cell.lead else 10.0)
        for i, rect in self.columns.place(w):
            lead = COMP_COLUMNS[i].kind == "lead"
            p.setFont(t.font("num", 19 if lead else 14, QFont.DemiBold))
            p.setPen(t.color("chalk" if lead else "fog"))
            p.drawText(QRectF(rect.x(), 0, rect.width(), self.H), Qt.AlignRight | Qt.AlignVCenter, info.values[i])
        if not self.show_badge:
            self._paint_arrow(p, QPointF(w - 11, self.H / 2), t.color("accent" if hot else "dim"))
        p.end()

    def _paint_arrow(self, p: QPainter, c: QPointF, color) -> None:
        dy = -2.5 if self.opened else 2.5
        path = QPainterPath(QPointF(c.x() - 5, c.y() - dy))
        path.lineTo(c.x(), c.y() + dy)
        path.lineTo(c.x() + 5, c.y() - dy)
        p.setBrush(Qt.NoBrush)
        p.setPen(QPen(color, 1.8, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
        p.drawPath(path)


# ---------------------------------------------------------------------- 点开以后
class MemberStrip(IconWidget):
    """一套阵容的固定成员，头像上写着名字。点一个看他的装备。"""

    unitClicked = Signal(str)
    R, STEP = 26.0, 58.0

    def __init__(self, theme: Theme, icons: IconCache | None, catalog: Catalog, cells: list[UnitCell]) -> None:
        super().__init__(theme, icons)
        self.catalog, self.cells = catalog, cells
        self.setFixedHeight(int(2 * self.R + 16))
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.setMouseTracking(True)
        self.setAccessibleName("固定成员：" + "、".join(c.unit.name for c in cells))

    def center(self, i: int) -> QPointF:
        step = min(self.STEP, (self.width() - 2 * self.R) / max(1, len(self.cells) - 1))
        return QPointF(self.R + i * step, self.R + 12)

    def _hit(self, pos: QPointF) -> UnitCell | None:
        return next((c for i, c in enumerate(self.cells)
                     if math.hypot(self.center(i).x() - pos.x(), self.center(i).y() - pos.y()) < self.R), None)

    def mouseMoveEvent(self, event) -> None:  # noqa: N802
        cell = self._hit(event.position())
        self.setCursor(Qt.PointingHandCursor if cell else Qt.ArrowCursor)
        self.setToolTip(unit_tip(self.catalog, cell) if cell else "")

    def mousePressEvent(self, event) -> None:  # noqa: N802
        cell = self._hit(event.position())
        if event.button() == Qt.LeftButton and cell is not None:
            self.unitClicked.emit(cell.unit.id)

    def paintEvent(self, event) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        for i, cell in enumerate(self.cells):
            paint_unit(p, self.theme, self.icons, self.catalog, self.center(i), self.R, cell, named=True)
        p.end()


class UnitRow(IconWidget):
    """一个弈子一行：左边头像和名字，右边写什么由子类决定。点一下看他的全部装备。"""

    clicked = Signal(str)
    H, NAME_X = 42, 40

    def __init__(self, theme: Theme, icons: IconCache | None, catalog: Catalog, cell: UnitCell) -> None:
        super().__init__(theme, icons)
        self.cell = cell
        self.setFixedHeight(self.H)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.setCursor(Qt.PointingHandCursor)
        self.setToolTip(unit_tip(catalog, cell))

    def mousePressEvent(self, event) -> None:  # noqa: N802
        if event.button() == Qt.LeftButton:
            self.clicked.emit(self.cell.unit.id)

    def enterEvent(self, event) -> None:  # noqa: N802
        self.update()

    def leaveEvent(self, event) -> None:  # noqa: N802
        self.update()

    def paintEvent(self, event) -> None:  # noqa: N802
        t, u = self.theme, self.cell.unit
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        paint_hex_icon(p, t, self.icons, u.icon, QPointF(17, self.H / 2), 14, u.name, t.cost_color(u.cost), 1.6, zoom=1.08)
        p.setFont(t.font("ui", 13))
        p.setPen(t.color("accent") if self.underMouse() else t.color("chalk"))
        room = self.name_room()
        p.drawText(QRectF(self.NAME_X, 0, room, self.H), Qt.AlignLeft | Qt.AlignVCenter,
                   QFontMetrics(p.font()).elidedText(short_name(u.name), Qt.ElideRight, room))
        self.paint_rest(p)
        p.end()

    def name_room(self) -> int:
        """名字最多写多宽。"""
        raise NotImplementedError

    def paint_rest(self, p: QPainter) -> None:
        raise NotImplementedError


class HolderRow(UnitRow):
    """谁带什么：三件装备的图标和名字。"""

    ITEMS_X, ITEM = 106, 26

    def __init__(self, theme: Theme, icons: IconCache | None, catalog: Catalog, cell: UnitCell) -> None:
        super().__init__(theme, icons, catalog, cell)
        self.items = [catalog.items[i] for i in cell.items if i in catalog.items]

    def name_room(self) -> int:
        return self.ITEMS_X - self.NAME_X - 6

    def paint_rest(self, p: QPainter) -> None:
        t, h, step = self.theme, self.H, self.ITEM + 4
        for k, it in enumerate(self.items):
            box = QRectF(self.ITEMS_X + k * step, (h - self.ITEM) / 2, self.ITEM, self.ITEM)
            paint_item_icon(p, t, self.icons, box, it.name, it.icon, False, 5)
        x = self.ITEMS_X + 3 * step + 6  # 名字左边对齐，不管带了几件
        room = self.width() - x
        if room >= 110:  # 再窄就只留图标，名字在悬停提示里
            p.setFont(t.font("ui", 12))
            p.setPen(t.color("dim"))
            fm, names = QFontMetrics(p.font()), [i.name for i in self.items]
            text = wrap_names(names, fm, room) or fm.elidedText("、".join(names), Qt.ElideRight, int(room))
            p.drawText(QRectF(x, 0, room, h), Qt.AlignLeft | Qt.AlignVCenter, text)


class FlexRow(UnitRow):
    """可以换的弈子：多少对局上了他，那些对局平均第几名。"""

    AVG_W, SHARE_W = 50, 96

    def __init__(self, theme: Theme, icons: IconCache | None, catalog: Catalog, cell: UnitCell, share: str, avg: str) -> None:
        super().__init__(theme, icons, catalog, cell)
        self.share, self.avg = share, avg

    def name_room(self) -> int:
        return self.width() - self.AVG_W - self.SHARE_W - self.NAME_X - 6

    def paint_rest(self, p: QPainter) -> None:
        t, w, h = self.theme, self.width(), self.H
        p.setFont(t.font("num", 14, QFont.DemiBold))
        p.setPen(t.color("fog"))
        p.drawText(QRectF(w - self.AVG_W, 0, self.AVG_W, h), Qt.AlignRight | Qt.AlignVCenter, self.avg)
        p.setFont(t.font("ui", 12))
        p.setPen(t.color("dim"))
        p.drawText(QRectF(w - self.AVG_W - self.SHARE_W, 0, self.SHARE_W - 8, h), Qt.AlignRight | Qt.AlignVCenter, self.share)
