"""Windows 全局热键（RegisterHotKey），在独立线程里跑消息循环。"""

from __future__ import annotations

import sys
import threading
from typing import Callable

MODIFIERS = {"alt": 0x0001, "ctrl": 0x0002, "control": 0x0002, "shift": 0x0004, "win": 0x0008}
MOD_NOREPEAT = 0x4000
WM_HOTKEY = 0x0312
WM_QUIT = 0x0012


def parse_hotkey(spec: str) -> tuple[int, int]:
    """"ctrl+alt+h" → (modifiers, virtual-key code)。"""
    mods = 0
    vk = 0
    for part in spec.lower().replace(" ", "").split("+"):
        if part in MODIFIERS:
            mods |= MODIFIERS[part]
        elif len(part) == 1 and part.isalnum():
            vk = ord(part.upper())
        elif part.startswith("f") and part[1:].isdigit() and 1 <= int(part[1:]) <= 24:
            vk = 0x70 + int(part[1:]) - 1
        else:
            raise ValueError(f"无法识别的热键：{spec}")
    if not vk:
        raise ValueError(f"热键缺少按键：{spec}")
    return mods, vk


class GlobalHotkey:
    def __init__(self, spec: str, callback: Callable[[], None]) -> None:
        self.spec = spec
        self.callback = callback
        self._thread: threading.Thread | None = None
        self._thread_id: int | None = None
        self.error: str | None = None

    def start(self) -> bool:
        if sys.platform != "win32":
            self.error = "全局热键仅支持 Windows"
            return False
        mods, vk = parse_hotkey(self.spec)
        ready = threading.Event()

        def run() -> None:
            import ctypes
            from ctypes import wintypes

            user32 = ctypes.windll.user32
            kernel32 = ctypes.windll.kernel32
            self._thread_id = kernel32.GetCurrentThreadId()
            if not user32.RegisterHotKey(None, 1, mods | MOD_NOREPEAT, vk):
                self.error = f"热键 {self.spec} 已被其他程序占用"
                ready.set()
                return
            ready.set()
            msg = wintypes.MSG()
            while user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
                if msg.message == WM_HOTKEY:
                    try:
                        self.callback()
                    except Exception:
                        pass
            user32.UnregisterHotKey(None, 1)

        self._thread = threading.Thread(target=run, name="hotkey", daemon=True)
        self._thread.start()
        ready.wait(2.0)
        return self.error is None

    def stop(self) -> None:
        if sys.platform == "win32" and self._thread_id:
            import ctypes

            ctypes.windll.user32.PostThreadMessageW(self._thread_id, WM_QUIT, 0, 0)
