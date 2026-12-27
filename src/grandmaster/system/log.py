"""运行日志：程序做了什么、出了什么错，写在本机的一个文件里，记问题时一起带上（``services/feedback.py``）。

只写状态和报错，不写别人的名字和编号。程序没有控制台，没接住的报错以前直接就没了，现在也进这里。
"""

from __future__ import annotations

import faulthandler
import logging
import sys
import threading
from logging.handlers import RotatingFileHandler
from pathlib import Path

log = logging.getLogger("grandmaster")
log.addHandler(logging.NullHandler())  # 没有 start 过（测试、命令行）时不往屏幕上写

MAX_BYTES = 1_000_000  # 写满一个换一个，最多留两个
LOG, OLD, CRASH = "log.txt", "log.txt.1", "crash.txt"
CRASH_TAIL = 6000

_crash_file = None  # 要一直开着：程序崩掉的那一刻由系统直接往里写


def start(folder: Path) -> None:
    """开始记。写不了文件就算了，不影响使用。"""
    global _crash_file
    try:
        folder.mkdir(parents=True, exist_ok=True)
        handler = RotatingFileHandler(folder / LOG, maxBytes=MAX_BYTES, backupCount=1, encoding="utf-8")
    except OSError:
        return
    handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(message)s"))
    log.addHandler(handler)
    log.setLevel(logging.INFO)
    sys.excepthook = lambda *exc: log.error("没接住的报错", exc_info=exc)
    threading.excepthook = lambda args: log.error(
        "线程 %s 里没接住的报错", args.thread.name if args.thread else "?",
        exc_info=(args.exc_type, args.exc_value, args.exc_traceback))
    try:
        crash = folder / CRASH
        if crash.exists() and (text := crash.read_text(encoding="utf-8", errors="replace").strip()):
            log.error("上一次运行时系统报的错：\n%s", text[-CRASH_TAIL:])
        _crash_file = open(crash, "w", encoding="utf-8")  # noqa: SIM115
        faulthandler.enable(_crash_file)
    except (OSError, RuntimeError):
        pass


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
