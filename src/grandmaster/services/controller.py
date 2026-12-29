"""把各项服务接起来，启动和退出也在这里。具体的事都由下面这些各管各的：

- ``game``     读客户端和游戏（:class:`~grandmaster.services.game_watcher.GameWatcher`）
- ``updates``  程序更新（:class:`~grandmaster.services.update_service.UpdateService`）
- ``chat``     快捷发话（:class:`~grandmaster.services.quick_chat.QuickChat`），打开了才占用按键
- ``feedback``  出错时存一份画面和状态（:class:`~grandmaster.services.feedback.Feedback`），打开了 ``watch`` 才盯着

大乱斗（``services/aram/``）：

- ``data``     统计数据（:class:`~grandmaster.services.aram.data_service.DataService`）
- ``scan``     截屏识别三选一（:class:`~grandmaster.services.aram.scan_service.ScanService`）
- ``coach``    这一局该怎么选：换人、海克斯、出装（:class:`~grandmaster.services.aram.coach.Coach`）
- ``bench``    选人时秒换替补席上的英雄（:class:`~grandmaster.services.aram.bench.Bench`），玩家点了才换
- ``players``  这一局的队友和对手最近的战绩（:class:`~grandmaster.services.aram.players.PlayerLookup`），打开了才查
- ``post_game``  打完一局谁 C 谁坑（:class:`~grandmaster.services.aram.post_game.PostGame`）
- ``record``   自己的海斗战绩（:class:`~grandmaster.services.aram.my_record.MyRecord`）

云顶（``services/tft/``）：

- ``tft``      资料和统计（:class:`~grandmaster.services.tft.service.TftService`），切到云顶时才启动
- ``journal``  自己的对局（:class:`~grandmaster.services.tft.recorder.TftRecorder`），打开记录才工作

耗时的工作都在后台线程里做，结果经由信号回到主线程。
"""

from __future__ import annotations

from PySide6.QtCore import QObject, Signal

from grandmaster.config import Settings
from grandmaster.data.aram import Dataset
from grandmaster.data.freshness import CheckLog
from grandmaster.game.tft_client import GAME_EXE
from grandmaster.services import feedback_state
from grandmaster.services.aram import feedback_state as aram_state
from grandmaster.services.aram.bench import Bench
from grandmaster.services.aram.coach import Coach
from grandmaster.services.aram.data_service import DataService
from grandmaster.services.aram.my_record import MyRecord
from grandmaster.services.aram.players import PlayerLookup
from grandmaster.services.aram.post_game import PostGame
from grandmaster.services.aram.scan_service import ScanService
from grandmaster.services.feedback import Feedback
from grandmaster.services.game_watcher import GameWatcher
from grandmaster.services.models import ClientSnapshot
from grandmaster.services.pet import PetService
from grandmaster.services.quick_chat import QuickChat
from grandmaster.services.tft import feedback_state as tft_state
from grandmaster.services.tft.recorder import TftRecorder
from grandmaster.services.tft.service import TftService
from grandmaster.services.tft.simulator import TftSimulator
from grandmaster.services.update_service import UpdateService
from grandmaster.services.workers import Workers
from grandmaster.system.process import process_ids
from grandmaster.version import built_at


class Controller(QObject):
    datasetChanged = Signal(object)  # Dataset
    clientChanged = Signal(object)  # ClientSnapshot
    statusChanged = Signal(str, str)  # key（data / tft / lcu / ocr / scan），消息
    hotkeyPressed = Signal()  # 可从任意线程发出

    def __init__(self, settings: Settings, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self.settings = settings
        self.workers = Workers()
        self.checks = CheckLog(settings.resolved_data_dir() / "checks.json", built_at())
        self.game = GameWatcher(settings, self.workers, self)
        self.updates = UpdateService(settings, self.workers, self.game, self.checks, self)
        self.chat = QuickChat(settings, self.workers, self.game, self)
        self.pet = PetService(settings, self.workers, self.game, self, tft_pids=lambda: process_ids(GAME_EXE))

        self.data = DataService(settings, self.workers, self.checks, self)
        self.scan = ScanService(settings, self.workers, self.game, self)
        self.coach = Coach(settings, self.data, self.game, self.scan, self)
        self.bench = Bench(self.workers, self.game, self)
        self.players = PlayerLookup(settings, self.workers, self.game, self)
        self.post_game = PostGame(settings, self.workers, self.game, self.data, self)
        self.record = MyRecord(settings, self.workers, self.game, self)

        self.tft = TftService(settings, self.workers, self.checks, self)
        self.tft_sim = TftSimulator(settings, self.workers, self.tft, self.scan.backend, self)
        self.journal = TftRecorder(settings, self.workers, self.game, self.scan.backend, self.tft, self)

        self.feedback = Feedback(settings, self.workers, self.game, self._describe, self.scan.debug_dir, self)

        self.data.status.connect(lambda message: self.statusChanged.emit("data", message))
        self.data.changed.connect(self._on_dataset)
        self.game.changed.connect(self._on_client)
        self.scan.status.connect(self.statusChanged)
        self.coach.status.connect(self.statusChanged)
        self.tft.status.connect(lambda message: self.statusChanged.emit("tft", message))
        self.tft.localRead.connect(self._refresh_data)
        self.pet.tftShotCaptured.connect(self.journal.record_shot)
        self.updates.changed.connect(lambda _state: self._refresh_data())
        self.hotkeyPressed.connect(lambda: self.scan.scan())

    @property
    def dataset(self) -> Dataset | None:
        return self.data.dataset

    @property
    def snapshot(self) -> ClientSnapshot:
        return self.game.snapshot

    # ================================================================== 启动和退出
    def start(self) -> None:
        self.data.start()
        self.scan.init_ocr()
        self.updates.start()
        self._refresh_data()
        self.scan.start()
        self.game.start()
        self.chat.start()
        self.pet.start()
        self.journal.start()

    def shutdown(self, install: bool = True) -> None:
        """install：有下载好的新版本时，退出后装上。换成管理员身份重新打开时先不装，免得两边撞上。"""
        self.feedback.stop()
        for service in (self.game, self.chat, self.pet, self.bench, self.scan, self.record, self.players, self.post_game, self.journal):
            service.stop()
        self.updates.stop(install)
        self.workers.shutdown()

    def _refresh_data(self) -> None:
        """数据太久没更新时单独联网查一次。新版本里带着新数据，所以正在查或者正在下新版本时不用。"""
        if not self.updates.busy:
            self.data.refresh()
            self.tft.refresh()

    # ================================================================== 出错时要存的状态，和运行日志
    def _describe(self) -> dict:
        return feedback_state.read({**feedback_state.parts(self), **aram_state.parts(self), **tft_state.parts(self)})

    def keep_log(self) -> None:
        """从现在起，把各项服务的变化写进运行日志。"""
        feedback_state.follow(self)
        aram_state.follow(self)

    # ================================================================== 界面先换好，再重算建议
    def _on_dataset(self, ds: Dataset) -> None:
        self.scan.set_names(ds.augment_names())
        self.datasetChanged.emit(ds)
        self.coach.refresh(new_data=True)

    def _on_client(self, snap: ClientSnapshot, prev: ClientSnapshot) -> None:
        self.coach.follow(snap, prev)
        self.clientChanged.emit(snap)
        self.statusChanged.emit("lcu", snap.status_text)
        self.coach.refresh()
