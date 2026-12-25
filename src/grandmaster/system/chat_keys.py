"""快捷发话的按键：按住一个键看短语，鼠标移到要说的那句上，松开就发。

听按键的办法和 :mod:`grandmaster.system.hotkey` 一样：只问这一个键按着没有，只在正在选人或者对局中、英雄联盟的窗口在最前面时才问。

原来是按住以后再按数字，靠登记热键把数字从游戏那里截下来（不截的话，按 1 会用掉一号格的装备）。国服的游戏里登记了也收不到，
截不住，所以改成用鼠标挑，按住的键也换成游戏里没用到的。
"""

from __future__ import annotations

from typing import Callable

from grandmaster.system.hotkey import IDLE_S, WATCH_S, Keys, KeyWatch, parse_hotkey
from grandmaster.system.windows import CLIENT_WINDOW_CLASS, GAME_WINDOW_CLASS

GAME, SELECT = "game", "select"
PLACES = {GAME_WINDOW_CLASS: GAME, CLIENT_WINDOW_CLASS: SELECT}
TILDE, TILDE_SCAN = "~", 0x29
MOUSE = {"mouse4": 0x05, "mouse5": 0x06}  # 鼠标侧键：后退、前进


def key_code(keys: Keys, name: str) -> int:
    """键名 → 虚拟键。「~」按位置找（数字 1 左边那个），不同语言的键盘上编号不一样。"""
    if name == TILDE:
        return keys.at(TILDE_SCAN) or 0xC0
    return MOUSE.get(name) or parse_hotkey(name)[1]


class ChatKeys(KeyWatch):
    """几个回调都在单独的线程里调用：on_open(在哪里)、on_release()、on_cancel()（按着的时候切走了，或者这一局结束了）。

    places：现在哪些地方可以用，由外面随时改：选人时是 {SELECT}，对局中是 {GAME}，其他时候为空。
    """

    def __init__(self, key: str, on_open: Callable[[str], None], on_release: Callable[[], None],
                 on_cancel: Callable[[], None], make_keys: Callable[[], Keys] = Keys) -> None:
        super().__init__(make_keys)
        self.key, self.on_open, self.on_release, self.on_cancel = key, on_open, on_release, on_cancel
        self.places: frozenset[str] = frozenset()
        self._vk = 0
        self._place = ""  # 按住的时候，是在哪里
        self._fresh = False  # 在这个窗口里看到它是松开的：接下来按下才算，按着切进来的不算

    def look(self) -> float:
        self._vk = self._vk or key_code(self.keys, self.key)
        place = PLACES.get(self.keys.front_class(), "")
        where = place if place in self.places else ""
        down = bool(where) and self.keys.is_down(self._vk)
        if self._place:
            if where != self._place:
                self._place = ""
                self.on_cancel()
            elif not down:
                self._place = ""
                self.on_release()
        elif down and self._fresh:
            self._place = where
            self.on_open(where)
        self._fresh = bool(where) and not down
        return WATCH_S if where else IDLE_S
