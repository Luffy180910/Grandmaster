"""是不是在用管理员身份运行，以及换成管理员身份重新打开。

国服的游戏是用管理员身份运行的。它在最前面时，普通程序问按键一直是「没按」，打的字也进不去，
所以快捷发话和对局里的热键都要管理员身份。
"""

from __future__ import annotations

import subprocess
import sys


def is_admin() -> bool:
    if sys.platform != "win32":
        return False
    import ctypes

    try:
        return bool(ctypes.windll.shell32.IsUserAnAdmin())
    except (AttributeError, OSError):
        return False


def launch_command() -> tuple[str, str]:
    """怎么再打开一次自己：程序、参数。"""
    if getattr(sys, "frozen", False):
        return sys.executable, ""
    return sys.executable, subprocess.list2cmdline(["-m", "grandmaster"])


def open_as_admin() -> bool:
    """用管理员身份再打开一个自己，Windows 会先问玩家同不同意。返回打开了没有；这边要自己退出。"""
    if sys.platform != "win32":
        return False
    import ctypes
    from ctypes import wintypes

    run = ctypes.WinDLL("shell32", use_last_error=True).ShellExecuteW
    run.argtypes = [wintypes.HWND, wintypes.LPCWSTR, wintypes.LPCWSTR, wintypes.LPCWSTR, wintypes.LPCWSTR, ctypes.c_int]
    run.restype = ctypes.c_size_t
    program, arguments = launch_command()
    return run(None, "runas", program, arguments or None, None, 1) > 32
