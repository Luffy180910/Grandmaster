"""从一次次读到的数字推出：每个回合剩多少金币、几级、多少血。"""

from grandmaster.data.tft.journal import Round
from grandmaster.services.tft.rounds import DOUBT, GONE_S, SAME_GAME_S, RoundLog

TICK = 0.5


class Play:
    """按顺序把画面喂进去，记下交出来的每一份。"""

    def __init__(self, now=1000.0):
        self.log, self.now, self.saved = RoundLog(), now, []

    def show(self, stage, gold=None, level=None, hp=None, times=DOUBT + 2):
        for _ in range(times):
            self._keep(self.log.see(stage, gold, level, hp, self.now))
            self.now += TICK
        return self

    def hide(self, seconds=GONE_S + 1):
        self.now += seconds
        self._keep(self.log.miss(self.now))
        return self

    def _keep(self, track):
        if track is not None:
            self.saved.append(track)

    @property
    def rounds(self):
        return self.saved[-1].rounds


def test_one_line_per_round():
    p = Play()
    p.show("3-1", 40, 6, 88).show("3-2", 52, 6, 88).show("3-2", 31, 7, 88).show("3-2", 31, 7, 80).show("3-3", 41, 7, 80).hide()
    assert p.rounds == (Round("3-1", 40, 40, 6, 88), Round("3-2", 31, 52, 7, 80), Round("3-3", 41, 41, 7, 80))
    assert len({t.at for t in p.saved}) == 1 and p.saved[-1].at < p.saved[-1].end  # 一局一条，后面的换掉前面的


def test_saved_after_every_round():
    """中途退出程序，前面的回合不会丢。"""
    p = Play().show("2-1", 10, 4, 100)
    assert p.saved == []
    p.show("2-2", 20, 4, 100)
    assert p.rounds == (Round("2-1", 10, 10, 4, 100),)
    p.hide()
    assert [r.stage for r in p.rounds] == ["2-1", "2-2"]
    before = len(p.saved)
    p.hide().hide()
    assert len(p.saved) == before  # 没有新东西就不重复存


def test_income_belongs_to_the_new_round():
    """回合号和发下来的钱差不多同时变，不能记到上一个回合头上。"""
    p = Play().show("3-1", 30, 6, 90).show("3-2", 43, 6, 90, times=1).show("3-2", 43, 6, 90).hide()
    assert p.rounds[0] == Round("3-1", 30, 30, 6, 90) and p.rounds[1].gold == 43


def test_one_odd_reading_is_ignored():
    p = Play().show("3-2", 50, 7, 72).show("3-2", 5, 1, 12, times=1).show("3-7", 50, 7, 72, times=1).show("3-2", 50, 7, 72).hide()
    assert p.rounds == (Round("3-2", 50, 50, 7, 72),)


def test_unreadable_numbers_stay_empty():
    p = Play().show("3-2", None, 7, None).show("", 9, 9, 9).show("3-3", 20, None, 60).hide()
    assert p.rounds == (Round("3-2", None, None, 7, None), Round("3-3", 20, 20, None, 60))


def test_wrong_start_is_corrected():
    """一开始把 7 级读成 1 级，后面一直读到 7，要能改回来；等级不会降，偶尔读低了不算。"""
    p = Play().show("4-1", 10, 1, 50, times=DOUBT + 1).show("4-1", 10, 7, 50).show("4-2", 10, 7, 50).show("4-2", 10, 6, 50, times=DOUBT - 1).hide()
    assert [r.level for r in p.rounds] == [7, 7]


def test_going_back_is_a_new_game():
    p = Play().show("5-1", 10, 8, 20).show("1-1", 0, 1, 100).show("1-2", 2, 1, 100).hide()
    assert [[r.stage for r in t.rounds] for t in p.saved] == [["5-1"], ["1-1"], ["1-1", "1-2"]]
    assert p.saved[0].at < p.saved[0].end < p.saved[1].at == p.saved[2].at


def test_short_break_is_the_same_game_long_break_is_not():
    p = Play().show("3-1", 10, 6, 90).hide(120).show("3-4", 20, 6, 80).hide()
    assert [r.stage for r in p.rounds] == ["3-1", "3-4"]
    first = p.saved[-1].at
    p.hide(SAME_GAME_S).show("3-5", 30, 6, 100).hide()
    assert p.saved[-1].at > first and [r.stage for r in p.rounds] == ["3-5"]


def test_stops_after_being_knocked_out():
    """出局以后留下来看别人打，屏幕上的数字不是自己的；下一局接着记。"""
    p = Play().show("5-1", 12, 8, 9).show("5-1", 12, 8, 0)
    assert p.rounds == (Round("5-1", 12, 12, 8, 0),)
    count = len(p.saved)
    p.show("5-2", 70, 9, 66).show("5-3", 70, 9, 66, times=int(SAME_GAME_S / TICK) + 5).hide()
    assert len(p.saved) == count
    p.show("1-1", 0, 1, 100).hide()
    assert [r.stage for r in p.rounds] == ["1-1"]


def test_current_is_the_latest_round_with_settled_numbers():
    p = Play()
    assert p.log.current is None
    p.show("3-1", 40, 6, 88)
    began, now = p.log.current
    assert now == Round("3-1", 40, 40, 6, 88)
    p.show("3-1", 12, 7, 88).show("3-1", 99, 1, 88, times=1)  # 最后这一眼是看错的
    assert p.log.current == (began, Round("3-1", 12, 40, 7, 88))
    p.show("3-2", 20, 7, 0).show("3-3", 70, 9, 66)  # 出局以后看的是别人的
    assert p.log.current == (began, Round("3-2", 20, 20, 7, 0))
    p.show("1-1", 0, 1, 100)
    assert p.log.current[0] > began and p.log.current[1] == Round("1-1", 0, 0, 1, 100)


def test_asks_for_another_look_when_one_more_would_settle_it():
    p = Play().show("3-1", 30, 6, 90)
    assert not p.log.unsure
    p.show("3-1", 28, 6, 90, times=1)
    assert p.log.unsure
    p.show("3-1", 28, 6, 90, times=1)
    assert not p.log.unsure
    p.show("3-1", 28, 5, 90, times=1)  # 等级不会变低，多半是看错了，慢慢再看
    assert not p.log.unsure
    p.show("3-1", 26, 6, 90, times=1).hide(1)  # 切出去了，着急也没用
    assert not p.log.unsure


def test_spending_everything_at_once_still_shows_what_i_had():
    """发了钱马上连着刷新，每个数只停留 0.4 秒。平时半秒看一眼，刚变的 0.1 秒后再看。"""
    log, shown = RoundLog(), [("6-4", 2)] * 60 + [("6-5", gold) for gold in (20, 18, 16, 14, 12, 10, 8) for _ in range(4)] + [("6-5", 0)] * 30
    last = -1.0
    for i, (stage, gold) in enumerate(shown):
        if i / 10 - last >= (0.1 if log.unsure else TICK) - 1e-6:
            last = i / 10
            log.see(stage, gold, 10, 28, 1000 + last)
    assert log.miss(1e9).rounds == (Round("6-4", 2, 2, 10, 28), Round("6-5", 0, 20, 10, 28))
