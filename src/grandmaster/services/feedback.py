"""程序自己发现出错时，马上把当时的画面、状态和日志存一份在本机，不上传；要分析时由作者自己发出去。

日志里写成 ``ERROR`` 的就算出错（``system/log.py``）。程序看不出来的问题，例如推荐得不对、面板挡住了东西，
在游戏或客户端里按热键也能存一份。
"""

from __future__ import annotations

import logging
import shutil
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

from PySide6.QtCore import QObject, Qt, Signal

from grandmaster.config import Settings, app_data_dir
from grandmaster.data.reports import LOG, STATE, Report, Reports, write_json
from grandmaster.game.tft_client import GAME_EXE, LAUNCHER_EXE
from grandmaster.geometry import Rect
from grandmaster.services.feedback_state import where
from grandmaster.services.game_watcher import GameWatcher
from grandmaster.services.workers import Workers
from grandmaster.system.log import log, recent, same
from grandmaster.system.process import process_ids
from grandmaster.system.windows import CLIENT_WINDOW_CLASS, GAME_WINDOW_CLASS, foreground_window, window_info
from grandmaster.vision.capture import grab

LOG_BYTES = 200_000  # 带上最近这么多日志
SCANS, SCAN_AGE_S = 6, 15 * 60  # 识别的排查截图带上最近几张、多久以内的
GAP_S, SAME_S = 10.0, 600.0  # 自动存的两份至少隔多久；同一个错误隔多久才再存
BY_HAND = "按热键记的"
CRASHED = "上一次用的时候程序崩了"


@dataclass(frozen=True)
class OwnWindows:
    """自己开着的窗口，由界面给（``ui/own_windows.py``）。游戏截图里没有它们：都设成了不被截屏。"""

    info: dict = field(default_factory=dict)  # 每个窗口在哪、屏幕缩放多少
    pictures: dict[str, Callable[[Path], object]] = field(default_factory=dict)  # 文件名 → 存到哪


class _Listener(logging.Handler):
    """日志里出现错误就告诉 Feedback。在哪个线程里都可能叫到。"""

    def __init__(self, tell: Callable[[str, str], None]) -> None:
        super().__init__(logging.ERROR)
        self.tell = tell

    def emit(self, record: logging.LogRecord) -> None:
        text = record.getMessage()
        error = record.exc_info[1] if record.exc_info else None
        if error is not None:
            text = f"{text}：{error.__class__.__name__}: {error}"
        try:
            self.tell(same(record), text[:300])
        except RuntimeError:  # 正在退出，Qt 那边已经没了
            pass


class Feedback(QObject):
    hotkeyPressed = Signal()  # 可从任意线程发出
    failed = Signal(str, str)  # 出错了：认是不是同一个错误的、写给人看的。可从任意线程发出
    changed = Signal()  # 多了、清掉了、打包好了
    captured = Signal(object)  # 用热键记好了：当时最前面那个窗口在哪（Rect）

    _written = Signal(object, object, str)  # Report、按热键时窗口在哪 Rect | None、没存成的原因
    _packed = Signal(object, str)  # 打包好的文件 Path | None、没打包成的原因

    def __init__(self, settings: Settings, workers: Workers, game: GameWatcher, describe: Callable[[], dict],
                 scans: Callable[[], Path], parent: QObject | None = None) -> None:
        """describe：读出当时的状态（``feedback_state.py``）；scans：识别的排查截图存在哪个文件夹。"""
        super().__init__(parent)
        self.settings, self.workers, self.game, self.describe, self.scans = settings, workers, game, describe, scans
        self.reports = Reports(app_data_dir() / "feedback")
        self.own_windows: Callable[[], OwnWindows] = OwnWindows  # 界面建好以后换成真的
        self.message = ""  # 没存成、没打包成的原因，写给玩家看
        self.packed: Path | None = None  # 最近一次打包好的
        self.saving = self.packing = False
        self._saved: dict[str, float] = {}  # 哪个错误什么时候存过
        self._last = -GAP_S
        self._listener = _Listener(self.failed.emit)
        self.hotkeyPressed.connect(lambda: self.capture(BY_HAND, by_hand=True))
        # 一定要排队：报错可能就出在画界面的时候，当场再画一遍会乱
        self.failed.connect(self._on_failed, Qt.QueuedConnection)
        self._written.connect(self._on_written)
        self._packed.connect(self._on_packed)

    def watch(self, crashed: bool = False) -> None:
        """开始盯着日志里的错误。crashed：上一次是崩掉的，也存一份，日志里有崩在哪。"""
        log.addHandler(self._listener)
        if crashed:
            log.error(CRASHED)

    def stop(self) -> None:
        log.removeHandler(self._listener)

    # ------------------------------------------------------------------ 存
    def _on_failed(self, key: str, what: str) -> None:
        now = time.monotonic()
        if (not self.settings.error_reports or self.saving or now - self._last < GAP_S
                or now - self._saved.get(key, -SAME_S) < SAME_S):
            return
        self._last = self._saved[key] = now
        self.capture(what)

    def capture(self, what: str, by_hand: bool = False) -> None:
        """最前面是游戏或客户端时，把它的画面也截下来。by_hand：按热键的，存好要说一声；自动存的不打扰人。"""
        if self.saving:
            return
        self.saving = True
        now = time.time()
        report = Report(self.reports.new_id(now), now, where(self.game.snapshot), what)
        state = self.describe()
        try:
            own = self.own_windows()
        except Exception as exc:  # noqa: BLE001  画不出来的可能正是有问题的那个窗口
            own = OwnWindows({"error": repr(exc)})
        state["windows"] = own.info
        log.info("存一份记录 %s：%s", report.id, what)
        self.workers.report.submit(self._write, report, state, own.pictures, by_hand, self.scans())

    def _write(self, report: Report, state: dict, pictures: dict, by_hand: bool, scans: Path) -> None:
        """后台线程。先截屏，画面随时会变。这里出错只写警告，写成错误的话又会来存一份。"""
        folder, window, shot, problem = self.reports.path(report.id), None, None, ""
        try:
            try:
                window = game_in_front()
                shot = grab(window) if window is not None else None
                state["screen"] = "截好了" if shot else "最前面的不是游戏，也不是客户端"
            except Exception as exc:  # noqa: BLE001  截不了也要把别的记下来
                state["screen"] = f"没截成：{exc!r}"
            folder.mkdir(parents=True, exist_ok=True)
            write_json(folder / STATE, state)  # 最要紧的先存，后面哪一步出错都还在
            (folder / LOG).write_text(recent(log_dir(), LOG_BYTES), encoding="utf-8")
            if shot is not None:
                shot.save(folder / "screen.jpg", "JPEG", quality=92)
            for name, save in pictures.items():
                save(folder / name)
            for path in _recent_scans(scans, report.at):
                shutil.copy2(path, folder / f"scan-{path.name}")
        except Exception as exc:  # noqa: BLE001
            log.warning("没有存全", exc_info=exc)
            problem = f"没有存全：{exc.__class__.__name__}: {exc}"
        self._written.emit(report, window if by_hand else None, problem)

    def _on_written(self, report: Report, window: Rect | None, problem: str) -> None:
        self.saving = False
        try:
            self.reports.add(report)
            self.message = problem
        except OSError as exc:
            self.message = f"没有存下来：{exc}"
        self.changed.emit()
        if window is not None:
            self.captured.emit(window)

    # ------------------------------------------------------------------ 打包、清掉
    def pack(self) -> None:
        """全部打包成一个文件，好发出去。"""
        if self.packing or not self.reports.items:
            return
        self.packing, self.packed = True, None
        self.workers.report.submit(self._pack, [r.id for r in self.reports.items])
        self.changed.emit()

    def _pack(self, ids: list[str]) -> None:
        """后台线程。"""
        try:
            self._packed.emit(self.reports.pack(ids, time.time()), "")
        except Exception as exc:  # noqa: BLE001
            log.warning("没打包成", exc_info=exc)
            self._packed.emit(None, f"没打包成：{exc.__class__.__name__}: {exc}")

    def _on_packed(self, package: Path | None, problem: str) -> None:
        self.packing, self.packed, self.message = False, package, problem
        self.changed.emit()

    def clear(self) -> None:
        if not self.packing:
            self.reports.clear()
            self.message = ""
            self.changed.emit()


def log_dir() -> Path:
    return app_data_dir() / "logs"


def game_in_front() -> Rect | None:
    """最前面的是英雄联盟的游戏、客户端或者云顶时，它在哪；是别的程序时返回 None，不截。"""
    for name in (GAME_WINDOW_CLASS, CLIENT_WINDOW_CLASS):
        found = window_info(name)
        if found is not None and found.foreground:
            return found.rect
    front = foreground_window()
    if front is not None and front.pid in [*process_ids(GAME_EXE), *process_ids(LAUNCHER_EXE)]:
        return front.rect
    return None


def _recent_scans(folder: Path, now: float) -> list[Path]:
    """刚才识别海克斯时存的排查截图和它们的说明。"""
    shots = [p for p in sorted(folder.glob("*.jpg"), reverse=True) if now - p.stat().st_mtime < SCAN_AGE_S][:SCANS]
    return [q for p in shots for q in (p, p.with_suffix(".txt")) if q.exists()]
