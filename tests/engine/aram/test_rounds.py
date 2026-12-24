"""轮次数据：哪几轮会出、概率、稀有度差距。"""

import pytest

from grandmaster.engine.aram import rounds
from grandmaster.engine.aram.rounds import appears, earned_rounds, fit_round, rarity_edge, rarity_share


def test_tables_are_consistent():
    ids = [a for group in rounds._APPEARS.values() for a in group]
    assert len(ids) == len(set(ids)) == 43
    for r in (1, 2, 3, 4, None):
        assert sum(rarity_share(r).values()) == pytest.approx(1, abs=0.002)
        edge = rarity_edge(r)
        assert 0 == edge["silver"] <= edge["gold"] < edge["prismatic"] < 0.04


def test_appears():
    assert [appears(3081, r) for r in (1, 2, 3, 4)] == [True, True, False, False]  # 命运之武器
    assert [appears(1389, r) for r in (1, 2, 3, 4)] == [False, False, False, True]  # 男爵之手
    assert all(appears(999999, r) for r in (1, 2, 3, 4)) and appears(1389, None)  # 新海克斯、不知道第几轮


def test_earned_rounds():
    assert [earned_rounds(x) for x in (1, 3, 6, 7, 10, 11, 14, 15, 18)] == [1, 1, 1, 2, 2, 3, 3, 4, 4]


def test_cards_correct_the_estimate():
    assert fit_round(2, [101, 102]) == 2
    assert fit_round(2, [1389, 102]) == 4  # 有男爵之手，一定是第 4 轮
    assert fit_round(4, [3081, 102], earned=4) == 2  # 有命运之武器，一定是前两轮
    assert fit_round(1, [1389], earned=2) == 1  # 对不上时不乱改
