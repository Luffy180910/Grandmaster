"""用户头像：方形，一条细边。"""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QPainter, QPixmap

from grandmaster.ui.theme.assets import ASSETS
from grandmaster.ui.theme.shapes import frame, paint_picture
from grandmaster.ui.theme.theme import Theme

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


def paint_avatar(p: QPainter, theme: Theme, box: QRectF, nickname: str, image_path: str = "") -> None:
    """有图片就从中间裁一个方块，没有就写昵称的第一个字。"""
    image = QPixmap(image_path) if image_path else QPixmap()
    if not image.isNull():
        paint_picture(p, box, image)
    else:
        p.fillRect(box, theme.color("panel"))
        p.setFont(theme.font("wordmark", round(box.height() * 0.46)))
        p.setPen(theme.color("ink"))
        p.drawText(box, Qt.AlignCenter, (nickname.strip() or "?")[0].upper())
    frame(p, box, theme.color("line"))
