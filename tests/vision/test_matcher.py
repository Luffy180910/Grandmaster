from grandmaster.geometry import Box
from grandmaster.vision.matcher import AugmentMatcher, OcrLine, normalize

NAMES = {
    1: "泰坦的坚决",
    2: "鼓声暴起 低音轰鸣",
    3: "升级：中娅",
    4: "属性叠属性叠属性！",
    5: "回归基本功",
    6: "力量",
    7: "质变：黄金阶",
    8: "质变：棱彩阶",
    9: "纯粹主义者 - 术师",
    10: "小蜜蜂！！！",
    11: "罪恶快感",
    12: "罪恶快感！",
}


def line(text, x, y, w=150, h=28):
    return OcrLine(text, Box(x, y, w, h))


def test_normalize():
    assert normalize("升级：中娅") == "升级中娅"
    assert normalize("升级:中娅") == "升级中娅"
    assert normalize("泰 坦 的 坚 决") == "泰坦的坚决"
    assert normalize("纯粹主义者 - 术师") == "纯粹主义者术师"
    assert normalize("ＡＢＣ！") == "abc"


def test_exact_and_noisy_matches():
    m = AugmentMatcher(NAMES)
    assert m.match_text("泰 坦 的 坚 决") == (1, 100.0)
    assert m.match_text("鼓声暴起低音轰鸣") == (2, 100.0)
    assert m.match_text("升级:中娅") == (3, 100.0)
    got = m.match_text("泰坦的坚夬")  # 一个字认错
    assert got and got[0] == 1 and got[1] >= 72
    got = m.match_text("属性叠属性叠属")  # 少了一个字
    assert got and got[0] == 4


def test_contained_name_with_extra_chars():
    m = AugmentMatcher(NAMES)
    assert m.match_text("棱彩 回归基本功")[0] == 5


def test_rejects_descriptions_and_short_fuzzy():
    m = AugmentMatcher(NAMES)
    assert m.match_text("获得泰坦的坚决效果后，每次受到伤害时获得护盾，持续3秒") is None
    assert m.match_text("力量") == (6, 100.0)
    assert m.match_text("力里") is None  # 两个字的名字只接受精确匹配
    assert m.combine([("力里", False), ("力", False)]) is None  # 合并读数同样不对两字名做模糊匹配
    assert m.match_text("x") is None


def test_rejects_ambiguous():
    m = AugmentMatcher(NAMES)
    # 与「质变：黄金阶」「质变：棱彩阶」同样接近
    assert m.match_text("质变阶") is None


def test_detect_three_cards_sorted_by_x():
    m = AugmentMatcher(NAMES)
    lines = [
        line("回归基本功", 1200, 300),
        line("泰 坦 的 坚 决", 200, 302),
        line("每次受到伤害时获得护盾，持续3秒，这是一段很长的描述文字", 180, 380, 400, 18),
        line("升级：中娅", 700, 298),
        line("力量", 650, 800),  # 别处的零散文字，不在标题行
    ]
    cards = m.detect(lines)
    assert [c.augment_id for c in cards] == [1, 3, 5]
    assert cards[0].name == "泰坦的坚决"


def test_detect_merges_split_name():
    m = AugmentMatcher(NAMES)
    lines = [
        line("鼓声暴起", 200, 300, 90),
        line("低音轰鸣", 300, 301, 90),
        line("回归基本功", 700, 300),
    ]
    cards = m.detect(lines)
    assert [c.augment_id for c in cards] == [2, 5]
    assert cards[0].box.x == 200 and cards[0].box.right == 390


def test_detect_dedupes_and_limits():
    m = AugmentMatcher(NAMES)
    lines = [line("泰坦的坚决", 100, 300), line("泰坦的坚决", 105, 305), line("回归基本功", 500, 300),
             line("升级中娅", 900, 300), line("小蜜蜂", 1300, 300)]
    cards = m.detect(lines, max_cards=3)
    assert len(cards) == 3
    assert len({c.augment_id for c in cards}) == 3
    assert [c.box.cx for c in cards] == sorted(c.box.cx for c in cards)


def test_detect_empty():
    assert AugmentMatcher(NAMES).detect([line("今天天气不错", 0, 0)]) == []


def test_names_differing_only_by_bang():
    m = AugmentMatcher(NAMES)
    assert m.match_text("罪恶快感") == (11, 100.0)
    assert m.match_text("罪恶快感!") == (12, 100.0)
    assert m.match_text("罪 恶 快 感 ！") == (12, 100.0)
    assert m.match_text("小蜜蜂!!!") == (10, 100.0)
    assert m.match_text("小蜜蜂！！")[0] == 10  # 少认一个感叹号
