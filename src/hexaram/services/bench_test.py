"""替补席测试：自定义房间里点一下就直接换人，不等客户端的冷却，看服务器认不认。只在试用版里有。

- 只在自定义房间里发：每次发之前 :meth:`~hexaram.game.lcu.LcuClient.swap_in_custom_room` 都会重新问客户端。
  匹配到的对局里，冷却是留给队友的时间，不能跳过（AGENTS.md 第 3 节第 1 条）。
- 玩家点一下只发一次，不会自己挑、自己换，也不会接着重试。
- 客户端回应成功不等于换到了：github.com/sunerpy/winer 2026-12 在国服碰到过，冷却期间发过去回应成功，英雄却没动。
  所以发完接着看选人会话，手上的英雄真的变了才算。
"""

from __future__ import annotations

import time
from dataclasses import dataclass

from PySide6.QtCore import QObject, QTimer, Signal

from hexaram.game.lcu import ChampSelectState, LcuClient, LcuCredentials, SwapReply
from hexaram.services.game_watcher import GameWatcher
from hexaram.services.models import ClientSnapshot
from hexaram.services.workers import Workers
from hexaram.version import for_testing

LOOK_MS, SLOW_MS = 150, 2000  # 自定义房间里、别的房间里，隔多久看一次
COOLDOWN_S = 3.0  # 英雄上了替补席、选人进入最后阶段以后，客户端要等这么久才让换（14.13 版本说明）
WAIT_S = 2.0  # 发出去这么久还没换到，就算没换到
KEEP = 8
FINAL = "FINALIZATION"  # 选人的最后阶段。自选英雄的模式里，整个替补席从这时开始算冷却


@dataclass
class Try:
    """点了一次。"""

    champion: int
    clock: str
    cooling: float  # 点的时候冷却还剩几秒，0 是已经过了
    sent_at: float
    reply: SwapReply | None = None
    answered_ms: int = 0
    landed_ms: int | None = None  # 发出去多久以后，手上的英雄变了
    over: bool = False


class BenchTest(QObject):
    changed = Signal()

    _looked = Signal(object, object, float)
    _answered = Signal(object, object, int)

    def __init__(self, workers: Workers, game: GameWatcher, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self.workers, self.game = workers, game
        self.custom: bool | None = None  # 是不是自定义房间；不在选人、还没读到时为空
        self.session: ChampSelectState | None = None
        self.tries: list[Try] = []  # 新的在前
        self._since: dict[int, float] = {}  # 替补席上的英雄 → 从什么时候开始算冷却
        self._lcu: LcuClient | None = None  # 只在后台线程里用
        self._busy = False
        self._timer = QTimer(self)
        self._timer.setInterval(SLOW_MS)
        self._timer.timeout.connect(self._look)
        self._looked.connect(self._on_look)
        self._answered.connect(self._on_answer)
        if for_testing():
            game.changed.connect(self._on_client)

    def stop(self) -> None:
        self._timer.stop()

    def cooling(self, champion: int) -> float:
        """这个英雄的冷却还剩几秒。"""
        return max(0.0, COOLDOWN_S - (time.monotonic() - self._since.get(champion, float("-inf"))))

    def _on_client(self, snap: ClientSnapshot, _prev: ClientSnapshot) -> None:
        selecting = snap.phase == "ChampSelect"
        if selecting == self._timer.isActive():
            return
        if selecting:
            self._timer.start()
            self._look()
        else:
            self._timer.stop()
            self.custom = self.session = None
            self._since = {}
            self.changed.emit()

    # ------------------------------------------------------------------ 看替补席
    def _look(self) -> None:
        creds = self.game.credentials
        if not self._busy and creds is not None:
            self._busy = True
            self.workers.chat.submit(self._read, creds)

    def _read(self, creds: LcuCredentials) -> None:
        """后台线程。"""
        custom = session = None
        try:
            lcu = self._client(creds)
            custom, session = lcu.in_custom_room(), lcu.champ_select()
        except Exception:  # noqa: BLE001  客户端刚好关了
            self._lcu = None
        self._looked.emit(custom, session, time.monotonic())

    def _client(self, creds: LcuCredentials) -> LcuClient:
        if self._lcu is None or self._lcu.creds != creds:
            self._lcu = LcuClient(creds)
        return self._lcu

    def _on_look(self, custom: bool | None, session: ChampSelectState | None, now: float) -> None:
        self._busy = False
        if not self._timer.isActive():  # 选人已经结束
            return
        self._timer.setInterval(LOOK_MS if custom else SLOW_MS)
        before, self.custom, self.session = self.session, custom, session
        bench = session.bench_champion_ids if session else ()
        final = session is not None and session.phase == FINAL and (before is None or before.phase != FINAL)
        self._since = {c: now if final else self._since.get(c, now) for c in bench}
        for t in self.tries:
            if not t.over:
                self._settle(t, session.my_champion_id if session else None, now)
        self.changed.emit()

    @staticmethod
    def _settle(t: Try, mine: int | None, now: float) -> None:
        if mine == t.champion:
            t.landed_ms, t.over = round((now - t.sent_at) * 1000), True
        elif now - t.sent_at > WAIT_S:
            t.over = True

    # ------------------------------------------------------------------ 换
    def swap(self, champion: int) -> None:
        """玩家点了一个替补席上的英雄：马上发一次。"""
        creds = self.game.credentials
        if not self.custom or creds is None or champion not in self._since:
            return
        t = Try(champion, time.strftime("%H:%M:%S"), self.cooling(champion), time.monotonic())
        self.tries = [t, *self.tries][:KEEP]
        self.workers.chat.submit(self._send, creds, t)
        self.changed.emit()

    def _send(self, creds: LcuCredentials, t: Try) -> None:
        """后台线程。"""
        start = time.monotonic()
        try:
            reply = self._client(creds).swap_in_custom_room(t.champion)
        except Exception as exc:  # noqa: BLE001
            reply, self._lcu = SwapReply(False, message=exc.__class__.__name__), None
        self._answered.emit(t, reply, round((time.monotonic() - start) * 1000))

    def _on_answer(self, t: Try, reply: SwapReply, ms: int) -> None:
        t.reply, t.answered_ms = reply, ms
        t.over = t.over or not reply.sent or reply.status >= 300
        self.changed.emit()
        if not t.over:
            self._look()  # 马上看换到没有，不等下一次定时
