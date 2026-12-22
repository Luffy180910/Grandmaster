"""叠在别的程序上面的透明窗口：置顶、点击穿透、不抢焦点、不会被截屏识别进去。

需要游戏使用「无边框」或「窗口」模式，全屏独占模式下任何悬浮窗都显示不出来。
"""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import QWidget

from hexaram.system.windows import exclude_from_capture


class PassthroughWindow(QWidget):
    def __init__(self) -> None:
        super().__init__(None)
        self.setWindowFlags(
            Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.Tool
            | Qt.WindowTransparentForInput | Qt.WindowDoesNotAcceptFocus
        )
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setAttribute(Qt.WA_TransparentForMouseEvents)
        self.setAttribute(Qt.WA_ShowWithoutActivating)

    def dpr(self) -> float:
        screen = self.screen() or QGuiApplication.primaryScreen()
        return screen.devicePixelRatio() if screen else 1.0

    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        exclude_from_capture(int(self.winId()))
