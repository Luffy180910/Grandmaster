"""云顶对局画面上自己的数字：现在第几回合、有多少金币、几级、剩多少血。

这几个数字的字体是固定的，所以不用文字识别，直接和十个数字的样子比：7 和 1、3 和 5 也分得开，而且不占处理器。
位置和样子照国服 S19 的对局录像量的。只看自己的：血量只读右上角自己那一格，下面别人的不看。
"""

from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import dataclass
from functools import cache
from math import sqrt
from operator import mul

from grandmaster.geometry import Rect
from grandmaster.vision.capture import grab
from grandmaster.vision.tft.cards import place, scale_of

SMALL = 720  # 先缩放成窗口高 720 时那么大再认：量样子用的录像就是这么大，数字高 11 像素
FAINT = 60  # 最亮和最暗差不到这么多，说明没有字
STROKE = 128  # 多亮才算笔画，最亮的是 255
CELL_W, CELL_H = 9, 12
FAR, CLEAR = 0.1, 0.04  # 和最像的数字差多少以内才认、第二像的至少要再差多少

RAMP = " .:-=+*#%@"  # 越往后越亮
SHAPES = (  # 0 到 9 的样子
    "   :=:   |    ::   |  .:-:   | ::::::: |    -=:  | .----=: |   .-==. |         |   :=-   |         ",
    " .=#%#=. |   -*=   | :*%%#+. |.+#####- |   -#%=  | :*###%= |  .=#*-. | .:::::. | .*%%%#: | .:++=:  ",
    " -#+-*%= |  -#%+   |.*#--*%= |.++=+%+. |  .*%%+  | :#+---. |  =#+.   |-*#####+.| +%-.=%+.| =%#*%#: ",
    ".**. -%*.| :**%+   |:#+  -%+.|   .+*.  |  -#=#+  | -#-     | :#*::.  |-+===*%= | *#. .%+.|.#*. =%+ ",
    ".#+  :*#:| .:-#+   |.#*. -%= |   -*:   | .*+:#+  | -#+:.   | =#**#*: |..  .+#: | +%= =#- |-%=  .##:",
    ":#+  .*#-|   :#+   | -- .+#: |  :##=:  | =#::#=  | -###*=. |.*%+=+%*.|    :#+  | .*%%%+. |:%+  :##:",
    ":%+  .+#-|   :#+   |    =%=  |  .-+#*: |.*+ :#+  | .::=#%= |.*#:  +%:|    +#:  | :#*=#%= |.##=:+%*.",
    ".#*. .*#:|   :#+   |   -#+.  |    .=%= |=%#*#%%+ |     :#*.|.*#:  =%:|   :#*.  |.#*. .#%:| -#%#*%= ",
    ".*#: :#*.|   :%+   |  :#+.   |.=:  -%= |-+++*%#- | --  :#*.| +%-..*#:|   =%-   |:%*.  *%:|  .-:+#: ",
    " =%*=*#- |   -%*.  | :#%+=++:|:#*--*#: |    -%+  |.*#=-+%= | :##+*#- |  .*#:   |.#%+-+%*.|   .=%+  ",
    " .=#%*-. |   =%#:  |.*%##%%*:|.=*##*-  |    -%+. |.-*##*=. |  :+**-  |  -%*.   | :+%%#=. |  :+%+.  ",
    "  .::.   |   :--.  | ....... | .:::.   |    .:.  |  .:::.  |         |  +%+    |  ....   | .=*=.   ",
)


@dataclass(frozen=True)
class Hud:
    """看到的一次。数字没看清的是 None。"""

    stage: str
    gold: int | None
    level: int | None
    hp: int | None


@dataclass(frozen=True)
class Mark:
    """切出来的一块：char 是「0」到「9」或「-」，别的都是「?」。左右是缩放以后的位置。"""

    char: str
    left: int
    right: int


@cache
def _shapes() -> tuple[bytes, ...]:
    rows = [row.split("|") for row in SHAPES]
    return tuple(bytes(RAMP.index(c) * 28 for row in rows for c in row[digit]) for digit in range(10))


def read_marks(image, scale: float) -> list[Mark]:
    """把一小块画面按空隙切开，一块一块认，从左到右。scale：放大多少才和窗口高 720 时一样大。"""
    low = whiteness(image, scale)
    return [Mark(_name(low, left, right), left, right) for left, right in _runs(low)] if low else []


def whiteness(image, scale: float):
    """有多白，底色算 0、最亮的算 255：弹窗把整个画面压暗时也一样。几乎没有明暗的返回 None。

    取三个颜色通道里最小的一个：白字三个都亮；金币图标、头像的金圈蓝色低，会变暗。
    """
    from PIL import Image, ImageChops

    r, g, b = image.convert("RGB").split()
    low = ImageChops.darker(ImageChops.darker(r, g), b)
    low = low.resize((max(1, round(low.width * scale)), max(1, round(low.height * scale))), Image.BICUBIC)
    dark, peak = low.getextrema()
    floor = dark + (peak - dark) // 8  # 底色不是一个颜色，比最暗的亮一点的也算底色
    return low.point(lambda v: max(0, v - floor) * 255 // (peak - floor)) if peak - dark >= FAINT else None


def _runs(low) -> list[tuple[int, int]]:
    """有笔画的列连成的一段一段。比一个数字还宽的，从笔画最少的一列再切开：横线和 4 会挨在一起。"""
    data, w = low.tobytes(), low.width
    columns = [data[x::w] for x in range(w)] + [b"\0"]
    runs, start = [], None
    for x, column in enumerate(columns):
        if max(column) > STROKE:
            start = x if start is None else start
        elif start is not None:
            while x - start > CELL_W:
                gap = min(range(start + 3, min(start + CELL_W + 1, x - 2)), key=lambda c: sum(columns[c]))
                runs.append((start, gap))
                start = gap + 1
            runs.append((start, x))
            start = None
    return runs


def _name(low, left: int, right: int) -> str:
    """这一段是哪个数字。大小不对，或者跟哪个都不太像，就是「?」。"""
    side = 1 if right - left > 4 else 0  # 量高的时候两边让一列：头像的金圈会贴着最后一个数字
    _, top, _, bottom = low.crop((left + side, 0, right - side, low.height)).point(lambda v: 255 if v > STROKE else 0).getbbox()
    if bottom - top <= 4 and right - left <= 6:
        return "-"
    if not 9 <= bottom - top <= CELL_H:
        return "?"
    mine = cell(low, left, top, right, bottom)
    (best, digit), (second, _) = sorted((_apart(mine, shape), i) for i, shape in enumerate(_shapes()))[:2]
    return str(digit) if best <= FAR and second - best >= CLEAR else "?"


def cell(low, left: int, top: int, right: int, bottom: int) -> bytes:
    """一个字摆进格子里的样子：重心在正中，差半个像素也对得上；最亮的算 255，不管旁边的东西多亮。"""
    from PIL import Image

    part = low.crop((left - 1, top - 1, right + 1, bottom + 1))  # 笔画边上淡的一圈也要
    peak = part.getextrema()[1]
    part = part.point(lambda v: v * 255 // peak)
    out = Image.new("L", (CELL_W, CELL_H))
    out.paste(part, ((CELL_W - part.width) // 2, (CELL_H - part.height) // 2))
    data = out.tobytes()
    total = sum(data)
    dx = sum(i % CELL_W * v for i, v in enumerate(data)) / total - (CELL_W - 1) / 2
    dy = sum(i // CELL_W * v for i, v in enumerate(data)) / total - (CELL_H - 1) / 2
    return out.transform(out.size, Image.AFFINE, (1, 0, dx, 0, 1, dy), Image.BILINEAR).tobytes()


def _apart(a: bytes, b: bytes) -> float:
    """两个样子差多少，0 是一样。用余弦距离：笔画粗一点细一点、清楚一点糊一点，都差得不多。"""
    return 1 - sum(map(mul, a, b)) / sqrt(sum(map(mul, a, a)) * sum(map(mul, b, b)))


@dataclass(frozen=True)
class Field:
    """画面上的一个数字：在哪里，切开以后应该是什么样。"""

    box: tuple[int, int, int, int]  # 1920×1080 下的左、上、宽、高，数字四周只留一点空
    pattern: str  # 括号里的是要的数字，「?」和「-」是图标、汉字切出来的
    edges: tuple[tuple[float, float], ...]  # 窗口不是 16:9 时可能靠着哪边，见 tft.place
    # 以下是缩放以后的像素。对不上说明有一部分被别的东西盖住了，或者有数字没认出来
    middle: float = 0  # 数字的正中离左边多远：几位数都一样
    word: int = 0  # 数字后面的汉字有多宽

    def read(self, image, scale: float) -> str:
        """没看清时是空字符串。"""
        marks = read_marks(image, scale)
        found = re.fullmatch(self.pattern, "".join(m.char for m in marks))
        if not found:
            return ""
        first, last = marks[found.start(1)], marks[found.end(1) - 1]
        if self.middle and abs((first.left + last.right) / 2 - self.middle) > SLACK:
            return ""
        if self.word and abs(marks[-1].right - marks[found.end(1)].left - self.word) > SLACK:
            return ""
        return found[1]


SLACK = 2
# 不是 16:9 的窗口还没见过真机画面，靠边和居中都试一下，哪个读得出来就是哪个
STAGE = Field((764, 6, 44, 26), r"([1-9]-[1-9])", ((0.5, 0), (0.5, 0.5)))  # 顶上「3-2」，左边的小人不算
GOLD = Field((918, 885, 70, 27), r"[-?]*(\d{1,3})[-?]*", ((0.5, 1), (0.5, 0.5)), middle=30.5)  # 底下正中，前面是金币图标
LEVEL = Field((275, 882, 57, 27), r"(\d{1,2})[-?]+", ((0.5, 1), (0.5, 0.5)), word=13)  # 左下角「7级」
HP = Field((1787, 192, 42, 24), r"[-?]*(\d{1,3})[-?]*", ((1, 0), (1, 0.5), (0.5, 0.5), (0.5, 0)), middle=14.5)  # 右上角自己头像旁边
# 自己掉出第 1 名后，大号白字血量随排名下移（8 行步长 80.2 px），仅在右侧头像带金圈（本人行）时读取，防误读对手
HP_ROW_FIELDS: tuple[tuple[Field, tuple[int, int, int, int]], ...] = tuple(
    (
        Field((1774, round(190 + row * 80.2), 60, 28), r"[-?]*(\d{1,3})[-?]*", ((1, 0), (1, 0.5), (0.5, 0.5), (0.5, 0))),
        (1830, round(172 + row * 80.2), 82, 66),
    )
    for row in range(1, 8)
)


def _has_gold_ring(image) -> bool:
    """本人头像外圈在右侧榜单上有醒目的亮金色边框，用于区分自己与下方对手行。"""
    rgb = image.convert("RGB")
    px = rgb.load()
    step = max(1, min(rgb.width, rgb.height) // 24)
    gold = 0
    for y in range(0, rgb.height, step):
        for x in range(0, rgb.width, step):
            r, g, b = px[x, y]
            if r > 175 and g > 135 and b < 105 and r - b > 70:
                gold += 1
                if gold >= 12:
                    return True
    return False


class HudReader:
    """只在识别线程里用。"""

    def __init__(self, grabber: Callable[[Rect], object] = grab) -> None:
        self.grabber = grabber

    def look(self, window: Rect) -> Hud | None:
        """不在对局画面里时返回 None。"""
        stage = self._read(window, STAGE)
        if not stage:
            return None
        gold_txt, level_txt = self._read(window, GOLD), self._read(window, LEVEL)
        hp = self._read_hp(window)
        return Hud(stage, int(gold_txt) if gold_txt else None, int(level_txt) if level_txt else None, hp)

    def _read_hp(self, window: Rect) -> int | None:
        txt = self._read(window, HP)
        if txt:
            return int(txt)
        for field, ring_box in HP_ROW_FIELDS:
            ring_rect = place(window, *ring_box, 1, 0)
            if not _has_gold_ring(self.grabber(ring_rect)):
                continue
            txt = self._read(window, field)
            if txt:
                val = int(txt)
                if 0 <= val <= 130:
                    return val
        return None

    def _read(self, window: Rect, field: Field) -> str:
        scale = SMALL / 1080 / scale_of(window)
        spots = dict.fromkeys(place(window, *field.box, across, down) for across, down in field.edges)
        return next((text for spot in spots if (text := field.read(self.grabber(spot), scale))), "")
