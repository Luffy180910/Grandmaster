"""云顶对局画面上自己的数字：怎么读一两位的数字。真的读字在 tools/ocr_check_numbers.py 里测。"""

import pytest

pytest.importorskip("PIL")

from PIL import Image, ImageDraw  # noqa: E402

from hexaram.vision import ink  # noqa: E402
from hexaram.vision.tft_hud import WAYS, parse_number, read_number  # noqa: E402
from tests.vision.test_tft import Ocr  # noqa: E402


@pytest.mark.parametrize("text, number", [
    ("52 52 52", 52), ("525252", 52), ("7 7 7", 7), ("100100 100", 100), ("0 0 0", 0),
    # 以下是 Windows 上真的读出来过的：单独的数字常被认成长得像的字母和偏旁，三遍里也会有一遍读错
    ("O O O", 0), ("lll", 1), ("l1 1l 11", 11), ("S0 50 5O", 50), ("10 厶 10 厶 10 厶", 104), ("40 厶 0 厶 0", 40),
    ("52 弓 2 52", 52), ("乁 6 乁 6 乁 6", 16), ("72 12 72", 72), ("108 108 408", 108), ("0@0", 0),
    ("44 44", None), ("112 們 2112", None), ("104 104 1", None), ("、 6 、 6 、 6", None),
    ("52 52 5", None), ("52 62 82", None), ("7 7", None), ("7", None), ("", None), ("了 了 了", None), ("1000 1000 1000", None),
])
def test_two_of_the_three_copies_have_to_be_the_same(text, number):
    assert parse_number(text) == number


def number_cell(size=(74, 36)):
    img = Image.new("RGB", size, (20, 26, 40))
    ImageDraw.Draw(img).rectangle((30, 9, 36, 26), fill=(240, 236, 222))
    return img


@pytest.mark.parametrize("texts, number, calls", [
    (("52 52 52", "52 52 52"), 52, 2),
    (("62 62 62", "52 52 52", "52 52 52"), 52, 3),  # 第一种读错了，后两种一样
    (("", "8 8 8", "8 8 8"), 8, 3),
    (("52 52 52", "62 62 62", "82 82 82"), None, 3),  # 各说各的就不算
    (("52 52 52",), None, 3),  # 只有一种读出来也不算
    ((), None, 3),
])
def test_two_ways_have_to_agree(texts, number, calls):
    ocr = Ocr(*texts)
    assert read_number(number_cell(), 1.0, ocr) == number
    assert ocr.calls == calls


def test_number_is_put_side_by_side_three_times():
    """白底黑字，三个一样的图案，中间隔开。"""
    out = WAYS[0](number_cell(), 1.0)
    row = [out.getpixel((x, out.height // 2)) < 128 for x in range(out.width)]
    assert sum(b and not a for a, b in zip(row, row[1:])) == 3


def test_empty_cell_is_left_alone():
    blank = Image.new("L", (40, 20), 255)
    assert ink.tiled(blank, 3) is blank
