"""快捷发话：按住一个键看短语，鼠标移到要说的那句上，松开就替玩家发到队伍聊天里。

- 对局中：由 :mod:`grandmaster.system.typist` 打进游戏的聊天框。
- 选人时：直接交给客户端发，不用打字。

默认开启。松开一次发一句，上一句还在打的时候又松开一次，就排在后面接着打。
"""

from __future__ import annotations

import time
from typing import Iterable

from PySide6.QtCore import QObject, QTimer, Signal

from grandmaster.config import TFT, Settings
from grandmaster.game.lcu import LcuClient
from grandmaster.services.game_watcher import GameWatcher
from grandmaster.services.models import ClientSnapshot
from grandmaster.services.workers import Workers
from grandmaster.system.chat_keys import GAME, SELECT, ChatKeys
from grandmaster.system.elevation import is_admin
from grandmaster.system.log import log, unexpected
from grandmaster.system.typist import BLOCKED, format_all_chat, type_line
from grandmaster.system.windows import GAME_WINDOW_CLASS, window_info

TEAM, ALL = "team", "all"  # 发给队友 / 发给所有人（仅对局中）
MAX_LINES = 9
MAX_CHARS = 40
NOTE_MS, REMIND_MS = 3000, 10_000  # 没发出去的原因、没有管理员身份的提醒，在画面上留多久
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
    _sent = Signal(str, str)  # where, problem（发给队友）
    _sent_all = Signal(str, str)  # where, problem（发给所有人）

    def __init__(self, settings: Settings, workers: Workers, game: GameWatcher, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self.settings, self.workers, self.game = settings, workers, game
        self.where = ""  # 面板开着时，是在对局里还是在选人；收起时为空
        self.holding = False  # 正按着，要列出短语。松开以后面板还开着，是有话要说
        self.pointed = -1  # 鼠标指着第几句，从 0 数；没指着是 -1。由界面告诉
        self.pointed_channel = TEAM  # 鼠标指着哪一栏：TEAM 发给队友 | ALL 发给所有人
        self.note = ""  # 要说的话：没发出去的原因
        self.last = ""  # 最近一次按了以后怎么样，写在设置里，没反应时看得出卡在哪一步
        self._keys: ChatKeys | None = None
        self._reminded = False
        self._heard = False  # 在对局里收到过按键：那就用得了，不用提醒管理员身份
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.timeout.connect(self._close)
        self._opened.connect(self._on_open)
        self._released.connect(self._on_release)
        self._cancelled.connect(self._close)
        self._sent.connect(self._on_sent)
        self._sent_all.connect(lambda w, p: self._on_sent(w, p, True))
        game.changed.connect(self._on_client)

    @property
    def lines(self) -> list[str]:
        return tidy(self.settings.chat_lines)

    @property
    def all_lines(self) -> list[str]:
        """对局中「发给所有人」一栏的短语；关掉开关或不在对局时界面不列出来。"""
        return tidy(self.settings.chat_all_lines) if self.settings.chat_all_enabled else []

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

    def set_all_enabled(self, on: bool) -> None:
        self._save("chat_all_enabled", on)
        self.changed.emit()

    def set_all_lines(self, lines: Iterable[str]) -> None:
        self._save("chat_all_lines", tidy(lines))
        self.changed.emit()

    def _save(self, key: str, value) -> None:
        setattr(self.settings, key, value)
        self.settings.save()

    # ------------------------------------------------------------------ 按键
    @staticmethod
    def _places(snap: ClientSnapshot) -> frozenset[str]:
        """现在哪里可以用。云顶是独立模式，这里只管英雄联盟对局和选人。"""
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
        self.where, self.holding, self.note, self.pointed, self.pointed_channel = where, True, "", -1, TEAM
        self._heard = self._heard or where == GAME
        self._log(where, "收到了按键，没有挑哪一句")
        self.changed.emit()

    def point(self, index: int, channel: str = TEAM) -> None:
        """界面告诉：鼠标指着哪一栏（TEAM/ALL）的第几句，从 0 数；没指着是 -1。"""
        self.pointed = index
        self.pointed_channel = ALL if channel == ALL else TEAM

    def _on_release(self) -> None:
        if not self.holding:  # 按着的时候切走了，面板已经收起：不发
            return
        where, index, channel = self.where, self.pointed, self.pointed_channel
        all_chat = channel == ALL and where == GAME
        lines = self.all_lines if all_chat else self.lines
        self._close()
        if not 0 <= index < len(lines):
            return
        self.workers.chat.submit(self._send, where, lines[index], self.game.credentials, all_chat)  # 只有一个线程，自然是一句一句来

    def _close(self) -> None:
        self._timer.stop()
        if self.where:
            self.where, self.holding, self.note, self.pointed, self.pointed_channel = "", False, "", -1, TEAM
            self.changed.emit()

    # ------------------------------------------------------------------ 发
    def _send(self, where: str, text: str, creds, all_chat: bool = False) -> None:
        """后台线程。"""
        problem = NO_ROOM
        try:
            if where == GAME:
                payload = format_all_chat(text) if all_chat else text
                problem = type_line(payload, _game_in_front)
            elif creds is not None and LcuClient(creds).say_in_champ_select(text):
                problem = ""
        except Exception as exc:  # 客户端刚好关了、系统不让
            unexpected("发快捷短语", exc)
            problem = f"没发出去：{exc.__class__.__name__}"
        if problem == BLOCKED or (problem == NO_ROOM and creds is not None):
            log.error("快捷短语：%s", problem)
        if all_chat:
            self._sent_all.emit(where, problem)
        else:
            self._sent.emit(where, problem)

    def _on_sent(self, where: str, problem: str, all_chat: bool = False) -> None:
        if problem:
            self._say(where, problem)
            return
        if where == GAME:
            msg = "收到了按键，已发给所有人" if all_chat else "收到了按键，字也打进去了"
        else:
            msg = "交给客户端发出去了"
        self._log(where, msg)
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
