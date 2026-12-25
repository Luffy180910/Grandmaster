"""写给玩家看的话：不依赖 Qt，单独测。"""

from grandmaster.ui.wording import gain_range, gain_text, search_key, tier_range


def test_gain_text_never_shows_negative_zero():
    assert [gain_text(x) for x in (0.123, -0.05, 0.004, -0.004)] == ["+0.12 名", "-0.05 名", "0.00 名", "0.00 名"]


def test_tier_ranges_cover_every_tier():
    assert [tier_range(t, 4.5) for t in "SABCD"] == ["4.30 以内", "4.30–4.45", "4.45–4.60", "4.60–4.85", "4.85 以后"]
    assert tier_range("S", 4.05) == "3.85 以内"  # 王者的名次整体更好，档位跟着往前挪


def test_item_tiers_say_how_much_better():
    assert [gain_range(t) for t in "SABCD"] == ["+0.15 以上", "+0.07 以上", "-0.03 以上", "-0.10 以上", "不到 -0.10"]


def test_search_ignores_case_and_punctuation():
    assert search_key("kda") in search_key("3K/DA 2法师") and search_key("r&b") == "rb"
