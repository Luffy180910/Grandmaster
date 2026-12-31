"""替玩家把一句话打进游戏的聊天框，按回车发出去。

游戏的聊天框不能粘贴，只能把字送进去：按回车打开聊天框，送整句话，再按回车发出去。
停多久照 github.com/sunerpy/winer 在国服真机上试通的来。
"""

from __future__ import annotations

import sys
import time
from typing import Callable

VK_RETURN, SCAN_RETURN = 0x0D, 0x1C
KEYUP, UNICODE = 0x0002, 0x0004  # KEYEVENTF_*
MODIFIERS = (0x10, 0x11, 0x12, 0x5B, 0x5C)  # Shift、Ctrl、Alt、两个 Win
PRESS_S = 0.03  # 回车按下多久，至少要跨过游戏的一帧
OPEN_S = 0.15  # 等聊天框打开
TAKE_S = 0.08  # 等字都进去
SHUT_S = 0.15  # 等聊天框收起来，下一句才能开始：还开着的时候按回车会把它关掉，后面的字就按进游戏里了，会放技能
LET_GO_S = 0.6  # 等玩家松开 Shift 这些键，最多等这么久

NOT_IN_FRONT = "游戏不在最前面，没有发"
HELD = "先松开 Shift、Ctrl、Alt 再发"
BLOCKED = "Windows 没让打字，没有发出去"
NOT_WINDOWS = "只能在 Windows 上用"

Event = tuple[int, int, int]  # 虚拟键、扫描码（送字的时候是这个字）、标志


def enter(up: bool) -> Event:
    return VK_RETURN, SCAN_RETURN, KEYUP if up else 0


def spell(text: str) -> list[Event]:
    """每个字一下一上。生僻字和表情在 Windows 里占两个编码，分开送。"""
    raw = text.encode("utf-16-le")
    codes = [int.from_bytes(raw[i:i + 2], "little") for i in range(0, len(raw), 2)]
    return [(0, code, UNICODE | up) for code in codes for up in (0, KEYUP)]


class Keyboard:
    """Windows 的键盘接口，测试里换成假的。"""

    def __init__(self) -> None:
        import ctypes
        from ctypes import wintypes

        class KeyInput(ctypes.Structure):
            _fields_ = [("vk", wintypes.WORD), ("scan", wintypes.WORD), ("flags", wintypes.DWORD),
                        ("time", wintypes.DWORD), ("extra", ctypes.c_size_t)]

        class MouseInput(ctypes.Structure):  # 用不上，但系统按最大的一种算大小
            _fields_ = [("dx", wintypes.LONG), ("dy", wintypes.LONG), ("data", wintypes.DWORD),
                        ("flags", wintypes.DWORD), ("time", wintypes.DWORD), ("extra", ctypes.c_size_t)]

        class Payload(ctypes.Union):
            _fields_ = [("key", KeyInput), ("mouse", MouseInput)]

        class Input(ctypes.Structure):
            _fields_ = [("type", wintypes.DWORD), ("payload", Payload)]

        self._ctypes, self._input, self._key = ctypes, Input, KeyInput
        self._user32 = ctypes.WinDLL("user32", use_last_error=True)
        self._user32.SendInput.argtypes = [wintypes.UINT, ctypes.POINTER(Input), ctypes.c_int]
        self._user32.GetAsyncKeyState.argtypes = [ctypes.c_int]
        self._user32.GetAsyncKeyState.restype = ctypes.c_short

    def send(self, events: list[Event]) -> bool:
        """一次送出去，中间不会夹进玩家按的键。返回送进去了没有。"""
        batch = (self._input * len(events))()
        for slot, (vk, scan, flags) in zip(batch, events):
            slot.type = 1  # INPUT_KEYBOARD
            slot.payload.key = self._key(vk, scan, flags, 0, 0)
        return self._user32.SendInput(len(events), batch, self._ctypes.sizeof(self._input)) == len(events)

    def is_down(self, vk: int) -> bool:
        return bool(self._user32.GetAsyncKeyState(vk) & 0x8000)

    def sleep(self, seconds: float) -> None:
        time.sleep(seconds)


def format_all_chat(text: str) -> str:
    """给一句话加上英雄联盟所有人聊天前缀 ``/all ``，避免重复叠加。"""
    stripped = text.strip()
    if stripped.lower().startswith("/all "):
        return stripped
    return f"/all {stripped}"


def type_line(text: str, in_front: Callable[[], bool], keyboard: Keyboard | None = None, *, all_chat: bool = False) -> str:
    """把一句话打进聊天框发出去。返回空字符串表示都按完了，否则是没发的原因。

    ``all_chat=True`` 时自动在前面加上 ``/all ``，通过普通回车打开聊天框并送出整句 Unicode，
    不额外按 Shift，避免在国服中文输入法下切中英文或卡住 Shift。
    聊天框原来要是关着的。每一步之前都看一眼游戏还在不在最前面，切走了就停下，免得打到别的窗口里。
    游戏用管理员身份运行、而本程序不是的时候，Windows 会把按键悄悄丢掉，这里看不出来；不过那时也看不到玩家按键，走不到这里。
    """
    if keyboard is None:
        if sys.platform != "win32":
            return NOT_WINDOWS
        keyboard = Keyboard()
    payload = format_all_chat(text) if all_chat else text
    waited = 0.0
    while any(keyboard.is_down(vk) for vk in MODIFIERS):  # 按着 Shift 回车会发给所有人，按着 Alt 回车会切换窗口模式
        if waited >= LET_GO_S:
            return HELD
        keyboard.sleep(PRESS_S)
        waited += PRESS_S
    for events, pause in (([enter(False)], PRESS_S), ([enter(True)], OPEN_S), (spell(payload), TAKE_S),
                          ([enter(False)], PRESS_S), ([enter(True)], SHUT_S)):
        if events != [enter(True)] and not in_front():  # 按下去的回车一定要松开
            return NOT_IN_FRONT
        if not keyboard.send(events):
            return BLOCKED
        keyboard.sleep(pause)
    return ""
