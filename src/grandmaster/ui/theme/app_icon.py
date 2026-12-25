"""程序图标与默认像素小人：暖色纸底、细墨框、32×43 像素小人（小尺寸切半身像保证五官清晰）。

图标不跟着界面深浅或强调色变；改了图标样子后要运行 ``packaging/make_icon.py`` 重新生成 ``packaging/app.ico``
（见 ``docs/dev/release.md``）。
"""

from __future__ import annotations

from functools import lru_cache

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QColor, QIcon, QImage, QPainter, QPixmap

PAPER, INK = "#F6F4E8", "#141413"
SIZES = (16, 24, 32, 48, 64, 128, 256)
BUST_BELOW = 28  # 24px、16px（任务栏小图标、游戏内顶部摘要条）切到半身像，留住头发、笑脸和红背心

_SYM = "ABCDEFGHIJKLMNOP"
_HEX = (
    "#0a0a0a", "#f7c99f", "#cb3135", "#df976f", "#ffffff", "#3e70b4", "#edbe61", "#c08f49",
    "#a31d22", "#d99183", "#2a5087", "#61432c", "#feca2c", "#d0caee", "#ab604a", "#be7f63",
)
SPRITE: tuple[str, ...] = (
    "...........A.....AA.............",
    "..........AAA...AAAA....A.......",
    ".......A..AAAAA.AAAAA..AA.......",
    "......AA.AAAAAAAAAAAAAAAA.A.....",
    "....AAAAAAAAAAAAAAAAAAAAAAAA....",
    "....AAAAAAAAAAAAAAAAAAAAAAAAA...",
    "...AAAAAAAAAAAAAAAAAAAAAAAAAAA..",
    ".AAAAAAAAAAAAAAAAAAAAAAAAAAAAAA.",
    "..AAAAAAAAAAADAAAAAAAAAAAAAAAA..",
    "...AAAAAAAAADDAAAADAAAAAAAAAA...",
    "..AAAAAAAAADBBAAAADAADAAAAAAAA..",
    "..AAAAAADADBBBBAAABBADDAAAAAAAA.",
    ".AAAAAAABAAABBBBAABBAABAAAAAAAAA",
    "AAAAAAAABBBBABBBBABABBBDAAAAA...",
    "...AAAADBAAABBBBBBBBAAABAAAAAA..",
    "..AAAAADAEEEABBBBBBAEEEADAAAAA..",
    "..AABBADAEAAEBBBBBBEAAEADABBAAA.",
    "...ABDABAEAAEBBBBBBEAAEABADBA...",
    "...ABDABBEEEBBBDBBBBEEEBBADBA...",
    "....ABABBBBBBBBBBBBBBBBDBABA....",
    ".....AABBBBBAAAAAAAABOBPBAA.....",
    "......ADBBBBAEEEEEEABBBBDA......",
    ".......ADBBBBAEEEEABBBBDA.......",
    "......AGAABBBBAAAABBBBAAGA......",
    "......AGGHAADBBBBBBBAAHGGA......",
    ".....AGGHHAAAAAAAAAAAAHHGGA.....",
    ".....AGHHACCADDDDDDACCAHHGA.....",
    ".....AGHACCCCABBBBACCCCAHGA.....",
    ".....AGACCACMAJBBJACCACCAGA.....",
    "......ACCCACCABJJBACCACCCA......",
    "......AACIACMAJBBJACCAICAA......",
    ".....ABBAAICCABBBBACCIAABBA.....",
    ".....ABBBAICMABBBBACCIABBBA.....",
    ".....ABBDAICCAAAAAACCIADBBA.....",
    "......AAA.AAAFFFFFFAAA.AAA......",
    "..........AFFFFFKFFFFA..........",
    ".........AKFFFKAAKFFFKA.........",
    ".........AEEENA..ANEEEA.........",
    "..........AAAAA..AAAAA..........",
    "..........ABBA....ABBA..........",
    ".........ALBBA....ABBLA.........",
    "........ABBLDA....ADLBBA........",
    "........AAAAAA....AAAAAA........",
)
BUST_ROWS = 31


@lru_cache(maxsize=2)
def _raw_sprite(bust: bool) -> QImage:
    rows = SPRITE[:BUST_ROWS] if bust else SPRITE
    palette = {ch: QColor(hx).rgba() for ch, hx in zip(_SYM, _HEX)}
    img = QImage(len(rows[0]), len(rows), QImage.Format_ARGB32)
    img.fill(0)
    for y, row in enumerate(rows):
        for x, ch in enumerate(row):
            if ch in palette:
                img.setPixel(x, y, palette[ch])
    return img


@lru_cache(maxsize=16)
def sprite_tile(px_size: int, bust: bool, bordered: bool) -> QImage:
    """生成 px_size × px_size 的方形像素小人图；接近整数倍时按整数格放大，小尺寸先整数放大再平滑缩回。"""
    size = max(1, px_size)
    bw = max(1, size // 64) if bordered else 0
    tile = QImage(size, size, QImage.Format_ARGB32_Premultiplied)
    tile.fill(QColor(PAPER))

    src = _raw_sprite(bust)
    if bust:
        avail_h = max(1, size - bw - max(1, round(size * 0.06)))
    else:
        avail_h = max(1, min(size - 2 * bw, round(size * 0.84)))
    int_scale = avail_h // src.height()
    if int_scale >= 1 and int_scale * src.height() >= avail_h * 0.85:
        tw, th = src.width() * int_scale, src.height() * int_scale
        scaled = src.scaled(tw, th, Qt.IgnoreAspectRatio, Qt.FastTransformation)
    else:
        th = avail_h
        tw = max(1, round(src.width() * (th / src.height())))
        hi = src.scaled(src.width() * 8, src.height() * 8, Qt.IgnoreAspectRatio, Qt.FastTransformation)
        scaled = hi.scaled(tw, th, Qt.IgnoreAspectRatio, Qt.SmoothTransformation)

    ox = (size - scaled.width()) // 2
    oy = (size - bw - scaled.height()) if bust else (size - scaled.height()) // 2
    p = QPainter(tile)
    p.drawImage(ox, oy, scaled)
    if bw:
        ink = QColor(INK)
        p.fillRect(0, 0, size, bw, ink)
        p.fillRect(0, size - bw, size, bw, ink)
        p.fillRect(0, bw, bw, size - 2 * bw, ink)
        p.fillRect(size - bw, bw, bw, size - 2 * bw, ink)
    p.end()
    return tile


def paint_pixel_avatar(p: QPainter, box: QRectF) -> None:
    """在头像方框里画默认像素小人（外框由调用方按主题细线统一画）。"""
    dpr = p.device().devicePixelRatioF() if p.device() else 1.0
    px = max(1, round(min(box.width(), box.height()) * dpr))
    bust = min(box.width(), box.height()) <= BUST_BELOW
    p.drawImage(box, sprite_tile(px, bust=bust, bordered=False))


def app_icon() -> QIcon:
    icon = QIcon()
    for size in SIZES:
        img = sprite_tile(size, bust=size <= BUST_BELOW, bordered=True)
        icon.addPixmap(QPixmap.fromImage(img))
    return icon
