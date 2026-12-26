"""叠在别的程序上面的透明窗口：置顶、点击穿透、不抢焦点、不会被截屏识别进去。

需要游戏使用「无边框」或「窗口」模式，全屏独占模式下任何悬浮窗都显示不出来。
"""

from __future__ import annotations

from PySide6.QtCore import QRect, Qt
from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import QWidget

from grandmaster.geometry import Rect
from grandmaster.system.windows import exclude_from_capture


def locate(target: Rect) -> tuple[QRect, QRect]:
    """别的程序的窗口（物理像素）在界面坐标里的位置，和它所在的屏幕能用的区域。

    每个屏幕以自己的左上角为原点缩放，几个屏幕缩放不一样时，要先知道窗口在哪个屏幕上。
    """
    cx, cy = target.left + target.width / 2, target.top + target.height / 2

    def holds(screen) -> bool:
        g, k = screen.geometry(), screen.devicePixelRatio()
        return g.x() <= cx < g.x() + g.width() * k and g.y() <= cy < g.y() + g.height() * k

    screen = next((s for s in QGuiApplication.screens() if holds(s)), QGuiApplication.primaryScreen())
    origin, k = screen.geometry().topLeft(), screen.devicePixelRatio()
    rect = QRect(round(origin.x() + (target.left - origin.x()) / k), round(origin.y() + (target.top - origin.y()) / k),
                 round(target.width / k), round(target.height / k))
    return rect, screen.availableGeometry()


class PassthroughWindow(QWidget):
    def __init__(self, interactive: bool = False) -> None:
        super().__init__(None)
        flags = Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.Tool | Qt.WindowDoesNotAcceptFocus
        if not interactive:
            flags |= Qt.WindowTransparentForInput
        self.setWindowFlags(flags)
        self.setAttribute(Qt.WA_TranslucentBackground)
        if not interactive:
            self.setAttribute(Qt.WA_TransparentForMouseEvents)
        self.setAttribute(Qt.WA_ShowWithoutActivating)

    def dpr(self) -> float:
        screen = self.screen() or QGuiApplication.primaryScreen()
        return screen.devicePixelRatio() if screen else 1.0

    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        exclude_from_capture(int(self.winId()))
