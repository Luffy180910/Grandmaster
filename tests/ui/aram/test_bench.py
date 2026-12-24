"""替补席页：替补席上的英雄每人一个按钮，点一下就换，最近几次列在下面。"""

import time

import pytest

pytest.importorskip("PySide6")

from grandmaster.config import Settings  # noqa: E402
from grandmaster.game.lcu import ChampSelectState, SwapReply  # noqa: E402
from grandmaster.services.aram.bench import (  # noqa: E402
    CANCELLED,
    FINAL,
    GONE,
    KEEP,
    LANDED,
    LEFT,
    NOT_CUSTOM,
    OFFLINE,
    TOO_LATE,
    Try,
)


@pytest.fixture()
def app(qapp, mini_dir, tmp_path):
    from grandmaster.services.controller import Controller
    from grandmaster.ui.theme import Theme
    from grandmaster.ui.window import MainWindow

    settings = Settings(data_dir=str(tmp_path / "data"), auto_update_data=False, auto_update_app=False, ocr_backend="none")
    settings.save = lambda *a, **k: None
    c = Controller(settings)
    w = MainWindow(c, theme=Theme.create())
    c.data.load(mini_dir)
    clicked: list[int] = []
    c.bench.swap = clicked.append

    def room(custom: bool | None, bench=(), enabled: bool = True, phase: str = FINAL) -> None:
        c.bench.custom = custom
        c.bench.session = ChampSelectState(0, 9, (), tuple(bench), enabled, 0, phase) if custom is not None else None
        c.bench.changed.emit()

    c.window, c.page, c.clicked, c.room = w, w.bench, clicked, room
    yield c
    c.shutdown()
    w.close()


def test_every_state_says_what_to_do(app):
    page, seen = app.page, []
    for args in ((None,), (False, (1, 2)), (True, (), False), (True, ()), (True, (1, 2))):
        app.room(*args)
        seen.append(page.verdict.text())
        ready = args == (True, (1, 2))
        assert len(page.slots) == (2 if ready else 0), args  # 匹配到的对局里没有按钮可点
        assert page.note.isHidden() is not ready and page.blank.isHidden() is ready
    assert seen == ["等你进自定义房间的选人", "这一局是匹配到的，不能用", "这个房间没有替补席", "替补席上还没有英雄", "替补席上有 2 个英雄"]


def test_a_full_room_fits(app, mini_dir):
    """五个人的房间，替补席上最多有十来个：换行放，窗口最窄时也不会超出去。"""
    from grandmaster.ui.pages.aram.bench import ACROSS, SLOT_W

    app.room(True, range(1, 11))
    wall = app.page.wall
    places = [wall.getItemPosition(wall.indexOf(s))[:2] for s in app.page.slots]
    assert places == [(i // ACROSS, i % ACROSS) for i in range(10)]
    narrowest = app.window.minimumWidth() - app.window.sidebar.width() - 2 * 36
    assert ACROSS * SLOT_W + (ACROSS - 1) * wall.horizontalSpacing() <= narrowest


def test_one_button_for_each_champion(app):
    ids = sorted(app.dataset.champions)[:3]
    app.room(True, ids[:2])
    slots = app.page.slots
    assert [s.name.text() for s in slots] == [app.dataset.champion_name(i) for i in ids[:2]]
    slots[1].button.click()
    assert app.clicked == [ids[1]]
    app.room(True, ids[:2])
    assert app.page.slots == slots  # 没变就不重做，不然按到一半的按钮会没了
    app.room(True, (ids[2], ids[0]))
    assert [s.champion for s in app.page.slots] == [ids[2], ids[0]]
    app.page.slots[0].button.click()
    assert app.clicked == [ids[1], ids[2]]


def test_waiting_shows_on_the_button(app):
    """还没换到的那个写着正在换，按钮变成取消；别的不变。"""
    ids = sorted(app.dataset.champions)[:3]
    bench, now = app.bench, time.monotonic()
    app.room(True, ids)
    bench._seen = {ids[0]: now - 60, ids[1]: now - 1, ids[2]: now - 1}
    bench.changed.emit()
    slots = app.page.slots
    assert [s.button.text() for s in slots] == ["换"] * 3
    assert slots[0].state.text() == "可以换" and slots[1].state.text().startswith("冷却还剩 ")
    bench.tries = [Try(ids[1], "20:05:01", False, 2.0, now)]
    bench.changed.emit()
    assert [s.button.text() for s in slots] == ["换", "取消", "换"]
    assert slots[1].state.text() == "正在换" and slots[2].state.text().startswith("冷却还剩 ")
    app.room(True, ids, phase="BAN_PICK")
    assert [s.state.text() for s in app.page.slots] == ["初选中", "初选完就换", "初选中"]


def test_results(app):
    from grandmaster.ui.pages.aram.bench import result_text, when_text

    t = lambda end="", reply=None, **k: Try(1, "20:05:01", k.pop("early", False), k.pop("cooling", 0.0), 0.0, 3, 0.0, reply, end, **k)  # noqa: E731
    ok = SwapReply(True, 204)
    for one, text in (
            (t(), "等着换"), (t(reply=ok), "等着换"), (t(LANDED, ok, took=0.061), "换到了，0.06 秒"),
            (t(CANCELLED, ok), "取消了"), (t(GONE), "替补席上没有它了"), (t(LEFT), "选人结束了"),
            (t(TOO_LATE, ok), "没换到，试了 3 次"), (t(TOO_LATE), "没换到，试了 3 次"),
            (t(TOO_LATE, SwapReply(True, 500, "on cooldown")), "没换到，客户端不让换（on cooldown）"),
            (t(TOO_LATE, SwapReply(True, 404)), "没换到，客户端不让换（404）"),
            (t(NOT_CUSTOM, SwapReply(False)), "客户端说不是自定义房间，没有换"),
            (t(OFFLINE, SwapReply(False, message="Timeout")), "没连上客户端（Timeout）")):
        assert result_text(one) == text
    assert [when_text(x) for x in (t(cooling=1.84), t(), t(cooling=1.0, early=True))] == ["冷却还剩 1.8 秒", "不在冷却", "初选还没结束"]

    page = app.page
    assert page.results.isHidden()
    app.bench.tries = [t(), t(LANDED, ok, took=0.06)]
    app.bench.changed.emit()
    shown = [[cell.text() for cell in cells] for line, cells in page.results.rows if not line.isHidden()]
    assert not page.results.isHidden() and page.blank.isHidden() and len(page.results.rows) == KEEP
    assert [(row[0], row[2], row[3]) for row in shown] == [("20:05:01", "不在冷却", "等着换"), ("20:05:01", "不在冷却", "换到了，0.06 秒")]
