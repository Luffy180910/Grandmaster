"""出错记录：什么算出错、什么时候存、存了什么、没存什么。"""

import json
import logging
import time
from types import SimpleNamespace

import pytest

pytest.importorskip("PySide6")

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
def c(controller, mini_dir):
    controller.data.load(mini_dir)
    return controller


def capture(c, what="试一下", **how):
    n = len(c.feedback.reports.items)
    c.feedback.capture(what, **how)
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
    c.coach.simulate("金色甲 金色乙 金色丙")
    report, _folder, state = capture(c, "有 1 张海克斯没认出来")
    assert report.what == "有 1 张海克斯没认出来" and report.where == "大乱斗游戏中"
    assert state["client"]["live"]["level"] == 9 and state["aram"]["champion_name"] == "强英雄"
    assert [x["name"] for x in state["aram"]["selection"]["cards"]] == ["金色甲", "金色乙", "金色丙"]
    assert not [k for k, v in state.items() if isinstance(v, dict) and "error" in v and k != "updates"]


def test_nothing_about_other_people(c, caplog):
    c.keep_log()
    with caplog.at_level(logging.INFO, "grandmaster"):
        in_game(c)
        c.players.changed.emit()
        _report, folder, _state = capture(c)
    assert "客户端：" in caplog.text and "队友对手：" in caplog.text
    written = caplog.text + "".join(p.read_text(encoding="utf-8") for p in folder.parent.rglob("*") if p.suffix in (".json", ".txt"))
    for secret in (SECRET_ID, SECRET_NAME, c.settings.motto):
        assert secret not in written


def test_the_log_does_not_repeat_itself(c, caplog):
    c.keep_log()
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


def test_only_the_game_is_on_the_picture(c, monkeypatch):
    from PIL import Image

    window, told, taken = Rect(10, 20, 64, 36), [], []
    monkeypatch.setattr(mod, "grab", lambda rect: taken.append(rect) or Image.new("RGB", (rect.width, rect.height)))
    c.feedback.captured.connect(told.append)
    monkeypatch.setattr(mod, "game_in_front", lambda: window)
    _report, folder, _state = capture(c)
    assert taken == [window] and (folder / "screen.jpg").exists() and not told  # 自动存的不打扰人
    capture(c, by_hand=True)
    assert told == [window]
    monkeypatch.setattr(mod, "game_in_front", lambda: None)  # 最前面是别的程序
    _report, folder, state = capture(c, by_hand=True)
    assert len(taken) == 2 and len(told) == 1 and "不是游戏" in state["screen"] and not (folder / "screen.jpg").exists()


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


def test_takes_recent_scans_along(c):
    import os

    folder = c.scan.debug_dir()
    folder.mkdir(parents=True)
    for name in ("new", "old"):
        (folder / f"{name}.jpg").write_bytes(b"x")
        (folder / f"{name}.txt").write_text("读数", encoding="utf-8")
    os.utime(folder / "old.jpg", (1, 1))
    _report, out, _state = capture(c)
    assert sorted(p.name for p in out.glob("scan-*")) == ["scan-new.jpg", "scan-new.txt"]


# ---------------------------------------------------------------------- 自己发现出错
@pytest.fixture()
def watched(c):
    c.feedback.watch()
    yield c
    c.feedback.stop()


def saved(c) -> list[str]:
    """等排着的都存完，早的在前。"""
    wait_for(lambda: False, 0.05)
    assert wait_for(lambda: not c.feedback.saving)
    return [r.what for r in reversed(c.feedback.reports.items)]


def boom() -> None:
    raise ValueError("算错了")


def test_an_error_in_any_thread_saves_a_report(watched):
    watched.workers.poll.submit(boom)
    assert wait_for(lambda: watched.feedback.reports.items)
    assert saved(watched) == ["后台任务出错：ValueError: 算错了"]
    folder = watched.feedback.reports.path(watched.feedback.reports.items[0].id)
    assert json.loads((folder / "state.json").read_text(encoding="utf-8"))["screen"]


def test_the_same_error_is_saved_once_and_not_too_many_at_a_time(watched, monkeypatch):
    now = [1000.0]
    monkeypatch.setattr(mod, "time", SimpleNamespace(monotonic=lambda: now[0], time=time.time))  # 只换它自己的，等待还要用真的
    tell = watched.feedback._on_failed
    tell("a", "甲")
    assert saved(watched) == ["甲"]
    now[0] += mod.GAP_S - 1
    tell("b", "乙")
    assert saved(watched) == ["甲"]  # 刚存过
    now[0] += 2
    tell("a", "甲")
    assert saved(watched) == ["甲"]  # 同一个
    tell("b", "乙")
    assert saved(watched) == ["甲", "乙"]
    now[0] += mod.SAME_S
    tell("a", "甲")
    assert saved(watched) == ["甲", "乙", "甲"]


def test_being_offline_or_switched_off_is_not_an_error(watched):
    from grandmaster.system.log import log, unexpected

    unexpected("读客户端", ConnectionError("连不上"))
    log.warning("小事")
    assert saved(watched) == []
    watched.settings.error_reports = False
    log.error("大事")
    assert saved(watched) == []


def test_a_crash_last_time_is_saved_too(c):
    c.feedback.watch(crashed=True)
    assert wait_for(lambda: c.feedback.reports.items) and saved(c) == [mod.CRASHED]
    c.shutdown()
    logging.getLogger("grandmaster").error("关掉以后的")
    assert saved(c) == [mod.CRASHED]


def test_trouble_while_saving_does_not_save_again(watched, monkeypatch):
    monkeypatch.setattr(mod, "write_json", lambda *a: boom())
    watched.feedback.capture("甲")
    assert saved(watched) == ["甲"] and "算错了" in watched.feedback.message


def test_cards_that_stay_unread_are_an_error(watched, monkeypatch):
    from grandmaster.vision.aram.scanner import ScanResult, Slot

    now, scan = [1000.0], watched.scan
    monkeypatch.setattr("grandmaster.services.aram.scan_service.time", SimpleNamespace(time=lambda: now[0]))

    def look(seconds: float, *slots: Slot) -> None:
        for _ in range(int(seconds * 10)):
            now[0] += 0.1
            scan.on_result(ScanResult(Rect(0, 0, 1600, 900), slots, 5.0))

    unread, covered = Slot(True, None, ("尖瑞发朋家",)), Slot(False, None)
    look(1.5, unread)  # 刚翻开
    look(0.5)
    look(5, unread, covered)  # 被计分板挡着
    assert saved(watched) == []
    look(5, unread, unread)
    assert saved(watched) == ["有 2 张海克斯没认出来，读到的是：尖瑞发朋家；尖瑞发朋家"]


def test_a_phrase_windows_refused_is_an_error(watched, monkeypatch):
    from grandmaster.services import quick_chat as chat

    monkeypatch.setattr(chat, "type_line", lambda *a: "游戏不在最前面，没有发")
    watched.chat._send(chat.GAME, "你好", None)
    assert saved(watched) == []
    monkeypatch.setattr(chat, "type_line", lambda *a: chat.BLOCKED)
    watched.chat._send(chat.GAME, "你好", None)
    assert saved(watched) == [f"快捷短语：{chat.BLOCKED}"]
