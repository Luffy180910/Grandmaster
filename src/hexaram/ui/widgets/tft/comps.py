"""阵容列表的一行。"""

from __future__ import annotations

import math

from PySide6.QtCore import QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QFont, QFontMetrics, QPainter
from PySide6.QtWidgets import QSizePolicy, QWidget

from hexaram.data.tft import Catalog
from hexaram.ui.icons import IconCache
from hexaram.ui.theme import Theme, paint_tier_badge
from hexaram.ui.widgets.tft.units import UnitCell, paint_unit


class CompRow(QWidget):
    """一套阵容：档位、名字、弈子，右边是数字。点一下展开。"""

    clicked = Signal()
    H, R, NUM_W = 98, 19.0, 74

    def __init__(self, theme: Theme, icons: IconCache | None, catalog: Catalog, badge: str, title: str, note: str,
                 cells: list[UnitCell], numbers: list[tuple[str, str]]) -> None:
        super().__init__()
        self.theme, self.icons, self.catalog = theme, icons, catalog
        self.badge, self.title, self.note = badge, title, note
        self.cells, self.numbers = cells, numbers
        self.opened = False
        self.setFixedHeight(self.H)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.setCursor(Qt.PointingHandCursor)
        self.setFocusPolicy(Qt.StrongFocus)
        self.setAccessibleName(title)
        self.setMouseTracking(True)
        if icons is not None:
            icons.loaded.connect(lambda _url: self.update())

    def set_opened(self, on: bool) -> None:
        self.opened = on
        self.update()

    def mousePressEvent(self, event) -> None:  # noqa: N802
        if event.button() == Qt.LeftButton:
            self.clicked.emit()

    def keyPressEvent(self, event) -> None:  # noqa: N802
        if event.key() in (Qt.Key_Return, Qt.Key_Enter, Qt.Key_Space):
            self.clicked.emit()
        else:
            super().keyPressEvent(event)

    def _centers(self) -> list[QPointF]:
        step = min(46.0, (self.width() - 52 - self.NUM_W * len(self.numbers) - 24) / max(1, len(self.cells)))
        return [QPointF(52 + self.R + 2 + i * step, 61) for i in range(len(self.cells))]

    def mouseMoveEvent(self, event) -> None:  # noqa: N802
        pos = event.position()
        hit = next((c for c, at in zip(self.cells, self._centers()) if math.hypot(at.x() - pos.x(), at.y() - pos.y()) < self.R), None)
        text = ""
        if hit is not None:
            names = "、".join(self.catalog.items[i].name for i in hit.items if i in self.catalog.items)
            text = f"{hit.unit.name}（{hit.unit.cost} 费）" + (f"\n{names}" if names else "") + ("\n可以换" if hit.faded else "")
        self.setToolTip(text)

    def enterEvent(self, event) -> None:  # noqa: N802
        self.update()

    def leaveEvent(self, event) -> None:  # noqa: N802
        self.update()

    def paintEvent(self, event) -> None:  # noqa: N802
        t = self.theme
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        w = self.width()
        hot = self.underMouse() or self.hasFocus()
        paint_tier_badge(p, t, QPointF(18, 49), 17, self.badge)
        p.setFont(t.font("kai", 17))
        p.setPen(t.color("accent") if self.opened or hot else t.color("chalk"))
        right = w - self.NUM_W * len(self.numbers) - 12
        name = QFontMetrics(p.font()).elidedText(self.title, Qt.ElideRight, int(right - 52))
        p.drawText(QRectF(52, 2, right - 52, 24), Qt.AlignLeft | Qt.AlignVCenter, name)
        if self.note:
            x = 52 + QFontMetrics(p.font()).horizontalAdvance(name) + 12
            p.setFont(t.font("ui", 12))
            p.setPen(t.color("dim"))
            p.drawText(QRectF(x, 3, max(0, right - x), 24), Qt.AlignLeft | Qt.AlignVCenter,
                       QFontMetrics(p.font()).elidedText(self.note, Qt.ElideRight, int(max(0, right - x))))
        for c, cell in zip(self._centers(), self.cells):
            paint_unit(p, t, self.icons, self.catalog, c, self.R, cell)
        for i, (value, caption) in enumerate(reversed(self.numbers)):
            x = w - self.NUM_W * (i + 1)
            lead = i == len(self.numbers) - 1
            p.setFont(t.font("num", 20 if lead else 15, QFont.DemiBold))
            p.setPen(t.color("chalk") if lead else t.color("fog"))
            p.drawText(QRectF(x, 29, self.NUM_W, 26), Qt.AlignRight | Qt.AlignVCenter, value)
            p.setFont(t.font("ui", 12))
            p.setPen(t.color("dim"))
            p.drawText(QRectF(x, 55, self.NUM_W, 18), Qt.AlignRight | Qt.AlignVCenter, caption)
        p.end()
