"""读一张卡的名字：依次换几种图像处理方式让 OCR 读，直到读出一个确实存在的名字。

单独一种方式会漏掉 2%～5% 的名字（多半是读成空的），几种合起来判断是 99.7%，没有认错的
（tools/ocr_check.py 的 1904 次测试）。平均只用试 1.1 种。
"""

from __future__ import annotations

from dataclasses import dataclass

from grandmaster.vision.ink import VARIANTS
from grandmaster.vision.matcher import AugmentMatcher
from grandmaster.vision.ocr import OcrBackend


@dataclass(frozen=True)
class Reading:
    augment_id: int | None
    score: float
    texts: tuple[str, ...]  # 每种方式读到的原文，排查用


class NameReader:
    def __init__(self, backend: OcrBackend, matcher: AugmentMatcher) -> None:
        self.backend = backend
        self.matcher = matcher

    def read(self, image, scale: float) -> Reading:
        """image 是卡名那一格；scale 是窗口相对 1080p 的倍数。"""
        texts: list[str] = []
        reads: list[tuple[str, bool]] = []
        for variant in VARIANTS:
            lines = self.backend.recognize(variant.make(image, 1.0 / scale).convert("RGB"))
            text = "".join(ln.text for ln in sorted(lines, key=lambda ln: ln.box.x))
            texts.append(text)
            exact = self.matcher.exact(text, variant.repeated)
            if exact is not None:
                return Reading(exact, 100.0, tuple(texts))
            reads.append((text, variant.repeated))
        best = self.matcher.combine(reads)
        return Reading(best[0], best[1], tuple(texts)) if best else Reading(None, 0.0, tuple(texts))
