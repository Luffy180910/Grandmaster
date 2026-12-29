"""对局里的按键：隔一会儿问一下系统「这个键现在按着没有」，只问用得到的那几个。

以前用热键登记（RegisterHotKey），国服的游戏里收不到：登记时不报错，但游戏在最前面时一次通知都没有。
窗口可以声明「我在最前面时，别的程序的热键不算数」（原始输入的 RIDEV_NOHOTKEYS），按键状态不受它影响，
两种情况都在 tests/system/test_keys_on_windows.py 里重现了。这样也不用装键盘钩子。

- 平时只看最前面是哪个窗口，用得到的窗口在最前面时才问按键；玩家按的别的键一概不问。
- 按的键照样会传给游戏，所以要挑游戏里没用到的。
- 游戏用管理员身份运行、本程序不是的时候，问到的一直是「没按」，按了没有反应。
"""

from __future__ import annotations

import sys
import threading
from typing import Callable, Collection

from grandmaster.system.windows import GAME_WINDOW_CLASS

MODIFIERS = {"ctrl": (0x11,), "alt": (0x12,), "shift": (0x10,), "win": (0x5B, 0x5C)}  # 名字 → 虚拟键，Win 键左右各一个
ALIASES = {"control": "ctrl"}
IDLE_S, WATCH_S = 0.12, 0.02  # 平时、用得到的窗口在最前面时，隔多久看一次。按一下键最短也有五六十毫秒


def parse_hotkey(spec: str) -> tuple[frozenset[str], int]:
    """"ctrl+alt+h" → （要一起按着的键，最后那个键的虚拟键）。"""
    mods, vk = set(), 0
    for part in spec.lower().replace(" ", "").split("+"):
        part = ALIASES.get(part, part)
        if part in MODIFIERS:
            mods.add(part)
        elif len(part) == 1 and part.isascii() and part.isalnum():
            vk = ord(part.upper())
        elif part.startswith("f") and part[1:].isdigit() and 1 <= int(part[1:]) <= 24:
            vk = 0x70 + int(part[1:]) - 1
        else:
            raise ValueError(f"无法识别的热键：{spec}")
    if not vk:
        raise ValueError(f"热键缺少按键：{spec}")
    return frozenset(mods), vk


class Keys:
    """用到的几个系统函数，测试里换成假的。"""

    def __init__(self) -> None:
        import ctypes
        from ctypes import wintypes

        self._user32 = u = ctypes.WinDLL("user32", use_last_error=True)
        self._name = ctypes.create_unicode_buffer(64)
        u.GetForegroundWindow.restype = wintypes.HWND
        u.GetClassNameW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
        u.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
        u.GetAsyncKeyState.argtypes = [ctypes.c_int]
        u.GetAsyncKeyState.restype = ctypes.c_short

    def front_class(self) -> str:
        """最前面那个窗口的类名；没有窗口时为空。"""
        window = self._user32.GetForegroundWindow()
        return self._name.value if window and self._user32.GetClassNameW(window, self._name, len(self._name)) else ""

    def front_pid(self) -> int:
        """最前面那个窗口所属的进程号；没有窗口时为 0。"""
        from ctypes import byref, wintypes

        window = self._user32.GetForegroundWindow()
        if not window:
            return 0
        pid = wintypes.DWORD()
        self._user32.GetWindowThreadProcessId(window, byref(pid))
        return int(pid.value)

    def is_down(self, vk: int) -> bool:
        return bool(self._user32.GetAsyncKeyState(vk) & 0x8000)

    def at(self, scan: int) -> int:
        """键盘上这个位置是哪个虚拟键；找不到时是 0。"""
        return self._user32.MapVirtualKeyW(scan, 1)


class KeyWatch:
    """在单独的线程里隔一会儿看一次。子类写 :meth:`look`：看一次，返回隔多久再看。"""

    def __init__(self, make_keys: Callable[[], Keys] = Keys) -> None:
        self._make_keys = make_keys
        self._stopping = threading.Event()
        self._thread: threading.Thread | None = None

    def start(self) -> bool:
        if sys.platform != "win32" and self._make_keys is Keys:
            return False
        self._thread = threading.Thread(target=self._run, name=type(self).__name__, daemon=True)
        self._thread.start()
        return True

    def stop(self) -> None:
        self._stopping.set()
        if self._thread is not None:
            self._thread.join(1.0)

    def _run(self) -> None:
        self.keys = self._make_keys()
        while not self._stopping.wait(self.look()):
            pass

    def look(self) -> float:
        raise NotImplementedError


class GameHotkeys(KeyWatch):
    """对局里的组合键，按一次叫一次。回调在这个线程里调用。有的在客户端里也算数，加的时候写明是哪些窗口。"""

    def __init__(self, make_keys: Callable[[], Keys] = Keys) -> None:
        super().__init__(make_keys)
        self._combos: list[tuple[frozenset[str], int, Callable[[], None], Collection[str]]] = []
        self._held: set[int] = set()  # 按着还没松开的是第几组

    def add(self, spec: str, action: Callable[[], None], windows: Collection[str] = (GAME_WINDOW_CLASS,)) -> None:
        """windows：这些窗口在最前面时才算数，写窗口的类名。写法不对时报 ValueError。要在 start 之前加。"""
        self._combos.append((*parse_hotkey(spec), action, windows))

    def look(self) -> float:
        front, wait = self.keys.front_class(), IDLE_S
        for k, (mods, vk, action, windows) in enumerate(self._combos):
            if front not in windows:
                self._held.add(k)  # 按着切进游戏的不算，要在游戏里重新按
                continue
            wait = WATCH_S
            if not self._pressed(mods, vk):
                self._held.discard(k)
            elif k not in self._held:
                self._held.add(k)
                action()
        return wait

    def _pressed(self, mods: frozenset[str], vk: int) -> bool:
        """正好是这几个键：多按了 Shift 之类的不算，那可能是别的组合键。"""
        return self.keys.is_down(vk) and all(
            any(map(self.keys.is_down, codes)) == (name in mods) for name, codes in MODIFIERS.items())
