"""一件装备的强度。"""

from __future__ import annotations

from PySide6.QtCore import QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QFontMetrics, QPainter
from PySide6.QtWidgets import QSizePolicy

from grandmaster.data.tft import Catalog, Unit
from grandmaster.engine.tft.comps import ItemStrength
from grandmaster.ui.icons import IconCache
from grandmaster.ui.theme import Theme
from grandmaster.ui.theme.shapes import paint_tier
from grandmaster.ui.widgets.bars import delta_axis, paint_delta_bar
from grandmaster.ui.widgets.icons import IconWidget, paint_icon, paint_item_icon
from grandmaster.ui.widgets.prose import fold
from grandmaster.ui.widgets.tft.table import Column, Columns
from grandmaster.ui.widgets.tft.units import FACE_ZOOM
from grandmaster.ui.widgets.tft.wording import gain_text
from grandmaster.ui.wording import games_text

HOLDERS = 4  # 列几个常带它的弈子
MIN_SPAN = 0.4  # 横条的总长至少代表这么多名，差距很小时不画得很夸张
ITEM_COLUMNS = Columns((Column("常带它的弈子", 136, "text"), Column("", 0, "text"), Column("比同类高", 84, "lead"),
                        Column("平均名次", 70), Column("使用率", 58)), start=256)  # 左边放得下「光明版斯特拉克的挑战护手」


class StrengthRow(IconWidget):
    """图标、名字和配方、谁常带它，右边是比同类装备好多少、平均名次和使用率。点头像看那个弈子。"""

    unitClicked = Signal(str)
    H, ICON, FACE, STEP = 54, 34, 26, 31

    def __init__(self, theme: Theme, icons: IconCache | None, catalog: Catalog, strength: ItemStrength, gains: list[float],
                 show_badge: bool = False, best: bool = False) -> None:
        """gains：同一类装备的全部数字，横条按它们定长短。show_badge：左边没有档位标签时，把档位画在行里。
        best：这一类里最强的一件，横条用强调色。"""
        super().__init__(theme, icons)
        self.strength, self.gains, self.show_badge, self.best = strength, gains, show_badge, best
        self.item = catalog.items[strength.item]
        self.recipe = " + ".join(catalog.items[r].name for r in self.item.recipe if r in catalog.items)
        self.holders = [catalog.units[u] for u in strength.record.holders[:HOLDERS] if u in catalog.units]
        self.setFixedHeight(self.H)
        self.setMinimumWidth(480)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.setMouseTracking(True)
        self.setAccessibleName(f"{self.item.name}，{strength.tier} 档，{gain_text(strength.gain)}")

    # ------------------------------------------------------------------ 交互
    def _face(self, i: int) -> QRectF:
        x = ITEM_COLUMNS.place(self.width())[0][1].x()
        return QRectF(round(x + i * self.STEP), (self.H - self.FACE) / 2, self.FACE, self.FACE)

    def center(self, i: int) -> QPointF:
        """第几个头像的中心。"""
        return self._face(i).center()

    def _hit(self, pos: QPointF) -> Unit | None:
        return next((u for i, u in enumerate(self.holders) if self._face(i).contains(pos)), None)

    def mouseMoveEvent(self, event) -> None:  # noqa: N802
        unit = self._hit(event.position())
        self.setCursor(Qt.PointingHandCursor if unit else Qt.ArrowCursor)
        self.setToolTip(f"{unit.name}（{unit.cost} 费）\n点一下看他带什么装备" if unit else self._tip())

    def mousePressEvent(self, event) -> None:  # noqa: N802
        unit = self._hit(event.position())
        if event.button() == Qt.LeftButton and unit is not None:
            self.unitClicked.emit(unit.id)

    def _tip(self) -> str:
        place = self.strength.record.place
        facts = f"{games_text(place.n)}，平均第 {place.avg:.2f} 名，前四率 {place.top4:.0%}"
        return fold(f"{self.item.name}\n{self.item.text}\n\n{facts}", self.theme.font("note"))

    # ------------------------------------------------------------------ 绘制
    def _name_x(self) -> int:
        return (32 if self.show_badge else 0) + self.ICON + 12

    def name_room(self) -> int:
        """名字和配方最多写多宽。"""
        return int(ITEM_COLUMNS.place(self.width())[0][1].x()) - self._name_x() - 8

    def paintEvent(self, event) -> None:  # noqa: N802
        t, r, h = self.theme, self.strength, self.H
        p = QPainter(self)
        _, bar, gain, avg, share = (rect for _, rect in ITEM_COLUMNS.place(self.width()))
        if self.show_badge:
            paint_tier(p, t, QRectF(0, (h - 20) / 2, 20, 20), r.tier)
        x, room = self._name_x(), self.name_room()
        paint_item_icon(p, t, self.icons, QRectF(x - self.ICON - 12, (h - self.ICON) / 2, self.ICON, self.ICON),
                        self.item.name, self.item.icon)
        p.setFont(t.font("cell"))
        p.setPen(t.color("ink"))
        p.drawText(QRectF(x, 7 if self.recipe else 0, room, 22 if self.recipe else h), Qt.AlignLeft | Qt.AlignVCenter,
                   QFontMetrics(p.font()).elidedText(self.item.name, Qt.ElideRight, room))
        if self.recipe:
            p.setFont(t.font("small"))
            p.setPen(t.color("fig-cap-ink"))
            p.drawText(QRectF(x, 28, room, 18), Qt.AlignLeft | Qt.AlignVCenter,
                       QFontMetrics(p.font()).elidedText(self.recipe, Qt.ElideRight, room))
        for i, u in enumerate(self.holders):
            paint_icon(p, t, self.icons, u.icon, self._face(i), u.name, FACE_ZOOM)
        track = QRectF(bar.x() + 8, 0, bar.width() - 16, h)
        zero, per = delta_axis(track, self.gains, MIN_SPAN, num_w=0)
        paint_delta_bar(p, t, track, r.gain, zero, per, "accent" if self.best else "ink-3", fmt="")
        p.setFont(t.font("data"))
        p.setPen(t.delta_color(r.gain))
        p.drawText(QRectF(gain.x(), 0, gain.width(), h), Qt.AlignRight | Qt.AlignVCenter, gain_text(r.gain))
        p.setFont(t.font("data", 13))
        p.setPen(t.color("ink-2"))
        used = r.record.share
        for rect, value in ((avg, f"{r.record.place.avg:.2f}"), (share, f"{used:.0%}" if used >= 0.1 else f"{used:.1%}")):
            p.drawText(QRectF(rect.x(), 0, rect.width(), h), Qt.AlignRight | Qt.AlignVCenter, value)
        p.end()
