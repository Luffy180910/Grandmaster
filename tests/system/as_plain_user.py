"""用普通身份运行一个 Python 脚本：python as_plain_user.py 脚本 参数…

测试机上什么都是管理员身份。这里照 Windows 的「用户账户控制」那样，先造一个去掉管理员、权限降到普通的身份，
再用它打开脚本，输出原样传回来。测试机的桌面只让管理员用，所以要先放宽，只能在用完就扔的测试机上跑。
"""

import ctypes
import msvcrt
import os
import subprocess
import sys
from ctypes import wintypes

HANDLE, DWORD = wintypes.HANDLE, wintypes.DWORD


class Label(ctypes.Structure):
    _fields_ = [("sid", wintypes.LPVOID), ("attributes", DWORD)]


class Startup(ctypes.Structure):
    _fields_ = [("cb", DWORD), ("reserved", wintypes.LPWSTR), ("desktop", wintypes.LPWSTR), ("title", wintypes.LPWSTR),
                ("x", DWORD), ("y", DWORD), ("w", DWORD), ("h", DWORD), ("chars_x", DWORD), ("chars_y", DWORD),
                ("fill", DWORD), ("flags", DWORD), ("show", wintypes.WORD), ("cb2", wintypes.WORD),
                ("reserved2", wintypes.LPVOID), ("stdin", HANDLE), ("stdout", HANDLE), ("stderr", HANDLE)]


class Process(ctypes.Structure):
    _fields_ = [("process", HANDLE), ("thread", HANDLE), ("pid", DWORD), ("tid", DWORD)]


def main() -> int:
    advapi, kernel = ctypes.WinDLL("advapi32", use_last_error=True), ctypes.WinDLL("kernel32", use_last_error=True)

    def call(fn, restype, argtypes, *args):
        fn.restype, fn.argtypes = restype, argtypes
        result = fn(*args)
        if not result:
            raise ctypes.WinError(ctypes.get_last_error())
        return result

    BOOL, ref, ptr = wintypes.BOOL, ctypes.byref, ctypes.POINTER
    kernel.GetCurrentProcess.restype = HANDLE
    mine, plain, sid = HANDLE(), HANDLE(), wintypes.LPVOID()
    call(advapi.OpenProcessToken, BOOL, [HANDLE, DWORD, ptr(HANDLE)], kernel.GetCurrentProcess(), 0xF01FF, ref(mine))
    call(advapi.CreateRestrictedToken, BOOL, [HANDLE, DWORD, DWORD, wintypes.LPVOID, DWORD, wintypes.LPVOID, DWORD,
                                              wintypes.LPVOID, ptr(HANDLE)], mine, 0x4, 0, None, 0, None, 0, None, ref(plain))
    call(advapi.ConvertStringSidToSidW, BOOL, [wintypes.LPCWSTR, ptr(wintypes.LPVOID)], "S-1-16-8192", ref(sid))
    label = Label(sid.value, 0x20)
    call(advapi.SetTokenInformation, BOOL, [HANDLE, ctypes.c_int, wintypes.LPVOID, DWORD],
         plain, 25, ref(label), ctypes.sizeof(label) + 12)
    user = ctypes.WinDLL("user32", use_last_error=True)
    anyone = ctypes.create_string_buffer(64)  # 不写谁能用，就是谁都能用
    call(advapi.InitializeSecurityDescriptor, BOOL, [wintypes.LPVOID, DWORD], anyone, 1)
    call(advapi.SetSecurityDescriptorDacl, BOOL, [wintypes.LPVOID, BOOL, wintypes.LPVOID, BOOL], anyone, True, None, False)
    user.GetProcessWindowStation.restype = user.GetThreadDesktop.restype = HANDLE
    for place in (user.GetProcessWindowStation(), user.GetThreadDesktop(kernel.GetCurrentThreadId())):
        call(user.SetUserObjectSecurity, BOOL, [HANDLE, ptr(DWORD), wintypes.LPVOID], place, ref(DWORD(4)), anyone)
    out = msvcrt.get_osfhandle(sys.stdout.fileno())
    os.set_handle_inheritable(out, True)
    start = Startup(cb=ctypes.sizeof(Startup), flags=0x100, stdout=out, stderr=out)
    process = Process()
    command = ctypes.create_unicode_buffer(subprocess.list2cmdline([sys.executable, *sys.argv[1:]]))
    call(advapi.CreateProcessAsUserW, BOOL,
         [HANDLE, wintypes.LPCWSTR, wintypes.LPWSTR, wintypes.LPVOID, wintypes.LPVOID, BOOL, DWORD, wintypes.LPVOID,
          wintypes.LPCWSTR, ptr(Startup), ptr(Process)],
         plain, None, command, None, None, True, 0x08000000, None, None, ref(start), ref(process))
    kernel.WaitForSingleObject.argtypes = [HANDLE, DWORD]
    kernel.WaitForSingleObject(process.process, 0xFFFFFFFF)
    code = DWORD()
    call(kernel.GetExitCodeProcess, BOOL, [HANDLE, ptr(DWORD)], process.process, ref(code))
    print("exit", hex(code.value), flush=True)
    return code.value


if __name__ == "__main__":
    raise SystemExit(main())
