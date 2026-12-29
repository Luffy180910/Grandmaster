"""运行日志：程序做了什么、出了什么错，写在本机的一个文件里。

写成 ``ERROR`` 的就是「出错了」，``services/feedback.py`` 看到会截图存一份，所以本来就会有的情况（没连上网、客户端刚好关了）
不要用它。接住了的报错用 :func:`unexpected`，它会分。只写状态和报错，不写别人的名字和编号。
"""

from __future__ import annotations

import faulthandler
import logging
import sys
import threading
import time
from logging.handlers import RotatingFileHandler
from pathlib import Path

log = logging.getLogger("grandmaster")
log.addHandler(logging.NullHandler())  # 没有 start 过（测试、命令行）时不往屏幕上写

MAX_BYTES = 1_000_000  # 写满一个换一个，最多留两个
LOG, OLD, CRASH = "log.txt", "log.txt.1", "crash.txt"
CRASH_TAIL = 6000
REPEAT_S = 60.0  # 同一个错误隔这么久才再写一次：定时器里的一秒能报几十次，会把前面有用的都挤掉

_crash_file = None  # 要一直开着：程序崩掉的那一刻由系统直接往里写


def unexpected(doing: str, exc: BaseException) -> None:
    """接住了的报错。连不上、超时、文件被占着（都是 ``OSError``，requests 的也是）是常有的事，只写一行；别的多半是代码有问题。"""
    if isinstance(exc, OSError):
        log.warning("%s：%s", doing, exc.__class__.__name__)
    else:
        log.error("%s时出错", doing, exc_info=exc)


def same(record: logging.LogRecord) -> str:
    """认是不是同一个错误：报错看是哪一行，带参数的 ERROR 看模板和行号，别的看写了什么。"""
    error, tb = record.exc_info[1:] if record.exc_info else (None, None)
    if error is None:
        if record.levelno >= logging.ERROR and record.args:
            return f"{Path(record.pathname).name}:{record.lineno} {record.msg}"
        return record.getMessage()
    while tb is not None and tb.tb_next is not None:
        tb = tb.tb_next
    place = f"{Path(tb.tb_frame.f_code.co_filename).name}:{tb.tb_lineno}" if tb is not None else ""
    return f"{error.__class__.__name__} {place}"


class _NoRepeats(logging.Filter):
    def __init__(self) -> None:
        super().__init__()
        self._last: dict[str, float] = {}

    def filter(self, record: logging.LogRecord) -> bool:
        if record.levelno < logging.WARNING:
            return True
        key, now = same(record), time.monotonic()
        if now - self._last.get(key, -REPEAT_S) < REPEAT_S:
            return False
        self._last[key] = now
        return True


def start(folder: Path) -> bool:
    """开始记，返回上一次是不是崩掉的。写不了文件就算了，不影响使用。"""
    global _crash_file
    try:
        folder.mkdir(parents=True, exist_ok=True)
        handler = RotatingFileHandler(folder / LOG, maxBytes=MAX_BYTES, backupCount=1, encoding="utf-8")
    except OSError:
        return False
    handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(message)s"))
    log.addHandler(handler)
    log.addFilter(_NoRepeats())
    log.setLevel(logging.INFO)
    sys.excepthook = lambda *exc: log.error("没接住的报错", exc_info=exc)
    threading.excepthook = lambda args: log.error(
        "线程 %s 里没接住的报错", args.thread.name if args.thread else "?",
        exc_info=(args.exc_type, args.exc_value, args.exc_traceback))
    text = ""
    try:
        crash = folder / CRASH
        if crash.exists() and (text := crash.read_text(encoding="utf-8", errors="replace").strip()):
            log.warning("上一次没有正常关掉，系统报的错：\n%s", text[-CRASH_TAIL:])
        _crash_file = open(crash, "w", encoding="utf-8")
        faulthandler.enable(_crash_file)
    except (OSError, RuntimeError):
        pass
    return bool(text)


def stop() -> None:
    """正常关掉。系统有时会写一些没让程序崩掉的错，到这里还活着就都不算。"""
    log.info("关掉了")
    if _crash_file is not None:
        faulthandler.disable()
        _crash_file.truncate(0)


def recent(folder: Path, limit: int) -> str:
    """最近的日志，最多这么多字节，从整行开始。没有时是空的。"""
    data = b""
    for name in (OLD, LOG):
        try:
            data += (folder / name).read_bytes()
        except OSError:
            pass
    if len(data) > limit:
        data = data[-limit:].partition(b"\n")[2]
    return data.decode("utf-8", errors="replace").replace("\r\n", "\n")  # Windows 的换行再存一次会变成两个
