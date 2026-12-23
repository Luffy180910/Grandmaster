"""英雄、海克斯、装备的图标，以及用户头像。"""

from __future__ import annotations

import math

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QWidget

from hexaram.ui.icons import IconCache
from hexaram.ui.theme import Theme, avatar_pixmap, fill_with_pixmap, hex_path, paint_facets


def paint_hex_icon(p: QPainter, theme: Theme, icons: IconCache | None, url: str, center: QPointF, r: float,
                   text: str, ring: QColor | None = None, ring_w: float = 2.0, alpha: float = 1.0,
                   zoom: float = 1.0, fill: QColor | None = None) -> None:
    """六边形里的头像或图标；图还没下载好时写名字的第一个字。"""
    p.save()
    p.setRenderHint(QPainter.Antialiasing)
    p.setOpacity(p.opacity() * alpha)
    path = hex_path(center, r)
    dpr = p.device().devicePixelRatioF() if p.device() else 1.0
    pm = icons.scaled(url, int(math.ceil(2 * r * zoom * dpr))) if (icons and url) else None
    if fill is not None or pm is None:
        p.fillPath(path, fill if fill is not None else theme.color("panel"))
    if pm is not None:
        fill_with_pixmap(p, path, pm, zoom)
    else:
        p.setFont(theme.font("kai", max(10, int(r * 0.82))))
        p.setPen(theme.color("fog") if fill is None else QColor("#B9C7D2"))
        p.drawText(QRectF(center.x() - r, center.y() - r, 2 * r, 2 * r), Qt.AlignCenter, (text or "?")[:1])
    if ring is not None:
        p.setBrush(Qt.NoBrush)
        p.setPen(QPen(ring, ring_w))
        p.drawPath(hex_path(center, r + ring_w * 0.5 + 1))
    p.restore()


def paint_item_icon(p: QPainter, theme: Theme, icons: IconCache | None, box: QRectF, name: str, icon: str,
                    owned: bool, radius: float = 7) -> None:
    """画一个装备图标；没有图标时用装备名的第一个字代替。已做出的描一圈绿色。"""
    clip = QPainterPath()
    clip.addRoundedRect(box, radius, radius)
    dpr = p.device().devicePixelRatioF() if p.device() else 1.0
    pm = icons.scaled(icon, int(math.ceil(box.width() * 1.06 * dpr))) if icons and icon else None
    if pm is not None:
        fill_with_pixmap(p, clip, pm, 1.06)
    else:
        p.fillPath(clip, theme.color("panel"))
        p.setFont(theme.font("kai", max(10, int(box.height() * 0.42))))
        p.setPen(theme.color("fog"))
        p.drawText(box, Qt.AlignCenter, name[:1])
    if owned:
        p.setPen(QPen(theme.color("up"), 2.4))
        p.setBrush(Qt.NoBrush)
        p.drawRoundedRect(box.adjusted(1.2, 1.2, -1.2, -1.2), radius - 1, radius - 1)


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


class HexAvatar(QWidget):
    """用户自己的头像。"""

    def __init__(self, theme: Theme, size: int = 72) -> None:
        super().__init__()
        self.theme = theme
        self._size = size
        self.nickname = ""
        self.image_path = ""
        self.setFixedSize(size, size)

    def set_profile(self, nickname: str, image_path: str = "") -> None:
        self.nickname, self.image_path = nickname, image_path
        self.update()

    def paintEvent(self, event) -> None:  # noqa: N802
        p = QPainter(self)
        dpr = self.devicePixelRatioF()
        p.drawPixmap(0, 0, avatar_pixmap(self.theme, self._size, self.nickname, self.image_path, dpr))
        p.end()


class HexIcon(IconWidget):
    """一个英雄或海克斯的六边形图标。"""

    def __init__(self, theme: Theme, icons: IconCache | None, size: int, zoom: float = 1.12) -> None:
        super().__init__(theme, icons)
        self.zoom = zoom
        self.url = self.text = ""
        self.ring: str | None = None  # 主题颜色名，或 "rarity:gold"（海克斯稀有度）、"cost:4"（云顶费用）
        self.empty = True
        self.setFixedSize(size, size)

    def _on_icon(self, url: str) -> None:
        if url == self.url:
            self.update()

    def set_icon(self, url: str, text: str, ring: str | None = None) -> None:
        self.url, self.text, self.ring, self.empty = url, text, ring, False
        self.update()

    def clear(self) -> None:
        self.url = self.text = ""
        self.empty = True
        self.update()

    def paintEvent(self, event) -> None:  # noqa: N802
        t = self.theme
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        c = QPointF(self.width() / 2, self.height() / 2)
        r = self.width() / 2 - 4
        if self.empty:
            p.setPen(QPen(t.color("line"), 1.5))
            p.drawPath(hex_path(c, r))
            paint_facets(p, c, r, t.color("dim"), 80)
        else:
            ring = None
            fill = None
            if self.ring and self.ring.startswith("rarity:"):
                ring = t.rarity_color(self.ring.split(":", 1)[1])
                fill = QColor(t.hud().color("deck"))  # 海克斯图标是浅色线条，两种模式都放在深色底上
            elif self.ring and self.ring.startswith("cost:"):
                ring = t.cost_color(int(self.ring.split(":", 1)[1]))
            elif self.ring:
                ring = t.color(self.ring)
            paint_hex_icon(p, t, self.icons, self.url, c, r, self.text, ring, 2.0, zoom=self.zoom, fill=fill)
        p.end()
