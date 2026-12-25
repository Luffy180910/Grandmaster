"""程序图标与默认头像：像素小人。原图是 ``assets/luffy.png``，一格一个像素，背景透明，四边不留空白。

图标不跟着界面深浅或强调色变。换了原图以后要运行 ``packaging/make_icon.py`` 重新生成 ``packaging/app.ico``
（见 ``docs/dev/release.md``）。
"""

from __future__ import annotations

from functools import lru_cache

from PySide6.QtCore import QRect, QRectF, Qt
from PySide6.QtGui import QColor, QIcon, QImage, QPainter, QPixmap

from grandmaster.ui.theme.assets import ASSETS

PAPER = "#F6F4E8"  # 头像垫的纸色：头发是黑的，深色外观下不垫就看不出来
SIZES = (16, 24, 32, 48, 64, 128, 256)
FULL_FROM = 48  # 比这小的只放半身像，全身缩到那么小看不清五官
BUST = QRect(0, 2, 32, 32)  # 32 像素的图标正好一格一个像素，16 像素正好四格并成一个


@lru_cache(maxsize=16)
def figure(size: int, bust: bool) -> QImage:
    """size × size 的小人，背景透明。放大整数倍能占到八成半高时就用整数倍，每一格都清楚；不能时才平滑缩放。"""
    art = QImage(str(ASSETS / "luffy.png"))
    if bust:
        art = art.copy(BUST)
    height = size // art.height() * art.height()
    exact = height >= size * 0.85
    if not exact:
        height = size if bust else round(size * 0.92)
        art = art.scaled(art.size() * 8)  # 先放大整数倍再缩，每一格的大小才一样
    width = round(art.width() * height / art.height())
    scaled = art.scaled(width, height, Qt.IgnoreAspectRatio, Qt.FastTransformation if exact else Qt.SmoothTransformation)

    out = QImage(size, size, QImage.Format_ARGB32_Premultiplied)
    out.fill(Qt.transparent)
    p = QPainter(out)
    p.drawImage((size - width) // 2, size - height if bust else (size - height) // 2, scaled)  # 半身像贴着底边
    p.end()
    return out


def paint_pixel_avatar(p: QPainter, box: QRectF) -> None:
    """在头像方框里画默认像素小人（外框由调用方按主题细线统一画）。"""
    dpr = p.device().devicePixelRatioF() if p.device() else 1.0
    side = min(box.width(), box.height())
    p.fillRect(box, QColor(PAPER))
    p.drawImage(box, figure(max(1, round(side * dpr)), bust=side < FULL_FROM))


def app_icon() -> QIcon:
    icon = QIcon()
    for size in SIZES:
        icon.addPixmap(QPixmap.fromImage(figure(size, bust=size < FULL_FROM)))
    return icon
