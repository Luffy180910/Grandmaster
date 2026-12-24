"""动效：多长、什么曲线，以及系统关掉动画时直接停在最终位置。"""

from __future__ import annotations

from typing import Callable

from PySide6.QtCore import QEasingCurve, QObject, Qt, QVariantAnimation
from PySide6.QtGui import QGuiApplication

DIM = 0.35  # 旁边的行退到多淡
DIM_MS, LOOK_MS = 250, 450  # 旁边退后；换深浅


def allowed() -> bool:
    """系统设置里关掉了动画，或者没有真的窗口（测试、渲染图片）时不动。"""
    app = QGuiApplication.instance()
    if app is None or app.platformName() == "offscreen":
        return False
    accessibility = getattr(app.styleHints(), "accessibility", None)  # Qt 6.10 起才有
    motion = getattr(accessibility(), "motionPreference", None) if accessibility else None
    return motion is None or motion() != Qt.MotionPreference.ReducedMotion


class Tween(QVariantAnimation):
    """从一个数变到另一个数，每一步调用 step。不让动时直接到终点。"""

    def __init__(self, owner: QObject, ms: int, step: Callable[[float], None]) -> None:
        super().__init__(owner)
        self.step = step
        self.setDuration(ms)
        self.setEasingCurve(QEasingCurve.OutCubic)
        self.valueChanged.connect(step)

    def go(self, start: float, end: float) -> None:
        self.stop()
        if start == end or not allowed():
            self.step(end)
            return
        self.setStartValue(float(start))
        self.setEndValue(float(end))
        self.start()
