"""替补席测试页：替补席上的英雄每人一个按钮，点一下发一次，结果列在下面。"""

import pytest

pytest.importorskip("PySide6")

from hexaram.config import Settings  # noqa: E402
from hexaram.game.lcu import ChampSelectState, SwapReply  # noqa: E402
from hexaram.services.bench_test import KEEP, Try  # noqa: E402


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

    def room(custom: bool | None, bench=(), enabled: bool = True) -> None:
        c.bench.custom = custom
        c.bench.session = ChampSelectState(0, 9, (), tuple(bench), enabled, 0) if custom is not None else None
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


def test_results(app):
    from hexaram.ui.pages.aram.bench_test import reply_text, result_text, when_text

    t = lambda **k: Try(1, "20:05:01", k.pop("cooling", 0.0), 0.0, **k)  # noqa: E731
    ok, no = SwapReply(True, 204), SwapReply(True, 500, "on cooldown")
    for one, reply, result in (
            (t(), "等回应", "在看"), (t(reply=ok, answered_ms=30), "成功，30 毫秒", "在看"),
            (t(reply=ok, answered_ms=30, landed_ms=45, over=True), "成功，30 毫秒", "换到了，45 毫秒"),
            (t(reply=ok, answered_ms=30, over=True), "成功，30 毫秒", "没换到"),
            (t(reply=no, answered_ms=9, over=True), "不让换（500），9 毫秒", "on cooldown"),
            (t(reply=SwapReply(True, 404), answered_ms=9, over=True), "不让换（404），9 毫秒", "没换到"),
            (t(reply=SwapReply(False), over=True), "没有发", "客户端说不是自定义房间"),
            (t(reply=SwapReply(False, message="Timeout"), over=True), "没有发", "没连上客户端（Timeout）"),
            (t(over=True), "等回应", "没换到")):
        assert (reply_text(one), result_text(one)) == (reply, result)
    assert (when_text(t(cooling=1.84)), when_text(t())) == ("冷却还剩 1.8 秒", "冷却过了以后")

    page = app.page
    assert page.results.isHidden()
    app.bench.tries = [t(reply=ok, landed_ms=45, over=True), t()]
    app.bench.changed.emit()
    shown = [[cell.text() for cell in row] for row in page.cells if not row[0].isHidden()]
    assert not page.results.isHidden() and len(page.cells) == KEEP
    assert [(row[0], row[4]) for row in shown] == [("20:05:01", "换到了，45 毫秒"), ("20:05:01", "在看")]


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
