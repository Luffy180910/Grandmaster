"""看一眼屏幕：有没有选海克斯的界面、每张卡是什么。

1. 只截卡名所在的一条（1080p 下 1440×36 像素），看有没有卡框（:mod:`~grandmaster.vision.aram.cards`），没有就结束，约几毫秒；
2. 有卡时，给每张卡的名字算指纹，和上次一样就沿用上次的结果，变了的才读字（:mod:`~grandmaster.vision.reader`）；
3. 标准位置上找不到时（``deep=True``），在大一点的区域里找卡框；还找不到就整块读一遍文字，从卡名推出位置。

对象只在识别线程里用，里面记着上一次每张卡的结果。
"""

from __future__ import annotations

import time
from collections.abc import Callable
from dataclasses import dataclass, field

from grandmaster.geometry import Box, Rect
from grandmaster.system.windows import find_game_window
from grandmaster.vision import ink
from grandmaster.vision.aram import cards as layouts
from grandmaster.vision.aram.cards import Layout
from grandmaster.vision.capture import grab, primary_monitor
from grandmaster.vision.matcher import AugmentMatcher, DetectedCard
from grandmaster.vision.ocr import OcrBackend
from grandmaster.vision.reader import NameReader

SEARCH_REGION = (0.08, 0.12, 0.92, 0.72)  # 找卡框的大区域，相对窗口的比例
MAX_TRIES = 4  # 同一个画面读不出来时最多试几次，之后等画面变化再读


@dataclass(frozen=True)
class Slot:
    """一张卡现在的情况。"""

    visible: bool  # 看得到卡框（被计分板挡住、正在播放重随动画时看不到）
    card: DetectedCard | None  # 认出来的海克斯；没读出来或看不到时为空
    texts: tuple[str, ...] = ()  # 没读出来时各种方式读到的原文


@dataclass(frozen=True)
class ScanResult:
    window: Rect
    slots: tuple[Slot, ...]  # 从左到右；空表示现在没有选卡界面
    elapsed_ms: float
    reads: int = 0  # 这次读了几张卡的字
    layout: Layout | None = None


@dataclass
class _Memory:
    """上一次看到的一张卡。"""

    signature: bytes = b""
    card: DetectedCard | None = None
    tries: int = 0
    texts: tuple[str, ...] = field(default_factory=tuple)


class CardScanner:
    def __init__(
        self,
        backend: OcrBackend,
        matcher: AugmentMatcher,
        search_region: tuple[float, float, float, float] | list[float] = SEARCH_REGION,
        window_finder: Callable[[], Rect | None] = find_game_window,
        grabber: Callable[[Rect], object] = grab,
    ) -> None:
        self.backend = backend
        self.reader = NameReader(backend, matcher)
        self.search_region = tuple(search_region)
        self.window_finder = window_finder
        self.grabber = grabber
        self._window: Rect | None = None
        self._layout: Layout | None = None  # 正在显示的排法；没有卡时为空
        self._custom: Layout | None = None  # 在非标准位置找到过的排法
        self._memory: list[_Memory] = []

    def set_matcher(self, matcher: AugmentMatcher) -> None:
        self.reader = NameReader(self.backend, matcher)
        self._memory = [_Memory() for _ in self._memory]

    def reset(self) -> None:
        """新的一局：忘掉上一局找到的非标准位置和每张卡的记忆。"""
        self._custom = None
        self._forget()

    # ------------------------------------------------------------------ 看一眼
    def scan(self, deep: bool = False, require_window: bool = True) -> ScanResult | None:
        """没有游戏窗口时返回 None。deep：标准位置上没有时，再花几十毫秒到处找找。"""
        window = self.window_finder()
        if window is None:
            if require_window:
                return None
            window = primary_monitor()
        if self._window is None or (window.width, window.height) != (self._window.width, self._window.height):
            self._custom = None  # 换了分辨率
            self._forget()
        self._window = window
        t0 = time.perf_counter()

        found = self._look(window)
        if found is None and deep:
            layout = self._search(window)
            if layout is not None:
                self._custom = layout
                found = self._look(window)
        if found is None:
            self._forget()
            return ScanResult(window, (), _ms(t0))
        slots, reads = self._read(found, window)
        if self._misplaced(slots):
            layout = layouts.search(*self._search_area(window), window)
            if layout is not None and abs(layout.name_y - found[0].name_y) > 4 * layout.scale:
                self._custom = layout
                self._forget()
                found = self._look(window) or found
                slots, more = self._read(found, window)
                reads += more
        return ScanResult(window, tuple(slots), _ms(t0), reads, found[0])

    def _read(self, found, window: Rect) -> tuple[list[Slot], int]:
        """每张卡是什么；画面没变的沿用上次的结果。"""
        layout, image, region, seen = found
        if self._layout is None or self._layout.count != layout.count:
            self._memory = [_Memory() for _ in range(layout.count)]
        self._layout = layout
        slots, reads = [], 0
        for i, visible in enumerate(seen):
            slot, read = self._slot(i, visible, layout, image, region, window)
            slots.append(slot)
            reads += read
        return slots, reads

    def _misplaced(self, slots: list[Slot]) -> bool:
        """看得到的卡试了两次一张都读不出来：可能整排上下挪了位置，核对一次。"""
        tries = [m.tries for s, m in zip(slots, self._memory) if s.visible]
        return all(s.card is None for s in slots) and len(tries) >= 2 and min(tries) == 2

    def _look(self, window: Rect) -> tuple[Layout, object, Rect, list[bool]] | None:
        """截卡名那一条，看卡在不在。"""
        if self._custom is not None:
            layout = self._custom
            region = layout.strip(window)
            image = self.grabber(region)
            if layout.framed:
                seen = layouts.check(image, region, window, layout)
            else:  # 没见过的卡框样式：有白字就当作看得到
                seen = [any(v > 40 for v in ink.signature(self._name_image(image, region, window, layout, i)))
                        for i in range(layout.count)]
            if sum(seen) >= 2 or (self._layout is layout and any(seen)):
                return layout, image, region, seen
        region = layouts.widest_strip(window)
        image = self.grabber(region)
        found = layouts.find_standard(image, region, window)
        if found is None and self._layout is not None and self._layout is not self._custom:
            seen = layouts.check(image, region, window, self._layout)  # 被挡得只剩一张时，沿用刚才的排法
            found = (self._layout, seen) if any(seen) else None
        return (found[0], image, region, found[1]) if found else None

    def _search_area(self, window: Rect) -> tuple[object, Rect]:
        region = window.sub(self.search_region)
        return self.grabber(region), region

    def _search(self, window: Rect) -> Layout | None:
        image, region = self._search_area(window)
        layout = layouts.search(image, region, window)
        if layout is None:
            offset = [ln.__class__(ln.text, ln.box.scaled(1.0, region.left, region.top), ln.confidence)
                      for ln in self.backend.recognize(image)]
            layout = layouts.layout_from_names([c.box for c in self.reader.matcher.detect(offset, layouts.MAX_CARDS)], window)
        return layout

    # ------------------------------------------------------------------ 一张卡
    def _slot(self, i: int, visible: bool, layout: Layout, image, region: Rect, window: Rect) -> tuple[Slot, int]:
        memory = self._memory[i]
        if not visible:
            return Slot(False, None), 0  # 记忆留着：挡住的东西关掉后，同一张卡不用重读
        crop = self._name_image(image, region, window, layout, i)
        signature = ink.signature(crop)
        if ink.changed(signature, memory.signature):
            memory = self._memory[i] = _Memory(signature)
        read = 0
        if memory.card is None and memory.tries < MAX_TRIES:
            memory.tries += 1
            read = 1
            reading = self.reader.read(crop, layout.scale)
            memory.texts = reading.texts
            if reading.augment_id is not None:
                name = layout.name(window, i)
                memory.card = DetectedCard(
                    reading.augment_id, self.reader.matcher.name_of(reading.augment_id), reading.score,
                    Box(name.left, name.top, name.width, name.height), reading.texts[-1], layout.card(window, i))
        return Slot(True, memory.card, () if memory.card else memory.texts), read

    @staticmethod
    def _name_image(image, region: Rect, window: Rect, layout: Layout, i: int):
        name = layout.name(window, i)
        return image.crop((name.left - region.left, name.top - region.top, name.right - region.left, name.bottom - region.top))

    def _forget(self) -> None:
        self._layout = None
        self._memory = []

    # ------------------------------------------------------------------ 排查
    def snapshot(self, window: Rect) -> tuple[Rect, object]:
        """截下整块区域，存排查截图用。"""
        region = window.sub(self.search_region)
        return region, self.grabber(region)


def _ms(t0: float) -> float:
    return (time.perf_counter() - t0) * 1000
