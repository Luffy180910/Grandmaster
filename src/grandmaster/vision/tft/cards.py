"""云顶选海克斯的界面：有没有、三张卡叫什么、现在是第几回合。

位置照国服独立客户端（S19）的真机截图量的。界面按 16:9 等比缩放，整体居中，窗口更宽或更高时两边留空。
只截卡名那一条看亮暗，像三张卡才读字；读字用的是和大乱斗同一套（:mod:`~grandmaster.vision.reader`）。
"""

from __future__ import annotations

import re
import time
from collections.abc import Callable
from dataclasses import dataclass

from grandmaster.geometry import Rect
from grandmaster.vision import ink
from grandmaster.vision.capture import grab
from grandmaster.vision.matcher import AugmentMatcher
from grandmaster.vision.ocr import OcrBackend
from grandmaster.vision.reader import NameReader

COUNT = 3
PITCH = 430  # 以下都是 1920×1080 下的像素
NAME_Y, NAME_W, NAME_H = 546, 268, 40
CARD_TOP, CARD_BOTTOM, CARD_W = 280, 800, 300
EDGE = (138, 152)  # 卡框离卡片中线多远
FACE = (112, 130)  # 卡面上名字够不到的地方
STAGE = (733, 2, 86, 36)  # 顶上「3-2」：左、上、宽、高
MAX_TRIES = 3
MAX_REST_S = 8.0

_STAGE = re.compile(r"([1-9])\s*[-－—–一]\s*([1-9])(?!\d)")


@dataclass(frozen=True)
class Choice:
    """看到的一次选海克斯。names 从左到右，没认出来的是 None。"""

    window: Rect
    names: tuple[int | None, ...]
    stage: str


def scale_of(window: Rect) -> float:
    """界面是 1920×1080 时的几倍。"""
    return min(window.width / 1920, window.height / 1080)


def place(window: Rect, x: float, y: float, w: float, h: float, across: float = 0.5, down: float = 0.5) -> Rect:
    """1920×1080 里的一块 → 屏幕上的位置。

    窗口不是 16:9 时，across、down 是界面在多出来的地方靠哪边：0 贴左（顶），0.5 居中，1 贴右（底）。
    """
    k = scale_of(window)
    left = window.left + (window.width - 1920 * k) * across + x * k
    up = window.top + (window.height - 1080 * k) * down + y * k
    return Rect(round(left), round(up), max(1, round(w * k)), max(1, round(h * k)))


def _center(i: int) -> float:
    return 960 + (i - (COUNT - 1) / 2) * PITCH


def strip_area(window: Rect) -> Rect:
    half = PITCH + EDGE[1] + 6
    return place(window, 960 - half, NAME_Y - NAME_H / 2, 2 * half, NAME_H)


def card_area(window: Rect, i: int) -> Rect:
    return place(window, _center(i) - CARD_W / 2, CARD_TOP, CARD_W, CARD_BOTTOM - CARD_TOP)


def card_at(window: Rect, point: tuple[int, int] | None) -> int | None:
    """鼠标在第几张卡上。"""
    if point is None:
        return None
    areas = (card_area(window, i) for i in range(COUNT))
    return next((i for i, a in enumerate(areas) if a.left <= point[0] < a.right and a.top <= point[1] < a.bottom), None)


def cards_seen(strip, window: Rect) -> list[bool]:
    """三张卡在不在：两边是亮的卡框，卡面靠边的地方几乎全黑。"""
    from PIL import Image

    k = scale_of(window)
    row = strip.convert("L").resize((strip.width, 1), Image.BOX).tobytes()
    origin = 960 - (PITCH + EDGE[1] + 6)

    def part(a: float, b: float) -> bytes:
        return row[max(0, round((a - origin) * k)):max(0, round((b - origin) * k))] or b"\0"

    out = []
    for i in range(COUNT):
        c = _center(i)
        frame = min(max(part(c - EDGE[1], c - EDGE[0])), max(part(c + EDGE[0], c + EDGE[1])))
        sides = [part(c - FACE[1], c - FACE[0]), part(c + FACE[0], c + FACE[1])]
        face = max(sum(s) / len(s) for s in sides)
        out.append(frame >= 80 and face <= 45 and frame - face >= 50)
    return out


def parse_stage(text: str) -> str:
    m = _STAGE.search(text)
    return f"{m[1]}-{m[2]}" if m else ""


@dataclass
class _Slot:
    signature: bytes = b""
    name: int | None = None
    tries: int = 0


class TftScanner:
    """只在识别线程里用，记着上一次每张卡的结果，画面没变就不重读。"""

    def __init__(self, backend: OcrBackend, matcher: AugmentMatcher, grabber: Callable[[Rect], object] = grab,
                 clock: Callable[[], float] = time.monotonic) -> None:
        self.backend, self.reader = backend, NameReader(backend, matcher)
        self.grabber, self.clock = grabber, clock
        self._slots = [_Slot() for _ in range(COUNT)]
        self._stage, self._stage_tries = "", 0
        self._misses = 0  # 看着像三张卡、却一个名字都读不出来，连着几次了
        self._rest_until = 0.0

    def look(self, window: Rect) -> Choice | None:
        """没有选海克斯的界面时返回 None。"""
        area = strip_area(window)
        strip = self.grabber(area)
        seen = cards_seen(strip, window)
        if sum(seen) < 2:
            self._forget()
            return None
        if self.clock() < self._rest_until:
            return None
        names = tuple(self._read(i, strip, area, window) if ok else None for i, ok in enumerate(seen))
        if all(n is None for n in names):
            if all(s.tries >= MAX_TRIES for s, ok in zip(self._slots, seen, strict=True) if ok):
                # 对局里碰巧像三张卡的画面：越认不出来歇得越久，不白白占着处理器
                self._misses += 1
                self._rest_until = self.clock() + min(MAX_REST_S, 2.0 ** self._misses / 2)
                self._slots = [_Slot() for _ in range(COUNT)]
            return None
        self._misses = 0
        if not self._stage and self._stage_tries < MAX_TRIES:
            self._stage_tries += 1
            self._stage = self._read_stage(window)
        return Choice(window, names, self._stage)

    def _forget(self) -> None:
        if any(s.signature for s in self._slots):
            self._slots = [_Slot() for _ in range(COUNT)]
        self._stage, self._stage_tries = "", 0
        self._misses = 0

    def _read(self, i: int, strip, area: Rect, window: Rect) -> int | None:
        box = place(window, _center(i) - NAME_W / 2, NAME_Y - NAME_H / 2, NAME_W, NAME_H)
        crop = strip.crop((box.left - area.left, 0, box.right - area.left, strip.height))
        signature = ink.signature(crop)
        slot = self._slots[i]
        if ink.changed(signature, slot.signature):
            slot = self._slots[i] = _Slot(signature, None, slot.tries if slot.name is None else 0)
        if slot.name is None and slot.tries < MAX_TRIES:
            slot.tries += 1
            slot.name = self.reader.read(crop, scale_of(window)).augment_id
        return slot.name

    def _read_stage(self, window: Rect) -> str:
        image = self.grabber(place(window, *STAGE, down=0))
        k = 3 / scale_of(window)
        dark = ink.ink(image, k, scale_of(window))
        # 三个字符太短，Windows OCR 常常当成杂点跳过：先并排放两遍，和读两个字的卡名一个办法
        for made in (ink.framed(ink.twice(dark), 30), ink.enlarged(image, k), ink.framed(dark, 40)):
            text = " ".join(line.text for line in self.backend.recognize(made.convert("RGB")))
            if stage := parse_stage(text):
                return stage
        return ""
