"""设置「通用」里的「模式」和「接受对局」。"""

from __future__ import annotations

from grandmaster.ui.context import UiContext
from grandmaster.ui.pages.settings.group import SettingsGroup

ACCEPT_NOTE = (
    "找到对局就马上接受，不会再问你；人不在电脑前时记得先关掉，不想接了可在客户端里退出排队。"
    "英雄联盟客户端里的模式都有效；云顶是单独的客户端，不起作用。"
)


class MatchSettings(SettingsGroup):
    def __init__(self, ctx: UiContext) -> None:
        super().__init__(ctx)
        self.section("模式").row("自动切换", self.toggle("客户端进了云顶或大乱斗的房间时，跟着切过去", "follow_client"))
        form = self.section("接受对局")
        form.row("自动接受", self.toggle("找到对局后直接接受", "auto_accept"))
        form.note(ACCEPT_NOTE)
