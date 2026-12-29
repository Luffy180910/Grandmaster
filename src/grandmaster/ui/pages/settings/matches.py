"""设置「通用」里的「模式」、「托盘」和「接受对局」。"""

from __future__ import annotations

from grandmaster.ui.context import UiContext
from grandmaster.ui.pages.settings.group import SettingsGroup

ACCEPT_NOTE = (
    "找到对局就马上接受，不会再问你；人不在电脑前时记得先关掉，不想接了可在客户端里退出排队。"
    "英雄联盟客户端里的模式都有效；云顶是单独的客户端，不起作用。"
)
TRAY_NOTE = "放进托盘后，游戏内提示、自动接受和桌宠照常工作；点击托盘图标回到窗口，右键点「退出」彻底关闭。"


class MatchSettings(SettingsGroup):
    def __init__(self, ctx: UiContext) -> None:
        super().__init__(ctx)
        self.section("模式").row("自动切换", self.toggle("客户端进了云顶或大乱斗的房间时，跟着切过去", "follow_client"))
        tray = self.section("托盘")
        tray.row("关闭按钮", self.toggle("点关闭时放进系统托盘，在后台继续运行", "close_to_tray"))
        tray.note(TRAY_NOTE)
        form = self.section("接受对局")
        form.row("自动接受", self.toggle("找到对局后直接接受", "auto_accept"))
        form.note(ACCEPT_NOTE)
