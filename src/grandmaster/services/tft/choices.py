"""云顶选海克斯：从一次次看到的画面推出「给了什么、刷新掉什么、选了哪张」。只有规则，不碰 Qt 和屏幕。

选了哪张画面上看不出来，用的是卡消失前鼠标停在哪张卡上，所以标成「猜的」，玩家可以自己改。
点按钮把卡收起来看棋盘时鼠标不在卡上；再打开还是那几张，就接着算同一次。
"""

from __future__ import annotations

from dataclasses import dataclass, field

from grandmaster.data.tft.journal import Offer

GONE_S = 0.4  # 画面闪一下不算关掉
REOPEN_S = 90.0


@dataclass
class _Open:
    at: float
    names: list[str]
    stage: str = ""
    rerolled: list[str] = field(default_factory=list)
    hover: int | None = None
    last: float = 0.0


class ChoiceTracker:
    def __init__(self, set_no: int = 0) -> None:
        self.set_no = set_no
        self._open: _Open | None = None
        self._closed: _Open | None = None

    @property
    def active(self) -> bool:
        return self._open is not None

    def see(self, names: tuple[str, ...], stage: str, hover: int | None, now: float) -> None:
        """看到了三张卡。没认出来的写空字符串。"""
        o = self._open
        if o is None:
            o = self._open = self._resume(names, now) or _Open(now, [""] * len(names))
        for i, name in enumerate(names):
            if name and name != o.names[i]:
                if o.names[i]:
                    o.rerolled.append(o.names[i])
                o.names[i] = name
        o.stage = o.stage or stage
        o.hover, o.last = hover, now

    def _resume(self, names: tuple[str, ...], now: float) -> _Open | None:
        c = self._closed
        same = c is not None and now - c.last <= REOPEN_S and any(a and a == b for a, b in zip(names, c.names, strict=True))
        return c if same else None

    def miss(self, now: float) -> Offer | None:
        """没看到。确定关掉的那一下返回这次选择。"""
        o = self._open
        if o is None or now - o.last < GONE_S:
            return None
        self._open, self._closed = None, o
        picked = o.names[o.hover] if o.hover is not None else ""
        return Offer(o.at, o.last, self.set_no, o.stage, tuple(o.names), tuple(o.rerolled), picked)
