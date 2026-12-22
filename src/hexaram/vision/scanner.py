"""截屏 → OCR → 匹配海克斯卡片。"""

from __future__ import annotations

import time
from dataclasses import dataclass
from typing import Callable

from hexaram.geometry import Box, Rect
from hexaram.system.windows import find_game_window
from hexaram.vision.capture import grab, primary_monitor
from hexaram.vision.matcher import AugmentMatcher, DetectedCard, OcrLine
from hexaram.vision.ocr import OcrBackend


@dataclass(frozen=True)
class ScanResult:
    cards: tuple[DetectedCard, ...]  # box 为屏幕物理像素坐标
    window: Rect
    region: Rect
    lines: tuple[OcrLine, ...]
    elapsed_ms: float
    image: object = None  # 截到的图（PIL），排查识别问题时保存
    strip: bool = False  # True：只识别了卡名所在的一条（快速复查）


def upscale_for(window_height: int) -> float:
    """按游戏窗口高度决定放大倍数：1080p 及以上不放大，小窗口放大到约 1080p 的字号（最多 2 倍）。

    卡名的字号和窗口高度成正比；按截图区域的高度判断会让 1080p 也放大 1.5 倍，
    像素多一倍多，OCR 慢很多，字却已经够大了。
    """
    if window_height >= 1000:
        return 1.0
    return min(2.0, 1080.0 / max(window_height, 1))


def strip_region(window: Rect, boxes: list[Box]) -> Rect | None:
    """上次识别到的卡名所在的那一条（上下各留 1.5 个字高、左右各留半张卡宽），用来快速复查重随。"""
    if not boxes:
        return None
    h = max(b.h for b in boxes)
    w = sum(b.w for b in boxes) / len(boxes)
    pad_x = max(w * 0.8, h * 4)
    left = max(window.left, int(min(b.x for b in boxes) - pad_x))
    right = min(window.right, int(max(b.right for b in boxes) + pad_x))
    top = max(window.top, int(min(b.y for b in boxes) - h * 1.5))
    bottom = min(window.bottom, int(max(b.bottom for b in boxes) + h * 1.5))
    if right - left < 10 or bottom - top < 10:
        return None
    return Rect(left, top, right - left, bottom - top)


class AugmentScanner:
    def __init__(
        self,
        backend: OcrBackend,
        matcher: AugmentMatcher,
        region_fractions: tuple[float, float, float, float] | list[float] = (0.08, 0.12, 0.92, 0.72),
        window_finder: Callable[[], Rect | None] = find_game_window,
        grabber: Callable[[Rect], object] = grab,
    ) -> None:
        self.backend = backend
        self.matcher = matcher
        self.region_fractions = tuple(region_fractions)
        self.window_finder = window_finder
        self.grabber = grabber

    def scan(self, require_window: bool = True, strip_boxes: list[Box] | None = None) -> ScanResult | None:
        """截屏识别。给了 ``strip_boxes``（上次的卡名位置）时只识别那一条，快得多。"""
        window = self.window_finder()
        if window is None:
            if require_window:
                return None
            window = primary_monitor()
        region = strip_region(window, strip_boxes) if strip_boxes else None
        strip = region is not None
        if region is None:
            region = window.sub(self.region_fractions)
        t0 = time.perf_counter()
        image = self.grabber(region)
        cards, lines = self.scan_image(image, offset=(region.left, region.top), scale=upscale_for(window.height))
        return ScanResult(tuple(cards), window, region, tuple(lines), (time.perf_counter() - t0) * 1000, image, strip)

    def scan_image(
        self, image, offset: tuple[float, float] = (0, 0), scale: float | None = None
    ) -> tuple[list[DetectedCard], list[OcrLine]]:
        """识别一张图（也用于 ``hexaram ocr-test`` 调试截图）。返回的坐标加上 offset。

        ``scale`` 为空时按「这张图是默认截图区域」估算窗口高度。
        """
        from PIL import Image

        if scale is None:
            frac = max(self.region_fractions[3] - self.region_fractions[1], 0.05)
            scale = upscale_for(int(image.height / frac))
        h = image.height
        img = image if scale == 1.0 else image.resize((int(image.width * scale), int(h * scale)), Image.LANCZOS)
        raw = self.backend.recognize(img)
        dx, dy = offset
        lines = [OcrLine(ln.text, ln.box.scaled(1.0 / scale, dx, dy), ln.confidence) for ln in raw]
        return self.matcher.detect(lines), lines
