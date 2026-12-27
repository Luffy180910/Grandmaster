"""叠在客户端和游戏上的全部东西：大乱斗的几块面板、快捷发话、按热键存记录时说的那一声、云顶的桌宠。不用切到助手窗口也能看到。"""

from __future__ import annotations

from PySide6.QtCore import QRect

from grandmaster.system.windows import window_info
from grandmaster.ui.icons import IconCache
from grandmaster.ui.ingame.aram.hud import AramHud
from grandmaster.ui.ingame.chat import ChatHud
from grandmaster.ui.ingame.feedback import FeedbackHud
from grandmaster.ui.ingame.tft.pet import PetHud
from grandmaster.ui.theme import Theme


class InGameLayer:
    def __init__(self, controller, theme: Theme, icons: IconCache | None = None, window_finder=window_info) -> None:
        """window_finder：按窗口类名找客户端和游戏的窗口，测试时换成假的。"""
        self.theme = theme.hud()  # 始终是深色，不跟着浅色外观变
        self.aram = AramHud(controller, self.theme, icons, window_finder)
        self.chat = ChatHud(controller, self.theme, window_finder, self._build_panel)
        self.feedback = FeedbackHud(controller.feedback, self.theme)
        self.pet = PetHud(controller, self.theme)
        self.parts = (self.aram, self.chat, self.feedback, self.pet)
        self.aram.refreshed.connect(self.chat.refresh)

    def _build_panel(self) -> QRect | None:
        build = self.aram.build
        return build.geometry() if build.isVisible() else None

    def set_accent(self, accent: str) -> None:
        self.theme.set_look(accent, "dark")
        for part in self.parts:
            for w in part.windows():
                if hasattr(w, "recolor"):  # 颜色写在控件自己的样式里，要重新写一遍
                    w.recolor()
                w.update()

    def set_profile(self, nickname: str, avatar: str) -> None:
        self.aram.overlay.set_profile(nickname, avatar)

    def close(self) -> None:
        for part in self.parts:
            part.close()
