"""设置页，分成通用、大乱斗、云顶三组。改动立即保存；影响其他部分的改动通过信号告诉主窗口。"""

from __future__ import annotations

import json

from PySide6.QtCore import Qt, QUrl, Signal
from PySide6.QtGui import QDesktopServices, QFont
from PySide6.QtWidgets import (
    QApplication,
    QComboBox,
    QDoubleSpinBox,
    QFileDialog,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLayout,
    QLineEdit,
    QPushButton,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from hexaram.config import BANDS
from hexaram.ui.context import UiContext
from hexaram.ui.modes import ARAM, MODE_NAMES, TFT
from hexaram.ui.pages.base import Page
from hexaram.ui.pages.settings_chat import ChatSettings
from hexaram.ui.theme import ACCENTS, MODES
from hexaram.ui.widgets.basic import Segmented, SwatchButton, Toggle, label, rule
from hexaram.version import app_version, is_trial, version_text

COMMON = "common"
GROUPS = [(COMMON, "通用"), (ARAM, MODE_NAMES[ARAM]), (TFT, MODE_NAMES[TFT])]
OCR_BACKENDS = {"auto": "自动选择", "windows": "Windows OCR", "rapidocr": "RapidOCR", "none": "关闭"}
HUD_SIDES = {"right": "客户端右侧", "left": "客户端左侧"}
HUD_BUILD_MODES = {"dead": "开局和阵亡时显示", "always": "一直显示", "off": "关闭"}
ABOUT = (
    "作者 Luffy180910，代码以 MIT 协议开源。<br>"
    "统计数据来自 github.com/czgreat/aramhex-data（CC BY-NC 4.0，不可商用）；"
    "云顶统计来自 stats.tftsimulator.app（tftstats），已征得作者同意；"
    "标题字体是霞鹜文楷的子集（SIL OFL 1.1）；英雄、海克斯和装备图标归 Riot Games 所有。<br>"
    "只读取屏幕画面和客户端本地接口，不读写游戏内存、不注入；除了你自己打开的「自动接受」和「快捷发话」，不会替你操作。"
    "第三方工具存在账号风险，请自行判断。"
    "本项目与腾讯、Riot Games 无关。"
)
ACCEPT_RISK = (
    "这是程序替你点接受，腾讯和 Riot 都没有说过允许，开了会多一份账号风险。"
    "人不在电脑前时不要开：进了游戏没人操作，会坑到队友。<br>"
    "找到对局就马上接受，不会再问你；不想接了，在客户端里退出排队，或者先关掉这个开关。"
    "英雄联盟客户端里的模式都有效；云顶是单独的客户端，不起作用。"
)
TRIAL_NOTE = "新功能先在这里试，好用再发给大家，可能有毛病。关掉以后会装回正式版。"
TRIAL_TAPS = 5  # 连点几下「当前版本」显示试用版的开关
TFT_SOURCES = (
    "弈子、羁绊、装备和海克斯来自国服官网 lol.qq.com/tft。阵容和装备的名次来自 tftstats（stats.tftsimulator.app），"
    "是韩服、欧服、美服大师以上的排位，已征得作者同意；看哪个段位在侧栏选。<br>"
    "局中不会在游戏画面上显示提示。打开「记录我的云顶对局」后，局中会读选海克斯界面上的名字，"
    "和你自己每个回合的金币、等级、血量，留着打完再看，只存在本机。"
)


def _button(text: str, fn, primary: bool = False) -> QPushButton:
    b = QPushButton(text)
    if primary:
        b.setProperty("kind", "primary")
    b.clicked.connect(lambda: fn())
    return b


def _in_row(*widgets: QWidget) -> QHBoxLayout:
    """几个控件排成一行，靠左。"""
    row = QHBoxLayout()
    for w in widgets:
        row.addWidget(w)
    row.addStretch(1)
    return row


class SettingsPage(Page):
    lookChanged = Signal()  # 深浅或强调色
    profileChanged = Signal()  # 昵称、签名、主页、头像
    hudChanged = Signal()  # 叠在客户端和游戏上的几块面板
    overlayToggled = Signal(bool)  # 三张卡下面的提示
    adminRequested = Signal()  # 用管理员身份重新打开

    def __init__(self, ctx: UiContext) -> None:
        super().__init__(ctx, "设置")
        self.s = ctx.settings
        self.body.setSpacing(0)
        self.tabs = Segmented(GROUPS, COMMON)
        self.tabs.changed.connect(self.show_group)
        self.body.addLayout(_in_row(self.tabs))
        self.body.addSpacing(8)
        self.groups: dict[str, QWidget] = {}
        builders = {COMMON: (self._build_look, self._build_profile, self._build_mode, self._build_accept,
                             self._build_chat, self._build_update, self._build_about),
                    ARAM: (self._build_data, self._build_recognition, self._build_ingame),
                    TFT: (self._build_tft,)}
        for key, _name in GROUPS:
            box = QWidget()
            self._target = QVBoxLayout(box)  # 下面几个 _build 往这里加
            self._target.setContentsMargins(0, 0, 0, 0)
            self._target.setSpacing(0)
            for build in builders[key]:
                build()
            self.body.addWidget(box)
            self.groups[key] = box
        self.body.addStretch(1)
        self.show_group(COMMON)

    def show_group(self, key: str) -> None:
        self.tabs.set_current(key)
        for k, box in self.groups.items():
            box.setVisible(k == key)

    def show_status(self, key: str, message: str) -> None:
        """两边数据的状态：侧栏只显示当前模式的，这里都能看到。"""
        text = {"data": self.data_text, "tft": self.tft_text}.get(key)
        if text is not None:
            text.setText(message)

    # ================================================================== 版式
    def _section(self, title: str) -> QFormLayout:
        """一组设置：左边是组名，右边是一列等宽的输入项。"""
        if self._target.count():
            self._target.addWidget(rule())
        row = QHBoxLayout()
        row.setContentsMargins(0, 14, 0, 18)
        row.setSpacing(24)
        name = label(title, "section")
        name.setFixedWidth(104)
        name.setContentsMargins(0, 6, 0, 0)
        row.addWidget(name, 0, Qt.AlignTop)
        holder = QWidget()
        holder.setMaximumWidth(600)
        form = QFormLayout(holder)
        form.setContentsMargins(0, 0, 0, 0)
        form.setHorizontalSpacing(12)
        form.setVerticalSpacing(12)
        form.setLabelAlignment(Qt.AlignLeft | Qt.AlignVCenter)
        form.setFieldGrowthPolicy(QFormLayout.ExpandingFieldsGrow)
        row.addWidget(holder, 1)
        row.addStretch(0)
        self._target.addLayout(row)
        return form

    @staticmethod
    def _row(form: QFormLayout, text: str, field: QWidget | QLayout, spacing: int = 8) -> None:
        """固定标签宽度，让所有输入框、开关、按钮左边对齐成一条线。"""
        if isinstance(field, QHBoxLayout):
            field.setSpacing(spacing)
        elif isinstance(field, QLabel) and field.wordWrap():  # 说明文字占满一行，不然右边空着也会提前换行
            policy = field.sizePolicy()
            policy.setHorizontalPolicy(QSizePolicy.Expanding)
            field.setSizePolicy(policy)
        lb = label(text, "muted")
        lb.setFixedWidth(92)
        lb.setMinimumHeight(30)
        form.addRow(lb, field)

    def _toggle(self, text: str, key: str, after=None) -> Toggle:
        """开关：直接对应一项设置。"""
        tg = Toggle(self.theme, text)
        tg.setChecked(getattr(self.s, key))

        def changed(on: bool) -> None:
            self.ctx.save(key, on)
            if after is not None:
                after()

        tg.toggled.connect(changed)
        return tg

    def _choice(self, options: dict[str, str], key: str, after=None) -> QComboBox:
        """下拉框：直接对应一项设置。"""
        combo = QComboBox()
        for value, text in options.items():
            combo.addItem(text, value)
        combo.setCurrentIndex(max(0, combo.findData(getattr(self.s, key))))

        def changed(_index: int) -> None:
            self.ctx.save(key, combo.currentData())
            if after is not None:
                after()

        combo.currentIndexChanged.connect(changed)
        return combo

    # ================================================================== 外观、个人
    def _build_look(self) -> None:
        form = self._section("外观")
        self.mode_seg = Segmented(list(MODES.items()), self.theme.mode)
        self.mode_seg.changed.connect(self.set_appearance)
        self._row(form, "深浅", _in_row(self.mode_seg))
        self.swatches: list[SwatchButton] = []
        for name, color in ACCENTS.items():
            b = SwatchButton(self.theme, color, name)
            b.setChecked(color.lower() == self.s.accent.lower())
            b.clicked.connect(lambda _=False, c=color: self.set_accent(c))
            self.swatches.append(b)
        self._row(form, "强调色", _in_row(*self.swatches), spacing=4)

    def set_appearance(self, mode: str) -> None:
        self.ctx.save("appearance", mode)
        self.mode_seg.set_current(mode)
        self.lookChanged.emit()

    def set_accent(self, color: str) -> None:
        for b in self.swatches:
            b.setChecked(b.color == color)
        self.ctx.save("accent", color)
        self.lookChanged.emit()

    def _build_profile(self) -> None:
        form = self._section("个人")

        def edit(text: str, key: str, max_len: int = 0) -> QLineEdit:
            ed = QLineEdit(getattr(self.s, key))
            if max_len:
                ed.setMaxLength(max_len)
            ed.editingFinished.connect(lambda: self.set_profile(key, ed.text()))
            self._row(form, text, ed)
            return ed

        self.ed_nick = edit("昵称", "nickname", 24)
        self.ed_motto = edit("签名", "motto", 40)
        self.ed_home = edit("主页", "homepage")
        self._row(form, "头像", _in_row(
            _button("选择图片", self._pick_avatar),
            _button("恢复默认", lambda: self.set_profile("avatar_path", "")),
            _button("用字母徽记", lambda: self.set_profile("avatar_path", "monogram")),
        ))
        self.fan_group_label = label(self.s.fan_group)
        self.fan_group_label.setFont(self.theme.font("num", 15, QFont.DemiBold))
        self.fan_group_label.setTextInteractionFlags(Qt.TextSelectableByMouse)
        self.btn_copy_group = _button("复制群号", self._copy_fan_group)
        group = QHBoxLayout()
        group.addWidget(self.fan_group_label)
        group.addSpacing(10)
        group.addWidget(self.btn_copy_group)
        group.addStretch(1)
        self._row(form, "QQ 粉丝群", group)

    def set_profile(self, key: str, value: str) -> None:
        value = value.strip()
        if getattr(self.s, key) != value:
            self.ctx.save(key, value)
            self.profileChanged.emit()

    def _pick_avatar(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self, "选择头像图片", "", "图片 (*.png *.jpg *.jpeg *.bmp *.webp)")
        if path:
            self.set_profile("avatar_path", path)

    def _copy_fan_group(self) -> None:
        QApplication.clipboard().setText(self.s.fan_group)
        self.btn_copy_group.setText("已复制")

    # ================================================================== 模式、接受对局、关于
    def _build_mode(self) -> None:
        form = self._section("模式")
        self._row(form, "自动切换", self._toggle("客户端进了云顶或大乱斗的房间时，跟着切过去", "follow_client"))

    def _build_accept(self) -> None:
        form = self._section("接受对局")
        self._row(form, "自动接受", self._toggle("找到对局后直接接受", "auto_accept"))
        self._text(form, ACCEPT_RISK)

    def _build_chat(self) -> None:
        self.quick_chat = ChatSettings(self)

    def _build_about(self) -> None:
        self._text(self._section("关于"), ABOUT)

    @staticmethod
    def _text(form: QFormLayout, text: str) -> None:
        """一段说明，占满整行。"""
        lb = label(text, "faint", wrap=True)
        lb.setTextFormat(Qt.RichText)
        form.addRow(lb)

    # ================================================================== 云顶
    def _build_tft(self) -> None:
        form = self._section("数据")
        self.tft_text = label("切到云顶时才会读取", "muted", wrap=True)
        self._row(form, "当前数据", self.tft_text)
        self._row(form, "", _in_row(_button("更新云顶数据", self.c.tft.update)))
        form = self._section("记录")
        self._row(form, "我的对局", label("在云顶的「对局」页里打开或关闭", "muted"))
        self._text(self._section("来源"), TFT_SOURCES)

    # ================================================================== 大乱斗：数据
    def _build_data(self) -> None:
        form = self._section("数据")
        data = self.c.data
        self.data_text = label("正在读取", "muted", wrap=True)
        self._row(form, "当前数据", self.data_text)
        self.band_combo = QComboBox()
        for key, text in BANDS.items():
            self.band_combo.addItem(text, key)
        self.band_combo.setCurrentIndex(max(0, self.band_combo.findData(self.s.band)))
        self.band_combo.currentIndexChanged.connect(lambda _: data.set_band(self.band_combo.currentData()))
        self._row(form, "统计分段", self.band_combo)
        self._row(form, "", _in_row(
            _button("现在更新数据", data.update),
            _button("从本地目录导入", self._import_local),
            _button("打开数据目录", lambda: _open_folder(self.s.resolved_data_dir())),
        ))

    def _import_local(self) -> None:
        path = QFileDialog.getExistingDirectory(self, "选择 aramhex-data 仓库根目录（包含 latest.json）")
        if path:
            self.c.data.import_local(path)

    # ================================================================== 大乱斗：识别
    def _build_recognition(self) -> None:
        form = self._section("识别")
        scan = self.c.scan
        self._row(form, "文字识别", self._choice(OCR_BACKENDS, "ocr_backend", scan.init_ocr))
        self.ocr_detail = label("", "muted", wrap=True)
        self.ocr_detail.setTextInteractionFlags(Qt.TextSelectableByMouse)
        self.ocr_detail.hide()
        self._ocr_form = form
        self._row(form, "", self.ocr_detail)
        form.setRowVisible(self.ocr_detail, False)
        self.btn_ocr_diag = _button("复制诊断信息", self._copy_ocr_diagnostics)
        self._row(form, "", _in_row(_button("重新启动识别", scan.init_ocr), self.btn_ocr_diag))
        self._row(form, "自动识别", self._toggle("游戏中自动识别海克斯", "auto_scan"))
        debug = QHBoxLayout()
        debug.addWidget(self._toggle("有卡没认出来时存一张截图，用来排查", "scan_debug"))
        debug.addStretch(1)
        debug.addWidget(_button("打开截图文件夹", lambda: _open_folder(scan.debug_dir())))
        self._row(form, "排查截图", debug)

    def show_ocr_error(self, error: str) -> None:
        self.ocr_detail.setText(("OCR 没能启动：\n" + error) if error else "")
        self.ocr_detail.setVisible(bool(error))
        self._ocr_form.setRowVisible(self.ocr_detail, bool(error))

    def _copy_ocr_diagnostics(self) -> None:
        info = {"version": app_version(), **self.c.scan.diagnostics()}
        QApplication.clipboard().setText(json.dumps(info, ensure_ascii=False, indent=1))
        self.btn_ocr_diag.setText("已复制，可以发给作者")

    # ================================================================== 大乱斗：游戏内显示
    def _build_ingame(self) -> None:
        form = self._section("游戏内显示")
        self.chk_overlay = self._toggle("在每张卡上显示海克斯建议", "overlay_enabled",
                                        lambda: self.overlayToggled.emit(self.s.overlay_enabled))
        self._row(form, "海克斯建议", self.chk_overlay)
        self._row(form, "选人面板", _in_row(self._toggle("选人时在客户端旁边显示胜率", "hud_champ_select", self.hudChanged.emit),
                                        self._choice(HUD_SIDES, "hud_champ_side", self.hudChanged.emit)), spacing=16)
        self._row(form, "出装面板", _in_row(self._choice(HUD_BUILD_MODES, "hud_build", self.hudChanged.emit),
                                        label(f"按 {self.s.hud_build_hotkey.upper()} 可以随时显示或隐藏", "faint")), spacing=12)
        self._row(form, "加载界面", self._toggle("两边显示队友和对手的战绩，要先在「队友对手」页打开", "hud_loading",
                                             self.hudChanged.emit))
        self._row(form, "赛后小结", self._toggle("打完在客户端旁边显示谁 C、谁坑", "hud_post_game", self.hudChanged.emit))
        spin = QDoubleSpinBox()
        spin.setRange(0.0, 10.0)
        spin.setDecimals(1)
        spin.setSingleStep(0.5)
        spin.setPrefix("胜率高出 ")
        spin.setSuffix(" %")
        spin.setButtonSymbols(QDoubleSpinBox.NoButtons)
        spin.setToolTip("替补席的英雄比你现在的英雄胜率高出这么多，才建议换")
        spin.setValue(self.s.swap_threshold_pp)
        spin.valueChanged.connect(lambda v: self.ctx.save("swap_threshold_pp", float(v)))
        self._row(form, "建议换人", spin)

    # ================================================================== 更新
    def _build_update(self) -> None:
        form = self._section("更新")
        updates = self.c.updates
        name = version_text()
        self.version_label = label(name if app_version() in name else f"{name}（{app_version()}）")
        self.version_label.mousePressEvent = self._version_tapped
        self._row(form, "当前版本", self.version_label)
        self.update_text = label("还没有检查", "muted", wrap=True)
        self._row(form, "状态", self.update_text)
        self.btn_check_update = _button("检查更新", updates.check)
        self.btn_download_update = _button("下载更新", updates.download)
        self.btn_apply_update = _button("立即重启更新", updates.apply, primary=True)
        self.btn_update_log = _button("复制更新日志", self._copy_update_log)
        self._row(form, "", _in_row(self.btn_check_update, self.btn_download_update, self.btn_apply_update, self.btn_update_log))
        self.btn_download_update.hide()
        self.btn_apply_update.hide()
        self._row(form, "自动更新", self._toggle("每天检查一次新版本，在后台下载，新数据也在里面", "auto_update_app"))
        self._row(form, "", self._toggle("数据一周没更新、又没有新版本时，单独联网查一次", "auto_update_data"))
        # 试用版是给作者用的，平时不显示，免得别人误开
        self.trial_toggle = self._toggle("提前收到还没发布的新版本", "trial_builds", updates.trial_changed)
        self.trial_note = label(TRIAL_NOTE, "faint", wrap=True)
        self._row(form, "试用版", self.trial_toggle)
        self._row(form, "", self.trial_note)
        self._update_form, self._taps = form, 0
        self._show_trial(self.s.trial_builds or is_trial())

    def _show_trial(self, on: bool) -> None:
        for w in (self.trial_toggle, self.trial_note):
            self._update_form.setRowVisible(w, on)

    def _version_tapped(self, _event) -> None:
        self._taps += 1
        if self._taps >= TRIAL_TAPS:
            self._show_trial(True)

    def show_update(self, state: dict) -> None:
        st = state.get("state")
        self.update_text.setText(state.get("text", ""))
        self.btn_download_update.setVisible(st == "available" or (st == "error" and state.get("update") is not None))
        self.btn_download_update.setText("重试下载" if st == "error" else "下载更新")
        self.btn_apply_update.setVisible(st == "ready")
        for w in (self.btn_check_update, self.trial_toggle):
            w.setEnabled(st not in ("checking", "downloading"))

    def _copy_update_log(self) -> None:
        QApplication.clipboard().setText(self.c.updates.diagnostics())
        self.btn_update_log.setText("已复制")


def _open_folder(path) -> None:
    path.mkdir(parents=True, exist_ok=True)
    QDesktopServices.openUrl(QUrl.fromLocalFile(str(path)))
