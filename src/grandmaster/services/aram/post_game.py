"""赛后小结：打完一局海斗，先看客户端的结算画面，没有的话再查战绩里的这一局，算出谁 C、谁坑。"""

from __future__ import annotations

from typing import Iterable

from PySide6.QtCore import QObject, QTimer, Signal

from grandmaster.config import ARAM, Settings
from grandmaster.data.aram.match_history import is_mayhem, whole
from grandmaster.data.aram.post_game import Battle, NotPlayedOut, from_history, from_screen
from grandmaster.engine.aram.post_game import Review, review
from grandmaster.game.lcu import LcuClient
from grandmaster.services.aram.data_service import DataService
from grandmaster.services.game_watcher import GameWatcher
from grandmaster.services.models import ClientSnapshot
from grandmaster.services.workers import Workers
from grandmaster.system.log import log, unexpected

NOTHING, READING, DONE, SKIPPED, FAILED = "nothing", "reading", "done", "skipped", "failed"
SCREENS = ("PreEndOfGame", "EndOfGame")  # 停在结算画面上
WAITS_S = (1, 2, 3, 5, 8, 12, 20, 30, 60)  # 打完以后各隔多久看一次


class PostGame(QObject):
    changed = Signal()

    _done = Signal(int, str, object, str)  # 第几局、结果是哪种、Battle、没读到的原因

    def __init__(self, settings: Settings, workers: Workers, game: GameWatcher, data: DataService,
                 parent: QObject | None = None) -> None:
        super().__init__(parent)
        self.settings, self.workers, self.game, self.data = settings, workers, game, data
        self.state = NOTHING
        self.review: Review | None = None
        self.problem = ""  # 没读到时，两个接口各回了什么；写给玩家看，也好告诉作者
        self._battle: Battle | None = None
        self._game_id = 0  # 正在打、刚打完的是哪一局；打开程序时就在结算画面上的话不知道，是 0
        self._round = 0  # 换一局就加一：上一局的结果来晚了就不要
        self._waits: list[float] = []
        self._busy = False
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.timeout.connect(self._ask)
        self._done.connect(self._on_done)
        game.changed.connect(self._on_client)
        data.changed.connect(self._on_dataset)

    def stop(self) -> None:
        self._round += 1
        self._timer.stop()

    # ------------------------------------------------------------------ 什么时候读
    def _on_client(self, snap: ClientSnapshot, prev: ClientSnapshot) -> None:
        if snap.phase == "ChampSelect" or (snap.in_game and not prev.in_game):
            self._forget()
        if snap.in_game:
            self._game_id = snap.game_id or self._game_id  # 打到一半客户端被关掉时读不到，用之前读到的
        elif prev.in_game:
            if prev.mode == ARAM:
                self._start(WAITS_S)
        elif snap.phase in SCREENS and snap.phase != prev.phase:
            if self.state == NOTHING and not prev.lcu_connected:  # 打开程序时已经在结算画面上了
                self._start(WAITS_S)
            elif self.state in (READING, FAILED):  # 结算画面刚出来，数据多半也好了，不等下一次
                self._ask()

    def _forget(self) -> None:
        self._round += 1
        self._timer.stop()
        self._waits, self._busy, self._game_id = [], False, 0
        self.review, self._battle, self.problem = None, None, ""
        if self.state != NOTHING:
            self.state = NOTHING
            self.changed.emit()

    def _start(self, waits: Iterable[float]) -> None:
        self._waits = list(waits)
        self.state = READING
        self._next()
        self.changed.emit()

    def _next(self) -> None:
        if self._waits:
            self._timer.start(int(self._waits.pop(0) * 1000))
        elif self.state == READING:
            self.state = FAILED
            if self.game.credentials is not None:
                log.error("赛后小结没出来：%s", self.problem)
            self.changed.emit()

    def _ask(self) -> None:
        creds = self.game.credentials
        if self._busy:
            return
        if creds is None:  # 客户端刚好断开了，过一会儿再看
            self.problem = "没连上客户端"
            self._next()
            return
        self._busy = True
        self._timer.stop()
        self.workers.net.submit(self._read, creds, self._round, self._game_id)

    def _read(self, creds, number: int, game_id: int) -> None:
        """后台线程。"""
        state, battle, why = READING, None, ""
        if number == self._round:  # 排队的时候可能已经开了下一局
            try:
                battle, why = read_battle(LcuClient(creds, timeout=10.0), game_id, self.settings.queue_ids)
                state = DONE if battle else READING
            except NotPlayedOut:
                state = SKIPPED
            except Exception as exc:  # noqa: BLE001  客户端刚好关了、太久没回应：过一会儿再看
                unexpected("读赛后数据", exc)
                why = f"客户端没有回应（{exc.__class__.__name__}）"
        self._done.emit(number, state, battle, why)

    def _on_done(self, number: int, state: str, battle: Battle | None, why: str) -> None:
        if number != self._round:
            return
        self._busy, self.problem = False, why
        if state == READING:
            self._next()
            return
        self._waits, self.state, self._battle = [], state, battle
        self._evaluate()
        self.changed.emit()

    def _on_dataset(self, _ds) -> None:
        if self._battle is not None:
            self._evaluate()
            self.changed.emit()

    def _evaluate(self) -> None:
        """统计数据还没读好时先等着：没有装备资料，分不清谁出的坦克装，评出来不准。"""
        if self._battle is None or self.data.dataset is None:
            return
        self.review = review(self._battle, self.data.dataset.items)
        if self.review is None:
            self.state = SKIPPED


def read_battle(lcu: LcuClient, game_id: int, queues: list[int]) -> tuple[Battle | None, str]:
    """返回这一局和没读到的原因。game_id 是 0 时不知道是哪一局，只认结算画面上写着是海斗的。"""
    screen = lcu.end_of_game()
    if screen is None:
        why = f"结算画面没有数据（{lcu.status}）"
    elif not (whole(screen.get("gameId")) == game_id if game_id else is_mayhem(screen, queues)):
        why = "结算画面上不是这一局"
    else:
        battle = from_screen(screen)
        if battle is not None:
            return battle, ""
        why = "结算画面的数据看不懂"
    if not game_id:
        return None, why
    row = lcu.my_match(game_id)
    if row is None:
        return None, f"{why}，战绩里也还没有（{lcu.status}）"
    battle = from_history(row, lcu.my_puuid() or "")
    return battle, "" if battle else f"{why}，战绩也看不懂"
