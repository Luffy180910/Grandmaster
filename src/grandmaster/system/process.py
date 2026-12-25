"""查进程：有没有在运行、启动参数是什么。

国服云顶的游戏进程受腾讯反作弊保护，所以这里只做两件事，都不碰游戏的内存：

- 看进程列表里的名字（``CreateToolhelp32Snapshot``），不打开任何进程；
- 读指定进程的启动参数，用 Windows 权限最低的查询方式（``PROCESS_QUERY_LIMITED_INFORMATION``）。
  不用 psutil 的 ``cmdline()``：它会先试着读对方的内存。

不是 Windows 时都返回空。
"""

from __future__ import annotations

import sys

QUERY_LIMITED = 0x1000
COMMAND_LINE = 60  # NtQueryInformationProcess 的 ProcessCommandLineInformation，Windows 8.1 起可用
MAX_COMMAND = 128 * 1024


def process_ids(name: str) -> list[int]:
    """正在运行的同名进程，不分大小写。"""
    if sys.platform != "win32":
        return []
    import ctypes
    from ctypes import wintypes as w

    class Entry(ctypes.Structure):
        _fields_ = [("dwSize", w.DWORD), ("cntUsage", w.DWORD), ("th32ProcessID", w.DWORD), ("th32DefaultHeapID", ctypes.c_size_t),
                    ("th32ModuleID", w.DWORD), ("cntThreads", w.DWORD), ("th32ParentProcessID", w.DWORD),
                    ("pcPriClassBase", w.LONG), ("dwFlags", w.DWORD), ("szExeFile", w.WCHAR * 260)]

    k = ctypes.WinDLL("kernel32", use_last_error=True)
    k.CreateToolhelp32Snapshot.argtypes, k.CreateToolhelp32Snapshot.restype = [w.DWORD, w.DWORD], w.HANDLE
    k.Process32FirstW.argtypes = k.Process32NextW.argtypes = [w.HANDLE, ctypes.POINTER(Entry)]
    k.CloseHandle.argtypes = [w.HANDLE]
    snapshot = k.CreateToolhelp32Snapshot(0x2, 0)
    if snapshot in (None, ctypes.c_void_p(-1).value):
        return []
    try:
        entry, found = Entry(dwSize=ctypes.sizeof(Entry)), []
        more = k.Process32FirstW(snapshot, ctypes.byref(entry))
        while more:
            if entry.szExeFile.lower() == name.lower():
                found.append(int(entry.th32ProcessID))
            more = k.Process32NextW(snapshot, ctypes.byref(entry))
        return found
    finally:
        k.CloseHandle(snapshot)


def command_line(pid: int) -> str | None:
    """一个进程的启动参数；没有权限或进程已经退出时返回 None。"""
    if sys.platform != "win32":
        return None
    import ctypes
    from ctypes import wintypes as w

    class Text(ctypes.Structure):  # UNICODE_STRING，后面紧跟着文字本身
        _fields_ = [("Length", w.USHORT), ("MaximumLength", w.USHORT), ("Buffer", ctypes.c_void_p)]

    k = ctypes.WinDLL("kernel32", use_last_error=True)
    k.OpenProcess.argtypes, k.OpenProcess.restype = [w.DWORD, w.BOOL, w.DWORD], w.HANDLE
    k.CloseHandle.argtypes = [w.HANDLE]
    query = ctypes.WinDLL("ntdll").NtQueryInformationProcess
    query.argtypes, query.restype = [w.HANDLE, w.ULONG, ctypes.c_void_p, w.ULONG, ctypes.POINTER(w.ULONG)], w.LONG
    handle = k.OpenProcess(QUERY_LIMITED, False, pid)
    if not handle:
        return None
    try:
        size = w.ULONG()
        query(handle, COMMAND_LINE, None, 0, ctypes.byref(size))  # 第一次只问要多大
        if not ctypes.sizeof(Text) <= size.value <= MAX_COMMAND:
            return None
        buffer = ctypes.create_string_buffer(size.value)
        if query(handle, COMMAND_LINE, buffer, size.value, ctypes.byref(size)) != 0:
            return None
        text = Text.from_buffer(buffer)
        start = (text.Buffer or 0) - ctypes.addressof(buffer)  # 文字就在我们自己的这块缓冲区里
        if not ctypes.sizeof(Text) <= start <= start + text.Length <= size.value:
            return None
        return buffer.raw[start:start + text.Length].decode("utf-16-le", errors="replace")
    finally:
        k.CloseHandle(handle)
