"""换深浅或强调色时，旧的样子盖在上面慢慢淡掉，不会一下子闪白。"""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtGui import QPainter
from PySide6.QtWidgets import QWidget

from grandmaster.ui.theme.motion import LOOK_MS, Tween


class LookFade(QWidget):
    def __init__(self, window: QWidget) -> None:
        """在换之前造出来：先拍下现在的样子，盖在整个窗口上。"""
        picture = window.grab()
        super().__init__(window)
        self.picture, self.left = picture, 1.0
        self.setAttribute(Qt.WA_TransparentForMouseEvents)
        self.setGeometry(window.rect())
        self.show()
        self.raise_()
        self.tween = Tween(self, LOOK_MS, self._step)
        self.tween.finished.connect(self.deleteLater)

    def _step(self, left: float) -> None:
        self.left = left
        self.update()

    def start(self) -> None:
        """换好了，开始淡掉。"""
        self.tween.go(1.0, 0.0)

    def paintEvent(self, event) -> None:  # noqa: N802
        p = QPainter(self)
        p.setOpacity(self.left)
        p.drawPixmap(0, 0, self.picture)
        p.end()
