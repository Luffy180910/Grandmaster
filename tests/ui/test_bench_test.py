"""替补席测试页：替补席上的英雄每人一个按钮，冷却中的点了先排上，结果列在下面。"""

import time

import pytest

pytest.importorskip("PySide6")

from hexaram.config import Settings  # noqa: E402
from hexaram.game.lcu import ChampSelectState, SwapReply  # noqa: E402
from hexaram.services.bench_test import (  # noqa: E402
    CANCELLED, FINAL, GONE, KEEP, LANDED, LEFT, NOT_CUSTOM, OFFLINE, TOO_LATE, Try,
)


@pytest.fixture()
def app(qapp, mini_dir, tmp_path):
    from hexaram.services.controller import Controller
    from hexaram.ui.theme import Theme
    from hexaram.ui.window import MainWindow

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

    c.window, c.page, c.clicked, c.room = w, w.bench_test, clicked, room
    yield c
    c.shutdown()
    w.close()


def test_every_state_says_what_to_do(app):
    page, seen = app.page, []
    for args in ((None,), (False, (1, 2)), (True, (), False), (True, ()), (True, (1, 2))):
        app.room(*args)
        seen.append(page.verdict.text())
        assert len(page.slots) == (2 if args == (True, (1, 2)) else 0), args  # 匹配到的对局里没有按钮可点
        assert page.note.isHidden() is (not page.slots)
    assert seen == ["等你进自定义房间的选人", "这一局是匹配到的，不能用", "这个房间没有替补席", "替补席上还没有英雄", "替补席上有 2 个英雄"]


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
    """排上的那个写着还有几秒换，按钮变成取消；别的不变。"""
    ids = sorted(app.dataset.champions)[:3]
    bench, now = app.bench, time.monotonic()
    app.room(True, ids)
    bench._seen = {ids[0]: now - 60, ids[1]: now - 1, ids[2]: now - 1}
    bench.changed.emit()
    slots = app.page.slots
    assert [s.button.text() for s in slots] == ["换"] * 3
    assert slots[0].cooling.text() == "冷却过了" and slots[1].cooling.text().startswith("冷却还剩 ")
    bench.tries = [Try(ids[1], "20:05:01", False, 2.0, now)]
    bench.changed.emit()
    assert [s.button.text() for s in slots] == ["换", "取消", "换"]
    assert slots[1].cooling.text().endswith(" 秒后换") and slots[2].cooling.text().startswith("冷却还剩 ")
    bench.tries = [Try(ids[0], "20:05:01", False, 0.0, now)]
    bench.changed.emit()
    assert [s.cooling.text() for s in slots][0] == "正在换" and slots[1].button.text() == "换"
    app.room(True, ids, phase="BAN_PICK")
    assert [s.cooling.text() for s in app.page.slots] == ["初选完就换", "初选中", "初选中"]


def test_results(app):
    from hexaram.ui.pages.aram.bench_test import result_text, when_text

    t = lambda end="", reply=None, **k: Try(1, "20:05:01", k.pop("early", False), k.pop("cooling", 0.0), 0.0, 1, 0.0, reply, end, **k)  # noqa: E731
    ok = SwapReply(True, 204)
    for one, text in (
            (t(), "等着换"), (t(reply=ok), "等着换"),
            (t(LANDED, ok, took=3.041, from_lock=True), "换到了，开始冷却以后 3.04 秒"),
            (t(LANDED, ok, took=0.06), "换到了，点了以后 0.06 秒"),
            (t(CANCELLED, ok), "取消了"), (t(GONE), "替补席上没有它了"), (t(LEFT), "选人结束了"),
            (t(TOO_LATE, ok), "没换到，客户端一直回应成功"),
            (t(TOO_LATE, SwapReply(True, 500, "on cooldown")), "没换到，客户端不让换（on cooldown）"),
            (t(TOO_LATE, SwapReply(True, 404)), "没换到，客户端不让换（404）"),
            (t(NOT_CUSTOM, SwapReply(False)), "客户端说不是自定义房间，没有发"),
            (t(OFFLINE, SwapReply(False, message="Timeout")), "没连上客户端（Timeout）")):
        assert result_text(one) == text
    assert [when_text(x) for x in (t(cooling=1.84), t(), t(cooling=1.0, early=True))] == ["冷却还剩 1.8 秒", "冷却过了", "初选还没结束"]

    page = app.page
    assert page.results.isHidden()
    app.bench.tries = [t(), t(LANDED, ok, took=0.06)]
    app.bench.changed.emit()
    shown = [[cell.text() for cell in row] for row in page.cells if not row[0].isHidden()]
    assert not page.results.isHidden() and len(page.cells) == KEEP
    assert [(row[0], row[3], row[4]) for row in shown] == [("20:05:01", "1 次", "等着换"), ("20:05:01", "1 次", "换到了，点了以后 0.06 秒")]


def test_only_in_test_builds(app):
    """从源码运行和试用版里有这一页，正式版里没有。"""
    import subprocess
    import sys
    from pathlib import Path

    from hexaram.ui.modes import BENCH_TEST, MODE_PAGES

    assert BENCH_TEST in MODE_PAGES["aram"] and not app.window.sidebar.nav_buttons[BENCH_TEST].isHidden()
    code = ("from hexaram import version; version.app_version = lambda: '{}'\n"
            "from hexaram.ui.modes import BENCH_TEST, MODE_PAGES; print(BENCH_TEST in MODE_PAGES['aram'])")
    src = str(Path(__file__).resolve().parents[2] / "src")
    for name, there in (("0.24.30", "False"), ("0.24.30-trial.131", "True")):
        done = subprocess.run([sys.executable, "-c", f"import sys; sys.path.insert(0, {src!r})\n" + code.format(name)],
                              capture_output=True, text=True)
        assert done.stdout.strip() == there, (name, done.stderr)
