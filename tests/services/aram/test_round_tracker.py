"""数现在是第几次选海克斯。"""

from grandmaster.services.aram.round_tracker import RoundTracker


def test_counts_screens_not_rerolls():
    t = RoundTracker()
    assert t.see([1, 2, 3], 3) == 1
    assert t.see([1, 2, 4], 3) == 1  # 重随
    assert t.see([5, 2, 4], 3) == 1
    assert t.see([5, 2, 4], 9) == 1  # 计分板挡了一下
    assert t.see([6, 7, 8], 9) == 2
    assert t.see([9, 10, 11], 16) == 3
    assert t.see([12, 13, 14], 16) == 4
    assert t.see([15, 16, 17], 18) == 4
    assert t.seen == set(range(1, 18))


def test_two_pending_screens_in_one_death():
    t = RoundTracker()
    t.see([1, 2, 3], 3)
    assert t.see([4, 5, 6], 11) == 2 and t.see([7, 8, 9], 11) == 3


def test_level_caps_the_count():
    """三张卡一口气全重随掉，看起来像换了一组，但等级还不够选下一次。"""
    t = RoundTracker()
    t.see([1, 2, 3], 3)
    assert t.see([4, 5, 6], 5) == 1
    assert t.see([7, 8, 9], 8) == 2


def test_started_in_the_middle_of_a_game():
    assert RoundTracker().see([1, 2, 3], 12) == 3
    assert RoundTracker().see([1, 2, 3]) == 1  # 不知道等级
    assert RoundTracker().see([3081, 2, 3], 12) == 2  # 命运之武器只在前两轮出


def test_reset():
    t = RoundTracker()
    t.see([1, 2, 3], 16)
    t.reset()
    assert t.current is None and not t.seen and t.see([1, 2, 3], 3) == 1
