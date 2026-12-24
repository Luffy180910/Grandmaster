"""让 Windows 标题栏和界面同色。"""

from __future__ import annotations

import sys

from grandmaster.ui.theme.theme import Theme


def style_titlebar(widget, theme: Theme) -> None:
    """让 Windows 的标题栏和界面同色（Win11 可以指定颜色，Win10 只能切换深浅）。"""
    if sys.platform != "win32":
        return
    try:
        import ctypes

        dwm = ctypes.windll.dwmapi.DwmSetWindowAttribute
        hwnd = ctypes.c_void_p(int(widget.winId()))

        def put(attr: int, value: int) -> None:
            v = ctypes.c_int(value)
            dwm(hwnd, ctypes.c_uint(attr), ctypes.byref(v), ctypes.sizeof(v))

        def colorref(name: str) -> int:
            q = theme.color(name)
            return q.red() | (q.green() << 8) | (q.blue() << 16)

        put(20, 1 if theme.mode == "dark" else 0)  # DWMWA_USE_IMMERSIVE_DARK_MODE
        put(35, colorref("bg"))  # DWMWA_CAPTION_COLOR
        put(36, colorref("ink-2"))  # DWMWA_TEXT_COLOR
    except Exception:  # noqa: BLE001  旧系统不支持就保持默认标题栏
        pass
