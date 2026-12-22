"""把一张卡的名字那一小格处理成文字识别容易读的样子。

Windows 自带的识别在整张游戏画面里会直接跳过两三个字的名字；单独截出来、放大、转成黑字白底之后就能读到。
每种处理方式漏掉的名字不一样，所以准备几种，读不出时换下一种。
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

NAME_PX = 20  # 1080p 下卡名的字高


def ink(image, scale: float):
    """白字深底 → 黑字白底。

    取三个颜色通道里最小的一个：重随时的金色特效蓝色很低，会被压暗，白字三个通道都亮，不受影响。
    """
    from PIL import Image, ImageChops, ImageOps

    r, g, b = image.convert("RGB").split()
    low = ImageChops.darker(ImageChops.darker(r, g), b)
    low = low.resize((max(1, round(low.width * scale)), max(1, round(low.height * scale))), Image.LANCZOS)
    return ImageOps.invert(ImageOps.autocontrast(low, cutoff=(0, 1)))


def framed(image, px: int):
    """四周加白边：文字贴着图片边缘时识别容易漏。"""
    from PIL import ImageOps

    return ImageOps.expand(image, px, fill=255)


def twice(image):
    """把字并排放两遍。两个字的名字太短，识别会当成杂点跳过，变成四个字就能读到。"""
    from PIL import Image

    box = image.point(lambda v: 255 if v < 140 else 0).getbbox()
    if box is None:
        return image
    w, gap = box[2] - box[0], max(8, image.height // 4)
    part = image.crop((box[0], 0, box[2], image.height))
    out = Image.new("L", (w * 2 + gap * 3, image.height), 255)
    out.paste(part, (gap, 0))
    out.paste(part, (gap * 2 + w, 0))
    return out


def enlarged(image, scale: float):
    """只放大，保留原来的颜色。"""
    from PIL import Image

    return image.convert("RGB").resize((max(1, round(image.width * scale)), max(1, round(image.height * scale))), Image.LANCZOS)


@dataclass(frozen=True)
class Variant:
    name: str
    make: Callable  # (图, 相对 1080p 的倍数) → 处理后的图
    repeated: bool = False  # 字放了两遍


# 按「单独用时认对的多少」排，前面的先试
VARIANTS = (
    Variant("黑白 3 倍", lambda im, k: framed(ink(im, 3 * k), 40)),
    Variant("两遍 2 倍", lambda im, k: framed(twice(ink(im, 2 * k)), 20), True),
    Variant("原色 2 倍", lambda im, k: enlarged(im, 2 * k)),
    Variant("两遍 3 倍", lambda im, k: framed(twice(ink(im, 3 * k)), 30), True),
    Variant("原色 3 倍", lambda im, k: enlarged(im, 3 * k)),
    Variant("黑白 4 倍", lambda im, k: framed(ink(im, 4 * k), 40)),
    Variant("黑白 2 倍", lambda im, k: framed(ink(im, 2 * k), 30)),
)
