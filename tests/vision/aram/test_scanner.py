"""识别流程：用现画的选卡界面跑真正的代码。每一条都对应真实对局里出过的问题。"""

import pytest
from PIL import Image

from grandmaster.geometry import Box, Rect
from grandmaster.vision.aram.debug import save_scan_debug
from grandmaster.vision.matcher import AugmentMatcher, split_words
from tests.vision.screens import Screen, make_scanner

NAMES = {1: "水果化", 2: "大力", 3: "逃跑计划", 4: "小蜜蜂！！！", 5: "大师铸就", 6: "捐赠", 7: "重量级打击手", 8: "濒死悟道", 9: "升级：耀光"}


@pytest.fixture
def matcher():
    return AugmentMatcher(NAMES)


def names(result):
    return [s.card.name if s.card else None for s in result.slots]


def test_two_character_names_are_read(matcher):
    """「大力」在整张画面里读不到，中间那张总是缺；单独截出来就能读到。"""
    scanner, ocr = make_scanner(Screen(["水果化", "大力", "逃跑计划"]), matcher)
    result = scanner.scan()
    assert names(result) == ["水果化", "大力", "逃跑计划"] and result.reads == 3
    assert result.slots[1].card.frame.bottom == 719


def test_reads_only_what_changed(matcher):
    screen = Screen(["水果化", "大力", "逃跑计划"])
    scanner, ocr = make_scanner(screen, matcher)
    scanner.scan()
    assert scanner.scan().reads == 0  # 画面没变，不读字
    assert all(r.height <= 40 for r in screen.grabs)  # 只截卡名那一条

    screen.names[0] = None  # 重随动画
    r = scanner.scan()
    assert names(r) == [None, "大力", "逃跑计划"] and not r.slots[0].visible and r.reads == 0
    screen.names[0] = "小蜜蜂！！！"
    r = scanner.scan()
    assert names(r) == ["小蜜蜂！！！", "大力", "逃跑计划"] and r.reads == 1


def test_scoreboard_hides_cards_without_forgetting_them(matcher):
    screen = Screen(["大师铸就", "捐赠", "重量级打击手"])
    scanner, _ = make_scanner(screen, matcher)
    scanner.scan()
    screen.cover = Rect(780, 100, 1140, 900)
    r = scanner.scan()
    assert names(r) == ["大师铸就", None, None]
    screen.cover = None
    r = scanner.scan()
    assert names(r) == ["大师铸就", "捐赠", "重量级打击手"] and r.reads == 0


def test_chat_and_shop_text_is_ignored(matcher):
    """聊天框里的「濒死悟道 已可用」以前会被当成一张卡。"""
    screen = Screen([])
    screen.chat = "濒死悟道"
    scanner, _ = make_scanner(screen, matcher)
    assert scanner.scan(deep=True).slots == ()


def test_four_cards(matcher):
    scanner, _ = make_scanner(Screen(["水果化", "大力", "逃跑计划", "捐赠"]), matcher)
    assert names(scanner.scan()) == ["水果化", "大力", "逃跑计划", "捐赠"]


def test_switching_between_three_and_four(matcher):
    screen = Screen(["水果化", "大力", "逃跑计划"])
    scanner, _ = make_scanner(screen, matcher)
    scanner.scan()
    screen.names = ["捐赠", "大师铸就", "重量级打击手", "大力"]
    assert names(scanner.scan()) == screen.names


def test_other_sizes_are_found_by_searching(matcher):
    screen = Screen(["水果化", "大力", "逃跑计划"], scale=0.85, shift_y=40)
    scanner, _ = make_scanner(screen, matcher)
    assert scanner.scan().slots == ()
    assert names(scanner.scan(deep=True)) == screen.names
    assert names(scanner.scan()) == screen.names  # 记住了位置，之后不用再找
    scanner.reset()
    assert scanner.scan().slots == ()  # 新的一局忘掉上一局的非标准位置和记忆


def test_row_moved_up_or_down_is_relocated(matcher):
    """左右位置没变、只是上下挪了：卡框看得到，但名字那一格截歪了，读不出来时要重新找位置。"""
    screen = Screen(["水果化", "大力", "逃跑计划"], shift_y=-50)
    scanner, ocr = make_scanner(screen, matcher)
    read = ocr.recognize
    ocr.recognize = lambda im: read(im) if screen.grabs[-1].top < 420 else []  # 截歪了什么都读不到
    assert names(scanner.scan()) == [None] * 3
    r = scanner.scan()
    assert names(r) == screen.names and r.layout.name_y == pytest.approx(395, abs=5)


def test_unknown_frame_style_falls_back_to_reading_the_whole_area(matcher):
    """万一有没见过的暗色卡框：从读到的两边的名字推出位置，中间的短名字也能补上。"""
    from tests.vision import screens

    screens.FRAME["dark"] = (30, 34, 40)
    screen = Screen(["大师铸就", "大力", "逃跑计划"], frame="dark")
    scanner, _ = make_scanner(screen, matcher)
    assert scanner.scan().slots == ()
    r = scanner.scan(deep=True)
    assert names(r) == screen.names and not r.layout.framed
    screen.names = []
    assert scanner.scan().slots == ()


def test_unreadable_card_stops_after_a_few_tries(matcher):
    screen = Screen(["水果化", "大力", "逃跑计划"])
    scanner, _ = make_scanner(screen, matcher, wrong={"大力": ""})
    reads = [scanner.scan().reads for _ in range(7)]
    assert reads == [3, 1, 1, 1, 0, 0, 0]
    r = scanner.scan()
    assert r.slots[1].visible and r.slots[1].card is None and len(r.slots[1].texts) == 7


def test_no_window(matcher):
    scanner, _ = make_scanner(Screen(["大力"] * 3), matcher)
    scanner.window_finder = lambda: None
    assert scanner.scan() is None


def test_split_words_separates_cards_on_one_line():
    # Windows OCR 把几张卡的名字识别成一行；中文每个字是一个「词」，字之间有小间隙
    words = []
    for x0, name in ((300, "大师铸就"), (820, "水果化"), (1340, "重量级打击手")):
        words += [(ch, Box(x0 + i * 26, 400, 24, 26)) for i, ch in enumerate(name)]
    assert [ln.text.replace(" ", "") for ln in split_words(words)] == ["大师铸就", "水果化", "重量级打击手"]
    assert split_words([]) == []


def test_save_scan_debug_writes_and_prunes(tmp_path, matcher):
    scanner, _ = make_scanner(Screen(["水果化", "大力", None]), matcher, wrong={"大力": "犬力"})
    result = scanner.scan()
    for i in range(5):
        path = save_scan_debug(tmp_path, result, Rect(153, 129, 64, 32), Image.new("RGB", (64, 32)), f"unread-{i}", keep=3)
    assert len(list(tmp_path.glob("*.jpg"))) == 3 and len(list(tmp_path.glob("*.txt"))) == 3
    txt = path.with_suffix(".txt").read_text(encoding="utf-8")
    assert "1920x1080" in txt and "第 1 张：水果化" in txt and "犬力" in txt and "看不到" in txt
