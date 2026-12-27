"""查这一局的队友和对手最近的战绩：选人时四个队友，进了加载界面再加上对面五个，一个人查一次。"""

from __future__ import annotations

from dataclasses import dataclass

from PySide6.QtCore import QObject, QTimer, Signal

from grandmaster.config import ARAM, Settings
from grandmaster.data.aram.players import Played, recent_games
from grandmaster.engine.aram.players import Form, form
from grandmaster.game.lcu import LcuClient, Seat
from grandmaster.services.game_watcher import GameWatcher
from grandmaster.services.models import IN_GAME_PHASES, ClientSnapshot
from grandmaster.services.workers import Workers
from grandmaster.system.log import log, unexpected

READING, DONE, PRIVATE, FAILED = "reading", "done", "private", "failed"
HIDDEN, NOBODY = "hidden", "nobody"  # 名字被游戏藏起来了；没有编号，多半是电脑玩家
RETRY_S = (3.0, 8.0)  # 没查到就隔一会儿再试，各隔多久
KEEP_PHASES = {"WaitingForStats", "PreEndOfGame", "EndOfGame", None}  # 刚打完、暂时没连上客户端：先留着


@dataclass(frozen=True)
class Found:
    """查到的一个人。"""

    state: str = READING
    name: str = ""
    games: tuple[Played, ...] = ()
    why: str = ""  # 没查到的原因


@dataclass(frozen=True)
class PlayerRow:
    """界面上的一行。"""

    champion: int
    state: str
    name: str = ""
    form: Form | None = None


class PlayerLookup(QObject):
    changed = Signal()  # 换了一局、换了英雄，或者多查到一个人

    _done = Signal(int, str, object, tuple)  # 第几轮、谁、Found、还能再试几次

    def __init__(self, settings: Settings, workers: Workers, game: GameWatcher, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self.settings, self.workers, self.game = settings, workers, game
        self.seats: tuple[Seat, ...] = ()
        self._found: dict[str, Found] = {}
        self._round = 0  # 换一局就加一：上一局的结果来晚了就不要
        self._done.connect(self._on_done)
        game.changed.connect(self._on_client)

    def set_enabled(self, on: bool) -> None:
        self.settings.lookup_players = on
        self.settings.save()
        if not on:
            self.forget()

    def stop(self) -> None:
        self._round += 1

    def forget(self) -> None:
        """清掉查到的，正在查的也不要了。"""
        self._round += 1
        if self.seats or self._found:
            self.seats, self._found = (), {}
            self.changed.emit()

    # ------------------------------------------------------------------ 给界面用
    def rows(self, ally: bool) -> list[PlayerRow]:
        """一边的几个人，不含自己。选人时换了英雄，「用这个英雄打过几局」跟着变。"""
        out = []
        for seat in self.seats:
            if seat.ally != ally:
                continue
            if not seat.puuid:
                out.append(PlayerRow(seat.champion, HIDDEN if seat.hidden else NOBODY))
            else:
                found = self._found[seat.puuid]
                out.append(PlayerRow(seat.champion, found.state, found.name, form(found.games, seat.champion)))
        return out

    @property
    def problem(self) -> str:
        """有人没查到时，写给玩家看的原因；都查到了时为空。"""
        return next((f.why for f in self._found.values() if f.state == FAILED and f.why), "")

    # ------------------------------------------------------------------ 什么时候查
    def _on_client(self, snap: ClientSnapshot, prev: ClientSnapshot) -> None:
        if not self.settings.lookup_players or snap.phase in KEEP_PHASES:
            return
        selecting = snap.phase == "ChampSelect"
        playing = selecting or snap.phase in IN_GAME_PHASES
        if not playing or snap.mode not in (ARAM, None) or (selecting and prev.phase != "ChampSelect"):
            self.forget()
        if playing and snap.mode == ARAM and snap.seats and snap.seats != self.seats:
            self._sit(snap.seats)

    def _sit(self, seats: tuple[Seat, ...]) -> None:
        self.seats = seats
        people = dict.fromkeys(s.puuid for s in seats if s.puuid)
        new = [p for p in people if p not in self._found]
        self._found = {p: self._found.get(p, Found()) for p in people}  # 已经不在这一局的人不留
        for puuid in new:
            self._ask(puuid, RETRY_S)
        self.changed.emit()

    def _ask(self, puuid: str, waits: tuple[float, ...]) -> None:
        creds = self.game.credentials
        if creds is None:
            self._on_done(self._round, puuid, Found(FAILED, why="客户端刚好断开了"), waits)
        else:
            self.workers.net.submit(self._read, creds, self._round, puuid, waits)

    def _read(self, creds, number: int, puuid: str, waits: tuple[float, ...]) -> None:
        """后台线程。"""
        found = Found(FAILED)
        if number == self._round:  # 排队的时候可能已经换了一局
            try:
                found = look_up(LcuClient(creds, timeout=10.0), puuid, self.settings.queue_ids)
            except Exception as exc:  # noqa: BLE001  客户端刚好关了、太久没回应
                unexpected("查队友对手", exc)
                found = Found(FAILED, why=f"客户端没有回应（{exc.__class__.__name__}）")
        self._done.emit(number, puuid, found, waits)

    def _on_done(self, number: int, puuid: str, found: Found, waits: tuple[float, ...]) -> None:
        if number != self._round or puuid not in self._found:
            return
        if found.state == FAILED and waits:
            QTimer.singleShot(int(waits[0] * 1000), self, lambda: self._retry(number, puuid, waits[1:]))
            return
        if found.state == FAILED and self.game.credentials is not None:
            log.error("队友对手没查到：%s", found.why)
        self._found[puuid] = found
        self.changed.emit()

    def _retry(self, number: int, puuid: str, waits: tuple[float, ...]) -> None:
        if number == self._round and puuid in self._found:
            self._ask(puuid, waits)


def look_up(lcu: LcuClient, puuid: str, queues: list[int]) -> Found:
    """查一个人：先看他公不公开，公开的才读战绩。"""
    who = lcu.summoner(puuid)
    if who is None:
        return Found(FAILED, why=f"客户端没有给名字（{lcu.status}）")
    name = str(who.get("gameName") or who.get("displayName") or "")
    if who.get("privacy") == "PRIVATE":
        return Found(PRIVATE, name)
    payload = lcu.recent_matches(puuid)
    if payload is None:
        return Found(FAILED, name, why=f"客户端没有给战绩（{lcu.status}）")
    return Found(DONE, name, recent_games(payload, puuid, queues))
