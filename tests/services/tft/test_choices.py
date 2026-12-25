"""从看到的画面推出：给了什么、刷新掉什么、选了哪张。"""

from grandmaster.services.tft.choices import ChoiceTracker


def test_pick_is_the_card_under_the_mouse():
    t = ChoiceTracker(19)
    t.see(("a", "", "c"), "", None, 10.0)
    t.see(("a", "b", "c"), "3-2", 1, 10.2)
    assert t.active and t.miss(10.3) is None  # 闪一下不算
    o = t.miss(10.7)
    assert (o.at, o.end, o.set_no, o.stage, o.choices, o.picked, o.confirmed) == (10.0, 10.2, 19, "3-2", ("a", "b", "c"), "b", False)
    assert not t.active and t.miss(11.0) is None


def test_rerolls_are_remembered():
    t = ChoiceTracker()
    t.see(("a", "b", "c"), "2-1", None, 1.0)
    t.see(("a", "", "c"), "2-1", None, 1.1)  # 正在翻的那一下读不出来，不算换掉
    t.see(("a", "d", "c"), "2-1", 0, 1.2)
    o = t.miss(2.0)
    assert o.choices == ("a", "d", "c") and o.rerolled == ("b",) and o.picked == "a"


def test_hiding_the_cards_to_look_at_the_board():
    """收起来再打开还是同一次选择，用同一个编号，后面那次盖掉前面的。"""
    t = ChoiceTracker()
    t.see(("a", "b", "c"), "3-2", None, 1.0)
    first = t.miss(2.0)
    assert first.picked == ""
    t.see(("a", "b", "c"), "", 2, 20.0)
    second = t.miss(21.0)
    assert second.at == first.at and second.picked == "c" and second.stage == "3-2"


def test_next_choice_is_a_new_one():
    t = ChoiceTracker()
    t.see(("a", "b", "c"), "2-1", 0, 1.0)
    first = t.miss(2.0)
    t.see(("x", "y", "z"), "3-2", 1, 60.0)
    assert t.miss(61.0).at != first.at
    t.see(("x", "y", "z"), "3-2", 1, 400.0)  # 隔太久，名字一样也算新的
    assert t.miss(401.0).at == 400.0
