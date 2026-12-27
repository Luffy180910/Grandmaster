"""写给玩家看的话：不依赖 Qt，单独测。"""

from grandmaster.ui.wording import search_key


def test_search_ignores_case_and_punctuation():
    assert search_key("kda") in search_key("3K/DA 2法师") and search_key("r&b") == "rb"
