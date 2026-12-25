"""云顶对局画面上自己的数字：位置照国服 S19 的对局录像量的，画面是用代码里的标准字形现画的，不含真实截图。"""

import random

import pytest

pytest.importorskip("PIL")

from PIL import Image, ImageChops, ImageDraw, ImageFilter  # noqa: E402

from grandmaster.geometry import Rect  # noqa: E402
from grandmaster.vision.tft import hud as mod  # noqa: E402
from grandmaster.vision.tft.cards import place, scale_of  # noqa: E402
from grandmaster.vision.tft.hud import Hud, HudReader  # noqa: E402

FULL = Rect(0, 0, 1920, 1080)
EDGES, MIDDLE = {"stage": (0.5, 0), "bottom": (0.5, 1), "right": (1, 0)}, dict.fromkeys(("stage", "bottom", "right"), (0.5, 0.5))
JI = [((6, 0), (1, 6), (5, 7), (0, 12), (5, 11)), ((0, 17), (6, 14)), ((8, 1), (16, 1), (14, 7), (18, 7), (9, 17)), ((11, 1), (11, 8), (8, 17)), ((11, 7), (18, 17))]  # 「级」的笔画


class Screen:
    """一块假的屏幕，窗口不在角上。只画自己的四个数字，别人的血量画在下面一格，看有没有误读。

    bold：笔画多粗，数字越小越粗，95 和游戏里差不多。
    """

    def __init__(self, window: Rect, anchors=EDGES, ground=(22, 30, 34), bold=95) -> None:
        self.window, self.anchors, self.k, self.bold = window, anchors, scale_of(window), bold
        self.image = Image.new("RGB", (window.width, window.height), ground)
        self.grabbed: list[Rect] = []

    def spot(self, x, y, w, h, edge) -> tuple[int, int, int, int]:
        r = place(self.window, x, y, w, h, *self.anchors[edge])
        return r.left - self.window.left, r.top - self.window.top, r.right - self.window.left, r.bottom - self.window.top

    def write(self, text: str, x: float, y: float, edge: str, color=(255, 255, 255)) -> None:
        """从 (x, y) 开始写一行数字，坐标是 1920×1080 下的；一个数字占 13.5 宽、18 高。"""
        for i, ch in enumerate(text):
            if ch == "-":
                self.block(x + i * 13.5 + 1, y + 9, 6, 3, edge, color)
                x -= 5
                continue
            shape = Image.frombytes("L", (mod.CELL_W, mod.CELL_H), mod._shapes()[int(ch)])
            shape = shape.resize((mod.CELL_W * 12, mod.CELL_H * 12), Image.BICUBIC).point(lambda v: 255 if v > self.bold else 0)  # 实心的笔画
            self.stamp(shape, x + i * 13.5, y, 13.5, 18, edge, color)

    def stamp(self, shape, x, y, w, h, edge, color) -> None:
        """把一个放大画好的字缩小了印上去，边缘和真的一样有深有浅。"""
        left, top, right, bottom = self.spot(x, y, w, h, edge)
        area = self.image.crop((left, top, right, bottom))
        ink = Image.composite(Image.new("RGB", area.size, color), Image.new("RGB", area.size), shape.resize(area.size, Image.BOX))
        self.image.paste(ImageChops.lighter(area, ink), (left, top))

    def block(self, x, y, w, h, edge, color) -> None:
        left, top, right, bottom = self.spot(x, y, w, h, edge)
        ImageDraw.Draw(self.image).rectangle((left, top, right - 1, bottom - 1), fill=color)

    def show(self, stage="", gold=None, level=None, hp=None) -> "Screen":
        if stage:
            self.write(stage, 769, 10, "stage", (232, 226, 198))
        if gold is not None:
            wide = len(str(gold)) * 13.5
            self.write(str(gold), 963.8 - wide / 2, 890, "bottom")
            self.block(963.8 - wide / 2 - 24, 891, 17, 15, "bottom", (205, 178, 112))  # 金币图标
        if level is not None:
            self.write(str(level), 279, 887, "bottom")
            word = Image.new("L", (200, 190))
            for stroke in JI:
                ImageDraw.Draw(word).line([(10 + dx * 10, 8 + dy * 10) for dx, dy in stroke], fill=255, width=19)
            self.stamp(word, 279 + len(str(level)) * 13.5, 886, 20, 19, "bottom", (250, 250, 250))
        if hp is not None:
            self.write(str(hp), 1808.8 - len(str(hp)) * 6.75, 195, "right")
            self.write("93", 1808.8 - 13.5, 280, "right")  # 下一格是别人的
        return self

    def grab(self, rect: Rect) -> Image.Image:
        self.grabbed.append(rect)
        return self.image.crop((rect.left - self.window.left, rect.top - self.window.top,
                                rect.right - self.window.left, rect.bottom - self.window.top))

    def read(self) -> Hud | None:
        return HudReader(self.grab).look(self.window)


SEEN = [Hud("2-1", 0, 4, 100), Hud("3-5", 9, 5, 98), Hud("4-7", 38, 7, 76), Hud("5-2", 52, 8, 46), Hud("6-3", 105, 10, 9), Hud("1-4", 17, 3, 1)]
SIZES = [(1280, 720), (1600, 900), (1920, 1080), (2560, 1440), (3840, 2160), (1366, 768)]


@pytest.mark.parametrize("size", SIZES)
def test_reads_my_numbers_at_any_window_size(size):
    window = Rect(100, 50, *size)
    assert [Screen(window).show(h.stage, h.gold, h.level, h.hp).read() for h in SEEN] == SEEN


@pytest.mark.parametrize("anchors", [EDGES, MIDDLE], ids=["靠边", "居中"])
@pytest.mark.parametrize("size", [(1920, 1200), (2560, 1600), (3440, 1440)])
def test_other_shapes_of_window(size, anchors):
    """不是 16:9 的窗口没见过真机画面，界面靠边还是居中都要读得到。"""
    window = Rect(0, 0, *size)
    assert [Screen(window, anchors).show(h.stage, h.gold, h.level, h.hp).read() for h in SEEN] == SEEN


def test_every_number_is_told_apart():
    reader = [Screen(FULL).show("3-2", n, None, n).read() for n in range(121)]
    assert [(h.gold, h.hp) for h in reader] == [(n, n) for n in range(121)]


@pytest.mark.parametrize(("bold", "blur"), [(75, 0), (95, 0), (120, 0), (75, 0.8), (95, 0.8)], ids=["粗", "正常", "细", "粗而且糊", "糊"])
@pytest.mark.parametrize("size", [(1280, 720), (1920, 1080), (2560, 1440)])
def test_thick_thin_sharp_or_soft(size, bold, blur):
    """量样子用的是压缩过的录像，真机上更清楚，显卡的锐化、缩放也会让笔画粗细不一样。"""
    window = Rect(0, 0, *size)
    for h in SEEN:
        s = Screen(window, bold=bold).show(h.stage, h.gold, h.level, h.hp)
        s.image = s.image.filter(ImageFilter.GaussianBlur(blur * window.height / 1080))
        assert s.read() == h


@pytest.mark.parametrize("size", SIZES)
def test_gold_ring_touching_my_health(size):
    """自己头像的金圈会贴着「100」的最后一个 0，边框的斜线也离得很近。"""
    s = Screen(Rect(0, 0, *size)).show("2-5", 30, 5, 100)
    s.block(1828, 180, 30, 50, "right", (241, 187, 45))
    s.block(1787, 190, 2, 4, "right", (200, 160, 90))
    assert s.read() == Hud("2-5", 30, 5, 100)


def test_dimmed_by_a_popup():
    """选海克斯、开小队规划器时整个画面会暗下来，数字还看得见。"""
    s = Screen(FULL).show("4-2", 64, 8, 71)
    s.image = s.image.point(lambda v: v * 2 // 5)
    assert s.read() == Hud("4-2", 64, 8, 71)


def test_half_hidden_numbers_are_not_guessed():
    """盖住一半时不能把 46 读成 6、把 105 读成 5、把 10 级读成 1 级。"""
    s = Screen(FULL).show("5-3", 105, 10, 46)
    s.block(1790, 190, 18, 30, "right", (12, 14, 18))
    s.block(925, 885, 40, 27, "bottom", (12, 14, 18))
    s.block(293, 884, 12, 24, "bottom", (250, 250, 250))
    assert s.read() == Hud("5-3", None, None, None)


def test_carousel_hides_gold_and_level():
    s = Screen(FULL).show("3-4", None, None, 90)
    s.block(270, 870, 760, 60, "bottom", (170, 120, 80))
    assert s.read() == Hud("3-4", None, None, 90)


def test_stray_dots_do_no_harm():
    """同一列里上下各有一个亮点，中间是黑的。"""
    s = Screen(FULL).show("3-2", 24, 6, 88)
    for y in (886, 910):
        s.block(1000 - 16, y, 2, 2, "bottom", (255, 255, 255))
    for y in (193, 213):
        s.block(1789, y, 2, 2, "right", (255, 255, 255))
    assert s.read() == Hud("3-2", 24, 6, 88)
    alone = Image.new("RGB", (70, 27))
    for y in (0, 25):
        alone.paste((255, 255, 255), (30, y, 32, y + 2))
    assert [m.char for m in mod.read_marks(alone, 2 / 3)] == ["?"]


def test_other_screens_show_nothing():
    dice = random.Random(7)
    noise = Image.frombytes("RGB", (192, 108), bytes(dice.randrange(256) for _ in range(192 * 108 * 3))).resize((1920, 1080), Image.BICUBIC)
    for image in (Image.new("RGB", (1920, 1080), c) for c in ((0, 0, 0), (60, 90, 80), (255, 255, 255))):
        s = Screen(FULL)
        s.image = image
        assert s.read() is None and len(s.grabbed) == 1  # 没看到回合就不再截别的地方
    for field in (mod.STAGE, mod.GOLD, mod.LEVEL, mod.HP):
        for x in range(0, 1840, 80):
            assert field.read(noise.crop((x, 500, x + field.box[2], 500 + field.box[3])), 2 / 3) == ""


@pytest.mark.parametrize("size", [(1920, 1080), (1920, 1200), (3440, 1440)])
def test_only_looks_at_my_own_health(size):
    """不读对手的血量：右边只看最上面自己那一格。"""
    window = Rect(0, 0, *size)
    s = Screen(window).show("3-2", 20, 6, 88)
    s.read()
    others = place(window, 1660, 250, 260, 600, 1, 0)
    assert s.grabbed and not any(r.right > others.left and r.bottom > others.top and r.top < others.bottom for r in s.grabbed)
