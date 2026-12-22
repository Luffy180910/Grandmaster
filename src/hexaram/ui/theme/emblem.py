"""用户头像和程序图标。"""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QIcon, QImage, QPainter, QPen, QPixmap

from hexaram.ui.theme.assets import ASSETS
from hexaram.ui.theme.palette import ICON_PALETTE
from hexaram.ui.theme.shapes import fill_with_pixmap, hex_path, paint_facets
from hexaram.ui.theme.theme import Theme

# 程序不再自带头像图片（仓库公开后不分发第三方版权图片）；放一张 avatar.jpg 到 assets 也会被当作默认头像
DEFAULT_AVATAR = ASSETS / "avatar.jpg"


def resolve_avatar(setting: str) -> str:
    """设置里的头像值 → 实际图片路径（空字符串表示画字母徽记）。

    ""：默认（有 assets/avatar.jpg 就用它，否则字母徽记）；"monogram"：字母徽记；其他：用户选的本地图片。
    """
    if setting == "monogram":
        return ""
    if setting and setting != "monogram" and Path(setting).exists():
        return setting
    return str(DEFAULT_AVATAR) if DEFAULT_AVATAR.exists() else ""


def avatar_pixmap(theme: Theme, size: int, nickname: str, image_path: str = "", dpr: float = 1.0) -> QPixmap:
    """六边形头像：有图片就裁成六边形，否则画一个带晶面的字母徽记。"""
    px = int(size * dpr)
    pm = QPixmap(px, px)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing)
    p.setRenderHint(QPainter.SmoothPixmapTransform)
    c = QPointF(px / 2, px / 2)
    r = px / 2 - max(2.0, px / 40)
    path = hex_path(c, r)
    accent = theme.color("accent")

    image = QImage(image_path) if image_path else QImage()
    if not image.isNull():
        side = min(image.width(), image.height())
        image = image.copy((image.width() - side) // 2, (image.height() - side) // 2, side, side)
        fill_with_pixmap(p, path, QPixmap.fromImage(image))
    else:
        p.fillPath(path, theme.color("panel"))
        paint_facets(p, c, r, accent, 70)
        letter = (nickname.strip() or "?")[0].upper()
        p.setFont(theme.font("kai", int(r * 0.95)))
        p.setPen(theme.color("chalk"))
        p.drawText(QRectF(c.x() - r, c.y() - r * 1.02, 2 * r, 2 * r), Qt.AlignCenter, letter)
    p.setPen(QPen(accent, max(2.0, px / 36)))
    p.drawPath(path)
    p.end()
    pm.setDevicePixelRatio(dpr)
    return pm


def app_icon(theme: Theme) -> QIcon:
    theme = theme.hud()  # 程序图标不随深浅模式变，也不随界面配色变
    theme.palette = replace(ICON_PALETTE, accent=theme.palette.accent)
    icon = QIcon()
    for size in (16, 24, 32, 48, 64, 128, 256):
        pm = QPixmap(size, size)
        pm.fill(Qt.transparent)
        p = QPainter(pm)
        p.setRenderHint(QPainter.Antialiasing)
        c = QPointF(size / 2, size / 2)
        r = size / 2 - max(1.0, size / 32)
        p.fillPath(hex_path(c, r), theme.color("ink"))
        paint_facets(p, c, r, theme.color("accent"), 200)
        p.setPen(QPen(theme.color("brass"), max(1.5, size / 22)))
        p.drawPath(hex_path(c, r))
        p.end()
        icon.addPixmap(pm)
    return icon
