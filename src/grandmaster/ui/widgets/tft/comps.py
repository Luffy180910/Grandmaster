"""阵容：列表里的一行，和点开以后的固定成员、谁带什么、可以换谁。"""

from __future__ import annotations

from dataclasses import dataclass

from PySide6.QtCore import QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QFontMetrics, QPainter
from PySide6.QtWidgets import QSizePolicy

from grandmaster.data.tft import Catalog
from grandmaster.engine.tft.comps import CompRating
from grandmaster.ui.icons import IconCache
from grandmaster.ui.theme import Theme
from grandmaster.ui.theme.pixels import paint_stars
from grandmaster.ui.theme.shapes import paint_arrow, paint_row_focus, paint_tier
from grandmaster.ui.widgets.gear import wrap_names
from grandmaster.ui.widgets.icons import IconWidget, paint_icon, paint_item_icon
from grandmaster.ui.widgets.tft.table import CHEVRON, Column, Columns
from grandmaster.ui.widgets.tft.units import FACE_ZOOM, UnitCell, paint_name, paint_unit, short_name, unit_tip

COMP_COLUMNS = (Column("平均名次", 66, "lead"), Column("前四率", 54), Column("第一率", 54, optional=True), Column("选用率", 56))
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
    H, NAME_W, TOP = 84, 152, 12
    LEAD, LEAD_W = 40, 60  # 主 C 的头像多大，占多宽
    UNIT, UNIT_W, UNIT_MIN = 32, 40, 35
    level = 1.0  # 旁边的行被指着时退后，见 widgets/tft/fade.py

    def __init__(self, theme: Theme, icons: IconCache | None, catalog: Catalog, info: CompInfo, show_badge: bool = False,
                 best: bool = False) -> None:
        """show_badge：单独拿出来用、左边没有档位标签时，把档位画在行里，箭头也不画。best：整页里最好的一套。"""
        super().__init__(theme, icons)
        self.catalog, self.info, self.show_badge, self.best = catalog, info, show_badge, best
        self.columns = Columns(COMP_COLUMNS, tail=0 if show_badge else CHEVRON)
        self.left = 40 if show_badge else 0
        self.opened = False
        self.setFixedHeight(self.H)
        self.setMinimumWidth(480)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.setCursor(Qt.PointingHandCursor)
        self.setFocusPolicy(Qt.TabFocus)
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
        hit = next((cell for cell, box in self._spots() if box.contains(event.position())), None)
        self.setToolTip(unit_tip(self.catalog, hit) if hit is not None else "")

    # ------------------------------------------------------------------ 绘制
    def name_room(self) -> int:
        """名字最多写多宽。"""
        return self.NAME_W - 14

    def _spots(self) -> list[tuple[UnitCell, QRectF]]:
        """每个弈子的头像在哪。地方不够时先不画可换的，再收紧、画小；主 C 不收，不然装备会叠在一起。"""
        x = float(self.left + self.NAME_W)
        cells = list(self.info.cells)
        leads = sum(c.lead for c in cells)
        room = self.columns.place(self.width())[0][1].x() - 8 - x - leads * self.LEAD_W
        while len(cells) > leads + 1 and cells[-1].faded and room / (len(cells) - leads) < self.UNIT_MIN:
            cells.pop()
        step = min(self.UNIT_W, int(room / max(1, len(cells) - leads)))
        out = []
        for cell in cells:
            size, w = (self.LEAD, self.LEAD_W) if cell.lead else (min(self.UNIT, step - 2), step)
            out.append((cell, QRectF(x, self.TOP + self.LEAD - size, size, size)))  # 底边对齐
            x += w
        return out

    def paintEvent(self, event) -> None:  # noqa: N802
        t, info, w = self.theme, self.info, self.width()
        p = QPainter(self)
        p.setOpacity(self.level)
        if self.show_badge:
            paint_tier(p, t, QRectF(0, self.TOP + 8, 24, 24), info.badge)
        room = self.name_room()
        p.setFont(t.font("row-title", 16))
        p.setPen(t.color("ink"))
        fm = QFontMetrics(p.font())
        title = fm.elidedText(info.title, Qt.ElideRight, room)
        p.drawText(QRectF(self.left, self.TOP - 1, room, 24), Qt.AlignLeft | Qt.AlignVCenter, title)
        p.setFont(t.font("small"))
        p.setPen(t.color("fig-cap-ink"))
        x = self.left + fm.horizontalAdvance(title) + 8
        if info.tag and x + QFontMetrics(p.font()).horizontalAdvance(info.tag) <= self.left + room:
            p.drawText(QRectF(x, self.TOP, room, 24), Qt.AlignLeft | Qt.AlignVCenter, info.tag)
        p.drawText(QRectF(self.left, self.TOP + 24, room, 18), Qt.AlignLeft | Qt.AlignVCenter,
                   QFontMetrics(p.font()).elidedText(info.sub, Qt.ElideRight, room))
        for cell, box in self._spots():
            paint_unit(p, t, self.icons, self.catalog, box, cell, 15)
        middle = self.TOP + self.LEAD // 2
        for i, rect in self.columns.place(w):
            lead = COMP_COLUMNS[i].kind == "lead"
            p.setFont(t.font("stat", 18) if lead else t.font("data", 13))
            p.setPen(t.color(("accent" if self.best else "ink") if lead else "ink-2"))
            p.drawText(QRectF(rect.x(), middle - 14, rect.width(), 28), Qt.AlignRight | Qt.AlignVCenter, info.values[i])
        if not self.show_badge:
            paint_arrow(p, QPointF(w - 9, middle), "up" if self.opened else "down",
                        t.color("ink" if self.underMouse() or self.opened else "ink-3"))
        if self.hasFocus():
            paint_row_focus(p, t, w, self.H)
        p.end()


# ---------------------------------------------------------------------- 点开以后
class MemberStrip(IconWidget):
    """一套阵容的固定成员，头像下面写着名字和费用。点一个看他的装备。"""

    unitClicked = Signal(str)
    SIZE, STEP, TOP = 48, 64, 8

    def __init__(self, theme: Theme, icons: IconCache | None, catalog: Catalog, cells: list[UnitCell]) -> None:
        super().__init__(theme, icons)
        self.catalog, self.cells = catalog, cells
        self.setFixedHeight(self.TOP + self.SIZE + 38)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.setMouseTracking(True)
        self.setAccessibleName("固定成员：" + "、".join(c.unit.name for c in cells))

    def box(self, i: int) -> QRectF:
        step = min(self.STEP, (self.width() - self.SIZE) / max(1, len(self.cells) - 1))
        return QRectF(round(i * step), self.TOP, self.SIZE, self.SIZE)

    def _hit(self, pos: QPointF) -> UnitCell | None:
        return next((c for i, c in enumerate(self.cells) if self.box(i).adjusted(0, 0, 0, 34).contains(pos)), None)

    def mouseMoveEvent(self, event) -> None:  # noqa: N802
        cell = self._hit(event.position())
        self.setCursor(Qt.PointingHandCursor if cell else Qt.ArrowCursor)
        self.setToolTip(unit_tip(self.catalog, cell) if cell else "")

    def mousePressEvent(self, event) -> None:  # noqa: N802
        cell = self._hit(event.position())
        if event.button() == Qt.LeftButton and cell is not None:
            self.unitClicked.emit(cell.unit.id)

    def paintEvent(self, event) -> None:  # noqa: N802
        t = self.theme
        p = QPainter(self)
        for i, cell in enumerate(self.cells):
            box = self.box(i)
            paint_icon(p, t, self.icons, cell.unit.icon, box, cell.unit.name, FACE_ZOOM)
            if cell.star >= 3:
                paint_stars(p, t, QPointF(box.center().x(), box.top()))
            paint_name(p, t, box, cell.unit.name, self.STEP - self.SIZE)
            p.setFont(t.font("micro"))
            p.setPen(t.color("fig-cap-ink"))
            p.drawText(QRectF(box.x(), box.bottom() + 20, box.width(), 14), Qt.AlignCenter, f"{cell.unit.cost} 费")
        p.end()


class UnitRow(IconWidget):
    """一个弈子一行：左边头像和名字，右边写什么由子类决定。点一下看他的全部装备。"""

    clicked = Signal(str)
    H, FACE, NAME_X = 42, 28, 40
    level = 1.0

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

    def paintEvent(self, event) -> None:  # noqa: N802
        t, u = self.theme, self.cell.unit
        p = QPainter(self)
        p.setOpacity(self.level)
        paint_icon(p, t, self.icons, u.icon, QRectF(0, (self.H - self.FACE) / 2, self.FACE, self.FACE), u.name, FACE_ZOOM)
        p.setFont(t.font("cell"))
        p.setPen(t.color("ink"))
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

    ITEMS_X, ITEM = 112, 26

    def __init__(self, theme: Theme, icons: IconCache | None, catalog: Catalog, cell: UnitCell) -> None:
        super().__init__(theme, icons, catalog, cell)
        self.items = [catalog.items[i] for i in cell.items if i in catalog.items]

    def name_room(self) -> int:
        return self.ITEMS_X - self.NAME_X - 6

    def paint_rest(self, p: QPainter) -> None:
        t, h, step = self.theme, self.H, self.ITEM + 4
        for k, it in enumerate(self.items):
            box = QRectF(self.ITEMS_X + k * step, (h - self.ITEM) / 2, self.ITEM, self.ITEM)
            paint_item_icon(p, t, self.icons, box, it.name, it.icon)
        x = self.ITEMS_X + 3 * step + 8  # 名字左边对齐，不管带了几件
        room = self.width() - x
        if room >= 110:  # 再窄就只留图标，名字在悬停提示里
            p.setFont(t.font("small"))
            p.setPen(t.color("fig-cap-ink"))
            fm, names = QFontMetrics(p.font()), [i.name for i in self.items]
            text = wrap_names(names, fm, room) or fm.elidedText("、".join(names), Qt.ElideRight, int(room))
            p.drawText(QRectF(x, 0, room, h), Qt.AlignLeft | Qt.AlignVCenter, text)


class FlexRow(UnitRow):
    """可以换的弈子：多少对局上了他，那些对局平均第几名。"""

    AVG_W, SHARE_W = 56, 100

    def __init__(self, theme: Theme, icons: IconCache | None, catalog: Catalog, cell: UnitCell, share: str, avg: str) -> None:
        super().__init__(theme, icons, catalog, cell)
        self.share, self.avg = share, avg

    def name_room(self) -> int:
        return self.width() - self.AVG_W - self.SHARE_W - self.NAME_X - 6

    def paint_rest(self, p: QPainter) -> None:
        t, w, h = self.theme, self.width(), self.H
        p.setFont(t.font("data"))
        p.setPen(t.color("ink"))
        p.drawText(QRectF(w - self.AVG_W, 0, self.AVG_W, h), Qt.AlignRight | Qt.AlignVCenter, self.avg)
        p.setFont(t.font("small"))
        p.setPen(t.color("fig-cap-ink"))
        p.drawText(QRectF(w - self.AVG_W - self.SHARE_W, 0, self.SHARE_W - 4, h), Qt.AlignRight | Qt.AlignVCenter, self.share)
