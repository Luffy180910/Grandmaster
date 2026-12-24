"""快捷发话的按键：按住一个键看短语，再按数字选一句，松开收起。

用系统的热键登记（RegisterHotKey），不装键盘钩子，玩家按的别的键一概看不到。登记了的键不会再传给游戏，所以：

- 按住的那个键，只有英雄联盟的窗口在最前面、而且正在选人或者对局中，才占用；
- 数字键只在按住的时候占用。不占用的话，按 1 会用掉一号格的装备。松开以后也要等数字键抬起来才放，
  不然还按着的那个数字会接着传给游戏。
"""

from __future__ import annotations

import sys
import threading
import time
from typing import Callable

from hexaram.system.hotkey import MOD_NOREPEAT, WM_HOTKEY, parse_hotkey
from hexaram.system.windows import CLIENT_WINDOW_CLASS, GAME_WINDOW_CLASS

GAME, SELECT = "game", "select"
PLACES = {GAME_WINDOW_CLASS: GAME, CLIENT_WINDOW_CLASS: SELECT}
TILDE = "~"
DIGITS = {n: 0x30 + n for n in range(1, 10)}  # 编号 → 虚拟键，主键盘上面那一排 1 到 9
HOLD = 100  # 按住的那个键登记时用的编号
IDLE_S, OPEN_S = 0.12, 0.02  # 平时、按住的时候，隔多久看一次
UNSEEN_S = 4.0  # 看不到键有没有松开时，隔这么久自己收起


class Win32Keys:
    """用到的几个系统函数，测试里换成假的。都要在同一个线程里用。"""

    def __init__(self) -> None:
        import ctypes
        from ctypes import wintypes

        self._ctypes, self._msg = ctypes, wintypes.MSG()
        self._user32 = u = ctypes.WinDLL("user32", use_last_error=True)
        u.GetForegroundWindow.restype = wintypes.HWND
        u.GetClassNameW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
        u.RegisterHotKey.argtypes = [wintypes.HWND, ctypes.c_int, wintypes.UINT, wintypes.UINT]
        u.UnregisterHotKey.argtypes = [wintypes.HWND, ctypes.c_int]
        u.PeekMessageW.argtypes = [ctypes.POINTER(wintypes.MSG), wintypes.HWND, wintypes.UINT, wintypes.UINT, wintypes.UINT]
        u.GetAsyncKeyState.argtypes = [ctypes.c_int]
        u.GetAsyncKeyState.restype = ctypes.c_short

    def code(self, key: str) -> int:
        """键名 → 虚拟键。「~」按位置找（数字 1 左边那个），不同语言的键盘上编号不一样。"""
        return (self._user32.MapVirtualKeyW(0x29, 1) or 0xC0) if key == TILDE else parse_hotkey(key)[1]

    def front_class(self) -> str:
        name = self._ctypes.create_unicode_buffer(64)
        window = self._user32.GetForegroundWindow()
        return name.value if window and self._user32.GetClassNameW(window, name, 64) else ""

    def register(self, number: int, vk: int) -> bool:
        return bool(self._user32.RegisterHotKey(None, number, MOD_NOREPEAT, vk))

    def unregister(self, number: int) -> None:
        self._user32.UnregisterHotKey(None, number)

    def is_down(self, vk: int) -> bool:
        return bool(self._user32.GetAsyncKeyState(vk) & 0x8000)

    def wait(self, seconds: float) -> list[int]:
        """等到按了登记过的键，或者时间到了。返回按了哪些。"""
        self._user32.MsgWaitForMultipleObjects(0, None, False, int(seconds * 1000), 0x04FF)  # QS_ALLINPUT
        got = []
        while self._user32.PeekMessageW(self._ctypes.byref(self._msg), None, 0, 0, 1):
            if self._msg.message == WM_HOTKEY:
                got.append(int(self._msg.wParam))
        return got


class ChatKeys:
    """在单独的线程里等按键。几个回调都在那个线程里调用：

    - on_open(在哪里, 看不看得到键有没有松开)、on_pick(第几句)、on_close()
    - on_taken(按住的那个键是不是被别的程序占了)，有变化时才调用

    places：现在哪些地方可以用，由外面随时改：选人时是 {SELECT}，对局中是 {GAME}，其他时候为空。
    """

    def __init__(self, key: str, on_open: Callable[[str, bool], None], on_pick: Callable[[int], None],
                 on_close: Callable[[], None], on_taken: Callable[[bool], None],
                 make_api: Callable[[], Win32Keys] = Win32Keys) -> None:
        self.key, self.on_open, self.on_pick, self.on_close, self.on_taken = key, on_open, on_pick, on_close, on_taken
        self.places: frozenset[str] = frozenset()
        self._taken = False
        self._make_api = make_api
        self._stopping = threading.Event()
        self._thread: threading.Thread | None = None
        self._place = ""  # 面板开着时，是在哪里
        self._until: float | None = None  # 看不到键有没有松开时，到什么时候收起
        self._armed = False
        self._digits: set[int] = set()  # 占用着的数字
        self._used: set[int] = set()  # 按过、还没抬起来的数字

    def start(self) -> bool:
        if sys.platform != "win32" and self._make_api is Win32Keys:
            return False
        self._thread = threading.Thread(target=self._run, name="chat-keys", daemon=True)
        self._thread.start()
        return True

    def stop(self) -> None:
        self._stopping.set()
        if self._thread is not None:
            self._thread.join(1.0)

    # ------------------------------------------------------------------ 下面都在自己的线程里
    def _run(self) -> None:
        self._begin()
        while not self._stopping.is_set():
            self._step(OPEN_S if self._place or self._digits else IDLE_S)
        self._end()

    def _begin(self) -> None:
        self.api = self._make_api()
        self._vk = self.api.code(self.key)

    def _step(self, seconds: float) -> None:
        for number in self.api.wait(seconds):
            self._pressed(number)
        self._look()

    def _where(self) -> str:
        """现在能在哪里用；不能用时为空。"""
        place = PLACES.get(self.api.front_class(), "")
        return place if place in self.places else ""

    def _look(self) -> None:
        where = self._where()
        if self._place:
            over = time.monotonic() >= self._until if self._until is not None else not self.api.is_down(self._vk)
            if over or where != self._place:
                self._close()
        self._used = {n for n in self._used if self.api.is_down(DIGITS[n])}
        if not self._place:
            for number in [n for n in self._digits if not self.api.is_down(DIGITS[n])]:
                self.api.unregister(number)
                self._digits.discard(number)
        if where and not self._armed:
            self._armed = self.api.register(HOLD, self._vk)
            if self._taken == self._armed:
                self._taken = not self._armed
                self.on_taken(self._taken)
        elif not where and self._armed:
            self.api.unregister(HOLD)
            self._armed = False

    def _pressed(self, number: int) -> None:
        """按住不放时键盘会不停重复，系统说好了不为重复的通知，但有的键盘和软件发出来的它认不出，所以这里再挡一道。"""
        if number == HOLD:
            if self._place and self._until is not None:  # 看不到松没松开的时候，再按一下就收起
                self._close()
            elif not self._place and (where := self._where()):
                self._open(where)
        elif self._place and number in self._digits and number not in self._used:
            self._used.add(number)
            self.on_pick(number)
            if self._until is not None:
                self._close()

    def _open(self, where: str) -> None:
        """刚按下却看不到键是按着的：游戏或客户端是用管理员身份运行的，本程序不是，Windows 不给看。

        选人时不用打字，改成按一下打开、过一会儿自己收起；对局里反正打不了字，只让外面说明原因，不占用数字键。
        """
        seen = self.api.is_down(self._vk)
        self._place, self._until = where, None if seen else time.monotonic() + UNSEEN_S
        if seen or where == SELECT:
            self._digits |= {n for n, vk in DIGITS.items() if n not in self._digits and self.api.register(n, vk)}
        self.on_open(where, seen)

    def _close(self) -> None:
        self._place, self._until = "", None
        self.on_close()

    def _end(self) -> None:
        if self._place:
            self._close()
        for number in (*self._digits, *([HOLD] if self._armed else ())):
            self.api.unregister(number)
        self._digits.clear()
        self._used.clear()
        self._armed = False
