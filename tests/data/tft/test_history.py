"""从云顶客户端翻自己的战绩：平时只要一页，中间有漏的接着往前翻，玩家自己点的翻到赛季开头。"""

import pytest

from grandmaster.data.tft.history import PAGE, read_history
from tests.data.tft.history_raw import game, payload

HOUR = 3600
NOW = 10_000 * HOUR


def season(numbers, **more):
    """G0 是最近的一局，一小时一局。"""
    return [game(f"G{i}", NOW - i * HOUR, **more) for i in numbers]


class Client:
    """照接口资料里的写法翻页。same_page：不管要第几页都给最近一页，英雄联盟那边的国服客户端就是这样。"""

    def __init__(self, rows, same_page=False, fails_at=None):
        self.rows, self.same_page, self.fails_at, self.asked = rows, same_page, fails_at, []

    def my_tft_matches(self, begin=0):
        self.asked.append(begin)
        if begin == self.fails_at:
            raise TimeoutError
        first = 0 if self.same_page else begin
        return "me", payload(*self.rows[first:first + PAGE])


def names(found):
    return [g.id for g in found.games]


def test_stops_at_the_last_recorded_game():
    c = Client(season(range(100)))
    found = read_history(c, last=NOW - 3 * HOUR)
    assert c.asked == [0] and len(found.games) == len(found.details) == PAGE  # 平时只要一页
    c = Client(season(range(100)))
    found = read_history(c, last=NOW - 45 * HOUR)  # 隔了四十几局没开程序：中间的不能漏
    assert c.asked == [0, 20, 40] and names(found) == [f"G{i}" for i in range(60)] and set(found.details) == set(names(found))


def test_first_time_reads_this_season_only():
    """临时的怀旧模式用的是很早的赛季编号，不能当成翻到头了。"""
    rows = season(range(30)) + season([30], queue=1220, set_no=3) + season(range(31, 45)) + season(range(45, 90), set_no=18)
    c = Client(rows)
    assert names(read_history(c)) == [f"G{i}" for i in range(45)] and c.asked == [0, 20, 40]
    c = Client(season(range(5)) + season(range(5, 90), set_no=18))
    assert len(read_history(c).games) == PAGE and c.asked == [0]  # 最近一页里带着的上赛季照旧留着


def test_asked_for_by_hand():
    c = Client(season(range(50)))
    assert len(read_history(c, last=NOW, everything=True).games) == 50 and c.asked == [0, 20, 40, 50]
    c = Client(season(range(50)), same_page=True)
    assert len(read_history(c, everything=True).games) == PAGE and c.asked == [0, 20]


def test_cleared_games_stay_gone():
    c, cleared = Client(season(range(50))), NOW - 3 * HOUR
    assert names(read_history(c, cleared=cleared)) == ["G0", "G1", "G2"] and c.asked == [0]
    assert len(read_history(c, cleared=cleared, everything=True).games) == 50


def test_a_page_that_never_comes():
    found = read_history(Client(season(range(50)), fails_at=20))
    assert found.cut and len(found.games) == PAGE  # 读到的留着
    with pytest.raises(TimeoutError):
        read_history(Client(season(range(50)), fails_at=0))
    c = Client(season(range(50)))
    assert not read_history(c, go_on=lambda: False).cut and c.asked == [0]  # 程序要关了，不再往下翻
