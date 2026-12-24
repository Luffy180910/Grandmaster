"""云顶选海克斯的界面：找三张卡、读名字和回合。画面是照真机截图的尺寸现画的。"""

import pytest

pytest.importorskip("PIL")

from PIL import Image, ImageDraw  # noqa: E402

from grandmaster.geometry import Box, Rect  # noqa: E402
from grandmaster.vision.matcher import AugmentMatcher, OcrLine, tft_family, tft_key, tft_marks  # noqa: E402
from grandmaster.vision.tft import cards as tft  # noqa: E402

NAMES = {0: "部分飞升", 1: "盲盒 I", 2: "盲盒 II", 3: "盲盒 III", 4: "认知税", 5: "认知税+", 6: "D个痛快！", 7: "成吨的属性", 8: "成吨的属性！"}


def screen(window: Rect, names=("部分飞升", "盲盒 I", "认知税"), shade=(45, 50, 70)):
    """卡框是亮的，卡面几乎全黑，名字用小方块代替（真的读字在 tools/ocr_check_tft.py 里测）。"""
    img = Image.new("RGB", (window.width, window.height), shade)
    d = ImageDraw.Draw(img)

    def box(x, y, w, h, color):
        r = tft.place(Rect(0, 0, window.width, window.height), x, y, w, h)
        d.rectangle((r.left, r.top, r.right - 1, r.bottom - 1), fill=color)

    for i, name in enumerate(names):
        if name is None:
            continue
        c = tft._center(i)
        box(c - 150, tft.CARD_TOP, 300, 520, (150, 120, 220))
        box(c - 136, tft.CARD_TOP + 20, 272, 480, (8, 6, 16))
        for k, ch in enumerate(name):
            for b in range(12):
                if ord(ch) >> b & 1:
                    box(c + (k - len(name) / 2) * 22 + (b % 4) * 5, 538 + (b // 4) * 6, 4, 5, (240, 236, 222))
    return img


class Ocr:
    """按顺序念出准备好的字。"""

    name = "假的"

    def __init__(self, *texts):
        self.texts, self.calls = list(texts), 0

    def recognize(self, image):
        self.calls += 1
        text = self.texts.pop(0) if self.texts else ""
        return [OcrLine(text, Box(0, 0, 10, 10))] if text else []


def make(image, *texts, clock=lambda: 0.0):
    ocr = Ocr(*texts)
    matcher = AugmentMatcher(NAMES, key=tft_key, marks=tft_marks, family=tft_family)
    grab = lambda r: image["now"].crop((r.left - 100, r.top - 50, r.right - 100, r.bottom - 50))  # noqa: E731
    return tft.TftScanner(ocr, matcher, grabber=grab, clock=clock), ocr


SIZES = [(1920, 1080), (1600, 900), (2560, 1440), (1920, 1200), (3440, 1440)]


@pytest.mark.parametrize("size", SIZES)
def test_reads_three_cards(size):
    window = Rect(100, 50, *size)  # 窗口不在屏幕角上
    s, ocr = make({"now": screen(window)}, "部分飞升", "盲 盒 l", "认知税", "3-2")
    got = s.look(window)
    assert got.names == (0, 1, 4) and got.stage == "3-2"
    calls = ocr.calls
    assert s.look(window) == got and ocr.calls == calls  # 画面没变就不重读


@pytest.mark.parametrize("size", SIZES)
def test_ordinary_screens_are_not_read(size):
    window = Rect(100, 50, *size)
    for image in (Image.new("RGB", size, (45, 50, 70)), Image.new("RGB", size, (0, 0, 0)), Image.new("RGB", size, (250, 250, 250)),
                  screen(window, (None, "盲盒 I", None))):
        s, ocr = make({"now": image})
        assert s.look(window) is None and ocr.calls == 0


def test_only_the_changed_card_is_read_again():
    window, image = Rect(100, 50, 1920, 1080), {}
    image["now"] = screen(window)
    s, ocr = make(image, "部分飞升", "盲盒 I", "认知税", "2-1", "D个痛快！")
    s.look(window)
    image["now"] = screen(window, ("部分飞升", "D个痛快！", "认知税"))
    assert s.look(window).names == (0, 6, 4) and ocr.calls == 5


def test_rests_when_nothing_can_be_read():
    """对局里碰巧像三张卡：试几次读不出来就歇一会儿。"""
    now, window = [0.0], Rect(100, 50, 1920, 1080)
    s, ocr = make({"now": screen(window)}, clock=lambda: now[0])
    for _ in range(tft.MAX_TRIES):
        assert s.look(window) is None
    calls = ocr.calls
    assert s.look(window) is None and ocr.calls == calls
    now[0] = 1.5
    s.look(window)
    assert ocr.calls > calls


def test_card_under_the_mouse():
    w = Rect(100, 50, 1920, 1080)
    assert [tft.card_at(w, (100 + x, 600)) for x in (530, 960, 1390)] == [0, 1, 2]
    assert tft.card_at(w, (100 + 745, 600)) is None and tft.card_at(w, (1060, 1000)) is None and tft.card_at(w, None) is None


@pytest.mark.parametrize("text, stage", [("3-2", "3-2"), ("总 3 - 2", "3-2"), ("4一2", "4-2"), ("3-25", ""), ("", ""), ("回合", "")])
def test_parse_stage(text, stage):
    assert tft.parse_stage(text) == stage


def test_names_that_differ_only_by_a_numeral_or_plus():
    m = AugmentMatcher(NAMES, key=tft_key, marks=tft_marks, family=tft_family)
    read = {"盲盒I": 1, "盲盒 l l": 2, "盲 盒 III": 3, "盲盒Ⅲ": 3, "盲盒|": 1, "认知税": 4, "认知税+": 5, "认知税 ＋": 5, "成吨的属性": 7, "成吨的属性!": 8}
    assert {t: m.exact(t) for t in read} == read
    assert m.exact("盲盒 II盲盒 II", repeated=True) == 2 and m.exact("认知税+认知税+", repeated=True) == 5
    assert m.exact("盲盒") is None  # 后面的数字没读到就不认，不猜是哪个
    assert m.combine([("盲盒", False), ("盲盒盲盒", True)]) is None
    assert m.combine([("部分飞开", False), ("部分升", False)])[0] == 0  # 没有同族的，读错一个字还是认得出
