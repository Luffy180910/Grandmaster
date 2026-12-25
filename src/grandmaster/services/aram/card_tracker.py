"""把一次次「看一眼」的结果变成该显示什么。只有规则，不碰 Qt 和屏幕。

- 所有卡都认出来了才给推荐；
- 有一张正在换（重随动画）或被计分板挡住时，不拿剩下的凑合着推荐，只保留还在的卡，等它回来；
- 看得到却一直读不出来，等一会儿后先比较认出来的，并说明缺了几张；
- 界面关掉后马上收起提示。
"""

from __future__ import annotations

from dataclasses import dataclass

from grandmaster.vision.aram.scanner import Slot
from grandmaster.vision.matcher import DetectedCard

GIVE_UP_S = 0.8  # 看得到却读不出来，等多久就先用认出来的
GONE_S = 0.3  # 多久看不到任何一张卡，算已经选完


@dataclass(frozen=True)
class Show:
    """给出推荐。missing：有几张没认出来。"""

    cards: tuple[DetectedCard, ...]
    missing: int = 0


@dataclass(frozen=True)
class Waiting:
    """有卡正在换。valid：还没变的卡。"""

    valid: tuple[int, ...]


@dataclass(frozen=True)
class Gone:
    pass


class CardTracker:
    def __init__(self) -> None:
        self.reset()

    def reset(self) -> None:
        self._last: Show | Waiting | None = None  # 上一次告诉界面的
        self._unread_since: float | None = None
        self._empty_since: float | None = None

    @property
    def active(self) -> bool:
        return self._last is not None

    def update(self, slots: tuple[Slot, ...], now: float) -> Show | Waiting | Gone | None:
        """返回要告诉界面的变化；没有变化时返回 None。"""
        if not slots:
            self._unread_since = None
            if self._last is None:
                return None
            self._empty_since = self._empty_since if self._empty_since is not None else now
            if now - self._empty_since < GONE_S:
                return None
            self.reset()
            return Gone()
        self._empty_since = None

        known = tuple(s.card for s in slots if s.card is not None)
        if len(known) == len(slots):
            self._unread_since = None
            return self._tell(Show(known))
        hidden = any(not s.visible for s in slots)
        if hidden:
            self._unread_since = None
        elif self._unread_since is None:
            self._unread_since = now
        elif known and now - self._unread_since >= GIVE_UP_S:
            return self._tell(Show(known, len(slots) - len(known)))
        if self._last is None:
            return None  # 刚出现，还在读
        return self._tell(Waiting(tuple(c.augment_id for c in known)))

    def _tell(self, event: Show | Waiting) -> Show | Waiting | None:
        if event == self._last:
            return None
        self._last = event
        return event
