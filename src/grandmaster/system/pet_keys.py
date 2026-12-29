"""路飞桌宠功能菜单的按键：按住一个键在鼠标旁展开功能菜单，鼠标滑到按钮上松开即触发，零点击不抢焦点。

听按键的办法与 :mod:`grandmaster.system.chat_keys` 一致：只在路飞可用的对局窗口（云顶、大乱斗）
或「放出来看看」桌面演示时监听这一个键，其余时间不做轮询。
"""

from __future__ import annotations

from collections.abc import Callable, Collection

from grandmaster.config import ARAM, TFT
from grandmaster.system.chat_keys import key_code
from grandmaster.system.hotkey import IDLE_S, WATCH_S, Keys, KeyWatch
from grandmaster.system.windows import GAME_WINDOW_CLASS, TFT_WINDOW_CLASS

DEMO = "demo"


class PetKeys(KeyWatch):
    """按住呼出路飞菜单的监听器。回调在监听线程里调用。

    - ``places``：允许触发的模式集合（``{ARAM}`` / ``{TFT}`` / 两者皆有）。
    - ``demo``：正在桌面演示时设为 True，任意窗口在前台都可以按住试用。
    - ``tft_pids``：云顶游戏进程号列表的获取函数（国服独立客户端类名兜底）。
    """

    def __init__(
        self,
        key: str,
        on_open: Callable[[str], None],
        on_release: Callable[[], None],
        on_cancel: Callable[[], None],
        tft_pids: Callable[[], Collection[int]] = tuple,
        make_keys: Callable[[], Keys] = Keys,
    ) -> None:
        super().__init__(make_keys)
        self.key = key
        self.on_open = on_open
        self.on_release = on_release
        self.on_cancel = on_cancel
        self._tft_pids = tft_pids
        self.places: frozenset[str] = frozenset()
        self.demo = False
        self._vk = 0
        self._place = ""  # 按住时是在哪个模式里
        self._fresh = False  # 在目标窗口里见过它是松开的，避免按着切窗口误触发

    def _current_place(self) -> str:
        if self.demo:
            return DEMO
        if not self.places:
            return ""
        front = self.keys.front_class()
        if ARAM in self.places and front == GAME_WINDOW_CLASS:
            return ARAM
        if TFT in self.places:
            if front == TFT_WINDOW_CLASS:
                return TFT
            pids = self._tft_pids()
            if pids and self.keys.front_pid() in pids:
                return TFT
        return ""

    def look(self) -> float:
        self._vk = self._vk or key_code(self.keys, self.key)
        where = self._current_place()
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
