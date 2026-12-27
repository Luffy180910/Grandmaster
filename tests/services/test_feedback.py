"""记问题：存了什么、没存什么，什么时候截屏，怎么传。"""

import json
import logging

import pytest

pytest.importorskip("PySide6")

from grandmaster.config import Settings  # noqa: E402
from grandmaster.data.feedback.cloud import CloudError  # noqa: E402
from grandmaster.game.lcu import Seat  # noqa: E402
from grandmaster.game.live import LiveState  # noqa: E402
from grandmaster.geometry import Rect  # noqa: E402
from grandmaster.services import feedback as mod  # noqa: E402
from grandmaster.services.aram.players import DONE, Found  # noqa: E402
from grandmaster.services.models import ClientSnapshot  # noqa: E402
from tests.helpers import wait_for  # noqa: E402

LIVE = LiveState("KIWI", 300.0, "强英雄", "", 9, (3157,), True)
SECRET_ID, SECRET_NAME = "puuid-of-someone-else", "别人的名字"


@pytest.fixture()
def c(qapp, mini_dir, tmp_path, monkeypatch):
    from grandmaster.services.controller import Controller

    monkeypatch.setattr(mod, "app_data_dir", lambda: tmp_path / "app")
    monkeypatch.setattr(mod, "app_config_dir", lambda: tmp_path / "config")
    settings = Settings(data_dir=str(tmp_path / "data"), auto_update_data=False, auto_update_app=False, ocr_backend="none")
    settings.save = lambda *a, **k: None
    c = Controller(settings)
    monkeypatch.setattr(c.scan, "debug_dir", lambda: tmp_path / "scan-debug")
    c.data.load(mini_dir)
    yield c
    c.shutdown()


def capture(c, **how):
    n = len(c.feedback.reports.items)
    c.feedback.capture(**how)
    assert wait_for(lambda: not c.feedback.saving and len(c.feedback.reports.items) > n)
    report = c.feedback.reports.items[0]
    folder = c.feedback.reports.path(report.id)
    return report, folder, json.loads((folder / "state.json").read_text(encoding="utf-8"))


def in_game(c) -> None:
    seats = (Seat(SECRET_ID, 2, True), Seat("", 3, False, True))
    c.game.apply(ClientSnapshot(lcu_connected=True, phase="InProgress", queue_id=2400, live=LIVE, seats=seats))
    c.players._found[SECRET_ID] = Found(DONE, SECRET_NAME)


def test_writes_what_was_going_on(c):
    in_game(c)
    c.simulate("金色甲 金色乙 金色丙")
    report, _folder, state = capture(c, note="  推荐的不对 ")
    assert report.note == "推荐的不对" and report.where == "大乱斗游戏中" and not report.sent
    assert state["client"]["live"]["level"] == 9 and state["aram"]["champion_name"] == "强英雄"
    assert [x["name"] for x in state["aram"]["selection"]["cards"]] == ["金色甲", "金色乙", "金色丙"]
    assert not [k for k, v in state.items() if isinstance(v, dict) and "error" in v and k != "updates"]


def test_nothing_about_other_people(c, caplog):
    from grandmaster.services.feedback_state import follow

    follow(c)
    with caplog.at_level(logging.INFO, "grandmaster"):
        in_game(c)
        c.players.changed.emit()
        _report, folder, _state = capture(c)
    c.feedback.set_token("my-cnb-token")
    capture(c)
    assert "客户端：" in caplog.text and "队友对手：" in caplog.text
    written = caplog.text + "".join(p.read_text(encoding="utf-8") for p in folder.parent.rglob("*") if p.suffix in (".json", ".txt"))
    for secret in (SECRET_ID, SECRET_NAME, "my-cnb-token", c.settings.motto):
        assert secret not in written


def test_the_log_does_not_repeat_itself(c, caplog):
    from grandmaster.services.feedback_state import follow

    follow(c)
    with caplog.at_level(logging.INFO, "grandmaster"):
        for _ in range(3):
            c.game.apply(ClientSnapshot())
            c.statusChanged.emit("ocr", "截屏识别已关闭")
        c.game.apply(ClientSnapshot(lcu_connected=True, lcu_message="客户端已连接"))
        c.game.apply(ClientSnapshot())
    assert caplog.text.count("lcu：未连接客户端") == 2 and caplog.text.count("截屏识别已关闭") == 1


def test_a_broken_part_does_not_lose_the_rest(c, monkeypatch):
    monkeypatch.setattr(type(c.scan), "diagnostics", lambda self: 1 / 0)
    c.feedback.own_windows = lambda: 1 / 0
    _report, _folder, state = capture(c)
    assert "ZeroDivisionError" in state["scan"]["error"] and "ZeroDivisionError" in state["windows"]["error"]
    assert state["client"]["phase"] is None


def test_the_screen_is_taken_only_with_the_hotkey_and_only_of_the_game(c, monkeypatch):
    from PIL import Image

    window, told, taken = Rect(10, 20, 64, 36), [], []
    monkeypatch.setattr(mod, "grab", lambda rect: taken.append(rect) or Image.new("RGB", (rect.width, rect.height)))
    c.feedback.captured.connect(told.append)
    monkeypatch.setattr(mod, "game_in_front", lambda: window)
    _report, folder, _state = capture(c)
    assert not taken and not told and not (folder / "screen.jpg").exists()
    _report, folder, _state = capture(c, screen=True)
    assert taken == [window] and told == [window] and (folder / "screen.jpg").exists()
    monkeypatch.setattr(mod, "game_in_front", lambda: None)  # 最前面是别的程序
    _report, folder, state = capture(c, screen=True)
    assert len(taken) == 1 and "不是游戏" in state["screen"] and not (folder / "screen.jpg").exists()


def test_other_programs_are_not_the_game(monkeypatch):
    from grandmaster.system.windows import Foreground, WindowInfo

    rect, open_windows = Rect(0, 0, 8, 8), {"RiotWindowClass": WindowInfo(Rect(1, 1, 8, 8), False)}
    monkeypatch.setattr(mod, "window_info", open_windows.get)
    monkeypatch.setattr(mod, "foreground_window", lambda: Foreground(7, rect))
    monkeypatch.setattr(mod, "process_ids", lambda name: [9])
    assert mod.game_in_front() is None
    monkeypatch.setattr(mod, "process_ids", lambda name: [7])
    assert mod.game_in_front() == rect  # 云顶
    open_windows["RCLIENT"] = WindowInfo(Rect(2, 2, 8, 8), True)
    assert mod.game_in_front() == Rect(2, 2, 8, 8)


def test_takes_recent_scans_along(c, tmp_path):
    import os

    folder = tmp_path / "scan-debug"
    folder.mkdir()
    for name in ("new", "old"):
        (folder / f"{name}.jpg").write_bytes(b"x")
        (folder / f"{name}.txt").write_text("读数", encoding="utf-8")
    os.utime(folder / "old.jpg", (1, 1))
    _report, out, _state = capture(c)
    assert sorted(p.name for p in out.glob("scan-*")) == ["scan-new.jpg", "scan-new.txt"]


def test_uploads_one_by_one_and_stops_at_a_problem(c, monkeypatch):
    sent, broken = [], []

    class FakeCloud:
        def __init__(self, repo, token) -> None:
            assert repo == c.settings.feedback_repo and token == "t"

        def upload(self, tag, title, body, package) -> None:
            if broken:
                raise CloudError("连不上 CNB")
            sent.append((tag, title, package.stat().st_size > 0))

    monkeypatch.setattr(mod, "Cloud", FakeCloud)
    c.feedback.set_token(" t ")
    first, *_ = capture(c, note="第一个\n细节")
    second, *_ = capture(c)
    broken.append(1)
    c.feedback.upload()
    assert wait_for(lambda: not c.feedback.sending) and c.feedback.message == "连不上 CNB" and len(c.feedback.waiting) == 2
    broken.clear()
    c.feedback.upload()
    assert wait_for(lambda: not c.feedback.waiting) and c.feedback.message == "都传上去了"
    assert [(tag, ok) for tag, _t, ok in sent] == [(first.id, True), (second.id, True)]
    assert sent[0][1] == "第一个（没在打）" and sent[1][1].startswith("还没写说明")
    c.feedback.write_note(first.id, "补充")
    assert [r.id for r in c.feedback.waiting] == [first.id]
