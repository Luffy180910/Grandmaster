"""自己用的时候碰到问题，当场记下来，以后传上去分析。

- 在游戏或客户端里按热键：连画面一起记，先不用写字，打完再补一句说明；
- 在设置的「反馈」里点：记当时的状态和自己的窗口，不截屏幕，免得截到别的程序。

记的东西先只存在本机（:mod:`grandmaster.data.feedback.reports`），点了上传才传到自己的私有仓库（``cloud``）。
"""

from __future__ import annotations

import shutil
import tempfile
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

from PySide6.QtCore import QObject, Signal

from grandmaster.config import Settings, app_config_dir, app_data_dir
from grandmaster.data.feedback.cloud import Cloud, CloudError
from grandmaster.data.feedback.reports import LOG, STATE, Report, Reports, pack, write_json
from grandmaster.game.tft_client import GAME_EXE, LAUNCHER_EXE
from grandmaster.geometry import Rect
from grandmaster.services.feedback_state import where
from grandmaster.services.game_watcher import GameWatcher
from grandmaster.services.workers import Workers
from grandmaster.system.log import log, recent
from grandmaster.system.process import process_ids
from grandmaster.system.windows import CLIENT_WINDOW_CLASS, GAME_WINDOW_CLASS, foreground_window, window_info
from grandmaster.vision.capture import grab

LOG_BYTES = 200_000  # 带上最近这么多日志
SCANS, SCAN_AGE_S = 6, 15 * 60  # 识别的排查截图带上最近几张、多久以内的


@dataclass(frozen=True)
class OwnWindows:
    """自己开着的窗口，由界面给（``ui/own_windows.py``）。游戏截图里没有它们：都设成了不被截屏。"""

    info: dict = field(default_factory=dict)  # 每个窗口在哪、屏幕缩放多少
    pictures: dict[str, Callable[[Path], object]] = field(default_factory=dict)  # 文件名 → 存到哪


class Feedback(QObject):
    hotkeyPressed = Signal()  # 可从任意线程发出
    changed = Signal()  # 多了、少了、改了，或者上传到哪一步了
    captured = Signal(object)  # 用热键记好了：当时最前面那个窗口在哪（Rect）

    _written = Signal(object, object, str)  # Report、窗口 Rect | None、没存成的原因
    _uploaded = Signal(object, str)  # Report、没传成的原因

    def __init__(self, settings: Settings, workers: Workers, game: GameWatcher, describe: Callable[[], dict],
                 scans: Callable[[], Path], parent: QObject | None = None) -> None:
        """describe：读出当时的状态（``feedback_state.py``）；scans：识别的排查截图存在哪个文件夹。"""
        super().__init__(parent)
        self.settings, self.workers, self.game, self.describe, self.scans = settings, workers, game, describe, scans
        self.reports = Reports(app_data_dir() / "feedback")
        self.token_file = app_config_dir() / "cnb-token.txt"
        self.own_windows: Callable[[], OwnWindows] = OwnWindows  # 界面建好以后换成真的
        self.message = ""  # 最近一次记、传得怎么样，写给玩家看
        self.saving = False
        self.sending: list[str] = []  # 正在传的和排着的，写的是编号
        self.hotkeyPressed.connect(lambda: self.capture(screen=True))
        self._written.connect(self._on_written)
        self._uploaded.connect(self._on_uploaded)

    # ------------------------------------------------------------------ 记
    def capture(self, note: str = "", screen: bool = False) -> None:
        """screen：最前面是游戏或客户端时，把它的画面也截下来。"""
        if self.saving:
            return
        self.saving = True
        now = time.time()
        report = Report(self.reports.new_id(now), now, where(self.game.snapshot), note.strip())
        state = self.describe()
        try:
            own = self.own_windows()
        except Exception as exc:  # noqa: BLE001  画不出来的可能正是有问题的那个窗口
            own = OwnWindows({"error": repr(exc)})
        state["windows"] = own.info
        log.info("记下一个问题：%s", report.id)
        self.workers.report.submit(self._write, report, state, own.pictures, screen, self.scans())
        self.changed.emit()

    def _write(self, report: Report, state: dict, pictures: dict, screen: bool, scans: Path) -> None:
        """后台线程。先截屏，画面随时会变。"""
        folder, window, problem = self.reports.path(report.id), None, ""
        try:
            shot = None
            if screen:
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
            log.exception("问题没有记全")
            problem = f"没有记全：{exc.__class__.__name__}: {exc}"
        self._written.emit(report, window, problem)

    def _on_written(self, report: Report, window: Rect | None, problem: str) -> None:
        self.saving = False
        try:
            self.reports.path(report.id).mkdir(parents=True, exist_ok=True)
            self.reports.put(report)
            self.message = problem or "记下来了"
        except OSError as exc:
            self.message = f"没有存下来：{exc}"
        self.changed.emit()
        if window is not None:
            self.captured.emit(window)

    # ------------------------------------------------------------------ 改
    def write_note(self, report_id: str, note: str) -> None:
        if self.reports.write_note(report_id, note.strip()):
            self.changed.emit()

    def delete(self, report_id: str) -> None:
        self.reports.delete(report_id)
        self.changed.emit()

    # ------------------------------------------------------------------ 传
    @property
    def token(self) -> str:
        """访问令牌单独放一个文件，不进设置：设置会跟着问题一起传上去。"""
        try:
            return self.token_file.read_text(encoding="utf-8").strip()
        except OSError:
            return ""

    def set_token(self, token: str) -> None:
        self.token_file.parent.mkdir(parents=True, exist_ok=True)
        self.token_file.write_text(token.strip(), encoding="utf-8")
        self.changed.emit()

    @property
    def waiting(self) -> list[Report]:
        """还没传的。"""
        return [r for r in self.reports.items if not r.sent]

    def upload(self) -> None:
        """把没传过的都传上去，一个一个来。"""
        if self.sending or not self.waiting:
            return
        self.sending = [r.id for r in reversed(self.waiting)]  # 旧的先传，仓库里新的排在上面
        self._next()

    def _next(self) -> None:
        self.sending = [i for i in self.sending if self.reports.get(i) is not None]  # 排着的时候可能删掉了
        if self.sending:
            self.message = f"正在上传，还有 {len(self.sending)} 个"
            self.workers.net.submit(self._upload, self.reports.get(self.sending[0]), self.settings.feedback_repo, self.token)
        else:
            self.message = "都传上去了"
        self.changed.emit()

    def _upload(self, report: Report, repo: str, token: str) -> None:
        """后台线程。"""
        problem = ""
        try:
            with tempfile.TemporaryDirectory() as temp:
                package = Path(temp) / f"{report.id}.zip"
                pack(self.reports.path(report.id), package)
                Cloud(repo, token).upload(report.id, *headline(report), package)
        except CloudError as exc:
            problem = str(exc)
        except Exception as exc:  # noqa: BLE001
            log.exception("上传出错")
            problem = f"上传出错：{exc.__class__.__name__}: {exc}"
        self._uploaded.emit(report, problem)

    def _on_uploaded(self, report: Report, problem: str) -> None:
        if problem:  # 后面的多半也传不上去，等玩家再点
            self.sending, self.message = [], problem
            log.warning("上传：%s", problem)
            self.changed.emit()
            return
        self.reports.mark_sent(report, time.time())
        self.sending = self.sending[1:]
        self._next()


def log_dir() -> Path:
    return app_data_dir() / "logs"


def headline(report: Report) -> tuple[str, str]:
    """仓库里显示的标题和正文。"""
    first = report.note.splitlines()[0] if report.note else "还没写说明"
    at = time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(report.at))
    return f"{first[:80]}（{report.where}）", f"{at}，{report.where}\n\n{report.note or '还没写说明'}"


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
