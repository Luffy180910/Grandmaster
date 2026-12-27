"""定时读取客户端和游戏内接口，状态变化时通知。只有打开了自动接受，才会替玩家接受对局。"""

from __future__ import annotations

import time

from PySide6.QtCore import QObject, QTimer, Signal

from grandmaster.config import Settings
from grandmaster.game.lcu import LcuAccessDenied, LcuClient, LcuCredentials, Seat, find_credentials
from grandmaster.game.live import LiveClient
from grandmaster.game.tft_client import LAUNCHER_EXE
from grandmaster.services.models import IN_GAME_PHASES, PRE_GAME_PHASES, READY_CHECK, ClientSnapshot
from grandmaster.services.workers import Workers
from grandmaster.system.log import unexpected
from grandmaster.system.process import process_ids

POLL_IDLE_MS = 1000
POLL_CHAMP_SELECT_MS = 400  # 选人阶段读得勤一点，换英雄、重随后胜率马上跟上
POLL_IN_GAME_MS = 500  # 游戏里读得勤一点，阵亡后尽快开始识别三选一
QUEUE_REFRESH_S = 3.0  # 房间里可能随时换队列，隔这么久重读一次
TFT_REFRESH_S = 3.0  # 云顶的独立客户端开没开，隔这么久看一次


class GameWatcher(QObject):
    changed = Signal(object, object)  # 新的 ClientSnapshot、上一个 ClientSnapshot

    _polled = Signal(object)

    def __init__(self, settings: Settings, workers: Workers, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self.settings, self.workers = settings, workers
        self.snapshot = ClientSnapshot()
        self._lcu: LcuClient | None = None
        self._live = LiveClient()
        self._last_cred_try = 0.0
        self._busy = False
        self._queue_checked = False  # 这次选人已经读过队列，不用每次都读
        self._last_queue_read = 0.0
        self._last_tft_look = 0.0
        self._timer = QTimer(self)
        self._timer.setInterval(POLL_IDLE_MS)
        self._timer.timeout.connect(self.poll)
        self._polled.connect(self.apply)

    @property
    def credentials(self) -> LcuCredentials | None:
        """正连着的客户端怎么连；没连上时为空。"""
        lcu = self._lcu
        return lcu.creds if lcu is not None else None

    def start(self) -> None:
        self._timer.start()
        self.poll()  # 不用等第一个定时周期

    def stop(self) -> None:
        self._timer.stop()

    def poll(self) -> None:
        if self._busy:
            return
        self._busy = True
        self.workers.poll.submit(self._read)

    def _read(self) -> None:
        """在后台线程里读一遍。"""
        snap = ClientSnapshot(owned_champions=self.snapshot.owned_champions, tft_open=self.snapshot.tft_open)
        try:
            if time.time() - self._last_tft_look > TFT_REFRESH_S:
                self._last_tft_look = time.time()
                snap.tft_open = bool(process_ids(LAUNCHER_EXE))
            if self._lcu is None and time.time() - self._last_cred_try > 2:
                self._last_cred_try = time.time()
                try:
                    creds = find_credentials(self.settings.extra_lockfile_dirs)
                    if creds:
                        self._lcu = LcuClient(creds)
                except LcuAccessDenied as exc:
                    snap.lcu_message = str(exc)
            if self._lcu is not None:
                try:
                    self._read_client(self._lcu, snap)
                except Exception as exc:  # noqa: BLE001  多半是客户端刚好关了
                    unexpected("读客户端", exc)
                    self._lcu = None
                    snap.lcu_message = "客户端连接断开，重新查找中"
            # 游戏内数据不依赖 LCU（客户端被关掉时游戏仍可能在运行）
            if snap.phase in IN_GAME_PHASES or snap.phase is None:
                snap.live = self._live.state()
        finally:
            self._polled.emit(snap)

    def _read_client(self, lcu: LcuClient, snap: ClientSnapshot) -> None:
        snap.phase = lcu.gameflow_phase()
        snap.lcu_connected = True
        snap.lcu_message = "客户端已连接"
        if snap.phase == "ChampSelect":
            if self.settings.lookup_players:
                snap.champ_select, snap.seats = lcu.champ_select_and_mates()
            else:
                snap.champ_select = lcu.champ_select()
            if not self._queue_checked:
                snap.queue_id = lcu.queue_id()
                if snap.owned_champions is None:
                    snap.owned_champions = lcu.owned_champion_ids()
        elif snap.phase in PRE_GAME_PHASES:
            prev = self.snapshot
            fresh = prev.phase in PRE_GAME_PHASES and time.time() - self._last_queue_read < QUEUE_REFRESH_S
            if not fresh:
                self._last_queue_read = time.time()
            snap.queue_id = prev.queue_id if fresh else lcu.queue_id()
            if snap.phase == READY_CHECK and self.settings.auto_accept:
                lcu.accept_ready_check()  # 没接受成功的话下一次读的时候再点
        elif snap.phase in IN_GAME_PHASES:
            # 中途打开本程序时选人阶段没拿到队列，这里补一次
            snap.queue_id = self.snapshot.queue_id or lcu.queue_id()
            # 刚进加载界面时客户端可能还没给编号，每次都再读；游戏开始以后就不读了
            snap.game_id = self.snapshot.game_id or (0 if self.snapshot.live else lcu.game_id())
            if self.settings.lookup_players:
                snap.seats = self._both_teams(lcu)

    def _both_teams(self, lcu: LcuClient) -> tuple[Seat, ...]:
        """两边都是谁。加载时每次都读：刚进去时客户端给的可能还不全。游戏开始以后就不会变了。"""
        prev = self.snapshot
        known = prev.seats if prev.phase in IN_GAME_PHASES else ()
        return known if known and prev.live is not None else lcu.both_teams() or known

    def apply(self, snap: ClientSnapshot) -> None:
        """换成新的快照并通知（在主线程里；测试和预览也直接调用它）。"""
        self._busy = False
        prev = self.snapshot
        selecting = snap.phase == "ChampSelect"
        if snap.queue_id is None and selecting:
            snap.queue_id = prev.queue_id
        self._queue_checked = selecting and (self._queue_checked or snap.queue_id is not None)
        snap.mode = snap.detect(self.settings.queue_ids, self.settings.tft_queue_ids)
        self.snapshot = snap
        self._timer.setInterval(
            POLL_CHAMP_SELECT_MS if selecting else POLL_IN_GAME_MS if snap.in_game else POLL_IDLE_MS)
        self.changed.emit(snap, prev)
