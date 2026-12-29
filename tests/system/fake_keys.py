"""假的键盘和窗口，代替 grandmaster.system.hotkey.Keys。"""

from __future__ import annotations


class FakeKeys:
    def __init__(self, front: str = "", pid: int = 0) -> None:
        self.front = front  # 最前面那个窗口的类名
        self.pid = pid  # 最前面那个窗口所属进程号
        self.down: set[int] = set()  # 按着的键
        self.asked: set[int] = set()  # 问过哪些键

    def front_class(self) -> str:
        return self.front

    def front_pid(self) -> int:
        return self.pid

    def is_down(self, vk: int) -> bool:
        self.asked.add(vk)
        return vk in self.down

    def at(self, scan: int) -> int:
        return {0x29: 0xC0}.get(scan, 0)

    def press(self, *codes: int) -> None:
        self.down |= set(codes)

    def release(self, *codes: int) -> None:
        self.down -= set(codes)
