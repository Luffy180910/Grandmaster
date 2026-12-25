"""Windows 上的假游戏窗口：窗口类名和真的一样，也不让别的程序的热键生效，里面有一个只认回车和打字的聊天框。"""

from __future__ import annotations

import ctypes
import time
from contextlib import contextmanager
from ctypes import wintypes

WM_DESTROY, WM_KEYDOWN, WM_CHAR, WM_HOTKEY = 0x0002, 0x0100, 0x0102, 0x0312
RIDEV_REMOVE, RIDEV_NOHOTKEYS, KEYUP = 0x0001, 0x0200, 0x0002
LRESULT = ctypes.c_ssize_t
WndProc = ctypes.WINFUNCTYPE(LRESULT, wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM)


class WindowClass(ctypes.Structure):
    _fields_ = [("style", wintypes.UINT), ("proc", WndProc), ("cls_extra", ctypes.c_int), ("wnd_extra", ctypes.c_int),
                ("instance", wintypes.HINSTANCE), ("icon", wintypes.HANDLE), ("cursor", wintypes.HANDLE),
                ("brush", wintypes.HANDLE), ("menu", wintypes.LPCWSTR), ("name", wintypes.LPCWSTR)]


class RawDevice(ctypes.Structure):  # RAWINPUTDEVICE
    _fields_ = [("page", wintypes.USHORT), ("usage", wintypes.USHORT), ("flags", wintypes.DWORD), ("target", wintypes.HWND)]


class Hand:
    """玩家的手：按下、松开。和真键盘走的是同一条路。"""

    def __init__(self) -> None:
        self.held: set[tuple[int, int]] = set()
        self._event = ctypes.WinDLL("user32").keybd_event
        self._event.argtypes = [wintypes.BYTE, wintypes.BYTE, wintypes.DWORD, ctypes.c_size_t]
        self._event.restype = None

    def press(self, vk: int, scan: int = 0) -> None:
        self.held.add((vk, scan))
        self._event(vk, scan, 0, 0)

    def release(self, vk: int, scan: int = 0) -> None:
        self.held.discard((vk, scan))
        self._event(vk, scan, KEYUP, 0)

    def let_go(self) -> None:
        for vk, scan in list(self.held):
            self.release(vk, scan)


@contextmanager
def only_one_at_a_time():
    """几个测试进程一起跑时，键盘和最前面的窗口只有一个，要排队用。"""
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.CreateMutexW.restype = wintypes.HANDLE
    kernel32.CreateMutexW.argtypes = [wintypes.LPVOID, wintypes.BOOL, wintypes.LPCWSTR]
    for name in ("ReleaseMutex", "CloseHandle"):
        getattr(kernel32, name).argtypes = [wintypes.HANDLE]
    kernel32.WaitForSingleObject.argtypes = [wintypes.HANDLE, wintypes.DWORD]
    mutex = kernel32.CreateMutexW(None, False, "grandmaster-test-keyboard")
    kernel32.WaitForSingleObject(mutex, 120_000)
    try:
        yield
    finally:
        kernel32.ReleaseMutex(mutex)
        kernel32.CloseHandle(mutex)


class FakeGame:
    BOX_S = 0.07  # 聊天框打开、收起要这么久，这时候来的字算是按进了游戏里

    def __init__(self, class_name: str, blocks_hotkeys: bool = True) -> None:
        """blocks_hotkeys：在最前面时，别的程序登记的热键都不生效。在国服的游戏里就是这样，按了一次通知都没有。"""
        self.class_name, self.blocks_hotkeys = class_name, blocks_hotkeys
        self.keys: list[int] = []  # 聊天框关着时，游戏收到的按键
        self.hotkeys = 0  # 这个线程登记的热键响了几次
        self.said: list[str] = []  # 发出去的话
        self.box: str | None = None  # 聊天框里的字；关着时是 None
        self.spilled = ""  # 聊天框没开着的时候来的字：真的游戏里会放技能
        self._settled = 0.0  # 聊天框什么时候开好、收好
        self.user32 = u = ctypes.WinDLL("user32", use_last_error=True)
        self.kernel32 = k = ctypes.WinDLL("kernel32", use_last_error=True)
        k.GetModuleHandleW.restype = wintypes.HMODULE
        u.CreateWindowExW.restype = wintypes.HWND
        u.CreateWindowExW.argtypes = [wintypes.DWORD, wintypes.LPCWSTR, wintypes.LPCWSTR, wintypes.DWORD, ctypes.c_int,
                                      ctypes.c_int, ctypes.c_int, ctypes.c_int, wintypes.HWND, wintypes.HMENU,
                                      wintypes.HINSTANCE, wintypes.LPVOID]
        u.DefWindowProcW.restype = LRESULT
        u.DefWindowProcW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
        u.GetForegroundWindow.restype = wintypes.HWND
        for name in ("SetForegroundWindow", "DestroyWindow", "BringWindowToTop"):
            getattr(u, name).argtypes = [wintypes.HWND]
        u.ShowWindow.argtypes = [wintypes.HWND, ctypes.c_int]
        u.GetWindowThreadProcessId.argtypes = [wintypes.HWND, wintypes.LPVOID]
        u.RegisterRawInputDevices.argtypes = [ctypes.POINTER(RawDevice), wintypes.UINT, wintypes.UINT]

    def __enter__(self) -> "FakeGame":
        self._proc = WndProc(self._on_message)  # 要留着，不然会被回收
        self._instance = self.kernel32.GetModuleHandleW(None)
        cls = WindowClass(proc=self._proc, instance=self._instance, name=self.class_name)
        if not self.user32.RegisterClassW(ctypes.byref(cls)):
            raise ctypes.WinError(ctypes.get_last_error())
        self.hwnd = self.user32.CreateWindowExW(0, self.class_name, "假的游戏", 0x10CF0000, 100, 100, 900, 600,
                                                None, None, self._instance, None)
        if not self.hwnd:
            raise ctypes.WinError(ctypes.get_last_error())
        if self.blocks_hotkeys:
            self._raw_keyboard(RIDEV_NOHOTKEYS)
        self.come_to_front()
        return self

    def _raw_keyboard(self, flags: int) -> None:
        device = RawDevice(0x01, 0x06, flags, None)  # 键盘
        if not self.user32.RegisterRawInputDevices(ctypes.byref(device), 1, ctypes.sizeof(device)):
            raise ctypes.WinError(ctypes.get_last_error())

    def __exit__(self, *_exc) -> None:
        if self.blocks_hotkeys:
            self._raw_keyboard(RIDEV_REMOVE)
        self.user32.DestroyWindow(self.hwnd)
        self.pump(0.05)
        self.user32.UnregisterClassW(self.class_name, ctypes.c_void_p(self._instance))

    def _on_message(self, hwnd, message, wparam, lparam):
        if message == WM_KEYDOWN and self.box is None:
            self.keys.append(int(wparam))
        elif message == WM_CHAR:
            self._on_char(chr(wparam))
            return 0
        return self.user32.DefWindowProcW(hwnd, message, wparam, lparam)

    def _on_char(self, char: str) -> None:
        settled = time.monotonic() >= self._settled
        if char == "\r":
            if self.box is None:
                self.box = "" if settled else None  # 还没收好就按回车：等于白按，框没有开
            else:
                self.said.append(self.box.encode("utf-16", "surrogatepass").decode("utf-16"))
                self.box = None
            self._settled = time.monotonic() + self.BOX_S
        elif self.box is None or not settled:
            self.spilled += char
        else:
            self.box += char

    def come_to_front(self) -> bool:
        """抢到最前面。Windows 不让后台程序抢，要先和现在最前面的那个窗口接上输入。"""
        me = self.kernel32.GetCurrentThreadId()
        for _ in range(40):
            other = self.user32.GetWindowThreadProcessId(self.user32.GetForegroundWindow(), None)
            joined = other and other != me and self.user32.AttachThreadInput(me, other, True)
            self.user32.ShowWindow(self.hwnd, 5)
            self.user32.BringWindowToTop(self.hwnd)
            self.user32.SetForegroundWindow(self.hwnd)
            if joined:
                self.user32.AttachThreadInput(me, other, False)
            self.pump(0.05)
            if self.in_front():
                return True
        return False

    def __repr__(self) -> str:
        return (f"<假的游戏：说过 {self.said}，聊天框 {self.box!r}，漏进游戏的字 {self.spilled!r}，按键 {self.keys}，"
                f"在最前面 {self.in_front()}>")

    def in_front(self) -> bool:
        return self.user32.GetForegroundWindow() == self.hwnd

    def pump(self, seconds: float, until=lambda: False) -> bool:
        """处理窗口消息，直到时间到了或者条件成立。"""
        message, end = wintypes.MSG(), time.monotonic() + seconds
        while True:
            while self.user32.PeekMessageW(ctypes.byref(message), None, 0, 0, 1):
                self.hotkeys += message.message == WM_HOTKEY
                self.user32.TranslateMessage(ctypes.byref(message))
                self.user32.DispatchMessageW(ctypes.byref(message))
            if until():
                return True
            if time.monotonic() >= end:
                return False
            time.sleep(0.005)
