"""替补席测试：自定义房间里点一下替补席上的英雄，冷却一结束马上换。冷却中的也能点，先排上。只在试用版里有。

- 冷却是服务器在管，跳不过去：冷却期间把换人发过去，客户端回应成功，英雄却不动。作者 2026-12-24 在自定义房间里试过，
  冷却中的换不到；github.com/sunerpy/winer 在国服的海斗里也碰到过，github.com/zeqino/hex-swap 原来写着不用等，当天就
  改成等满三秒。所以守着它，一结束就换；不去找绕过服务器的办法。
- 要等三秒的有三种（英雄联盟维基，25.13 版本以后）：英雄刚放上替补席；选人刚进入最后阶段，整个替补席一起算；自己刚换过一次。
  初选还没结束时，别人没选的卡也换不了，同样是回应成功、实际没换（github.com/lay-codes/aram-picker）。
- 只在自定义房间里发：每次发之前 :meth:`~hexaram.game.lcu.LcuClient.swap_in_custom_room` 都会重新问客户端。
  匹配到的对局里，冷却是留给队友的时间，不能这样抢（AGENTS.md 第 3 节第 1 条）。
- 一次只排一个，是玩家自己点的那个；换到、取消、不在替补席上了，或者冷却结束以后好几秒还没换到，就停。
- 客户端回应成功不等于换到了，要看选人会话里手上的英雄真的变了没有。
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

LOOK_MS, WAIT_MS, SLOW_MS = 100, 40, 2000  # 自定义房间里、排着英雄的时候、别的房间里，隔多久看一次
ROOM_S = 1.0  # 隔多久重新问一次是不是自定义房间
COOLDOWN_S = 3.0
EARLY_S, AFTER_S = 0.3, 1.5  # 冷却快结束和刚结束的这一段试得勤。提前一点：看到英雄放上来时，服务器那边已经开始算了
FAST_S, PROBE_S = 0.15, 1.0  # 这一段里、别的时候，隔多久试一次。照 winer 在国服用的来
GIVE_UP_S = 5.0  # 冷却结束这么久还没换到，就不试了
MOST = 40  # 排上一次最多试这么多次
KEEP = 8
FINAL = "FINALIZATION"  # 选人的最后阶段
NEVER = float("-inf")

LANDED, CANCELLED, GONE, TOO_LATE, LEFT, NOT_CUSTOM, OFFLINE = "换到了", "取消", "不在了", "没换到", "选人结束", "不是自定义", "没连上"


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
    took: float = 0.0  # 换到用了几秒
    from_lock: bool = False  # took 从开始冷却算起；冷却早就过了的，或者没看到是什么时候开始的，从点的时候算起


def due(now: float, last: float, opens: float) -> bool:
    """冷却估计在 opens 结束，上一次是 last 试的，现在该不该再试一次。刚点的时候先试一次：万一不用等呢。"""
    return now - last >= (FAST_S if opens - EARLY_S <= now <= opens + AFTER_S else PROBE_S)


class BenchTest(QObject):
    changed = Signal()

    _looked = Signal(object, object, float)
    _answered = Signal(int, object)

    def __init__(self, workers: Workers, game: GameWatcher, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self.workers, self.game = workers, game
        self.tries: list[Try] = []  # 新的在前
        self._lcu: LcuClient | None = None  # 只在后台线程里用
        self._busy = self._asking = False  # 正在看、正在试
        self._forget()
        self._timer = QTimer(self)
        self._timer.setInterval(SLOW_MS)
        self._timer.timeout.connect(self._look)
        self._looked.connect(self._on_look)
        self._answered.connect(self._on_answer)
        if for_testing():
            game.changed.connect(self._on_client)

    def _forget(self) -> None:
        self.custom: bool | None = None  # 是不是自定义房间；不在选人、还没读到时为空
        self.session: ChampSelectState | None = None
        self._seen: dict[int, float] = {}  # 替补席上的英雄 → 什么时候看到它放上来的
        self._final = self._swapped = self._room_at = NEVER  # 什么时候进的最后阶段、自己换的英雄、问的是不是自定义房间
        self._first = NEVER  # 什么时候看的第一眼。在这之前开始的冷却，不知道是从什么时候开始的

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
        """这个英雄的冷却估计什么时候结束。"""
        return max(self._seen.get(champion, NEVER), self._final, self._swapped) + COOLDOWN_S

    def cooling(self, champion: int) -> float:
        """冷却还剩几秒。"""
        return max(0.0, self.opens(champion) - time.monotonic())

    def _on_client(self, snap: ClientSnapshot, _prev: ClientSnapshot) -> None:
        selecting = snap.phase == "ChampSelect"
        if selecting == self._timer.isActive():
            return
        if selecting:
            self._timer.start(SLOW_MS)
            self._look()
        else:
            self._timer.stop()
            self._finish(LEFT)
            self._forget()
            self.changed.emit()

    # ------------------------------------------------------------------ 看替补席
    def _look(self) -> None:
        creds, now = self.game.credentials, time.monotonic()
        if self._busy or creds is None:
            return
        self._busy = True
        ask = self.custom is None or now - self._room_at >= ROOM_S
        self._room_at = now if ask else self._room_at
        self.workers.chat.submit(self._read, creds, None if ask else self.custom)

    def _read(self, creds: LcuCredentials, custom: bool | None) -> None:
        """后台线程。"""
        session = None
        try:
            lcu = self._client(creds)
            custom = lcu.in_custom_room() if custom is None else custom
            session = lcu.champ_select()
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
        self.custom = self.custom if custom is None else custom
        if self.custom is False:
            self._finish(NOT_CUSTOM)
        if session is not None:  # 偶尔一次没读到，当作没变
            self._settle(session, now)
            self._note(session, now)
        self._go(now)
        self._timer.setInterval(WAIT_MS if self.want else LOOK_MS if self.custom else SLOW_MS)
        self.changed.emit()

    def _settle(self, session: ChampSelectState, now: float) -> None:
        """排着的那个换到了没有，还在不在。"""
        t = self.want
        if t is None:
            return
        if session.my_champion_id == t.champion:
            opens = self.opens(t.champion)
            t.from_lock = opens > t.at and opens - COOLDOWN_S > self._first
            t.took = now - (opens - COOLDOWN_S if t.from_lock else t.at)
            self._finish(LANDED)
        elif t.champion not in session.bench_champion_ids:
            self._finish(GONE)

    def _note(self, session: ChampSelectState, now: float) -> None:
        """记下三种冷却各从什么时候开始。"""
        before, self.session = self.session, session
        if before is None:
            self._first = now
        if session.phase == FINAL and (before is None or before.phase != FINAL):
            self._final = now
        if before is not None and before.my_champion_id and session.my_champion_id != before.my_champion_id:
            self._swapped = now
        self._seen = {c: self._seen.get(c, now) for c in session.bench_champion_ids}

    # ------------------------------------------------------------------ 换
    def swap(self, champion: int) -> None:
        """玩家点了替补席上的一个英雄：排上它。排着的就是它的话，再点一次是取消。"""
        if not self.custom or champion not in self._seen:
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
            reply = self._client(creds).swap_in_custom_room(champion)
        except Exception as exc:  # noqa: BLE001
            reply, self._lcu = SwapReply(False, message=exc.__class__.__name__), None
        self._answered.emit(champion, reply)

    def _on_answer(self, champion: int, reply: SwapReply) -> None:
        self._asking = False
        t = self.want
        if t is not None and t.champion == champion:  # 不然是已经取消了
            t.reply = reply
            if not reply.sent:
                self._finish(OFFLINE if reply.message else NOT_CUSTOM)
        self.changed.emit()
        self._look()  # 马上看换到没有，不等下一次定时
