"""运行日志：没接住的报错也要留下来。"""

import logging
import sys
import threading

import pytest

from grandmaster.system import log as mod


@pytest.fixture()
def started(tmp_path, monkeypatch):
    import faulthandler

    monkeypatch.setattr(sys, "excepthook", sys.excepthook)
    monkeypatch.setattr(threading, "excepthook", threading.excepthook)
    monkeypatch.setattr(faulthandler, "enable", lambda *a, **k: None)  # pytest 自己也在用
    before = list(mod.log.handlers)
    (tmp_path / mod.CRASH).write_text("Windows fatal exception: access violation", encoding="utf-8")
    mod.start(tmp_path)
    yield tmp_path
    for handler in [h for h in mod.log.handlers if h not in before]:
        mod.log.removeHandler(handler)
        handler.close()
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
