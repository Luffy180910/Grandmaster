"""云顶对局画面上自己的数字：现在第几回合、有多少金币、几级、剩多少血。

只读自己的，不读右边列表里别人的血量，也不看别人的棋盘。
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

from hexaram.geometry import Rect
from hexaram.vision import ink
from hexaram.vision.capture import grab
from hexaram.vision.ocr import OcrBackend

TIMES = 3  # 一两位的数字太短，并排放三遍才读得到
# 读中文的引擎会把单独的数字认成长得像的字母和符号
LOOKALIKE = str.maketrans({**dict.fromkeys("OoQD〇○。", "0"), **dict.fromkeys("lI|丨!｜", "1"), **dict.fromkeys("Zz", "2"),
                           **dict.fromkeys("Ss", "5"), **dict.fromkeys("B", "8"), **dict.fromkeys("gq", "9"), "b": "6"})
# 几种处理方式，读错的地方各不相同：两种读出来一样才算数
WAYS: tuple[Callable, ...] = (
    lambda im, k: ink.framed(ink.tiled(ink.ink(im, 3 * k, k), TIMES), 30),
    lambda im, k: ink.framed(ink.tiled(ink.ink(im, 2 * k, k), TIMES), 20),
    lambda im, k: ink.framed(ink.tiled(ink.ink(im, 4 * k, k), TIMES), 40),
)


@dataclass(frozen=True)
class Hud:
    """看到的一次。回合没读出来是空字符串，数字没读出来是 None。"""

    stage: str
    gold: int | None
    level: int | None
    hp: int | None


def parse_number(text: str) -> int | None:
    """「52 52 52」→ 52。三遍读得不一样就不算。"""
    s = "".join(text.split()).translate(LOOKALIKE)
    one, rest = divmod(len(s), TIMES)
    part = s[:one]
    return int(part) if one and not rest and one <= 3 and part.isascii() and part.isdigit() and s == part * TIMES else None


def read_number(image, k: float, backend: OcrBackend) -> int | None:
    """读一小格里的数字，亮字暗底。k：要放大多少才和 1080p 一样大。"""
    seen: set[int] = set()
    for way in WAYS:
        lines = backend.recognize(way(image, k).convert("RGB"))
        n = parse_number(" ".join(ln.text for ln in sorted(lines, key=lambda ln: ln.box.x)))
        if n in seen:
            return n
        if n is not None:
            seen.add(n)
    return None


class HudReader:
    """只在识别线程里用。"""

    def __init__(self, backend: OcrBackend, grabber: Callable[[Rect], object] = grab) -> None:
        self.backend, self.grabber = backend, grabber

    def look(self, window: Rect) -> Hud | None:
        """不在对局画面里时返回 None。"""
        return None  # 位置要照真机截图量，量好之前什么都不读
