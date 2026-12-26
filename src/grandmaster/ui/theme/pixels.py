"""像素图形：像素路飞吉祥物与表情、小道具、三星标记、对勾，和背景的点阵。画在格子里，只按整数倍放大。"""

from __future__ import annotations

from functools import lru_cache

from PySide6.QtCore import QPointF, QRect, QRectF, Qt
from PySide6.QtGui import QColor, QImage, QPainter

from grandmaster.ui.theme.assets import ASSETS
from grandmaster.ui.theme.shapes import block
from grandmaster.ui.theme.theme import Theme

# 像素路飞：直接从 assets/luffy.png（32×46，透明底）派生各表情帧，保持与程序图标同一张原图
LUFFY_W, LUFFY_H = 32, 46
LUFFY_FACES = ("normal", "blink", "happy", "wink", "look_left", "look_right", "starry")

_SKIN = QColor("#fac89c")
_INK = QColor("#0a0a0a")
_WHITE = QColor("#ffffff")
_BLUSH = QColor("#f09086")
_STAR_GOLD = QColor("#ffe066")

# 待机小动作附带的像素小道具（1 格 = 1 像素，按整数倍放大）
PROPS: dict[str, tuple[str, ...]] = {
    "sparkle": (
        "..#..",
        "..#..",
        "#####",
        "..#..",
        "..#..",
    ),
    "note": (
        "..###",
        "..#.#",
        "..#..",
        "###..",
        "###..",
        ".#...",
    ),
    "heart": (
        ".#.#.",
        "#####",
        ".###.",
        "..#..",
    ),
}

STAR = ("..#..", "#####", ".###.", ".#.#.")
CHECK = (".....#", "....##", "#..##.", "####..", ".##...")
DOT_PITCH = 9  # 点阵的点落在多大的格子上


def _clear_eye(img: QImage, x0: int) -> None:
    """用肤色抹掉单只眼眶（x0 为左眼 8 或右眼 19），方便重画闭眼或笑眼。"""
    for x in range(x0 + 1, x0 + 4):
        img.setPixelColor(x, 17, _SKIN)
    for y in range(18, 22):
        for x in range(x0, x0 + 5):
            if y == 21 and x in (x0, x0 + 4):
                continue
            img.setPixelColor(x, y, _SKIN)


def _add_blush(img: QImage) -> None:
    for x in (8, 9, 22, 23):
        img.setPixelColor(x, 22, _BLUSH)


@lru_cache(maxsize=len(LUFFY_FACES))
def luffy_sprite(face: str = "normal") -> QImage:
    """返回 32×46 的像素路飞透明底原图，按 face 派生对应表情。"""
    art = QImage(str(ASSETS / "luffy.png")).convertToFormat(QImage.Format_ARGB32_Premultiplied)
    if face == "normal":
        return art
    if face == "blink":
        for x0 in (8, 19):
            _clear_eye(art, x0)
        for x in (9, 10, 11, 12, 19, 20, 21, 22):
            art.setPixelColor(x, 20, _INK)
    elif face == "happy":
        for x0 in (8, 19):
            _clear_eye(art, x0)
        for x in (10, 11, 20, 21):
            art.setPixelColor(x, 19, _INK)
        for x in (9, 12, 19, 22):
            art.setPixelColor(x, 20, _INK)
        _add_blush(art)
    elif face == "wink":
        _clear_eye(art, 19)
        for x in (20, 21):
            art.setPixelColor(x, 19, _INK)
        for x in (19, 22):
            art.setPixelColor(x, 20, _INK)
        _add_blush(art)
    elif face == "look_left":
        for y in (19, 20):
            for x in range(9, 13):
                art.setPixelColor(x, y, _INK if x in (9, 10) else _WHITE)
            for x in range(19, 23):
                art.setPixelColor(x, y, _INK if x in (19, 20) else _WHITE)
    elif face == "look_right":
        for y in (19, 20):
            for x in range(9, 13):
                art.setPixelColor(x, y, _INK if x in (11, 12) else _WHITE)
            for x in range(19, 23):
                art.setPixelColor(x, y, _INK if x in (21, 22) else _WHITE)
    elif face == "starry":
        art.setPixelColor(10, 19, _STAR_GOLD)
        art.setPixelColor(20, 19, _STAR_GOLD)
        _add_blush(art)
    return art


@lru_cache(maxsize=4)
def _silhouette(rgb: int) -> QImage:
    """整个人涂成一种颜色的剪影，垫在下面当描边。各种表情的外形都一样，只要一张。"""
    art = luffy_sprite().copy()
    p = QPainter(art)
    p.setCompositionMode(QPainter.CompositionMode_SourceIn)
    p.fillRect(art.rect(), QColor(rgb))
    p.end()
    return art


def paint_luffy(p: QPainter, x: float, y: float, size: int, face: str = "normal", outline: QColor | None = None) -> None:
    """按整数像素倍放大绘制路飞，关闭平滑插值让每一格都利落。outline：在外面描一格宽的边，深色底上黑头发才看得清。"""
    box = QRect(round(x), round(y), LUFFY_W * size, LUFFY_H * size)
    p.save()
    p.setRenderHint(QPainter.SmoothPixmapTransform, False)
    if outline is not None:
        for dx, dy in ((-size, 0), (size, 0), (0, -size), (0, size)):
            p.drawImage(box.translated(dx, dy), _silhouette(outline.rgb()))
    p.drawImage(box, luffy_sprite(face))
    p.restore()


def paint_pixels(p: QPainter, x: float, y: float, size: int, rows: tuple[str, ...], colors: dict[str, QColor]) -> None:
    """size：一格多少像素。同一行里连着的同色格子一次画完，中间才不会有缝。"""
    for j, row in enumerate(rows):
        i = 0
        while i < len(row):
            n = len(row[i:]) - len(row[i:].lstrip(row[i]))
            if row[i] in colors:
                block(p, x + i * size, y + j * size, n * size, size, colors[row[i]])
            i += n


def paint_prop(p: QPainter, x: float, y: float, size: int, kind: str, color: QColor) -> None:
    """绘制路飞身边的像素小道具（星花、音符、爱心）。"""
    rows = PROPS.get(kind)
    if rows:
        paint_pixels(p, x, y, size, rows, {"#": color})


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
