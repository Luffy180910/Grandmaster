"""设置里「云顶」的那一组：数据、记录、桌宠、数据来源。"""

from __future__ import annotations

from PySide6.QtCore import Signal

from grandmaster.ui.context import UiContext
from grandmaster.ui.pages.settings.chat import KEYS as HOLD_KEYS
from grandmaster.ui.pages.settings.group import SettingsGroup, in_row, open_folder
from grandmaster.ui.widgets.basic import SureButton, button, label

PET_PLACES = {"free": "自由走", "shop": "沿着商店上沿", "corners": "只在两个下角"}
PET_TALKS = {"quiet": "安静", "normal": "正常", "chatty": "话多"}
PET_VOICE_LEVELS = {"urgent": "仅紧急提醒", "key": "关键提醒", "all": "全部播报"}
PET_VOICE_RATES = {-1: "偏慢", 0: "正常", 1: "偏快", 2: "快速"}
CAPTURE_NOTE = (
    "打开后会自动开启「记录我的云顶对局」；每个回合只在开打瞬间和战斗结束时各存一张原图（以及回合血量与耗时记录），"
    "专门用于后续复盘和校准战斗模拟引擎。最多留最近 15 局，全部存在本机，绝不上传；画面里含同局玩家名，不要发到公开的地方。"
)
ALERT_NOTE = (
    "追三强提醒通过纯读屏识别游戏右侧对手的 2★ 合成播报与棋盘扫描结果，发现同一对手持有 2 个两星同名弈子时在画面顶部弹出醒目警示条并提示音；"
    "对手标识仅驻留本局内存，不写盘、不读进程内存。<br>"
    "站位投影在「对局预测」页点击「优化己方站位」后，自动把更优站位与移动箭头 1:1 叠画到云顶游戏棋盘上（未开游戏时以悬浮 4×7 示意卡展示），"
    "点击穿透且不入截屏。"
)
PET_NOTE = (
    "它平时半透明且点不到，对局里以云顶高手视角围绕装备乘区、前排血抗、破抗重伤闭环、站位博弈、经济节奏与海克斯配平给出精炼提醒，支持本机系统离线中文语音播报（紧急提醒可打断旧播报）。<br>"
    "游戏里按住菜单按键，在鼠标旁展开路飞功能菜单，滑到按钮上松开即用（一键截游戏画面并自动挂到本局记录、识盘预测己方/敌方、打开主窗口等）。"
    "截图和录屏里没有它；游戏要用无边框或窗口模式。"
)
SOURCES = (
    "弈子、羁绊、装备和海克斯来自国服官网 lol.qq.com/tft。阵容和装备的名次来自 tftstats（stats.tftsimulator.app），"
    "是韩服、欧服、美服大师以上的排位；看哪个段位在侧栏选。<br>"
    "打开「记录我的云顶对局」后，局中会读选海克斯界面上的名字和你自己每个回合的金币、等级、血量，打完在「对局」页看。"
)


class TftSettings(SettingsGroup):
    hudChanged = Signal()  # 追三提醒或站位投影开关变化
    petChanged = Signal()  # 桌宠：开关、走哪里、话多少
    petTried = Signal()  # 放出来看看

    def __init__(self, ctx: UiContext) -> None:
        super().__init__(ctx)
        form = self.section("数据")
        self.data_text = label("切到云顶时才会读取", "muted", wrap=True)
        form.row("当前数据", self.data_text)
        form.row("", in_row(button("更新云顶数据", self.c.tft.update)))

        rec = self.section("记录")
        rec.row("我的对局", label("在云顶的「对局」页里打开或关闭", "muted"))
        self.capture_toggle = self.toggle("自动采集每个回合的开打与结束画面", "tft_capture_battles", self._on_capture_toggled)
        rec.row("战斗采集", self.capture_toggle)
        self.capture_text = label("", "muted", wrap=True)
        rec.row("已采集", self.capture_text)
        self.btn_clear_captures = SureButton("全部删掉", "再点一下就全部删掉", self.c.journal.clear_battle_captures)
        rec.row("", in_row(
            button("打开采集文件夹", lambda: open_folder(self.c.journal.battle_captures.folder)),
            self.btn_clear_captures,
        ))
        rec.note(CAPTURE_NOTE)

        hud_sec = self.section("提醒与投影")
        hud_sec.row(
            "追三强提醒",
            self.toggle("发现对手持有两个两星同弈子时局内强提醒", "tft_double_two_star_alert", self.hudChanged.emit),
        )
        hud_sec.row(
            "站位投影",
            self.toggle("点击站位优化后在屏幕上显示更优站位", "tft_pos_overlay", self.hudChanged.emit),
        )
        hud_sec.row("", in_row(
            button("试看提醒", self.c.journal.preview_double_two_star_alert),
            label("游戏需使用无边框或窗口模式", "faint"),
        ))
        hud_sec.note(ALERT_NOTE)

        form, changed = self.section("桌宠"), self.petChanged.emit
        form.row("放出来", self.toggle("对局里有个小家伙走来走去，以高手视角给出局内提醒", "tft_pet", changed))
        form.row("走哪里", self.choice(PET_PLACES, "tft_pet_place", changed))
        form.row("话多少", self.choice(PET_TALKS, "tft_pet_talk", changed))
        form.row("语音播报", self.toggle("用系统离线中文语音播报云顶高手提醒", "tft_pet_voice", changed))
        form.row("播报范围", self.choice(PET_VOICE_LEVELS, "tft_pet_voice_level", changed))
        form.row("语音语速", self.choice(PET_VOICE_RATES, "tft_pet_voice_rate", changed))
        form.row("菜单按键", self.choice(HOLD_KEYS, "pet_key", lambda: self.c.pet.set_key(self.s.pet_key)))
        form.row("", in_row(
            button("放出来看看", self.petTried.emit),
            button("试听语音", self.c.pet.test_voice),
            button("打开截图文件夹", lambda: open_folder(self.s.resolved_screenshot_dir())),
        ))
        form.note(PET_NOTE)
        self.section("来源").note(SOURCES)
        self.c.statusChanged.connect(self._on_status)
        self.c.journal.changed.connect(self._refresh_captures)
        self._refresh_captures()

    def _on_capture_toggled(self) -> None:
        self.c.journal.set_capture_battles(self.capture_toggle.isChecked())

    def _refresh_captures(self) -> None:
        games, rounds = self.c.journal.battle_captures.summary()
        self.capture_text.setText(f"已采集 {games} 局 · {rounds} 个回合" if games else "还没有采集到战斗画面")
        self.btn_clear_captures.reset()
        self.btn_clear_captures.setVisible(games > 0)

    def _on_status(self, key: str, message: str) -> None:
        """侧栏只显示当前模式的数据，这里一直看得到。"""
        if key == "tft":
            self.data_text.setText(message)
