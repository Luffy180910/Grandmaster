"""两种矩形，各层共用。

- :class:`Rect`：屏幕上的窗口和截图区域，整数，单位是物理像素；
- :class:`Box`：OCR 读到的一行字的位置，小数，可以缩放和平移。
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Rect:
    left: int
    top: int
    width: int
    height: int

    @property
    def right(self) -> int:
        return self.left + self.width

    @property
    def bottom(self) -> int:
        return self.top + self.height

    def sub(self, fractions: tuple[float, float, float, float] | list[float]) -> "Rect":
        """按比例取子区域：(left, top, right, bottom)，取值 0~1。"""
        left, top, right, bottom = fractions
        return Rect(
            self.left + int(self.width * left),
            self.top + int(self.height * top),
            max(1, int(self.width * (right - left))),
            max(1, int(self.height * (bottom - top))),
        )


@dataclass(frozen=True)
class Box:
    x: float
    y: float
    w: float
    h: float

    @property
    def cx(self) -> float:
        return self.x + self.w / 2

    @property
    def cy(self) -> float:
        return self.y + self.h / 2

    @property
    def right(self) -> float:
        return self.x + self.w

    @property
    def bottom(self) -> float:
        return self.y + self.h

    def union(self, other: "Box") -> "Box":
        x, y = min(self.x, other.x), min(self.y, other.y)
        return Box(x, y, max(self.right, other.right) - x, max(self.bottom, other.bottom) - y)

    def scaled(self, s: float, dx: float = 0.0, dy: float = 0.0) -> "Box":
        return Box(self.x * s + dx, self.y * s + dy, self.w * s, self.h * s)
