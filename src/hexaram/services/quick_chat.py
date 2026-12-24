"""快捷发话：按住一个键看短语，鼠标移到要说的那句上，松开就替玩家发到队伍聊天里。

- 对局中：由 :mod:`hexaram.system.typist` 打进游戏的聊天框。
- 选人时：直接交给客户端发，不用打字。

默认关闭。松开一次只发一句，发完要隔一会儿才能再发；没有连发、定时发、自动发，短语里也不会带上别人的战绩
（AGENTS.md 第 3 节第 1 条）。
"""

from __future__ import annotations

import time
from typing import Iterable

from PySide6.QtCore import QObject, QTimer, Signal

from hexaram.config import Settings
from hexaram.game.lcu import LcuClient
from hexaram.game.mode import TFT
from hexaram.services.game_watcher import GameWatcher
from hexaram.services.models import ClientSnapshot
from hexaram.services.workers import Workers
from hexaram.system.chat_keys import GAME, SELECT, ChatKeys
from hexaram.system.elevation import is_admin
from hexaram.system.typist import type_line
from hexaram.system.windows import GAME_WINDOW_CLASS, window_info

MAX_LINES = 9
MAX_CHARS = 40
REST_S = 2.0  # 两句之间至少隔这么久，免得刷屏被禁言
NOTE_MS, REMIND_MS = 3000, 10_000  # 没发出去的原因、没有管理员身份的提醒，在画面上留多久
TOO_FAST = "刚发过一句，等一下再发"
NO_ROOM = "没发出去：客户端里没有找到选人的聊天"
NOT_ADMIN = "快捷发话现在用不了：助手没有用管理员身份打开，收不到游戏里按的键。打完这局在「设置 → 通用」里换"


def tidy(lines: Iterable[str]) -> list[str]:
    """去掉空行、换行和看不见的字符，太长的截断，最多九句。"""
    out = []
    for line in lines:
        text = "".join(ch if ch.isprintable() else " " for ch in str(line)).strip()[:MAX_CHARS].strip()
        if text:
            out.append(text)
    return out[:MAX_LINES]


class QuickChat(QObject):
    changed = Signal()  # 面板要出来、收起，或者上面的话变了；设置变了

    _opened = Signal(str)
    _released = Signal()
    _cancelled = Signal()
    _sent = Signal(str, str)

    def __init__(self, settings: Settings, workers: Workers, game: GameWatcher, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self.settings, self.workers, self.game = settings, workers, game
        self.where = ""  # 面板开着时，是在对局里还是在选人；收起时为空
        self.holding = False  # 正按着，要列出短语。松开以后面板还开着，是有话要说
        self.pointed = -1  # 鼠标指着第几句，从 0 数；没指着是 -1。由界面告诉
        self.note = ""  # 要说的话：没发出去的原因
        self.last = ""  # 最近一次按了以后怎么样，写在设置里，没反应时看得出卡在哪一步
        self._keys: ChatKeys | None = None
        self._sending = self._reminded = False
        self._heard = False  # 在对局里收到过按键：那就用得了，不用提醒管理员身份
        self._last_sent = float("-inf")
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.timeout.connect(self._close)
        self._opened.connect(self._on_open)
        self._released.connect(self._on_release)
        self._cancelled.connect(self._close)
        self._sent.connect(self._on_sent)
        game.changed.connect(self._on_client)

    @property
    def lines(self) -> list[str]:
        return tidy(self.settings.chat_lines)

    def start(self) -> None:
        if self.settings.quick_chat and self._keys is None:
            self._keys = ChatKeys(self.settings.chat_key, self._opened.emit, self._released.emit, self._cancelled.emit)
            self._keys.places = self._places(self.game.snapshot)
            self._keys.start()

    def stop(self) -> None:
        if self._keys is not None:
            self._keys.stop()
            self._keys = None
        self._close()

    # ------------------------------------------------------------------ 设置
    def set_enabled(self, on: bool) -> None:
        self._save("quick_chat", on)
        if on:
            self.start()
        else:
            self.stop()

    def set_key(self, key: str) -> None:
        self._save("chat_key", key)
        self.stop()
        self.start()

    def set_lines(self, lines: Iterable[str]) -> None:
        self._save("chat_lines", tidy(lines))
        self.changed.emit()

    def _save(self, key: str, value) -> None:
        setattr(self.settings, key, value)
        self.settings.save()

    # ------------------------------------------------------------------ 按键
    @staticmethod
    def _places(snap: ClientSnapshot) -> frozenset[str]:
        """现在哪里可以用。云顶局中不放任何面板（AGENTS.md 第 3 节第 4 条），所以不能用。"""
        if snap.mode == TFT:
            return frozenset()
        if snap.phase == "ChampSelect":
            return frozenset({SELECT})
        return frozenset({GAME}) if snap.in_game else frozenset()

    def _on_client(self, snap: ClientSnapshot, _prev: ClientSnapshot) -> None:
        if self._keys is None:
            return
        self._keys.places = places = self._places(snap)
        if GAME not in places:
            self._reminded = False
        elif snap.live is not None and snap.live.opening and not self._reminded:  # 刚进游戏，还在泉水里
            self._reminded = True
            if not self._heard and not is_admin():
                self._say(GAME, NOT_ADMIN, REMIND_MS)

    def _on_open(self, where: str) -> None:
        self._timer.stop()
        self.where, self.holding, self.note, self.pointed = where, True, "", -1
        self._heard = self._heard or where == GAME
        self._log(where, "收到了按键，没有挑哪一句")
        self.changed.emit()

    def point(self, index: int) -> None:
        """界面告诉：鼠标指着第几句，从 0 数；没指着是 -1。"""
        self.pointed = index

    def _on_release(self) -> None:
        if not self.holding:  # 按着的时候切走了，面板已经收起：不发
            return
        where, index, lines = self.where, self.pointed, self.lines
        self._close()
        if not 0 <= index < len(lines):
            return
        if self._sending or time.monotonic() - self._last_sent < REST_S:
            self._say(where, TOO_FAST)
            return
        self._sending = True
        self.workers.chat.submit(self._send, where, lines[index], self.game.credentials)

    def _close(self) -> None:
        self._timer.stop()
        if self.where:
            self.where, self.holding, self.note = "", False, ""
            self.changed.emit()

    # ------------------------------------------------------------------ 发
    def _send(self, where: str, text: str, creds) -> None:
        """后台线程。"""
        problem = NO_ROOM
        try:
            if where == GAME:
                problem = type_line(text, _game_in_front)
            elif creds is not None and LcuClient(creds).say_in_champ_select(text):
                problem = ""
        except Exception as exc:  # noqa: BLE001  客户端刚好关了、系统不让
            problem = f"没发出去：{exc.__class__.__name__}"
        self._sent.emit(where, problem)

    def _on_sent(self, where: str, problem: str) -> None:
        self._sending = False
        if problem:
            self._say(where, problem)
            return
        self._last_sent = time.monotonic()
        self._log(where, "收到了按键，字也打进去了" if where == GAME else "交给客户端发出去了")
        self.changed.emit()

    def _say(self, where: str, text: str, ms: int | None = None) -> None:
        """有问题才写出来，过一会儿自己收起。发出去的那句在聊天里看得到，不用再说。"""
        self._log(where, text)
        if not self.holding:  # 又按住了，正在挑下一句：不打断
            self.where, self.note = where, text
            self._timer.start(ms or NOTE_MS)
        self.changed.emit()

    def _log(self, where: str, text: str) -> None:
        self.last = f"{time.strftime('%H:%M')} {'对局里' if where == GAME else '选人时'}：{text}"


def _game_in_front() -> bool:
    game = window_info(GAME_WINDOW_CLASS)
    return game is not None and game.foreground
