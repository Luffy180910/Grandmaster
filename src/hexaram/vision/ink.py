"""把一张卡的名字那一小格处理成文字识别容易读的样子。

Windows 自带的识别在整张游戏画面里会直接跳过两三个字的名字；单独截出来、放大、转成黑字白底之后就能读到。
每种处理方式漏掉的名字不一样，所以准备几种，读不出时换下一种。
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

STROKE_PX = 9  # 1080p 下比这更窄的才算笔画
SIGNATURE_SIZE = (104, 12)  # 一个字约 8 列
CHAR_COLUMNS = 8


def strokes(image, scale_to_1080: float = 1.0):
    """只留下名字的笔画，去掉背景：返回灰度图，字亮、底黑。

    1. 取三个颜色通道里最小的一个：重随时的金色特效蓝色很低，会被压暗，白字三个通道都亮，不受影响；
    2. 减去「抹掉细线之后的画面」：光晕、特效是大片渐变，会被减掉，只剩笔画。
    """
    from PIL import ImageChops, ImageFilter

    r, g, b = image.convert("RGB").split()
    low = ImageChops.darker(ImageChops.darker(r, g), b)
    size = max(3, round(STROKE_PX / scale_to_1080) | 1)
    background = low.filter(ImageFilter.MinFilter(size)).filter(ImageFilter.MaxFilter(size))
    return ImageChops.subtract(low, background)


def ink(image, scale: float, scale_to_1080: float = 1.0):
    """黑字白底，放大 scale 倍。"""
    from PIL import Image, ImageOps

    s = strokes(image, scale_to_1080)
    s = s.resize((max(1, round(s.width * scale)), max(1, round(s.height * scale))), Image.LANCZOS)
    return ImageOps.invert(ImageOps.autocontrast(s, cutoff=(0, 0.5)))


def framed(image, px: int):
    """四周加白边：文字贴着图片边缘时识别容易漏。"""
    from PIL import ImageOps

    return ImageOps.expand(image, px, fill=255)


def tiled(image, times: int):
    """把字并排放几遍。两个字的名字、一两位的数字太短，识别会当成杂点跳过，放几遍就能读到。"""
    from PIL import Image

    box = image.point(lambda v: 255 if v < 140 else 0).getbbox()
    if box is None:
        return image
    w, gap = box[2] - box[0], max(8, image.height // 4)
    part = image.crop((box[0], 0, box[2], image.height))
    out = Image.new("L", (w * times + gap * (times + 1), image.height), 255)
    for i in range(times):
        out.paste(part, (gap + i * (w + gap), 0))
    return out


def twice(image):
    return tiled(image, 2)


def enlarged(image, scale: float):
    """只放大，保留原来的颜色。"""
    from PIL import Image

    return image.convert("RGB").resize((max(1, round(image.width * scale)), max(1, round(image.height * scale))), Image.LANCZOS)


def signature(image) -> bytes:
    """名字的指纹：只看白字在哪，缩得很小。悬停的光晕不影响它，用来判断这张卡换了没有，不用每次都读字。"""
    from PIL import Image, ImageChops

    r, g, b = image.convert("RGB").split()
    white = ImageChops.darker(ImageChops.darker(r, g), b).point(lambda v: 255 if v > 150 else 0)
    return white.resize(SIGNATURE_SIZE, Image.BOX).tobytes()


def changed(a: bytes, b: bytes) -> bool:
    """两个指纹是不是不同的名字。按一个字的宽度分块比，只差一个字也能看出来。"""
    if a == b:  # 画面没动时完全一样，绝大多数时候走这里
        return False
    if len(a) != len(b):
        return True
    w, _ = SIGNATURE_SIZE
    typical = max(400.0, (sum(a) + sum(b)) / 2 / max(1, sum(1 for x in range(0, w, CHAR_COLUMNS) if _block(a, x) > 200)))
    return max(_block(bytes(abs(p - q) for p, q in zip(a, b, strict=True)), x) for x in range(0, w, CHAR_COLUMNS // 2)) > typical * 0.2


def _block(data: bytes, x: int) -> int:
    w, h = SIGNATURE_SIZE
    return sum(sum(data[y * w + x:y * w + min(w, x + CHAR_COLUMNS)]) for y in range(h))


@dataclass(frozen=True)
class Variant:
    name: str
    make: Callable  # (图, 相对 1080p 的倍数) → 处理后的图
    repeated: bool = False  # 字放了两遍


# 单独用时认对的多少（tools/ocr_check.py，8 种字体、分辨率和特效 × 238 个名字）：两遍 3 倍 98.0%，两遍 2 倍 97.7%，
# 黑白 2 倍 95.9%，黑白 3 倍 95.7%，其余 94% 多。漏掉的各不相同，依次试完合起来判断是 99.7%，平均只用试 1.1 种
VARIANTS = (
    Variant("两遍 3 倍", lambda im, k: framed(twice(ink(im, 3 * k, k)), 30), True),
    Variant("黑白 3 倍", lambda im, k: framed(ink(im, 3 * k, k), 40)),
    Variant("原色 2 倍", lambda im, k: enlarged(im, 2 * k)),
    Variant("两遍 2 倍", lambda im, k: framed(twice(ink(im, 2 * k, k)), 20), True),
    Variant("原色 3 倍", lambda im, k: enlarged(im, 3 * k)),
    Variant("黑白 4 倍", lambda im, k: framed(ink(im, 4 * k, k), 40)),
    Variant("黑白 2 倍", lambda im, k: framed(ink(im, 2 * k, k), 30)),
)
