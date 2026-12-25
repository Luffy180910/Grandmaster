"""用户头像：方形，一条细边。默认画自带的像素小人，可切换字母徽记或本地图片。"""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QPainter, QPixmap

from grandmaster.ui.theme.app_icon import paint_pixel_avatar
from grandmaster.ui.theme.assets import ASSETS
from grandmaster.ui.theme.shapes import frame, paint_picture
from grandmaster.ui.theme.theme import Theme

# 放一张 avatar.jpg 到 assets 也会覆盖默认像素小人（仅本地开发用，不入库）
DEFAULT_AVATAR = ASSETS / "avatar.jpg"
MONOGRAM = "monogram"


def resolve_avatar(setting: str) -> str:
    """设置里的头像值 → 实际绘制标识。

    ""：默认（有 assets/avatar.jpg 就用它，否则返回 "" 画像素小人）；
    "monogram"：画昵称首字母徽记；
    其他：用户选的本地图片路径（文件不存在时回退到默认像素小人）。
    """
    if setting == MONOGRAM:
        return MONOGRAM
    if setting and Path(setting).exists():
        return setting
    return str(DEFAULT_AVATAR) if DEFAULT_AVATAR.exists() else ""


def paint_avatar(p: QPainter, theme: Theme, box: QRectF, nickname: str, image_path: str = "") -> None:
    """默认画像素小人；设为 monogram 时写昵称的第一个字；有本地图片时从中间裁成方块。"""
    if image_path == MONOGRAM:
        p.fillRect(box, theme.color("panel"))
        p.setFont(theme.font("wordmark", round(box.height() * 0.46)))
        p.setPen(theme.color("ink"))
        p.drawText(box, Qt.AlignCenter, (nickname.strip() or "?")[0].upper())
    else:
        image = QPixmap(image_path) if image_path else QPixmap()
        if not image.isNull():
            paint_picture(p, box, image)
        else:
            paint_pixel_avatar(p, box)
    frame(p, box, theme.color("line"))
