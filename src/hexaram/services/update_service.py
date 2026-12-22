"""程序自动更新的流程：什么时候检查、下载，失败后多久重试。具体怎么下载见 :mod:`hexaram.system.updater`。"""

from __future__ import annotations

from datetime import datetime

from PySide6.QtCore import QObject, QTimer, Signal

from hexaram.config import Settings
from hexaram.services.game_watcher import GameWatcher
from hexaram.services.models import IN_GAME_PHASES
from hexaram.services.workers import Workers
from hexaram.system.updater import AppUpdater, UpdaterUnavailable, update_diagnostics

RETRY_MIN = (2, 10, 30)  # 检查或下载失败后隔几分钟再试
RECHECK_MIN = 120  # 程序常常一开一整天，只在启动时查一次会错过新版本
BUSY_RETRY_MIN = 5
BUSY_PHASES = IN_GAME_PHASES | {"ChampSelect"}  # 对局中不占网络


class UpdateService(QObject):
    # 状态：dict(state, text, update[, percent])，state 为 idle / checking / none / available / downloading / ready /
    # error / unavailable
    changed = Signal(object)

    _stateFromWorker = Signal(object)

    def __init__(self, settings: Settings, workers: Workers, game: GameWatcher, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self.settings, self.workers, self.game = settings, workers, game
        self.updater: AppUpdater | None = None  # 第一次检查时创建
        self.state: dict = {"state": "idle", "text": "", "update": None}
        self._failures = 0
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.timeout.connect(self.auto_check)
        self._stateFromWorker.connect(self._set_state)

    def start(self) -> None:
        if self.settings.auto_update_app:
            self.check(auto=True)

    def stop(self) -> None:
        """程序退出：已经下载好但还没安装的更新，退出后静默安装，下次打开就是新版本。"""
        self._timer.stop()
        if self.state.get("state") == "ready" and self.updater is not None:
            try:
                self.updater.apply_on_exit(self.state["update"])
            except Exception:  # noqa: BLE001
                pass

    # ------------------------------------------------------------------ 操作
    def check(self, auto: bool = False) -> None:
        """检查新版本；auto=True 时发现更新直接在后台下载。"""
        if self.state.get("state") in ("checking", "downloading", "ready"):
            return  # 已经下载好的等重启安装，不重复下载
        self._timer.stop()
        self._set_state({"state": "checking", "text": "正在检查新版本…", "update": None})
        if self.updater is None:
            self.updater = AppUpdater()
        self.workers.net.submit(self._check_job, self.updater, auto)

    def download(self) -> None:
        update = self.state.get("update")
        # 下载失败后也可以直接重试（完整包会接着上次下好的部分继续）
        if update is None or self.state.get("state") not in ("available", "error"):
            return
        self.workers.net.submit(self._download_job, self.updater, update)

    def apply(self) -> None:
        """立即重启并安装。"""
        update = self.state.get("update")
        if update is None or self.state.get("state") != "ready":
            return
        try:
            self.updater.apply_and_restart(update)
        except Exception as exc:  # noqa: BLE001
            self._set_state({"state": "error", "text": f"安装更新失败：{exc}", "update": update})

    def auto_check(self) -> None:
        if not self.settings.auto_update_app:
            return
        if self.game.snapshot.phase in BUSY_PHASES:
            self._timer.start(BUSY_RETRY_MIN * 60_000)
            return
        self.check(auto=True)

    def diagnostics(self) -> str:
        return update_diagnostics(self.state)

    # ------------------------------------------------------------------ 后台线程
    def _check_job(self, updater: AppUpdater, auto: bool) -> None:
        emit = self._stateFromWorker.emit
        try:
            update = updater.check()
        except UpdaterUnavailable as exc:
            emit({"state": "unavailable", "text": str(exc), "update": None})
            return
        except Exception as exc:  # noqa: BLE001
            emit({"state": "error", "update": None,
                  "text": f"检查更新失败，可能是连不上 GitHub，过几分钟会自动再试。详细原因：{exc}"})
            return
        if update is None:
            now = datetime.now().strftime("%H:%M")
            emit({"state": "none", "text": f"已是最新版本（{now} 检查）", "update": None})
            return
        kind = "增量" if update.is_delta else "完整"
        emit({"state": "available", "text": f"发现新版本 v{update.version}（{kind}更新 {update.download_text}）",
              "update": update})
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
                text += "（可能同时开着两个海斗助手，或者上一次更新还在安装，关掉其他窗口后再试）"
            else:
                text += "（国内连 GitHub 不稳定，点「重试下载」会接着下）"
            emit({"state": "error", "text": text, "update": update})
            return
        emit({"state": "ready", "text": f"{title} 已下载，重启后生效（不重启的话关闭程序时自动安装）", "update": update})

    # ------------------------------------------------------------------ 状态
    def _set_state(self, state: dict) -> None:
        self.state = state
        kind = state.get("state")
        if kind == "error":
            self._failures += 1
        elif kind in ("none", "ready"):  # 「发现新版本」不算成功，不然下载反复失败时会每两分钟重来一次
            self._failures = 0
        if self.settings.auto_update_app and kind in ("none", "error"):
            minutes = RETRY_MIN[min(self._failures, len(RETRY_MIN)) - 1] if kind == "error" else RECHECK_MIN
            self._timer.start(minutes * 60_000)
        self.changed.emit(state)
