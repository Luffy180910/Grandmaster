"""截屏 → OCR → 匹配海克斯卡片。"""

from __future__ import annotations

import time
from dataclasses import dataclass
from typing import Callable

from hexaram.vision.capture import Rect, find_game_window, grab, primary_monitor
from hexaram.vision.matcher import AugmentMatcher, DetectedCard, OcrLine
from hexaram.vision.ocr import OcrBackend


@dataclass(frozen=True)
class ScanResult:
    cards: tuple[DetectedCard, ...]  # box 为屏幕物理像素坐标
    window: Rect
    region: Rect
    lines: tuple[OcrLine, ...]
    elapsed_ms: float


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

    def scan(self, require_window: bool = True) -> ScanResult | None:
        window = self.window_finder()
        if window is None:
            if require_window:
                return None
            window = primary_monitor()
        region = window.sub(self.region_fractions)
        t0 = time.perf_counter()
        image = self.grabber(region)
        cards, lines = self.scan_image(image, offset=(region.left, region.top))
        return ScanResult(tuple(cards), window, region, tuple(lines), (time.perf_counter() - t0) * 1000)

    def scan_image(self, image, offset: tuple[float, float] = (0, 0)) -> tuple[list[DetectedCard], list[OcrLine]]:
        """识别一张图（也用于 ``hexaram ocr-test`` 调试截图）。返回的坐标加上 offset。"""
        from PIL import Image

        scale = 1.0
        h = image.height
        if h < 600:  # 小字放大后识别率更高
            scale = 2.0
        elif h < 900:
            scale = 1.5
        img = image if scale == 1.0 else image.resize((int(image.width * scale), int(h * scale)), Image.LANCZOS)
        raw = self.backend.recognize(img)
        dx, dy = offset
        lines = [OcrLine(ln.text, ln.box.scaled(1.0 / scale, dx, dy), ln.confidence) for ln in raw]
        return self.matcher.detect(lines), lines
