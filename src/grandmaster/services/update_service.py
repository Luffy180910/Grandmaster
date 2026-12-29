"""程序自动更新的流程：什么时候检查、下载，失败后多久重试。具体怎么下载见 :mod:`grandmaster.system.updater`。"""

from __future__ import annotations

from datetime import datetime

from PySide6.QtCore import QObject, QTimer, Signal

from grandmaster.config import Settings
from grandmaster.data.freshness import CheckLog
from grandmaster.services.game_watcher import GameWatcher
from grandmaster.services.models import IN_GAME_PHASES
from grandmaster.services.workers import Workers
from grandmaster.system.update_sources import SOURCES, TRIAL_SOURCES
from grandmaster.system.updater import AppUpdater, UpdateCheckFailed, UpdaterUnavailable, update_diagnostics
from grandmaster.version import app_version, is_trial

CHECK_KEY, CHECK_HOURS = "app", 20  # 一天查一次。不写 24：每天差不多时间开机的人，不会变成隔一天才查
RETRY_MIN = (2, 10, 30)  # 检查或下载失败后隔几分钟再试，都不行就等明天
BUSY_RETRY_MIN = 5
BUSY_PHASES = IN_GAME_PHASES | {"ChampSelect"}  # 对局中不占网络


class UpdateService(QObject):
    # 状态：dict(state, text, update[, percent])，state 为 idle / checking / none / available / downloading / ready /
    # error / unavailable
    changed = Signal(object)
    restartRequested = Signal()  # 已经安排好退出后安装并重启，让主程序走统一的退出收尾

    _stateFromWorker = Signal(object)

    def __init__(self, settings: Settings, workers: Workers, game: GameWatcher, checks: CheckLog,
                 parent: QObject | None = None) -> None:
        super().__init__(parent)
        self.settings, self.workers, self.game, self.checks = settings, workers, game, checks
        self.updater: AppUpdater | None = None  # 第一次检查时创建
        self.state: dict = {"state": "idle", "text": "", "update": None}
        self._failures = 0
        self._applied = False  # 已经安排过一次安装，退出收尾时不要再起第二个 Update.exe
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.timeout.connect(self.auto_check)
        self._stateFromWorker.connect(self._set_state)

    @property
    def busy(self) -> bool:
        """正在查，或者有新版本。"""
        return self.state.get("state") in ("checking", "available", "downloading", "ready")

    def start(self) -> None:
        if not self.settings.auto_update_app:
            return
        hours = self.checks.hours_since(CHECK_KEY)
        if hours >= CHECK_HOURS:
            self.check(auto=True, patient=True)
        else:  # 今天查过了；程序一直开着的话，到时间再查
            ago = f"{int(hours)} 小时前" if hours >= 1 else "刚刚"
            self._set_state({"state": "idle", "text": f"已是最新版本（{ago}确认过）", "update": None})
            self._wait((CHECK_HOURS - hours) * 60)

    def stop(self, install: bool = True) -> None:
        """程序退出：已经下载好但还没安装的更新，退出后静默安装，下次打开就是新版本。"""
        self._timer.stop()
        if install and not self._applied and self.state.get("state") == "ready" and self.updater is not None:
            try:
                self.updater.apply_on_exit(self.state["update"])
                self._applied = True
            except Exception:  # noqa: BLE001
                pass

    # ------------------------------------------------------------------ 操作
    def check(self, auto: bool = False, patient: bool = False) -> None:
        """检查新版本；auto=True 时发现更新直接在后台下载。patient：不是玩家点的，没有人在等，可以查得仔细一点。"""
        if self.state.get("state") in ("checking", "downloading", "ready"):
            return  # 已经下载好的等重启安装，不重复下载
        self._timer.stop()
        self._set_state({"state": "checking", "text": "正在检查新版本…", "update": None})
        if self.updater is None:
            self.updater = self._new_updater()
        self.workers.net.submit(self._check_job, self.updater, auto, patient)

    def _new_updater(self) -> AppUpdater:
        if not self.settings.trial_builds:
            return AppUpdater(SOURCES, back_to_stable=is_trial())
        # 装着试用版时只跟着试用版走：正式版里可能还没有正在试的改动。试用过的改动正式发布以后，会接在试用版后面
        return AppUpdater(TRIAL_SOURCES if is_trial() else TRIAL_SOURCES + SOURCES)

    def trial_changed(self) -> None:
        """刚打开或者关掉了试用版：已经下好、还没装的不要了，马上重新查一次。"""
        (self.updater or self._new_updater()).drop_newer_than(app_version())
        self.updater = None
        self._set_state({"state": "idle", "text": "", "update": None})
        self.check()

    def download(self) -> None:
        update = self.state.get("update")
        # 下载失败后也可以直接重试（完整包会接着上次下好的部分继续）
        if update is None or self.state.get("state") not in ("available", "error"):
            return
        self.workers.net.submit(self._download_job, self.updater, update)

    def apply(self) -> None:
        """安排退出后静默安装并重启，再由主程序走统一的退出收尾立刻退出。"""
        update = self.state.get("update")
        if self._applied or update is None or self.state.get("state") != "ready":
            return
        try:
            self.updater.apply_and_restart(update)
        except Exception as exc:  # noqa: BLE001
            self._set_state({"state": "error", "text": f"安装更新失败：{exc}", "update": update})
            return
        self._applied = True
        self.restartRequested.emit()

    def auto_check(self) -> None:
        if not self.settings.auto_update_app:
            return
        if self.game.snapshot.phase in BUSY_PHASES:
            self._wait(BUSY_RETRY_MIN)
            return
        self.check(auto=True, patient=True)

    def diagnostics(self) -> str:
        return update_diagnostics(self.state, self.updater.trace if self.updater is not None else ())

    # ------------------------------------------------------------------ 后台线程
    def _check_job(self, updater: AppUpdater, auto: bool, patient: bool) -> None:
        emit = self._stateFromWorker.emit
        try:
            update = updater.check(patient)
        except UpdaterUnavailable as exc:
            emit({"state": "unavailable", "text": str(exc), "update": None})
            return
        except UpdateCheckFailed:  # 每个地址的原因在「复制更新日志」里
            emit({"state": "error", "update": None, "text": "检查更新失败，国内和 GitHub 的下载地址都没连上，稍后会自动再试"})
            return
        except Exception as exc:  # noqa: BLE001
            emit({"state": "error", "update": None, "text": f"检查更新失败，稍后会自动再试：{exc}"})
            return
        if update is None:
            now = datetime.now().strftime("%H:%M")
            emit({"state": "none", "text": f"已是最新版本（{now} 检查）", "update": None})
            return
        what = "可以装回正式版" if update.is_downgrade else "发现试用版" if is_trial(update.version) else "发现新版本"
        kind = "增量" if update.is_delta else "完整"
        emit({"state": "available", "text": f"{what} v{update.version}（{kind}更新 {update.download_text}）", "update": update})
        if auto:
            self._download_job(updater, update)

    def _download_job(self, updater: AppUpdater, update) -> None:
        emit = self._stateFromWorker.emit
        title = f"v{update.version}"
        emit({"state": "downloading", "text": f"正在下载 {title}…", "update": update})
        try:
            updater.download(update, lambda pct: emit(
                {"state": "downloading", "text": f"正在下载 {title}：{int(pct)}%", "update": update, "percent": int(pct)}))
        except Exception as exc:  # noqa: BLE001
            text = f"下载更新失败：{exc}"
            if "lock" in str(exc).lower():
                text += "（可能同时开着两个 Grandmaster，或者上一次更新还在安装，关掉其他窗口后再试）"
            else:
                text += "（点「重试下载」会接着已经下好的部分）"
            emit({"state": "error", "text": text, "update": update})
            return
        emit({"state": "ready", "text": f"{title} 已下载，重启后生效（不重启的话关闭程序时自动安装）", "update": update})

    # ------------------------------------------------------------------ 状态
    def _wait(self, minutes: float) -> None:
        """过这么久再自动检查。"""
        self._timer.start(max(1, int(minutes * 60_000)))

    def _set_state(self, state: dict) -> None:
        self.state = state
        kind = state.get("state")
        if kind == "error":
            self._failures += 1
        elif kind in ("none", "ready"):  # 「发现新版本」不算成功，不然下载反复失败时会每两分钟重来一次
            self._failures = 0
        if kind == "none":  # 下好了新版本不记：万一退出时没装上，下次打开要能再查出来
            self.checks.done(CHECK_KEY)
        if self.settings.auto_update_app and kind in ("none", "error"):
            self._wait(RETRY_MIN[self._failures - 1] if 0 < self._failures <= len(RETRY_MIN) else CHECK_HOURS * 60)
        self.changed.emit(state)
