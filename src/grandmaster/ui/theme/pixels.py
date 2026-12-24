"""像素图形：吉祥物墨点、三星标记、对勾，和背景的点阵。画在格子里，只按整数倍放大。"""

from __future__ import annotations

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QPainter

from grandmaster.ui.theme.shapes import block
from grandmaster.ui.theme.theme import Theme

# 墨点，一只专吃 bug 的小貘。20×15 格，颜色固定，不翻转、不描边，一屏只出现一次
MODIAN = (
    ".....sb....sb.......",
    ".....bb....bb.......",
    "....llllllllbb......",
    "...lbbbbbbbbbbb.....",
    "..bbbbbbbbbbbbbccc..",
    "..bbbbbbbbbbbbbcccc.",
    "..bbwebbbbbbbbbccccc",
    "..bbeebbbbbbbbbccccc",
    ".bbbbbbbppbbbbbccccb",
    "bbbbbbbbbbbbbbcccccb",
    "bbbbbbbbbbbbbbccccbb",
    "bb..bbbbbbbbbbssssbb",
    "dd...bbbbbbbbbbbbbbb",
    ".....bbb.dd..bbb.dd.",
    ".....bbb.dd..bbb.dd.",
)
SHUT = (6, "..bbbbbbbbbbbbbccccc")  # 眨眼时换掉这一行
MODIAN_COLORS = {"b": "#4d74a8", "l": "#7198ca", "d": "#35527c", "c": "#f3e8d3", "s": "#d9c8a8", "p": "#e59a86",
                 "e": "#141413", "w": "#fbf7ee"}
MODIAN_W, MODIAN_H = len(MODIAN[0]), len(MODIAN)

STAR = ("..#..", "#####", ".###.", ".#.#.")
CHECK = (".....#", "....##", "#..##.", "####..", ".##...")
DOT_PITCH = 9  # 点阵的点落在多大的格子上


def paint_pixels(p: QPainter, x: float, y: float, size: int, rows: tuple[str, ...], colors: dict[str, QColor]) -> None:
    """size：一格多少像素。同一行里连着的同色格子一次画完，中间才不会有缝。"""
    for j, row in enumerate(rows):
        i = 0
        while i < len(row):
            n = len(row[i:]) - len(row[i:].lstrip(row[i]))
            if row[i] in colors:
                block(p, x + i * size, y + j * size, n * size, size, colors[row[i]])
            i += n


def paint_modian(p: QPainter, x: float, y: float, size: int, shut: bool = False) -> None:
    rows = tuple(SHUT[1] if shut and j == SHUT[0] else row for j, row in enumerate(MODIAN))
    paint_pixels(p, x, y, size, rows, {k: QColor(v) for k, v in MODIAN_COLORS.items()})


def paint_stars(p: QPainter, theme: Theme, center: QPointF, n: int = 3) -> None:
    """几颗星，放在一条实心的小签里，压在图片上也看得清。"""
    step = len(STAR[0]) + 2
    w, h = n * step + 2, len(STAR) + 4
    x, y = round(center.x() - w / 2), round(center.y() - h / 2)
    block(p, x, y, w, h, theme.color("invert"))
    for k in range(n):
        paint_pixels(p, x + 2 + k * step, y + 2, 1, STAR, {"#": theme.color("bg")})


def paint_check(p: QPainter, theme: Theme, corner: QPointF) -> None:
    """右下角的对勾：已经有了的。corner 是图标的右下角。"""
    w, h = len(CHECK[0]) + 4, len(CHECK) + 4
    x, y = round(corner.x() - w), round(corner.y() - h)
    block(p, x, y, w, h, theme.color("invert"))
    paint_pixels(p, x + 2, y + 2, 1, CHECK, {"#": theme.color("bg")})


def _dice(i: int, j: int, seed: int) -> int:
    """格子的位置 → 固定的随机数。只看位置，窗口变大时原来的点才不会乱跳。"""
    n = (i * 374761393 + j * 668265263 + seed) & 0xFFFFFFFF
    n = ((n ^ (n >> 13)) * 1274126177) & 0xFFFFFFFF
    return n ^ (n >> 16)


def paint_dots(p: QPainter, theme: Theme, box: QRectF, seed: int = 7) -> None:
    """背景的点阵，像纸上落的墨粉。大约每一百格有一个点，大小两种。"""
    p.save()
    p.setRenderHint(QPainter.Antialiasing)
    p.setPen(Qt.NoPen)
    p.setBrush(theme.color("space-dot", 115))
    for j in range(int(box.height() // DOT_PITCH)):
        for i in range(int(box.width() // DOT_PITCH)):
            n = _dice(i, j, seed) % 1000
            if n < 12:
                r = 2.0 if n < 4 else 1.1
                p.drawEllipse(QPointF(box.x() + (i + 0.5) * DOT_PITCH, box.y() + (j + 0.5) * DOT_PITCH), r, r)
    p.restore()
