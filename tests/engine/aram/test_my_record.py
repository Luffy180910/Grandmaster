"""自己的战绩怎么数：局数、胜场、同样的选择大家的胜率。"""

import pytest

from grandmaster.data.aram.my_games import MyGame
from grandmaster.engine.aram.my_record import ENOUGH, Tally, by_augment, by_champion, total


def game(gid: int, champion: int, augments=(), win: bool = True) -> MyGame:
    return MyGame(str(gid), float(gid), champion, tuple(augments), win)


GAMES = [game(1, 1, (101, 102)), game(2, 1, (101,), False), game(3, 2, (101,)), game(4, 2, (102,), False), game(5, 1, (102,))]


def test_counts_per_champion_and_augment(model):
    assert [(t.id, t.games, t.wins) for t in by_champion(GAMES, model)] == [(1, 3, 2), (2, 2, 1)]
    assert [(t.id, t.games, t.wins) for t in by_augment(GAMES, model)] == [(101, 3, 2), (102, 3, 2)]
    more = [*GAMES, game(6, 2, (102,), False), game(7, 2, (102,), False)]
    assert [t.id for t in by_champion(more, model)] == [2, 1] and [t.id for t in by_augment(more, model)] == [102, 101]
    whole = total(GAMES, model)
    assert (whole.games, whole.wins, whole.rate) == (5, 3, 0.6)
    assert total([], model) is None and by_champion([], model) == [] == by_augment([], model)


def test_compares_with_what_everyone_gets_from_the_same_choice(model):
    strong, weak = model.baseline(1), model.baseline(2)
    assert total(GAMES, model).usual == pytest.approx((3 * strong + 2 * weak) / 5)
    assert [t.usual for t in by_champion(GAMES, model)] == pytest.approx([strong, weak])
    gold = next(t for t in by_augment(GAMES, model) if t.id == 101)  # 两局在强英雄身上，一局在弱英雄身上
    assert gold.usual == pytest.approx((2 * model.score(1, 101).win_rate + model.score(2, 101).win_rate) / 3)


def test_unknown_things_have_no_reference(model):
    assert by_champion([game(1, 777)], model)[0].usual is None
    assert by_augment([game(1, 1, (8888,))], model)[0].usual is None
    assert total(GAMES, None).usual is None and by_augment(GAMES, None)[0].usual is None  # 统计还没读进来


def test_few_games_say_nothing():
    few, many = Tally(1, ENOUGH - 1, 10, 0.5), Tally(1, ENOUGH, 10, 0.5)
    assert not few.enough and many.enough
    assert many.swing == pytest.approx(0.219, abs=0.001) and Tally(1, 100, 50, None).swing == pytest.approx(0.098)
