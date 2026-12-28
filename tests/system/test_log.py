"""运行日志：没接住的报错也要留下来。"""

import logging
import sys
import threading
from types import SimpleNamespace

import pytest

from grandmaster.system import log as mod


@pytest.fixture()
def started(tmp_path, monkeypatch):
    import faulthandler

    monkeypatch.setattr(sys, "excepthook", sys.excepthook)
    monkeypatch.setattr(threading, "excepthook", threading.excepthook)
    for name in ("enable", "disable"):
        monkeypatch.setattr(faulthandler, name, lambda *a, **k: None)  # pytest 自己也在用
    before, filters = list(mod.log.handlers), list(mod.log.filters)
    (tmp_path / mod.CRASH).write_text("Windows fatal exception: access violation", encoding="utf-8")
    assert mod.start(tmp_path)
    yield tmp_path
    for handler in [h for h in mod.log.handlers if h not in before]:
        mod.log.removeHandler(handler)
        handler.close()
    mod.log.filters[:] = filters
    mod.log.setLevel(logging.NOTSET)
    mod._crash_file.close()


def test_keeps_errors_nobody_caught(started):
    try:
        raise ValueError("主线程的")
    except ValueError:
        sys.excepthook(*sys.exc_info())
    t = threading.Thread(target=lambda: 1 / 0)
    t.start()
    t.join()
    text = mod.recent(started, 100_000)
    assert "ValueError: 主线程的" in text and "ZeroDivisionError" in text
    assert "access violation" in text and (started / mod.CRASH).read_text(encoding="utf-8") == ""  # 上次崩溃的只写一遍


def test_the_same_error_is_written_once_a_minute(started, monkeypatch):
    now = [1000.0]
    monkeypatch.setattr(mod, "time", SimpleNamespace(monotonic=lambda: now[0]))
    for doing in ("看画面", "看画面", "读战绩"):
        try:
            {}["没有"]
        except KeyError as exc:
            mod.unexpected(doing, exc)
    for text_read in ("甲", "乙"):
        mod.log.error("没认出来：%s", text_read)
    mod.unexpected("读客户端", ConnectionError("https://127.0.0.1/别人的编号"))
    now[0] += mod.REPEAT_S
    mod.log.error("别的")
    text = mod.recent(started, 100_000)
    assert text.count("KeyError") == 1 and text.count("没认出来：") == 1
    assert "WARNING 读客户端：ConnectionError" in text and "编号" not in text and "ERROR 别的" in text


def test_a_normal_exit_is_not_a_crash(started):
    mod._crash_file.write("Windows fatal exception: code 0x8001010d")  # 系统报了错，但程序没有崩
    mod._crash_file.flush()
    mod.stop()
    assert (started / mod.CRASH).read_text(encoding="utf-8") == ""


def test_recent_starts_on_a_whole_line(tmp_path):
    assert mod.recent(tmp_path, 100) == ""
    (tmp_path / mod.OLD).write_bytes("第一行\r\n第二行\r\n".encode())  # Windows 上写出来的是这样
    (tmp_path / mod.LOG).write_bytes("第三行\r\n".encode())
    assert mod.recent(tmp_path, 1000) == "第一行\n第二行\n第三行\n"
    assert mod.recent(tmp_path, 25) == "第二行\n第三行\n"


def test_worker_errors_are_written_down(caplog):
    from grandmaster.services.workers import Workers

    workers = Workers()
    with caplog.at_level(logging.ERROR, "grandmaster"):
        workers.poll.submit(lambda: 1 / 0)
        workers.shutdown()
        workers.poll.shutdown(wait=True)
    assert "ZeroDivisionError" in caplog.text
