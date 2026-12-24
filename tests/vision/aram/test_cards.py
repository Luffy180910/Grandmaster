"""找卡框：有没有选海克斯的界面、几张、每张看不看得到。"""

import pytest

from grandmaster.geometry import Box, Rect
from grandmaster.vision.aram.cards import find_standard, layout_from_names, search, standard_layouts, widest_strip
from tests.vision.screens import WINDOW, Screen


def look(screen):
    region = widest_strip(screen.window)
    return find_standard(screen.grab(region), region, screen.window)


@pytest.mark.parametrize("window", [Rect(0, 0, 1920, 1080), Rect(100, 50, 2560, 1440), Rect(0, 0, 1366, 768), Rect(0, 0, 3840, 2160)])
@pytest.mark.parametrize("n", [3, 4])
def test_finds_standard_layouts_at_any_resolution(window, n):
    layout, seen = look(Screen(["大力"] * n, window))
    assert layout.count == n and seen == [True] * n


@pytest.mark.parametrize("frame", ["silver", "gold", "prismatic"])
def test_any_rarity_frame_works(frame):
    assert look(Screen(["大力", "捐赠", "逃跑计划"], frame=frame))[1] == [True] * 3


def test_flipping_or_covered_cards_are_reported_as_hidden():
    assert look(Screen(["大师铸就", None, "重量级打击手"]))[1] == [True, False, True]
    screen = Screen(["大师铸就", "捐赠", "重量级打击手"])
    screen.cover = Rect(700, 100, 1220, 900)  # 按 Tab 打开的计分板
    assert look(screen) is None  # 只剩一张，不能单凭它断定有选卡界面


def test_no_cards_no_layout():
    assert look(Screen([])) is None
    screen = Screen([])
    screen.cover = Rect(300, 200, 900, 500)  # 商店
    region = WINDOW.sub((0.08, 0.12, 0.92, 0.72))
    assert look(screen) is None and search(screen.grab(region), region, WINDOW) is None


@pytest.mark.parametrize("n,scale,shift", [(3, 0.85, 40), (4, 0.8, 60), (3, 1.0, -50)])
def test_search_finds_scaled_or_moved_cards(n, scale, shift):
    screen = Screen(["大力"] * n, scale=scale, shift_y=shift)
    region = WINDOW.sub((0.08, 0.12, 0.92, 0.72))
    layout = search(screen.grab(region), region, WINDOW)
    assert layout.count == n and layout.scale == pytest.approx(scale, abs=0.01)
    assert layout.name_y == pytest.approx(192 + shift + 253 * scale, abs=5)
    region = layout.strip(WINDOW)
    from grandmaster.vision.aram.cards import check

    assert check(screen.grab(region), region, WINDOW, layout) == [True] * n


def test_layout_from_names_needs_a_symmetric_row():
    name = lambda cx, y=435: Box(cx - 40, y, 80, 20)  # noqa: E731
    layout = layout_from_names([name(592), name(1328)], WINDOW)  # 中间的短名字没读到
    assert layout.count == 3 and not layout.framed and layout.centers() == [592, 960, 1328]
    assert layout_from_names([name(408), name(776)], WINDOW).count == 4
    assert layout_from_names([name(592)], WINDOW) is None
    assert layout_from_names([name(300), name(420)], WINDOW) is None  # 聊天框里挨着的两个
    assert layout_from_names([name(592), name(960, 640)], WINDOW) is None  # 不在一行


def test_name_and_card_rects_match_real_screenshots():
    """1080p 真实截图量出来的位置：卡名在 y 433～457，三张卡的边框从 432 到 1488。"""
    layout = standard_layouts(WINDOW)[0]
    for i, cx in enumerate((592, 960, 1328)):
        r = layout.name(WINDOW, i)
        assert r.left < cx - 65 and r.right > cx + 65 and r.top <= 433 and r.bottom >= 457
    assert layout.card(WINDOW, 0).x == 432 and layout.card(WINDOW, 2).right == 1488
    assert layout.card(WINDOW, 1).y == 192 and layout.card(WINDOW, 1).bottom == 719
