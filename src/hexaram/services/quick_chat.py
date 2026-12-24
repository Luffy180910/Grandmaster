"""快捷发话：按住一个键看短语，再按数字，替玩家发到队伍聊天里。

- 对局中：由 :mod:`hexaram.system.typist` 打进游戏的聊天框。
- 选人时：直接交给客户端发，不用打字。

默认关闭。按一下只发一句，发完要隔一会儿才能再发；没有连发、定时发、自动发，短语里也不会带上别人的战绩
（AGENTS.md 第 3 节第 1 条）。
"""

from __future__ import annotations

import time
from typing import Iterable

from PySide6.QtCore import QObject, Signal

from hexaram.config import Settings
from hexaram.game.lcu import LcuClient
from hexaram.services.game_watcher import GameWatcher
from hexaram.services.models import ClientSnapshot
from hexaram.services.workers import Workers
from hexaram.system.chat_keys import GAME, SELECT, ChatKeys
from hexaram.system.elevation import is_admin
from hexaram.system.typist import type_line
from hexaram.system.windows import GAME_WINDOW_CLASS, window_info

MAX_LINES = 9  # 数字键 1 到 9
MAX_CHARS = 40
REST_S = 2.0  # 两句之间至少隔这么久，免得刷屏被禁言
NEED_ADMIN = "游戏是用管理员身份运行的，助手也要这样打开才能替你打字。「设置 → 通用 → 快捷发话」里有按钮"
MAYBE_ADMIN = "没发出去的话，用管理员身份打开助手再试"
TOO_FAST = "刚发过一句，等一下再按"
NO_ROOM = "没发出去：客户端里没有找到选人的聊天"


def tidy(lines: Iterable[str]) -> list[str]:
    """去掉空行、换行和看不见的字符，太长的截断，最多九句。"""
    out = []
    for line in lines:
        text = "".join(ch if ch.isprintable() else " " for ch in str(line)).strip()[:MAX_CHARS].strip()
        if text:
            out.append(text)
    return out[:MAX_LINES]


class QuickChat(QObject):
    changed = Signal()  # 面板要出来、收起，或者上面的提示变了；设置变了

    _opened = Signal(str, bool)
    _picked = Signal(int)
    _closed = Signal()
    _took = Signal(bool)
    _sent = Signal(str)

    def __init__(self, settings: Settings, workers: Workers, game: GameWatcher, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self.settings, self.workers, self.game = settings, workers, game
        self.where = ""  # 面板开着时，是在对局里还是在选人；收起时为空
        self.note = ""  # 面板最下面的提示
        self.blocked = False  # 面板开着，但是发不了：只写原因，不列短语
        self.key_taken = False  # 按住的那个键被别的程序占了
        self._keys: ChatKeys | None = None
        self._sending = False
        self._last = float("-inf")
        self._opened.connect(self._on_open)
        self._picked.connect(self.send)
        self._closed.connect(self._on_close)
        self._took.connect(self._on_took)
        self._sent.connect(self._on_sent)
        game.changed.connect(self._on_client)

    @property
    def lines(self) -> list[str]:
        return tidy(self.settings.chat_lines)

    def start(self) -> None:
        if self.settings.quick_chat and self._keys is None:
            self._keys = ChatKeys(self.settings.chat_key, self._opened.emit, self._picked.emit, self._closed.emit,
                                  self._took.emit)
            self._keys.places = self._places(self.game.snapshot)
            self._keys.start()

    def stop(self) -> None:
        if self._keys is not None:
            self._keys.stop()
            self._keys = None
        self.key_taken = False
        self._on_close()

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
        if snap.phase == "ChampSelect":
            return frozenset({SELECT})
        return frozenset({GAME}) if snap.in_game else frozenset()

    def _on_client(self, snap: ClientSnapshot, _prev: ClientSnapshot) -> None:
        if self._keys is not None:
            self._keys.places = self._places(snap)

    def _on_open(self, where: str, seen: bool) -> None:
        self.where, self.note = where, ""
        self.blocked = where == GAME and not seen
        if self.blocked:
            self.note = NEED_ADMIN
        elif where == GAME and not is_admin():
            self.note = MAYBE_ADMIN
        self.changed.emit()

    def _on_close(self) -> None:
        if self.where:
            self.where = self.note = ""
            self.changed.emit()

    def _on_took(self, taken: bool) -> None:
        self.key_taken = taken
        self.changed.emit()

    # ------------------------------------------------------------------ 发
    def send(self, number: int) -> None:
        """发第几句，从 1 数。"""
        lines, where = self.lines, self.where
        if not where or self.blocked or not 1 <= number <= len(lines):
            return
        if self._sending or time.monotonic() - self._last < REST_S:
            self._say(TOO_FAST)
            return
        self._sending = True
        self.workers.chat.submit(self._send, where, lines[number - 1], self.game.credentials)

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
        self._sent.emit(problem)

    def _on_sent(self, problem: str) -> None:
        self._sending = False
        if not problem:
            self._last = time.monotonic()
        self._say(problem)

    def _say(self, text: str) -> None:
        """有问题才写出来。发出去的那句在聊天里看得到，不用再说。"""
        if self.where and text:
            self.note = text
            self.changed.emit()


def _game_in_front() -> bool:
    game = window_info(GAME_WINDOW_CLASS)
    return game is not None and game.foreground
