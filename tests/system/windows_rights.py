"""测试机上什么都是管理员身份。这里造出普通身份，看两种身份碰到一起时会怎样。

- ``python windows_rights.py 脚本 参数…``：把权限降到普通，再运行那个脚本。窗口和键盘看的是程序启动时的权限。
- :func:`plain_user`：这个线程暂时换成普通身份，照「用户账户控制」那样去掉管理员。看的是能不能打开别人建的东西。
"""

from __future__ import annotations

import ctypes
import subprocess
import sys
from contextlib import contextmanager
from ctypes import wintypes

HANDLE, DWORD, BOOL, ptr = wintypes.HANDLE, wintypes.DWORD, wintypes.BOOL, ctypes.POINTER
TOKEN_ALL_ACCESS, LUA_TOKEN, INTEGRITY = 0xF01FF, 0x4, 25
MEDIUM = "S-1-16-8192"


class Label(ctypes.Structure):
    _fields_ = [("sid", wintypes.LPVOID), ("attributes", DWORD)]


def _call(fn, argtypes, *args) -> None:
    fn.restype, fn.argtypes = BOOL, argtypes
    if not fn(*args):
        raise ctypes.WinError(ctypes.get_last_error())


def _my_token(advapi) -> HANDLE:
    kernel, token = ctypes.WinDLL("kernel32", use_last_error=True), HANDLE()
    kernel.GetCurrentProcess.restype = HANDLE
    _call(advapi.OpenProcessToken, [HANDLE, DWORD, ptr(HANDLE)], kernel.GetCurrentProcess(), TOKEN_ALL_ACCESS, ctypes.byref(token))
    return token


def _lower(advapi, token: HANDLE) -> None:
    sid = wintypes.LPVOID()
    _call(advapi.ConvertStringSidToSidW, [wintypes.LPCWSTR, ptr(wintypes.LPVOID)], MEDIUM, ctypes.byref(sid))
    label = Label(sid.value, 0x20)
    _call(advapi.SetTokenInformation, [HANDLE, ctypes.c_int, wintypes.LPVOID, DWORD],
          token, INTEGRITY, ctypes.byref(label), ctypes.sizeof(label) + 12)


@contextmanager
def plain_user():
    advapi, plain = ctypes.WinDLL("advapi32", use_last_error=True), HANDLE()
    _call(advapi.CreateRestrictedToken, [HANDLE, DWORD, DWORD, wintypes.LPVOID, DWORD, wintypes.LPVOID, DWORD, wintypes.LPVOID,
                                         ptr(HANDLE)], _my_token(advapi), LUA_TOKEN, 0, None, 0, None, 0, None, ctypes.byref(plain))
    _lower(advapi, plain)
    _call(advapi.ImpersonateLoggedOnUser, [HANDLE], plain)
    try:
        yield
    finally:
        _call(advapi.RevertToSelf, [])


if __name__ == "__main__":
    _advapi = ctypes.WinDLL("advapi32", use_last_error=True)
    _lower(_advapi, _my_token(_advapi))
    raise SystemExit(subprocess.run([sys.executable, *sys.argv[1:]]).returncode)
