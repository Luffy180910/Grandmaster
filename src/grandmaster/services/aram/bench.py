"""替补席：选人时点一下替补席上的英雄就换，不用等客户端界面上的三秒冷却。

- 那三秒主要是客户端界面上的：直接请客户端换，冷却中的也几乎马上就换到；若服务器也在等冷却或处于初选阶段，
  客户端可能回应成功但英雄没变，所以要看选人会话里手上的英雄真的变了才算换到，没换到就接着试几秒。
- 一次只排一个，是玩家自己点的那个；换到、取消、不在替补席上了，或者好几秒还没换到，就停。
"""

from __future__ import annotations

import time
from dataclasses import dataclass

from PySide6.QtCore import QObject, QTimer, Signal

from grandmaster.game.lcu import ChampSelectState, LcuClient, LcuCredentials, SwapReply
from grandmaster.services.game_watcher import GameWatcher
from grandmaster.services.models import ClientSnapshot
from grandmaster.services.workers import Workers

LOOK_MS, WAIT_MS = 100, 40  # 平时选人时、排着英雄的时候，隔多久看一次
COOLDOWN_S = 3.0  # 客户端界面上的冷却（英雄联盟维基，25.13 版本以后）
EARLY_S, AFTER_S = 0.3, 1.5  # 点了没换到的话，冷却快结束和刚结束的这一段试得勤一点
FAST_S, PROBE_S = 0.15, 1.0  # 这一段里、别的时候，隔多久试一次
GIVE_UP_S = 5.0  # 冷却结束这么久还没换到，就不试了
MOST = 40  # 排上一次最多试这么多次
KEEP = 8
FINAL = "FINALIZATION"  # 选人的最后阶段
NEVER = float("-inf")

LANDED, CANCELLED, GONE, TOO_LATE, LEFT, OFFLINE = "换到了", "取消", "不在了", "没换到", "选人结束", "没连上"


@dataclass
class Try:
    """排上的一个英雄。"""

    champion: int
    clock: str
    early: bool  # 点的时候初选还没结束
    cooling: float  # 点的时候冷却还剩几秒，0 是已经过了
    at: float
    times: int = 0  # 试了几次
    last: float = NEVER  # 上一次什么时候试的
    reply: SwapReply | None = None  # 客户端上一次怎么回应的
    end: str = ""  # 怎么结束的，还排着是空的
    took: float = 0.0  # 点了以后几秒换到的


def due(now: float, last: float, opens: float) -> bool:
    """冷却估计在 opens 结束，上一次是 last 试的，现在该不该再试一次。刚点的时候马上试。"""
    return now - last >= (FAST_S if opens - EARLY_S <= now <= opens + AFTER_S else PROBE_S)


class Bench(QObject):
    changed = Signal()

    _looked = Signal(object, float)
    _answered = Signal(int, object)

    def __init__(self, workers: Workers, game: GameWatcher, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self.workers, self.game = workers, game
        self.tries: list[Try] = []  # 新的在前
        self._lcu: LcuClient | None = None  # 只在后台线程里用
        self._busy = self._asking = False  # 正在看、正在试
        self._forget()
        self._timer = QTimer(self)
        self._timer.setInterval(LOOK_MS)
        self._timer.timeout.connect(self._look)
        self._looked.connect(self._on_look)
        self._answered.connect(self._on_answer)
        game.changed.connect(self._on_client)

    def _forget(self) -> None:
        self.session: ChampSelectState | None = None
        self._seen: dict[int, float] = {}  # 替补席上的英雄 → 什么时候看到它放上来的
        self._final = self._swapped = NEVER  # 什么时候进的最后阶段、自己换的英雄

    def stop(self) -> None:
        self._timer.stop()

    @property
    def want(self) -> Try | None:
        """正排着的那个。"""
        return self.tries[0] if self.tries and not self.tries[0].end else None

    @property
    def early(self) -> bool:
        """初选还没结束。"""
        return self.session is not None and self.session.phase != FINAL

    def opens(self, champion: int) -> float:
        """这个英雄的冷却什么时候结束：刚放上替补席、选人刚进最后阶段、自己刚换过一次，都从那时起算三秒。"""
        return max(self._seen.get(champion, NEVER), self._final, self._swapped) + COOLDOWN_S

    def cooling(self, champion: int) -> float:
        """冷却还剩几秒。"""
        return max(0.0, self.opens(champion) - time.monotonic())

    def _on_client(self, snap: ClientSnapshot, _prev: ClientSnapshot) -> None:
        selecting = snap.phase == "ChampSelect"
        if selecting == self._timer.isActive():
            return
        if selecting:
            self._timer.start(LOOK_MS)
            self._look()
        else:
            self._timer.stop()
            self._finish(LEFT)
            self._forget()
            self.changed.emit()

    # ------------------------------------------------------------------ 看替补席
    def _look(self) -> None:
        creds = self.game.credentials
        if self._busy or creds is None:
            return
        self._busy = True
        self.workers.chat.submit(self._read, creds)

    def _read(self, creds: LcuCredentials) -> None:
        """后台线程。"""
        session = None
        try:
            session = self._client(creds).champ_select()
        except Exception:  # noqa: BLE001  客户端刚好关了
            self._lcu = None
        self._looked.emit(session, time.monotonic())

    def _client(self, creds: LcuCredentials) -> LcuClient:
        if self._lcu is None or self._lcu.creds != creds:
            self._lcu = LcuClient(creds)
        return self._lcu

    def _on_look(self, session: ChampSelectState | None, now: float) -> None:
        self._busy = False
        if not self._timer.isActive():  # 选人已经结束
            return
        if session is not None:  # 偶尔一次没读到，当作没变
            self._settle(session, now)
            self._note(session, now)
        self._go(now)
        self._timer.setInterval(WAIT_MS if self.want else LOOK_MS)
        self.changed.emit()

    def _settle(self, session: ChampSelectState, now: float) -> None:
        """排着的那个换到了没有，还在不在。"""
        t = self.want
        if t is None:
            return
        if session.my_champion_id == t.champion:
            t.took = now - t.at
            self._finish(LANDED)
        elif t.champion not in session.bench_champion_ids:
            self._finish(GONE)

    def _note(self, session: ChampSelectState, now: float) -> None:
        """记下三种冷却各从什么时候开始。"""
        before, self.session = self.session, session
        if session.phase == FINAL and (before is None or before.phase != FINAL):
            self._final = now
            if self.want is not None:  # 初选时就排上的：现在能换了，马上试
                self.want.last = NEVER
        if before is not None and before.my_champion_id and session.my_champion_id != before.my_champion_id:
            self._swapped = now
        self._seen = {c: self._seen.get(c, now) for c in session.bench_champion_ids}

    # ------------------------------------------------------------------ 换
    def swap(self, champion: int) -> None:
        """玩家点了替补席上的一个英雄：排上它。排着的就是它的话，再点一次是取消。"""
        if not self._timer.isActive() or champion not in self._seen:
            return
        before = self.want
        self._finish(CANCELLED)
        if before is None or before.champion != champion:
            now = time.monotonic()
            self.tries = [Try(champion, time.strftime("%H:%M:%S"), self.early, self.cooling(champion), now), *self.tries][:KEEP]
            self._timer.setInterval(WAIT_MS)
            self._go(now)
        self.changed.emit()

    def _finish(self, end: str) -> None:
        if (t := self.want) is not None:
            t.end = end

    def _go(self, now: float) -> None:
        """排着的英雄，到了该试的时候就试一次。"""
        t, creds = self.want, self.game.credentials
        if t is None or self._asking or creds is None:
            return
        # 初选什么时候结束不知道，先隔一会儿试一次；冷却早就过了的，从点的时候算起
        opens = float("inf") if self.early else max(self.opens(t.champion), t.at)
        if t.times >= MOST or now > opens + GIVE_UP_S:
            self._finish(TOO_LATE)
        elif due(now, t.last, opens):
            t.times, t.last, self._asking = t.times + 1, now, True
            self.workers.chat.submit(self._send, creds, t.champion)

    def _send(self, creds: LcuCredentials, champion: int) -> None:
        """后台线程。"""
        try:
            reply = self._client(creds).swap_bench(champion)
        except Exception as exc:  # noqa: BLE001
            reply, self._lcu = SwapReply(False, message=exc.__class__.__name__), None
        self._answered.emit(champion, reply)

    def _on_answer(self, champion: int, reply: SwapReply) -> None:
        self._asking = False
        t = self.want
        if t is not None and t.champion == champion:  # 不然是已经取消了
            t.reply = reply
            if not reply.sent:
                self._finish(OFFLINE)
        self.changed.emit()
        self._look()  # 马上看换到没有，不等下一次定时
