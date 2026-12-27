"""桌宠的图：一个动作一张，放在 ``ui/assets/``，名字以 ``pet-`` 开头。换成别的角色只换这些图，不用改代码。

- ``pet-stand``：站着。必须有，别的图都和它一样大，脚踩在最下面一行
- ``pet-walk1``、``pet-walk2``……：走路，朝右画，有几张就轮着放几张；往左走时自动翻过来
- ``pet-blink``、``pet-happy``、``pet-hurt``、``pet-wow``：眨眼、高兴、疼、吃惊
- ``pet-coin1`` 到 ``pet-coin5``：盖在身上的，存了几个 10 块就盖哪张
- ``pet-crack1``、``pet-crack2``：盖在身上的，血不到 40、不到 20

除了 ``pet-stand`` 都可以没有：没有走路的图就一颠一颠地走，没有表情就一直是站着的样子，没有要盖的就不盖。
一格一个像素，背景透明，多大都行：画到屏幕上总是差不多高。换角色时把上一个的图删干净，和 ``pet-stand`` 不一样大的不会用。
"""

from __future__ import annotations

from itertools import count, takewhile
from pathlib import Path

from PySide6.QtGui import QImage, QPainter, QTransform

from grandmaster.ui.theme import ASSETS

TALL = 84  # 1080 高的画面上大约画多高
CRACKS = ((20, 2), (40, 1))  # 血不超过多少，裂到什么程度


class Art:
    def __init__(self, folder: Path = ASSETS) -> None:
        pictures = {path.stem.removeprefix("pet-"): QImage(str(path)).convertToFormat(QImage.Format_ARGB32_Premultiplied)
                    for path in folder.glob("pet-*.png")}
        size = pictures["stand"].size()
        self.w, self.h = size.width(), size.height()
        self._pictures = {name: picture for name, picture in pictures.items() if picture.size() == size}  # 不一样大的是上一个角色剩下的
        self.walk = tuple(takewhile(self._pictures.__contains__, (f"walk{i}" for i in count(1))))
        self._drawn: dict[tuple, QImage] = {}

    def cell(self, scale: float) -> int:
        """一格画多少个屏幕像素。scale：游戏画面是 1080 高的几倍。"""
        return max(1, round(TALL * scale / self.h))

    def draw(self, name: str = "stand", gold: int = 0, hp: int = 100, left: bool = False) -> QImage:
        """一个动作，身上盖好金币和裂缝。没有这个动作就用站着的。"""
        name = name if name in self._pictures else "stand"
        key = (name, min(5, gold // 10), next((n for most, n in CRACKS if hp <= most), 0), left)
        if key not in self._drawn:
            self._drawn[key] = self._compose(*key)
        return self._drawn[key]

    def _compose(self, name: str, coins: int, crack: int, left: bool) -> QImage:
        picture = self._pictures[name].copy()
        lift = _top(picture) - _top(self._pictures["stand"])  # 走路时身子一上一下，盖着的跟着动
        p = QPainter(picture)
        for extra in (f"crack{crack}", f"coin{coins}"):
            if extra in self._pictures:
                p.drawImage(0, lift, self._pictures[extra])
        p.end()
        return picture.transformed(QTransform.fromScale(-1, 1)) if left else picture


def _top(picture: QImage) -> int:
    """最上面有东西的是第几行。"""
    return next((y for y in range(picture.height()) if any(picture.pixelColor(x, y).alpha() for x in range(picture.width()))), 0)
