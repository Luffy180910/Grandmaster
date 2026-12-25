"""英雄、弈子、海克斯、装备的图标，以及用户头像。全部是方的，不描彩色的边。"""

from __future__ import annotations

import math

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QPainter
from PySide6.QtWidgets import QWidget

from grandmaster.ui.icons import IconCache
from grandmaster.ui.theme import Theme, paint_avatar
from grandmaster.ui.theme.pixels import paint_check
from grandmaster.ui.theme.shapes import frame, paint_picture

FACE_ZOOM = 1.12  # 头像四周有一圈黑边，放大一点裁掉
AUGMENT_ZOOM = 0.86  # 海克斯图标是线条，四周留一点空


def paint_icon(p: QPainter, theme: Theme, icons: IconCache | None, url: str, box: QRectF, text: str,
               zoom: float = FACE_ZOOM, ground: QColor | None = None) -> None:
    """一个方形图标；图还没下载好时写名字的第一个字。ground：图标是透明底的线条时垫的底色。"""
    dpr = p.device().devicePixelRatioF() if p.device() else 1.0
    pm = icons.scaled(url, int(math.ceil(box.width() * zoom * dpr))) if (icons and url) else None
    if ground is not None:
        p.fillRect(box, ground)
    if pm is not None and zoom >= 1:
        paint_picture(p, box, pm, zoom)
        return
    if pm is not None:
        spare = box.width() * (1 - zoom) / 2
        paint_picture(p, box.adjusted(spare, spare, -spare, -spare), pm)
        return
    if ground is None:
        p.fillRect(box, theme.color("bg-raised"))
        frame(p, box, theme.color("line-soft"))
    p.setFont(theme.font("cell", max(10, int(box.height() * 0.4))))
    p.setPen(theme.color("ink-2") if ground is None else theme.color("tile-ink"))
    p.drawText(box, Qt.AlignCenter, (text or "?")[:1])


def paint_augment(p: QPainter, theme: Theme, icons: IconCache | None, url: str, box: QRectF, text: str,
                  best: bool = False, zoom: float = AUGMENT_ZOOM) -> None:
    """海克斯图标，两种外观都放在深色底上。best：现在推荐的那一个，放在强调色的方块上，一屏只有它。"""
    paint_icon(p, theme, icons, url, box, text, zoom, theme.color("tile" if best else "shade"))


def paint_item_icon(p: QPainter, theme: Theme, icons: IconCache | None, box: QRectF, name: str, icon: str,
                    owned: bool = False) -> None:
    """一个装备图标，已经做出来的右下角打勾。"""
    paint_icon(p, theme, icons, icon, box, name, 1.06)
    if owned:
        paint_check(p, theme, QPointF(box.right(), box.bottom()))


class IconWidget(QWidget):
    """会画图标的控件：图标下载好时重画。

    要连到自己的方法上，控件删掉时才会自动断开。连到 lambda 的话不会断，换过几次列表后，
    删掉的行还占着内存，每下载好一个图标都要报一次错。
    """

    def __init__(self, theme: Theme, icons: IconCache | None) -> None:
        super().__init__()
        self.theme, self.icons = theme, icons
        if icons is not None:
            icons.loaded.connect(self._on_icon)

    def _on_icon(self, _url: str) -> None:
        self.update()


class Avatar(QWidget):
    """用户自己的头像。"""

    def __init__(self, theme: Theme, size: int) -> None:
        super().__init__()
        self.theme = theme
        self.nickname = ""
        self.image_path = ""
        self.setFixedSize(size, size)

    def set_profile(self, nickname: str, image_path: str = "") -> None:
        self.nickname, self.image_path = nickname, image_path
        self.update()

    def paintEvent(self, event) -> None:  # noqa: N802
        p = QPainter(self)
        paint_avatar(p, self.theme, QRectF(self.rect()), self.nickname, self.image_path)
        p.end()


class Portrait(IconWidget):
    """单独一个图标：英雄、弈子的头像，或者海克斯。"""

    def __init__(self, theme: Theme, icons: IconCache | None, size: int, augment: bool = False, zoom: float = 0.0) -> None:
        super().__init__(theme, icons)
        self.augment = augment
        self.zoom = zoom or (AUGMENT_ZOOM if augment else FACE_ZOOM)
        self.url = self.text = ""
        self.best = False
        self.empty = True
        self.setFixedSize(size, size)

    def _on_icon(self, url: str) -> None:
        if url == self.url:
            self.update()

    def set_icon(self, url: str, text: str, best: bool = False) -> None:
        self.url, self.text, self.best, self.empty = url, text, best, False
        self.update()

    def clear(self) -> None:
        self.url = self.text = ""
        self.empty = True
        self.update()

    def paintEvent(self, event) -> None:  # noqa: N802
        t, box = self.theme, QRectF(self.rect())
        p = QPainter(self)
        if self.empty:
            frame(p, box, t.color("line"))
        elif self.augment:
            paint_augment(p, t, self.icons, self.url, box, self.text, self.best, self.zoom)
        else:
            paint_icon(p, t, self.icons, self.url, box, self.text, self.zoom)
        p.end()
