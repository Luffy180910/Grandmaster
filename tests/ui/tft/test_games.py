"""云顶的「对局」页：没打开时说明做什么，打开后列出每局和选过的海克斯，可以改选了哪张、清空。"""

import pytest

pytest.importorskip("PySide6")

from grandmaster.data.tft.details import DetailStore  # noqa: E402
from grandmaster.data.tft.journal import Offer, Round, Track, parse_history  # noqa: E402
from tests.data.tft.history_raw import game, payload  # noqa: E402
from tests.ui.tft.test_pages import open_tft, tags, texts  # noqa: E402
from tests.ui.tft.test_pages import window as plain_window  # noqa: E402,F401


@pytest.fixture
def window(plain_window, tmp_path):  # noqa: F811
    from grandmaster.data.tft.journal import Journal

    plain_window.c.journal.journal = Journal(tmp_path / "journal.json")
    plain_window.c.journal.details = DetailStore(tmp_path / "details.json")
    return plain_window


def fill(w, n=3):
    games = [game(f"G{i}", 1_000_000 + i * 4000, place=1 + i % 8) for i in range(n)]
    j = w.c.journal.journal
    j.add_games(parse_history(payload(*games), "me"))
    a, b, c = list(w.c.tft.catalog.augments)[:3]
    j.put_offer(Offer(999_000.0, 999_010.0, 19, "2-1", (a, b, ""), (c,), b))
    w.c.journal.changed.emit()
    return a, b, c


def test_on_by_default_and_explains_itself(window):
    w = window
    open_tft(w)
    page = w.tft_games
    assert w.s.tft_record and page.toggle.isChecked()
    assert page.verdict.text() == "还没有对局记录" and "自动记录" in page.blank.text.text() and page.btn_clear.isHidden()
    assert "打开云顶客户端" in page.state.text() and page.btn_reload.isHidden()
    page.toggle.click()
    assert not w.s.tft_record and page.verdict.text() == "可以记录自己的云顶对局"
    page.toggle.click()


def test_reload_reads_the_whole_season(window, monkeypatch):
    asked = []
    monkeypatch.setattr(window.c.journal, "read_history", lambda everything=False: asked.append(everything))
    open_tft(window)
    window.tft_games.btn_reload.click()
    assert asked == [True]


def test_lists_games_and_choices(window):
    w = window
    open_tft(w)
    a, b, _ = fill(w)
    page = w.tft_games
    assert page.verdict.text() == "3 局平均第 2.00 名" and "其中 1 局知道选了什么海克斯" in page.verdict.sub.text()
    assert [t[0] for t in tags(page)] == ["选过的", "每一局"] and len(page.cards) == 3
    (line,) = page.cards[-1].offers  # 最早的那局
    assert [x.isChecked() for x in line.buttons] == [False, True, False] and not line.buttons[2].isEnabled()
    assert "猜的" in line.hint.text() and any("看不出好坏" in t for t in texts(page))
    line.buttons[0].click()
    (line,) = page.cards[-1].offers
    assert [x.isChecked() for x in line.buttons] == [True, False, False] and line.hint.text() == ""
    assert w.c.journal.journal.offers[0].picked == a


def test_long_lists_open_in_parts(window):
    w = window
    open_tft(w)
    fill(w, 25)
    page = w.tft_games
    assert len(page.cards) == 20 and not page.btn_more.isHidden()
    page.btn_more.click()
    assert len(page.cards) == 25 and page.btn_more.isHidden()


ROUNDS = (Round("1-2", 0, 2, 1, 100), Round("2-1", 10, 14, 4, 100), Round("2-2"), Round("2-3", 31, 52, 5, 92), Round("3-1", 58, 64, 7, 41))


def with_rounds(w, *games):
    """给第几局（从旧到新）加上每个回合的记录。"""
    for i in games:
        end = 1_000_000 + i * 4000
        w.c.journal.journal.put_track(Track(end - 1900, end - 60, ROUNDS))
    w.c.journal.changed.emit()


def test_rounds_of_a_game_open_and_close(window):
    """最新一局默认展开；自己点过的，刷新以后保持原样。"""
    w = window
    open_tft(w)
    fill(w)
    page = w.tft_games
    assert all(c.chart is None for c in page.cards)  # 以前的对局没有记过
    with_rounds(w, 1, 2)
    newest, middle, oldest = page.cards
    assert oldest.chart is None and not newest.chart.isHidden() and middle.chart.isHidden()
    newest.line.clicked.emit()
    middle.line.clicked.emit()
    assert newest.chart.isHidden() and not middle.chart.isHidden() and middle.line.opened
    page.refresh()
    newest, middle, _ = page.cards
    assert newest.chart.isHidden() and not middle.chart.isHidden()


def test_round_numbers_are_in_the_tooltip(window):
    from grandmaster.ui.widgets.tft.rounds import round_tip

    w = window
    open_tft(w)
    fill(w, 1)
    with_rounds(w, 0)
    (card,) = w.tft_games.cards
    chart = card.chart
    chart.resize(700, chart.height())
    assert [chart.at(chart.x(i)) for i in range(5)] == [0, 1, 2, 3, 4] and chart.at(chart.LEFT - 5) is None and chart.at(690) is None
    assert [chart.rounds[i].stage for i in chart.stages()] == ["1-2", "2-1", "3-1"]
    chart._point(3)
    assert chart.toolTip() == "2-3\n金币：剩 31，最多时 52\n等级：5\n血量：92"
    assert not chart.grab().isNull()  # 有没读出来的回合也画得出来
    chart._point(None)
    assert chart.toolTip() == ""
    assert round_tip(ROUNDS[2]).count("没读出来") == 3 and round_tip(Round("4-1", 0, 0, 8, 7)).split("\n")[1] == "金币：剩 0"


def test_long_game_fits_in_a_narrow_window(window):
    from grandmaster.ui.widgets.tft.rounds import RoundChart

    chart = RoundChart(window.theme, [Round(f"{1 + i // 7}-{1 + i % 7}", i, i, 9, 100 - i) for i in range(48)])
    chart.resize(chart.minimumWidth(), chart.height())
    assert chart.x(47) + chart.step() / 2 <= chart.width() - chart.END + 0.01 and chart.step() > 4
    assert not chart.grab().isNull()


def test_clearing_needs_two_clicks(window):
    w = window
    open_tft(w)
    fill(w)
    page = w.tft_games
    page.btn_clear.click()
    assert w.c.journal.journal.games and "再点一次" in page.btn_clear.text()
    page.btn_clear.click()
    assert not w.c.journal.journal.games and page.btn_clear.isHidden()


def test_client_of_its_own_switches_to_tft(window):
    """国服云顶是单独的客户端：开着它、英雄联盟那边闲着，就当作在玩云顶。"""
    from grandmaster.services.models import ClientSnapshot

    w = window
    w.c.game.apply(ClientSnapshot(tft_open=True))
    assert w.game_mode == "tft" and w.sidebar.st_lcu.text.text() == "云顶客户端已打开"
    w.c.game.apply(ClientSnapshot(lcu_connected=True, phase="Lobby", queue_id=2400, tft_open=True))
    assert w.game_mode == "aram"  # 大乱斗的房间优先
    w.c.game.apply(ClientSnapshot(lcu_connected=True, phase="None", tft_open=True))
    assert w.game_mode == "tft"
