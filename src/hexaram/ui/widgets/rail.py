"""侧栏里的导航、状态行、深浅切换按钮。"""

from __future__ import annotations

import math

from PySide6.QtCore import QPointF, QRectF, QSize, Qt
from PySide6.QtGui import QFont, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QAbstractButton, QHBoxLayout, QWidget

from hexaram.ui.theme import Theme, hex_path
from hexaram.ui.widgets.basic import ElidedLabel


class NavButton(QAbstractButton):
    """侧栏的一项：选中时左边出现一个实心六边形，不用色块。"""

    H = 42

    def __init__(self, theme: Theme, text: str) -> None:
        super().__init__()
        self.theme = theme
        self.setText(text)
        self.setCheckable(True)
        self.setCursor(Qt.PointingHandCursor)
        self.setFixedHeight(self.H)
        self.setFocusPolicy(Qt.StrongFocus)

    def sizeHint(self) -> QSize:  # noqa: N802
        return QSize(180, self.H)

    def paintEvent(self, event) -> None:  # noqa: N802
        t = self.theme
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        h = self.height()
        active = self.isChecked()
        c = QPointF(30, h / 2)
        if active:
            p.fillPath(hex_path(c, 6), t.color("accent"))
        elif self.underMouse() or self.hasFocus():
            p.setPen(QPen(t.color("accent") if self.hasFocus() else t.color("dim"), 1.4))
            p.drawPath(hex_path(c, 5.5))
        p.setFont(t.font("ui", 15, QFont.DemiBold if active else QFont.Normal))
        p.setPen(t.color("chalk") if active or self.underMouse() else t.color("fog"))
        p.drawText(QRectF(48, 0, self.width() - 54, h), Qt.AlignVCenter | Qt.AlignLeft, self.text())
        p.end()

    def enterEvent(self, event) -> None:  # noqa: N802
        self.update()

    def leaveEvent(self, event) -> None:  # noqa: N802
        self.update()


class StatusRow(QWidget):
    COLORS = {"ok": "up", "warn": "brass", "error": "down", "off": "dim"}

    def __init__(self, theme: Theme, title: str) -> None:
        super().__init__()
        self.theme = theme
        self.state = "off"
        self.name = title
        self.setFixedHeight(22)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(42, 0, 14, 0)
        lay.setSpacing(0)
        self.text = ElidedLabel(title)
        self.text.setProperty("role", "faint")
        lay.addWidget(self.text, 1)

    def set_status(self, text: str, state: str, detail: str = "") -> None:
        self.state = state
        self.text.setText(text)
        self.setToolTip(f"{self.name}：{detail or text}")
        self.update()

    def paintEvent(self, event) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(Qt.NoPen)
        p.setBrush(self.theme.color(self.COLORS.get(self.state, "dim")))
        p.drawEllipse(QPointF(30, self.height() / 2), 3, 3)
        p.end()


class ModeButton(QAbstractButton):
    """深色 / 浅色切换：画的是切换之后的样子（深色时画太阳）。"""

    def __init__(self, theme: Theme) -> None:
        super().__init__()
        self.theme = theme
        self.setFixedSize(30, 30)
        self.setCursor(Qt.PointingHandCursor)
        self.setFocusPolicy(Qt.StrongFocus)
        self.setAccessibleName("切换深色或浅色")

    def paintEvent(self, event) -> None:  # noqa: N802
        t = self.theme
        self.setToolTip("换成浅色" if t.mode == "dark" else "换成深色")
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        color = t.color("accent") if self.underMouse() or self.hasFocus() else t.color("dim")
        c = QPointF(15, 15)
        if t.mode == "dark":
            p.setPen(QPen(color, 1.6, Qt.SolidLine, Qt.RoundCap))
            p.drawEllipse(c, 4.2, 4.2)
            for i in range(8):
                a = math.radians(45 * i)
                p.drawLine(QPointF(c.x() + 7 * math.cos(a), c.y() + 7 * math.sin(a)),
                           QPointF(c.x() + 9 * math.cos(a), c.y() + 9 * math.sin(a)))
        else:
            moon = QPainterPath()
            moon.addEllipse(c, 7.5, 7.5)
            cut = QPainterPath()
            cut.addEllipse(QPointF(c.x() + 4, c.y() - 3), 6.4, 6.4)
            p.fillPath(moon.subtracted(cut), color)
        p.end()

    def enterEvent(self, event) -> None:  # noqa: N802
        self.update()

    def leaveEvent(self, event) -> None:  # noqa: N802
        self.update()
