"""云顶的「对局」页：没打开时说明做什么，打开后列出每局和选过的海克斯，可以改选了哪张、清空。"""

import pytest

pytest.importorskip("PySide6")

from hexaram.data.tft.journal import Offer, parse_history  # noqa: E402
from tests.data.tft.history_raw import game, payload  # noqa: E402
from tests.ui.test_tft import open_tft, tags, texts  # noqa: E402
from tests.ui.test_tft import window as plain_window  # noqa: E402,F401


@pytest.fixture
def window(plain_window, tmp_path):  # noqa: F811
    from hexaram.data.tft.journal import Journal

    plain_window.c.journal.journal = Journal(tmp_path / "journal.json")
    return plain_window


def fill(w, n=3):
    games = [game(f"G{i}", 1_000_000 + i * 4000, place=1 + i % 8) for i in range(n)]
    j = w.c.journal.journal
    j.add_games(parse_history(payload(*games), "me"))
    a, b, c = list(w.c.tft.catalog.augments)[:3]
    j.put_offer(Offer(999_000.0, 999_010.0, 19, "2-1", (a, b, ""), (c,), b))
    w.c.journal.changed.emit()
    return a, b, c


def test_off_by_default_and_explains_itself(window):
    w = window
    open_tft(w)
    page = w.tft_games
    assert not w.s.tft_record and not page.toggle.isChecked()
    assert page.verdict.text() == "可以记录自己的云顶对局" and "不上传" in page.verdict.sub.text() and page.btn_clear.isHidden()
    page.toggle.click()
    assert w.s.tft_record and page.verdict.text() == "还没有对局记录"
    assert "打开云顶客户端" in page.state.text() and page.btn_reload.isHidden()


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
    from hexaram.services.models import ClientSnapshot

    w = window
    w.c.game.apply(ClientSnapshot(tft_open=True))
    assert w.game_mode == "tft" and w.sidebar.st_lcu.text.text() == "云顶客户端已打开"
    w.c.game.apply(ClientSnapshot(lcu_connected=True, phase="Lobby", queue_id=2400, tft_open=True))
    assert w.game_mode == "aram"  # 大乱斗的房间优先
    w.c.game.apply(ClientSnapshot(lcu_connected=True, phase="None", tft_open=True))
    assert w.game_mode == "tft"
