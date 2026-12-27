"""设置页，分成通用、大乱斗、云顶、反馈四组。改动立即保存；影响其他部分的改动通过信号告诉主窗口。"""

from __future__ import annotations

import json

from PySide6.QtCore import Qt, QUrl, Signal
from PySide6.QtGui import QDesktopServices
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
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from grandmaster.config import BANDS
from grandmaster.ui.context import UiContext
from grandmaster.ui.modes import ARAM, MODE_NAMES, TFT
from grandmaster.ui.pages.base import Page
from grandmaster.ui.pages.settings_chat import ChatSettings
from grandmaster.ui.pages.settings_feedback import FeedbackSettings
from grandmaster.ui.pages.settings_uninstall import UninstallSettings
from grandmaster.ui.theme import ACCENTS, MODES
from grandmaster.ui.widgets.basic import TEXT_WIDTH, Segmented, SwatchButton, Toggle, button, combo_box, label, rule
from grandmaster.version import app_version, is_trial, version_text

COMMON, FEEDBACK = "common", "feedback"
GROUPS = [(COMMON, "通用"), (ARAM, MODE_NAMES[ARAM]), (TFT, MODE_NAMES[TFT]), (FEEDBACK, "反馈")]
OCR_BACKENDS = {"auto": "自动选择", "windows": "Windows OCR", "rapidocr": "RapidOCR", "none": "关闭"}
HUD_SIDES = {"right": "客户端右侧", "left": "客户端左侧"}
HUD_BUILD_MODES = {"dead": "开局和阵亡时显示", "always": "一直显示", "off": "关闭"}
PET_PLACES = {"free": "自由走", "shop": "沿着商店上沿", "corners": "只在两个下角"}
PET_TALKS = {"quiet": "安静", "normal": "正常", "chatty": "话多"}
PET_NOTE = (
    "它只说已经发生的事，比如掉了多少血、升到几级，不教你下一步怎么打。这些数字来自「对局」页的记录，关掉记录它就不出来。<br>"
    "游戏要用无边框或窗口模式。鼠标点不到它，指着它会变淡；选海克斯时它会让开；截图和录屏里没有它。"
)
ACCEPT_NOTE = (
    "找到对局就马上接受，不会再问你；人不在电脑前时记得先关掉，不想接了可在客户端里退出排队。"
    "英雄联盟客户端里的模式都有效；云顶是单独的客户端，不起作用。"
)
TRIAL_NOTE = "新功能先在这里试，好用再发正式版。关掉以后会装回正式版。"
TRIAL_TAPS = 5  # 连点几下「当前版本」显示试用版的开关
TFT_SOURCES = (
    "弈子、羁绊、装备和海克斯来自国服官网 lol.qq.com/tft。阵容和装备的名次来自 tftstats（stats.tftsimulator.app），"
    "是韩服、欧服、美服大师以上的排位；看哪个段位在侧栏选。<br>"
    "打开「记录我的云顶对局」后，局中会读选海克斯界面上的名字和你自己每个回合的金币、等级、血量，打完在「对局」页看。"
)


def _in_row(*widgets: QWidget) -> QHBoxLayout:
    """几个控件排成一行，靠左。"""
    row = QHBoxLayout()
    row.setSpacing(12)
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
    petChanged = Signal()  # 云顶的桌宠：开关、走哪里、话多少
    petTried = Signal()  # 放出来看看

    def __init__(self, ctx: UiContext) -> None:
        super().__init__(ctx, "设置")
        self.s = ctx.settings
        self.body.setSpacing(0)
        self.tabs = Segmented(GROUPS, COMMON)
        self.tabs.changed.connect(self.show_group)
        self.body.addLayout(_in_row(self.tabs))
        self.body.addSpacing(12)
        self.groups: dict[str, QWidget] = {}
        builders = {COMMON: (self._build_look, self._build_profile, self._build_mode, self._build_accept,
                             self._build_chat, self._build_update, self._build_uninstall),
                    ARAM: (self._build_data, self._build_recognition, self._build_ingame),
                    TFT: (self._build_tft,),
                    FEEDBACK: (self._build_feedback,)}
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
        self._target.addWidget(rule())
        row = QHBoxLayout()
        row.setContentsMargins(0, 18, 0, 26)
        row.setSpacing(24)
        name = label(title, "section")
        name.setFixedWidth(112)
        name.setContentsMargins(0, 6, 0, 0)
        row.addWidget(name, 0, Qt.AlignTop)
        holder = QWidget()
        holder.setMaximumWidth(TEXT_WIDTH)
        form = QFormLayout(holder)
        form.setContentsMargins(0, 0, 0, 0)
        form.setHorizontalSpacing(12)
        form.setVerticalSpacing(14)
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
            field.setContentsMargins(0, 6, 0, 6)  # 一行字正好和左边的标签一样高；有几行时，第一行和标签对齐
        lb = label(text, "muted")
        lb.setFixedWidth(92)
        lb.setFixedHeight(34)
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
        combo = combo_box()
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
            button("选择图片", self._pick_avatar),
            button("恢复默认", lambda: self.set_profile("avatar_path", "")),
            button("用字母徽记", lambda: self.set_profile("avatar_path", "monogram")),
        ))
        self.fan_group_label = label(self.s.fan_group, "data")
        self.fan_group_label.setTextInteractionFlags(Qt.TextSelectableByMouse)
        self.btn_copy_group = button("复制群号", self._copy_fan_group)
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

    # ================================================================== 模式、接受对局
    def _build_mode(self) -> None:
        form = self._section("模式")
        self._row(form, "自动切换", self._toggle("客户端进了云顶或大乱斗的房间时，跟着切过去", "follow_client"))

    def _build_accept(self) -> None:
        form = self._section("接受对局")
        self._row(form, "自动接受", self._toggle("找到对局后直接接受", "auto_accept"))
        self._text(form, ACCEPT_NOTE)

    def _build_chat(self) -> None:
        self.quick_chat = ChatSettings(self)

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
        self._row(form, "", _in_row(button("更新云顶数据", self.c.tft.update)))
        form = self._section("记录")
        self._row(form, "我的对局", label("在云顶的「对局」页里打开或关闭", "muted"))
        form = self._section("桌宠")
        changed = self.petChanged.emit
        self._row(form, "放出来", self._toggle("对局里有个小家伙走来走去，说几句刚发生的事", "tft_pet", changed))
        self._row(form, "走哪里", self._choice(PET_PLACES, "tft_pet_place", changed))
        self._row(form, "话多少", self._choice(PET_TALKS, "tft_pet_talk", changed))
        self._row(form, "", _in_row(button("放出来看看", self.petTried.emit), label("不用开云顶，在桌面上走一分钟", "faint")))
        self._text(form, PET_NOTE)
        self._text(self._section("来源"), TFT_SOURCES)

    # ================================================================== 大乱斗：数据
    def _build_data(self) -> None:
        form = self._section("数据")
        data = self.c.data
        self.data_text = label("正在读取", "muted", wrap=True)
        self._row(form, "当前数据", self.data_text)
        self.band_combo = combo_box()
        for key, text in BANDS.items():
            self.band_combo.addItem(text, key)
        self.band_combo.setCurrentIndex(max(0, self.band_combo.findData(self.s.band)))
        self.band_combo.currentIndexChanged.connect(lambda _: data.set_band(self.band_combo.currentData()))
        self._row(form, "统计分段", self.band_combo)
        self._row(form, "", _in_row(
            button("现在更新数据", data.update),
            button("从本地目录导入", self._import_local),
            button("打开数据目录", lambda: _open_folder(self.s.resolved_data_dir())),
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
        self.btn_ocr_diag = button("复制诊断信息", self._copy_ocr_diagnostics)
        self._row(form, "", _in_row(button("重新启动识别", scan.init_ocr), self.btn_ocr_diag))
        self._row(form, "自动识别", self._toggle("游戏中自动识别海克斯", "auto_scan"))
        self._row(form, "排查截图", _in_row(self._toggle("有卡没认出来时存一张截图，用来排查", "scan_debug"),
                                         button("打开截图文件夹", lambda: _open_folder(scan.debug_dir()))), spacing=16)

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
        self.btn_check_update = button("检查更新", updates.check)
        self.btn_download_update = button("下载更新", updates.download)
        self.btn_apply_update = button("立即重启更新", updates.apply, "primary")
        self.btn_update_log = button("复制更新日志", self._copy_update_log)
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

    def _build_uninstall(self) -> None:
        self.uninstall = UninstallSettings(self)

    def _build_feedback(self) -> None:
        self.feedback = FeedbackSettings(self)


def _open_folder(path) -> None:
    path.mkdir(parents=True, exist_ok=True)
    QDesktopServices.openUrl(QUrl.fromLocalFile(str(path)))
