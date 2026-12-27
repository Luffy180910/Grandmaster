"""设置里「云顶」的那一组：数据、记录、桌宠、数据来源。"""

from __future__ import annotations

from PySide6.QtCore import Signal

from grandmaster.ui.context import UiContext
from grandmaster.ui.pages.settings.group import SettingsGroup, in_row
from grandmaster.ui.widgets.basic import button, label

PET_PLACES = {"free": "自由走", "shop": "沿着商店上沿", "corners": "只在两个下角"}
PET_TALKS = {"quiet": "安静", "normal": "正常", "chatty": "话多"}
PET_NOTE = (
    "它只说已经发生的事，比如掉了多少血、升到几级，不教你下一步怎么打。这些数字来自「对局」页的记录，关掉记录它就不出来。<br>"
    "游戏要用无边框或窗口模式。鼠标点不到它，指着它会变淡；选海克斯时它会让开；截图和录屏里没有它。"
)
SOURCES = (
    "弈子、羁绊、装备和海克斯来自国服官网 lol.qq.com/tft。阵容和装备的名次来自 tftstats（stats.tftsimulator.app），"
    "是韩服、欧服、美服大师以上的排位；看哪个段位在侧栏选。<br>"
    "打开「记录我的云顶对局」后，局中会读选海克斯界面上的名字和你自己每个回合的金币、等级、血量，打完在「对局」页看。"
)


class TftSettings(SettingsGroup):
    petChanged = Signal()  # 桌宠：开关、走哪里、话多少
    petTried = Signal()  # 放出来看看

    def __init__(self, ctx: UiContext) -> None:
        super().__init__(ctx)
        form = self.section("数据")
        self.data_text = label("切到云顶时才会读取", "muted", wrap=True)
        form.row("当前数据", self.data_text)
        form.row("", in_row(button("更新云顶数据", self.c.tft.update)))
        self.section("记录").row("我的对局", label("在云顶的「对局」页里打开或关闭", "muted"))
        form, changed = self.section("桌宠"), self.petChanged.emit
        form.row("放出来", self.toggle("对局里有个小家伙走来走去，说几句刚发生的事", "tft_pet", changed))
        form.row("走哪里", self.choice(PET_PLACES, "tft_pet_place", changed))
        form.row("话多少", self.choice(PET_TALKS, "tft_pet_talk", changed))
        form.row("", in_row(button("放出来看看", self.petTried.emit), label("不用开云顶，在桌面上走一分钟", "faint")))
        form.note(PET_NOTE)
        self.section("来源").note(SOURCES)
        self.c.statusChanged.connect(self._on_status)

    def _on_status(self, key: str, message: str) -> None:
        """侧栏只显示当前模式的数据，这里一直看得到。"""
        if key == "tft":
            self.data_text.setText(message)
