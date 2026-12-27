"""Windows 窗口：查找英雄联盟客户端和游戏的窗口，让自己的窗口不被截屏。

坐标统一为屏幕物理像素；不是 Windows 时查找都返回 None。
"""

from __future__ import annotations

import sys
from dataclasses import dataclass

from grandmaster.geometry import Rect

GAME_WINDOW_CLASS = "RiotWindowClass"
CLIENT_WINDOW_CLASS = "RCLIENT"  # 英雄联盟客户端（LeagueClientUx）的主窗口
TFT_WINDOW_CLASS = "UnrealWindow"  # 云顶的独立客户端。照虚幻引擎的默认名字写的，还没在国服真机上核对；别的虚幻游戏也叫这个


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


@dataclass(frozen=True)
class Foreground:
    pid: int
    rect: Rect


def foreground_window() -> Foreground | None:
    """正在用的那个窗口：属于哪个进程、客户区在哪。"""
    if sys.platform != "win32":
        return None
    import ctypes
    from ctypes import wintypes

    user32 = _user32()
    user32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
    hwnd = user32.GetForegroundWindow()
    if not hwnd or user32.IsIconic(hwnd):
        return None
    pid, rect, pt = wintypes.DWORD(), wintypes.RECT(), wintypes.POINT(0, 0)
    user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    if not user32.GetClientRect(hwnd, ctypes.byref(rect)) or rect.right <= 0 or rect.bottom <= 0:
        return None
    user32.ClientToScreen(hwnd, ctypes.byref(pt))
    return Foreground(int(pid.value), Rect(pt.x, pt.y, rect.right, rect.bottom))


def cursor_position() -> tuple[int, int] | None:
    """鼠标现在在哪（物理像素）。只看，不移动。"""
    if sys.platform != "win32":
        return None
    import ctypes
    from ctypes import wintypes

    pt = wintypes.POINT()
    return (pt.x, pt.y) if ctypes.WinDLL("user32").GetCursorPos(ctypes.byref(pt)) else None


def exclude_from_capture(hwnd: int) -> None:
    """让一个窗口不出现在截屏里（Windows 10 2004 以上），避免把自己的提示识别进去。"""
    if sys.platform != "win32":
        return
    import ctypes
    from ctypes import wintypes

    WDA_EXCLUDEFROMCAPTURE = 0x11
    try:
        fn = ctypes.windll.user32.SetWindowDisplayAffinity
        fn.argtypes = [wintypes.HWND, wintypes.DWORD]
        fn(hwnd, WDA_EXCLUDEFROMCAPTURE)
    except Exception:  # noqa: BLE001  旧系统不支持
        pass
