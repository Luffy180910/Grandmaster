"""把自己开着的窗口画下来：主窗口、叠在游戏上的面板、桌宠。出错时存下来用。

它们大多设成了不被截屏（免得识别到自己），所以游戏截图里没有，要单独存，再写明各自在屏幕的哪里。
"""

from __future__ import annotations

from functools import partial
from pathlib import Path

from PySide6.QtCore import QRect
from PySide6.QtGui import QGuiApplication, QImage
from PySide6.QtWidgets import QApplication

from grandmaster.services.feedback import OwnWindows


def _numbers(rect: QRect) -> list[int]:
    return [rect.x(), rect.y(), rect.width(), rect.height()]


def _save(image: QImage, path: Path) -> None:
    image.save(str(path))


def own_windows() -> OwnWindows:
    """位置是界面坐标，乘上所在屏幕的缩放才是物理像素。"""
    windows, pictures = [], {}
    for w in QApplication.topLevelWidgets():
        if not w.isVisible() or w.width() < 2 or w.height() < 2:
            continue
        name = f"window-{len(windows) + 1}-{type(w).__name__}.png"
        windows.append({"file": name, "place": _numbers(w.geometry()), "scale": w.devicePixelRatioF(),
                        "screen": w.screen().name() if w.screen() else "", "minimized": w.isMinimized()})
        pictures[name] = partial(_save, w.grab().toImage())  # 画要在主线程，存成文件可以放到后台
    screens = [{"name": s.name(), "place": _numbers(s.geometry()), "free": _numbers(s.availableGeometry()), "scale": s.devicePixelRatio()}
               for s in QGuiApplication.screens()]
    return OwnWindows({"open": windows, "screens": screens}, pictures)
