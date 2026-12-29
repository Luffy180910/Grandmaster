"""选海克斯的界面在哪、有几张卡：只看卡框的亮暗，不读字，一次几毫秒。

卡片的大小和位置是固定的（随窗口高度缩放，整排居中），卡框是亮的，卡面几乎全黑。所以：

- 平时只截卡名所在的那一条，看标准位置上有没有成对的卡框（:func:`check`），没有就不用识别；
- 标准位置上没有时，再在大一点的区域里找等宽、等距、左右对称的卡框（:func:`search`），
  应付别的窗口比例和界面缩放。

聊天框、商店说明、技能说明里也会出现海克斯的名字，但那里没有卡框，不会被当成三选一。
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Iterable
from dataclasses import dataclass

from grandmaster.geometry import Box, Rect

# 1080p 窗口下量出来的尺寸（像素）
REF_H = 1080
CARD_W, CARD_H = 320, 527
CARD_TOP = 192
FRAME_W = 21  # 卡框的宽度
PITCH = 368  # 相邻两张卡的中心距
NAME_Y = 445  # 卡名的中线
NAME_W, NAME_H = 260, 32  # 卡名那一格
STRIP_H = 36  # 截图只截这么高的一条
MAX_CARDS = 4


@dataclass(frozen=True)
class Layout:
    """一排卡片的位置，单位是屏幕像素，相对窗口左上角。"""

    count: int
    center_x: float
    name_y: float
    scale: float  # 相对 1080p 的倍数
    framed: bool = True  # False：不是看到卡框，而是从读到的名字推出来的

    def centers(self) -> list[float]:
        return [self.center_x + (i - (self.count - 1) / 2) * PITCH * self.scale for i in range(self.count)]

    def strip(self, window: Rect) -> Rect:
        """所有卡名所在的一条，两边留到卡框外面一点。"""
        s = self.scale
        half = ((self.count - 1) / 2 * PITCH + CARD_W / 2 + 8) * s
        return _clip(window, self.center_x - half, self.name_y - STRIP_H / 2 * s, 2 * half, STRIP_H * s)

    def name(self, window: Rect, i: int) -> Rect:
        s = self.scale
        return _clip(window, self.centers()[i] - NAME_W / 2 * s, self.name_y - NAME_H / 2 * s, NAME_W * s, NAME_H * s)

    def card(self, window: Rect, i: int) -> Box:
        """整张卡，用来决定提示画在哪。"""
        s = self.scale
        return Box(window.left + self.centers()[i] - CARD_W / 2 * s, window.top + self.name_y - (NAME_Y - CARD_TOP) * s,
                   CARD_W * s, CARD_H * s)


def _clip(window: Rect, x: float, y: float, w: float, h: float) -> Rect:
    left, top = max(0, round(x)), max(0, round(y))
    right, bottom = min(window.width, round(x + w)), min(window.height, round(y + h))
    return Rect(window.left + left, window.top + top, max(1, right - left), max(1, bottom - top))


def standard_layouts(window: Rect) -> list[Layout]:
    """三张和四张的标准位置。"""
    s = window.height / REF_H
    return [Layout(n, window.width / 2, NAME_Y * s, s) for n in (3, MAX_CARDS)]


def widest_strip(window: Rect) -> Rect:
    """能盖住三张和四张两种排法的一条。"""
    return standard_layouts(window)[-1].strip(window)


def _columns(gray, rows: int) -> list[bytes]:
    """把图横着压成 rows 行，每行是各列的平均亮度。"""
    from PIL import Image

    data = gray.resize((gray.width, rows), Image.BOX).tobytes()
    return [data[i * gray.width:(i + 1) * gray.width] for i in range(rows)]


def _mean(row: bytes, a: float, b: float) -> float:
    part = row[max(0, round(a)):max(0, round(b))]
    return sum(part) / len(part) if part else 0.0


# ---------------------------------------------------------------------- 标准位置
def check(image, region: Rect, window: Rect, layout: Layout) -> list[bool]:
    """每张卡现在看不看得到（被计分板、商店挡住，或者正在播放重随动画时看不到）。"""
    rows = _columns(image.convert("L"), 4)
    s = layout.scale
    out = []
    for cx in layout.centers():
        x0 = window.left + cx - CARD_W / 2 * s - region.left
        x1 = x0 + CARD_W * s
        frame = [_mean(r, a, a + (FRAME_W - 8) * s) for r in rows for a in (x0 + 4 * s, x1 - (FRAME_W - 4) * s)]
        inner = [_mean(r, a, a + 16 * s) for r in rows for a in (x0 + (FRAME_W + 5) * s, x1 - (FRAME_W + 21) * s)]
        out.append(x0 > -4 * s and x1 < region.width + 4 * s
                   and min(frame) >= 60 and max(inner) <= 125 and min(frame) - max(inner) >= 40)
    return out


def find_standard(image, region: Rect, window: Rect) -> tuple[Layout, list[bool]] | None:
    """标准位置上至少有两张卡时返回排法和每张卡看不看得到。"""
    best = None
    for layout in standard_layouts(window):
        seen = check(image, region, window, layout)
        if sum(seen) >= 2 and (best is None or sum(seen) > sum(best[1])):
            best = (layout, seen)
    return best


# ---------------------------------------------------------------------- 任意位置
def _pairs(row: bytes, s: float) -> list[tuple[int, int]]:
    """一行里成对的卡框：亮、暗（中间可能有字）、亮，宽度像一张卡。"""
    runs, i, n = [], 0, len(row)
    while i < n:
        if row[i] >= 95:
            j = i
            while j < n and row[j] >= 95:
                j += 1
            if FRAME_W * 0.5 * s <= j - i <= FRAME_W * 1.7 * s:
                runs.append((i, j))
            i = j
        else:
            i += 1
    out = []
    for k, (l0, l1) in enumerate(runs):
        for r0, r1 in runs[k + 1:]:
            if r1 - l0 > CARD_W * 1.2 * s:
                break
            side = round(20 * s)
            inner = max(row[l1 + 3:l1 + side] + row[r0 - side:r0 - 3], default=255)
            frame = min(_mean(row, l0, l1), _mean(row, r0, r1))
            if r1 - l0 >= CARD_W * 0.65 * s and inner <= 125 and frame - inner >= 40:
                out.append((l0, r1))
                break
    # 一张卡的右框和下一张的右框也会配成对，互相重叠时留窄的
    kept: list[tuple[int, int]] = []
    for a, b in sorted(out, key=lambda ab: ab[1] - ab[0]):
        if all(b <= c or a >= d for c, d in kept):
            kept.append((a, b))
    return sorted(kept)


def search(image, region: Rect, window: Rect) -> Layout | None:
    """在一大块截图里找一排等宽、等距、左右对称的卡框。"""
    gray = image.convert("L")
    s0 = window.height / REF_H
    step = max(8, round(24 * s0))
    hits: Counter = Counter()
    where: dict[tuple, int] = {}
    for y in range(0, gray.height - step, step):
        pairs = _pairs(_columns(gray.crop((0, y, gray.width, y + max(4, step // 3))), 1)[0], s0)
        if len(pairs) >= 2:
            key = tuple(pairs)
            hits[key] += 1
            where.setdefault(key, y)
    for pairs, n in hits.most_common(3):
        if n < 2:
            break
        layout = _layout_from_pairs(pairs, region, window)
        if layout is None:
            continue
        # 顺着卡框上下找到头，就知道卡片多高、名字在哪；取最高的一张，免得被挡住一截
        spans = [_vertical_span(gray, a, b - a, where[pairs]) for a, b in pairs]
        top, bottom = max(spans, key=lambda tb: tb[1] - tb[0])
        w = CARD_W * layout.scale
        if not 1.35 <= (bottom - top) / w <= 1.9:
            continue
        name_y = region.top - window.top + top + (NAME_Y - CARD_TOP) * layout.scale
        return Layout(layout.count, layout.center_x, name_y, layout.scale)
    return None


def _vertical_span(gray, left: int, width: int, y: int) -> tuple[int, int]:
    """卡片左边框从哪到哪。"""
    from PIL import Image

    box = (left + round(width * 0.02), 0, left + round(width * 0.045) + 1, gray.height)
    line = gray.crop(box).resize((1, gray.height), Image.BOX).tobytes()
    top = bottom = y
    while top > 0 and line[top - 1] >= 65:
        top -= 1
    while bottom < gray.height - 1 and line[bottom + 1] >= 65:
        bottom += 1
    return top, bottom


def _layout_from_pairs(pairs: Iterable[tuple[int, int]], region: Rect, window: Rect) -> Layout | None:
    pairs = sorted(pairs)
    widths = [b - a for a, b in pairs]
    w = sorted(widths)[len(widths) // 2]
    if max(widths) - min(widths) > w * 0.06:
        return None
    s = w / CARD_W
    return _symmetric([region.left - window.left + (a + b) / 2 for a, b in pairs], s, window, True)


def _symmetric(centers: list[float], s: float, window: Rect, framed: bool, name_y: float = 0.0) -> Layout | None:
    """几张卡的中心应该以窗口中线为准等距排开。返回能放下它们的最少张数。"""
    offsets = [(c - window.width / 2) / (PITCH * s) for c in centers]
    for count in (3, MAX_CARDS):  # 三张时偏移是整数，四张时是半个
        slots = [i - (count - 1) / 2 for i in range(count)]
        if all(min(abs(o - k) for k in slots) <= 0.06 for o in offsets) and len({round(o * 2) for o in offsets}) == len(offsets):
            return Layout(count, window.width / 2, name_y, s, framed)
    return None


def layout_from_names(boxes: list[Box], window: Rect) -> Layout | None:
    """卡框认不出来时（没见过的卡框样式）：从读到的两三个卡名推出整排的位置。"""
    if len(boxes) < 2:
        return None
    s = window.height / REF_H
    ys = [b.cy for b in boxes]
    if max(ys) - min(ys) > 10 * s or any(abs(b.h - 20 * s) > 9 * s for b in boxes):
        return None
    return _symmetric([b.cx - window.left for b in boxes], s, window, False, sum(ys) / len(ys) - window.top)
