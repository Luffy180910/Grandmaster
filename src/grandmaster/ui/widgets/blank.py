"""还没有内容可看时：墨点蹲在一片点阵里，旁边一句话说明这里会出现什么。"""

from __future__ import annotations

from PySide6.QtCore import QRectF, QTimer
from PySide6.QtGui import QPainter
from PySide6.QtWidgets import QVBoxLayout, QWidget

from grandmaster.ui.theme import Theme, motion
from grandmaster.ui.theme.pixels import MODIAN_H, MODIAN_W, paint_dots, paint_modian
from grandmaster.ui.theme.shapes import fill
from grandmaster.ui.widgets.basic import label

PIXEL = 4  # 墨点一格画多大
X, H = 36, 168
BLINK_EVERY_MS, BLINK_MS = 4800, 150


class Blank(QWidget):
    def __init__(self, theme: Theme, text: str = "", lines: str = "上下") -> None:
        """lines：哪边画线。紧挨着别的分隔线的那边不画。"""
        super().__init__()
        self.theme, self.lines = theme, lines
        self.shut = False
        self.setMinimumHeight(H)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(X + MODIAN_W * PIXEL + 32, 10, 24, 10)
        self.text = label(text, "muted", wrap=True)
        self.text.setMaximumWidth(420)
        lay.addWidget(self.text)
        self._blink = QTimer(self)
        self._blink.timeout.connect(self._close_eyes)

    def _close_eyes(self) -> None:
        self._set_shut(True)
        QTimer.singleShot(BLINK_MS, self, lambda: self._set_shut(False))

    def _set_shut(self, on: bool) -> None:
        self.shut = on
        self.update()

    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        if motion.allowed():
            self._blink.start(BLINK_EVERY_MS)

    def hideEvent(self, event) -> None:  # noqa: N802
        super().hideEvent(event)
        self._blink.stop()

    def paintEvent(self, event) -> None:  # noqa: N802
        t, w, h = self.theme, self.width(), self.height()
        p = QPainter(self)
        paint_dots(p, t, QRectF(0, 0, w, h))
        for side, y in (("上", 0), ("下", h - 1)):
            if side in self.lines:
                fill(p, 0, y, w, 1, t.color("line-soft"))
        paint_modian(p, X, (h - MODIAN_H * PIXEL) // 2, PIXEL, self.shut)
        p.end()
