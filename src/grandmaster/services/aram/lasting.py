"""不对劲的情况持续了一阵子才算数，一次只说一遍。"""

from __future__ import annotations


class Lasting:
    def __init__(self, seconds: float) -> None:
        self.seconds = seconds
        self._since: float | None = None
        self._told = False

    def see(self, wrong: bool, now: float) -> bool:
        """现在是不是不对劲。到了该说的那一下返回 True。"""
        if not wrong:
            self._since, self._told = None, False
            return False
        self._since = now if self._since is None else self._since
        if self._told or now - self._since < self.seconds:
            return False
        self._told = True
        return True
