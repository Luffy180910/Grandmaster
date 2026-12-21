"""定位游戏窗口并截屏（mss）。坐标统一为屏幕物理像素。"""

from __future__ import annotations

import sys
import threading
from dataclasses import dataclass

GAME_WINDOW_CLASS = "RiotWindowClass"
CLIENT_WINDOW_CLASS = "RCLIENT"  # 英雄联盟客户端（LeagueClientUx）的主窗口


@dataclass(frozen=True)
class Rect:
    left: int
    top: int
    width: int
    height: int

    @property
    def right(self) -> int:
        return self.left + self.width

    @property
    def bottom(self) -> int:
        return self.top + self.height

    def sub(self, fractions: tuple[float, float, float, float] | list[float]) -> "Rect":
        """按比例取子区域：(left, top, right, bottom)，取值 0~1。"""
        l, t, r, b = fractions
        return Rect(
            self.left + int(self.width * l),
            self.top + int(self.height * t),
            max(1, int(self.width * (r - l))),
            max(1, int(self.height * (b - t))),
        )


def enable_dpi_awareness() -> None:
    """让坐标和截屏都使用物理像素（Qt 启动后本身也会设置，这里是兜底）。"""
    if sys.platform != "win32":
        return
    import ctypes

    try:
        ctypes.windll.user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))  # PER_MONITOR_AWARE_V2
    except Exception:
        try:
            ctypes.windll.shcore.SetProcessDpiAwareness(2)
        except Exception:
            pass


def _user32():
    import ctypes
    from ctypes import wintypes

    user32 = ctypes.WinDLL("user32", use_last_error=True)
    user32.FindWindowW.argtypes = [wintypes.LPCWSTR, wintypes.LPCWSTR]
    user32.FindWindowW.restype = wintypes.HWND
    user32.IsIconic.argtypes = [wintypes.HWND]
    user32.GetClientRect.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.RECT)]
    user32.ClientToScreen.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.POINT)]
    user32.GetForegroundWindow.restype = wintypes.HWND
    user32.IsWindowVisible.argtypes = [wintypes.HWND]
    return user32


def find_game_window() -> Rect | None:
    """游戏窗口（客户区）的位置；游戏未运行或最小化时返回 None。"""
    if sys.platform != "win32":
        return None
    import ctypes
    from ctypes import wintypes

    user32 = _user32()
    hwnd = user32.FindWindowW(GAME_WINDOW_CLASS, None)
    if not hwnd or user32.IsIconic(hwnd):
        return None
    rect = wintypes.RECT()
    if not user32.GetClientRect(hwnd, ctypes.byref(rect)):
        return None
    pt = wintypes.POINT(0, 0)
    user32.ClientToScreen(hwnd, ctypes.byref(pt))
    if rect.right <= 0 or rect.bottom <= 0:
        return None
    return Rect(pt.x, pt.y, rect.right - rect.left, rect.bottom - rect.top)


@dataclass(frozen=True)
class WindowInfo:
    rect: Rect
    foreground: bool


def window_info(class_name: str) -> WindowInfo | None:
    """按窗口类名找窗口：位置（客户区，物理像素）和是否在最前面；找不到或最小化时返回 None。"""
    if sys.platform != "win32":
        return None
    import ctypes
    from ctypes import wintypes

    user32 = _user32()
    hwnd = user32.FindWindowW(class_name, None)
    if not hwnd or user32.IsIconic(hwnd) or not user32.IsWindowVisible(hwnd):
        return None
    rect = wintypes.RECT()
    if not user32.GetClientRect(hwnd, ctypes.byref(rect)) or rect.right <= 0 or rect.bottom <= 0:
        return None
    pt = wintypes.POINT(0, 0)
    user32.ClientToScreen(hwnd, ctypes.byref(pt))
    fg = user32.GetForegroundWindow()
    return WindowInfo(Rect(pt.x, pt.y, rect.right - rect.left, rect.bottom - rect.top), bool(fg) and fg == hwnd)


def is_game_foreground() -> bool:
    if sys.platform != "win32":
        return False
    user32 = _user32()
    hwnd = user32.FindWindowW(GAME_WINDOW_CLASS, None)
    return bool(hwnd) and user32.GetForegroundWindow() == hwnd


def primary_monitor() -> Rect:
    import mss

    with mss.mss() as sct:
        m = sct.monitors[1]
        return Rect(m["left"], m["top"], m["width"], m["height"])


_local = threading.local()


def _sct():
    """每个线程一个 mss 实例（mss 不能跨线程用，每次新建又要重新申请设备上下文，比较慢）。"""
    sct = getattr(_local, "sct", None)
    if sct is None:
        import mss

        sct = _local.sct = mss.mss()
    return sct


def grab(rect: Rect):
    """截取屏幕区域，返回 PIL.Image（RGB）。可在任意线程调用。"""
    from PIL import Image

    box = {"left": rect.left, "top": rect.top, "width": rect.width, "height": rect.height}
    try:
        shot = _sct().grab(box)
    except Exception:
        # 显示器变化等情况下旧实例可能失效，重建一次
        _local.sct = None
        shot = _sct().grab(box)
    return Image.frombytes("RGB", shot.size, shot.bgra, "raw", "BGRX")
