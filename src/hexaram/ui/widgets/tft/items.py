"""一件装备的强度。"""

from __future__ import annotations

import math

from PySide6.QtCore import QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QFont, QFontMetrics, QPainter
from PySide6.QtWidgets import QSizePolicy

from hexaram.data.tft import Catalog, Unit
from hexaram.engine.tft import ItemStrength
from hexaram.ui.icons import IconCache
from hexaram.ui.theme import Theme, paint_tier_badge
from hexaram.ui.widgets.bars import delta_axis, paint_delta_bar
from hexaram.ui.widgets.icons import IconWidget, paint_hex_icon, paint_item_icon
from hexaram.ui.widgets.tft.table import PAD, Column, Columns
from hexaram.ui.wording import gain_text, games_text

HOLDERS = 4  # 列几个常带它的弈子
MIN_SPAN = 0.4  # 横条的总长至少代表这么多名，差距很小时不画得很夸张
ITEM_COLUMNS = Columns((Column("常带它的弈子", 134, "text"), Column("", 0, "text"), Column("比同类高", 74, "lead"),
                        Column("平均名次", 66), Column("使用率", 58)), start=272)  # 左边放得下「光明版斯特拉克的挑战护手」


class StrengthRow(IconWidget):
    """图标、名字和配方、谁常带它，右边是比同类装备好多少、平均名次和使用率。点头像看那个弈子。"""

    unitClicked = Signal(str)
    H, R, STEP = 54, 14.0, 32.0

    def __init__(self, theme: Theme, icons: IconCache | None, catalog: Catalog, strength: ItemStrength, gains: list[float],
                 show_badge: bool = False) -> None:
        """gains：同一类装备的全部数字，横条按它们定长短。show_badge：左边没有档位标签时，把档位画在行里。"""
        super().__init__(theme, icons)
        self.strength, self.gains, self.show_badge = strength, gains, show_badge
        self.item = catalog.items[strength.item]
        self.recipe = " + ".join(catalog.items[r].name for r in self.item.recipe if r in catalog.items)
        self.holders = [catalog.units[u] for u in strength.record.holders[:HOLDERS] if u in catalog.units]
        self.setFixedHeight(self.H)
        self.setMinimumWidth(480)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.setMouseTracking(True)
        self.setAccessibleName(f"{self.item.name}，{strength.tier} 档，{gain_text(strength.gain)}")

    # ------------------------------------------------------------------ 交互
    def center(self, i: int) -> QPointF:
        """第几个头像的中心。"""
        x = ITEM_COLUMNS.place(self.width())[0][1].x()
        return QPointF(x + self.R + 2 + i * self.STEP, self.H / 2)

    def _hit(self, pos: QPointF) -> Unit | None:
        return next((u for i, u in enumerate(self.holders)
                     if math.hypot(self.center(i).x() - pos.x(), self.center(i).y() - pos.y()) < self.R + 1), None)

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
        return f"{self.item.name}\n{self.item.text}\n\n{games_text(place.n)}，平均第 {place.avg:.2f} 名，前四率 {place.top4:.0%}"

    # ------------------------------------------------------------------ 绘制
    def paintEvent(self, event) -> None:  # noqa: N802
        t, r, h = self.theme, self.strength, self.H
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        holders, bar, gain, avg, share = (rect for _, rect in ITEM_COLUMNS.place(self.width()))
        x = float(PAD)
        if self.show_badge:
            paint_tier_badge(p, t, QPointF(x + 12, h / 2), 13, r.tier)
            x += 36
        paint_item_icon(p, t, self.icons, QRectF(x, (h - 36) / 2, 36, 36), self.item.name, self.item.icon, False, 6)
        x += 47
        room = holders.x() - x - 8
        p.setFont(t.font("ui", 14))
        p.setPen(t.color("chalk"))
        p.drawText(QRectF(x, 7 if self.recipe else 0, room, 22 if self.recipe else h), Qt.AlignLeft | Qt.AlignVCenter,
                   QFontMetrics(p.font()).elidedText(self.item.name, Qt.ElideRight, int(room)))
        if self.recipe:
            p.setFont(t.font("ui", 12))
            p.setPen(t.color("dim"))
            p.drawText(QRectF(x, 28, room, 18), Qt.AlignLeft | Qt.AlignVCenter,
                       QFontMetrics(p.font()).elidedText(self.recipe, Qt.ElideRight, int(room)))
        for i, u in enumerate(self.holders):
            paint_hex_icon(p, t, self.icons, u.icon, self.center(i), self.R, u.name, t.cost_color(u.cost), 1.5, zoom=1.08)
        track = QRectF(bar.x(), 0, bar.width() - 8, h)
        zero, per = delta_axis(track, self.gains, MIN_SPAN, num_w=0)
        paint_delta_bar(p, t, track, r.gain, zero, per, fmt="")
        p.setFont(t.font("num", 15, QFont.DemiBold))
        p.setPen(t.delta_color(r.gain))
        p.drawText(QRectF(gain.x(), 0, gain.width(), h), Qt.AlignRight | Qt.AlignVCenter, gain_text(r.gain))
        p.setFont(t.font("num", 14, QFont.DemiBold))
        p.setPen(t.color("fog"))
        used = r.record.share
        for rect, value in ((avg, f"{r.record.place.avg:.2f}"), (share, f"{used:.0%}" if used >= 0.1 else f"{used:.1%}")):
            p.drawText(QRectF(rect.x(), 0, rect.width(), h), Qt.AlignRight | Qt.AlignVCenter, value)
        p.end()
