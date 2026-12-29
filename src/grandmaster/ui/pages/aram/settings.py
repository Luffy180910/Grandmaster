"""设置里「大乱斗」的那一组：数据、识别、游戏内显示。"""

from __future__ import annotations

import json

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QApplication, QDoubleSpinBox, QFileDialog

from grandmaster.config import BANDS
from grandmaster.ui.context import UiContext
from grandmaster.ui.pages.settings.group import SettingsGroup, in_row, open_folder
from grandmaster.ui.widgets.basic import button, combo_box, label
from grandmaster.version import app_version

OCR_BACKENDS = {"auto": "自动选择", "windows": "Windows OCR", "rapidocr": "RapidOCR", "none": "关闭"}
HUD_SIDES = {"right": "客户端右侧", "left": "客户端左侧"}
HUD_BUILD_MODES = {"dead": "开局和阵亡时显示", "always": "一直显示", "off": "关闭"}


class AramSettings(SettingsGroup):
    hudChanged = Signal()  # 叠在客户端和游戏上的几块：开关、放哪边
    petChanged = Signal()  # 大乱斗桌宠开关

    def __init__(self, ctx: UiContext) -> None:
        super().__init__(ctx)
        self._build_data()
        self._build_recognition()
        self._build_ingame()
        self.c.statusChanged.connect(self._on_status)
        self.c.scan.ocrErrorChanged.connect(self.show_ocr_error)

    def _on_status(self, key: str, message: str) -> None:
        """侧栏只显示当前模式的数据，这里一直看得到。"""
        if key == "data":
            self.data_text.setText(message)

    # ------------------------------------------------------------------ 数据
    def _build_data(self) -> None:
        form, data = self.section("数据"), self.c.data
        self.data_text = label("正在读取", "muted", wrap=True)
        form.row("当前数据", self.data_text)
        self.band_combo = combo_box()
        for key, text in BANDS.items():
            self.band_combo.addItem(text, key)
        self.band_combo.setCurrentIndex(max(0, self.band_combo.findData(self.s.band)))
        self.band_combo.currentIndexChanged.connect(lambda _: data.set_band(self.band_combo.currentData()))
        form.row("统计分段", self.band_combo)
        form.row("", in_row(
            button("现在更新数据", data.update),
            button("从本地目录导入", self._import_local),
            button("打开数据目录", lambda: open_folder(self.s.resolved_data_dir())),
        ))

    def _import_local(self) -> None:
        path = QFileDialog.getExistingDirectory(self, "选择 aramhex-data 仓库根目录（包含 latest.json）")
        if path:
            self.c.data.import_local(path)

    # ------------------------------------------------------------------ 识别
    def _build_recognition(self) -> None:
        form = self._ocr_form = self.section("识别")
        scan = self.c.scan
        form.row("文字识别", self.choice(OCR_BACKENDS, "ocr_backend", scan.init_ocr))
        self.ocr_detail = label("", "muted", wrap=True)
        self.ocr_detail.setTextInteractionFlags(Qt.TextSelectableByMouse)
        self.ocr_detail.hide()
        form.row("", self.ocr_detail)
        form.setRowVisible(self.ocr_detail, False)
        self.btn_ocr_diag = button("复制诊断信息", self._copy_ocr_diagnostics)
        form.row("", in_row(button("重新启动识别", scan.init_ocr), self.btn_ocr_diag))
        form.row("自动识别", self.toggle("游戏中自动识别海克斯", "auto_scan"))
        form.row("排查截图", in_row(self.toggle("有卡没认出来时存一张截图，用来排查", "scan_debug"),
                                button("打开截图文件夹", lambda: open_folder(scan.debug_dir()))), spacing=16)

    def show_ocr_error(self, error: str) -> None:
        self.ocr_detail.setText(("OCR 没能启动：\n" + error) if error else "")
        self.ocr_detail.setVisible(bool(error))
        self._ocr_form.setRowVisible(self.ocr_detail, bool(error))

    def _copy_ocr_diagnostics(self) -> None:
        info = {"version": app_version(), **self.c.scan.diagnostics()}
        QApplication.clipboard().setText(json.dumps(info, ensure_ascii=False, indent=1))
        self.btn_ocr_diag.setText("已复制，可以发给作者")

    # ------------------------------------------------------------------ 游戏内显示
    def _build_ingame(self) -> None:
        form, changed = self.section("游戏内显示"), self.hudChanged.emit
        form.row("海克斯建议", self.toggle("在每张卡上显示海克斯建议", "overlay_enabled", changed))
        form.row("选人面板", in_row(self.toggle("选人时在客户端旁边显示胜率", "hud_champ_select", changed),
                                self.choice(HUD_SIDES, "hud_champ_side", changed)), spacing=16)
        form.row("出装面板", in_row(self.choice(HUD_BUILD_MODES, "hud_build", changed),
                                label(f"按 {self.s.hud_build_hotkey.upper()} 可以随时显示或隐藏", "faint")), spacing=12)
        form.row("加载界面", self.toggle("两边显示队友和对手的战绩，要先在「队友对手」页打开", "hud_loading", changed))
        form.row("赛后小结", self.toggle("打完在客户端旁边显示谁 C、谁坑", "hud_post_game", changed))
        form.row("路飞桌宠", self.toggle("大乱斗里也放出路飞小人，按住菜单键截屏、识别海克斯、开关出装", "aram_pet", self.petChanged.emit))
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
        form.row("建议换人", spin)
