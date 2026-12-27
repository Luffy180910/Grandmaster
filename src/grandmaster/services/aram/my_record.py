"""自己的海斗战绩：连上客户端以后、每打完一局以后，从客户端读一次，新的攒到本机。

只读登录的这个账号自己的。客户端要去它的服务器上取战绩，有时要等几秒，所以放在联网的线程里做，
不耽误读选人和阵亡。
"""

from __future__ import annotations

import time
from pathlib import Path
from typing import Iterable

from PySide6.QtCore import QObject, QTimer, Signal

from grandmaster.config import ARAM, Settings, app_data_dir
from grandmaster.data.aram.my_games import MyGame, MyGames, read_history
from grandmaster.game.lcu import LcuClient
from grandmaster.services.game_watcher import GameWatcher
from grandmaster.services.models import ClientSnapshot
from grandmaster.services.workers import Workers
from grandmaster.system.log import unexpected

AFTER_CONNECT_S = (3, 20, 60)  # 刚登录时客户端可能还没准备好，没读到就隔一会儿再试
AFTER_GAME_S = (8, 15, 30, 60)  # 刚打完的那一局，要过几秒到几十秒才进战绩
OFFLINE = "没连上英雄联盟客户端"


class MyRecord(QObject):
    changed = Signal()  # 多了对局、清空了，或者状态变了

    _done = Signal(object, str)  # read_history 的结果、出了什么问题

    def __init__(self, settings: Settings, workers: Workers, game: GameWatcher, parent: QObject | None = None,
                 path: Path | None = None) -> None:
        super().__init__(parent)
        self.settings, self.workers, self.game = settings, workers, game
        self.store = MyGames(path or app_data_dir() / "aram-record.json")
        self.problem = ""  # 没读到的原因，正常时为空
        self.reading = False
        self._waits: list[float] = []  # 还要再试几次，各隔多久
        self._expecting = False  # 刚打完一局，要等它出现
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.timeout.connect(self.read)
        self._done.connect(self._on_done)
        game.changed.connect(self._on_client)

    def stop(self) -> None:
        self._timer.stop()

    @property
    def games(self) -> list[MyGame]:
        return self.store.games

    @property
    def status(self) -> str:
        """现在能不能记，写给玩家看。"""
        if self.store.unsaved:
            return f"记录没能写进文件：{self.store.unsaved}"
        if self.reading:
            return "正在读战绩"
        if not self.game.snapshot.lcu_connected:
            return OFFLINE
        return self.problem or "每打完一局自动记一次"

    # ------------------------------------------------------------------ 什么时候读
    def _on_client(self, snap: ClientSnapshot, prev: ClientSnapshot) -> None:
        if prev.in_game and not snap.in_game and prev.mode == ARAM:
            self._expecting = True
            self._plan(AFTER_GAME_S)
        elif snap.lcu_connected and not prev.lcu_connected and not snap.in_game:
            self._plan(AFTER_CONNECT_S)

    def _plan(self, waits: Iterable[float]) -> None:
        self._waits = list(waits)
        self._next()

    def _next(self) -> None:
        if self._waits:
            self._timer.start(int(self._waits.pop(0) * 1000))
        else:
            self._expecting = False

    def read(self, everything: bool = False) -> None:
        """everything：玩家自己点的，从头翻一遍；平时只读上次看过之后的。"""
        if self.reading:
            return
        creds = self.game.credentials
        if creds is None:
            self._on_done(None, OFFLINE)
            return
        self.reading = True
        self.changed.emit()
        since = 0.0 if everything else self.store.seen
        self.workers.net.submit(self._read, creds, since, frozenset(g.id for g in self.games))

    def _read(self, creds, since: float, known: frozenset[str]) -> None:
        """后台线程。"""
        try:
            found = read_history(LcuClient(creds, timeout=10.0), self.settings.queue_ids, since, known)
            self._done.emit(found, "" if found else "客户端没有给战绩，登录后过一会儿再试")
        except Exception as exc:  # noqa: BLE001  客户端刚好关了、太久没回应
            unexpected("读战绩", exc)
            self._done.emit(None, f"读战绩出错：{exc.__class__.__name__}")

    def _on_done(self, found: tuple[list[MyGame], float] | None, problem: str) -> None:
        self.reading, self.problem = False, problem
        added = found is not None and self.store.add(*found)
        if added or (found is not None and not self._expecting):
            self._waits, self._expecting = [], False
        else:
            self._next()
        self.changed.emit()

    # ------------------------------------------------------------------ 玩家的操作
    def clear(self) -> None:
        self.store.clear(time.time())
        self.changed.emit()
