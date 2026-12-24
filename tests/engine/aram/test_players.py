"""队友和对手最近打得怎么样：只数数。"""

import pytest

from grandmaster.data.aram.players import Played
from grandmaster.engine.aram.players import MARKS, form, side


def game(win: bool = True, champion: int = 1, mayhem: bool = True, kda=(6, 4, 20)) -> Played:
    return Played(champion, win, *kda, mayhem)


def test_counts_only_mayhem_when_there_is_any():
    f = form([game(win=False), game(champion=2, mayhem=False), game(champion=2, kda=(10, 8, 30))], champion=2)
    assert (f.games, f.wins, f.mayhem) == (2, 1, True)
    assert f.kda == (8, 6, 25) and f.marks == (False, True)
    assert (f.on_games, f.on_wins) == (1, 1)  # 用这个英雄的，也只数海斗里的


def test_falls_back_to_other_modes_and_says_so():
    f = form([game(mayhem=False), game(win=False, mayhem=False)])
    assert (f.games, f.wins, f.mayhem) == (2, 1, False)
    assert (f.on_games, f.on_wins) == (0, 0)  # 不知道用什么英雄
    assert form([]) is None and form((), 3) is None


def test_marks_are_the_latest_few():
    f = form([game(win=i < 3) for i in range(MARKS + 5)])
    assert f.marks == (True,) * 3 + (False,) * (MARKS - 3) and f.games == MARKS + 5


def test_side_adds_mayhem_only():
    forms = [form([game()] * 3 + [game(win=False)] * 5), form([game(mayhem=False)] * 20), None, form([game()] * 8)]
    s = side(forms)
    assert (s.people, s.games, s.wins) == (2, 16, 11) and s.rate == 11 / 16
    assert s.swing == pytest.approx(0.245)
    assert side([None, form([game(mayhem=False)])]) is None and side([]) is None
