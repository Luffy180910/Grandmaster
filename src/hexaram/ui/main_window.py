"""主面板：选人 / 海克斯 / 出装 / 设置。"""

from __future__ import annotations

import os
import subprocess
import sys

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QFont
from PySide6.QtWidgets import (
    QAbstractItemView,
    QCheckBox,
    QComboBox,
    QCompleter,
    QDoubleSpinBox,
    QFileDialog,
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMainWindow,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from hexaram import __version__
from hexaram.config import BANDS
from hexaram.data import ATTRIBUTION, RARITY_LABELS, Dataset
from hexaram.engine import AugmentScore, ChampSelectAdvice
from hexaram.engine.items import BuildAdvice
from hexaram.ui.controller import ClientSnapshot, Controller, SelectionView
from hexaram.ui.overlay import TIER_COLORS, AugmentOverlay
from hexaram.vision.matcher import AugmentMatcher, Box, DetectedCard

SOURCE_LABELS = {"current": "当前", "bench": "替补席", "teammate": "队友"}
OCR_BACKENDS = {"auto": "自动", "windows": "Windows OCR", "rapidocr": "RapidOCR", "none": "关闭"}


def _item(text, align_right: bool = False, color: QColor | None = None, bold: bool = False) -> QTableWidgetItem:
    it = QTableWidgetItem(str(text))
    it.setFlags(it.flags() & ~Qt.ItemIsEditable)
    if align_right:
        it.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
    if color is not None:
        it.setForeground(color)
    if bold:
        f = it.font()
        f.setBold(True)
        it.setFont(f)
    return it


def _table(headers: list[str], stretch: tuple[int, ...] | None = None) -> QTableWidget:
    """stretch：自动拉伸的列；默认拉伸最后一列。"""
    t = QTableWidget(0, len(headers))
    t.setHorizontalHeaderLabels(headers)
    t.verticalHeader().setVisible(False)
    t.setSelectionBehavior(QAbstractItemView.SelectRows)
    t.setSelectionMode(QAbstractItemView.SingleSelection)
    header = t.horizontalHeader()
    header.setSectionResizeMode(QHeaderView.ResizeToContents)
    if stretch is None:
        header.setStretchLastSection(True)
    else:
        for col in stretch:
            header.setSectionResizeMode(col, QHeaderView.Stretch)
    return t


def _games(n: int) -> str:
    return f"{n / 10000:.1f}万" if n >= 10000 else str(n)


def _pp(x: float | None) -> str:
    return "-" if x is None else f"{x:+.1f}%"


class MainWindow(QMainWindow):
    def __init__(self, controller: Controller, overlay: AugmentOverlay | None = None) -> None:
        super().__init__()
        self.c = controller
        self.overlay = overlay
        self.setWindowTitle(f"海斗助手 v{__version__}")
        self.resize(880, 680)

        tabs = QTabWidget()
        tabs.addTab(self._build_champ_tab(), "选人")
        tabs.addTab(self._build_augment_tab(), "海克斯")
        tabs.addTab(self._build_items_tab(), "出装")
        tabs.addTab(self._build_settings_tab(), "设置")
        self.tabs = tabs
        self.setCentralWidget(tabs)

        self.lbl_data = QLabel("数据：-")
        self.lbl_lcu = QLabel("客户端：-")
        self.lbl_ocr = QLabel("OCR：-")
        self.lbl_scan = QLabel("")
        for w in (self.lbl_data, self.lbl_lcu, self.lbl_ocr):
            self.statusBar().addWidget(w)
        self.statusBar().addPermanentWidget(self.lbl_scan)

        c = controller
        c.statusChanged.connect(self._on_status)
        c.datasetChanged.connect(self._on_dataset)
        c.clientChanged.connect(self._on_client)
        c.champSelectChanged.connect(self._on_champ_select)
        c.selectionChanged.connect(self._on_selection)
        c.buildChanged.connect(self._on_build)
        c.historyChanged.connect(self._on_history)
        if c.dataset:
            self._on_dataset(c.dataset)

    # ================================================================== 选人
    def _build_champ_tab(self) -> QWidget:
        w = QWidget()
        lay = QVBoxLayout(w)
        self.cs_summary = QLabel("进入海克斯大乱斗选人后显示建议")
        self.cs_summary.setFont(QFont(self.font().family(), 14, QFont.Bold))
        self.cs_summary.setWordWrap(True)
        self.cs_table = _table(["英雄", "来源", "胜率（平滑）", "相对当前", "原始胜率", "局数"], stretch=(0,))
        self.cs_reroll = QLabel("")
        self.cs_reroll.setWordWrap(True)
        note = QLabel("胜率为国服海斗统计向全局平均收缩后的结果；「相对当前」为换成该英雄后的胜率变化。"
                      "本工具只给建议，不会自动换人。")
        note.setWordWrap(True)
        note.setStyleSheet("color: gray")
        lay.addWidget(self.cs_summary)
        lay.addWidget(self.cs_table, 1)
        lay.addWidget(self.cs_reroll)
        lay.addWidget(note)
        return w

    def _on_champ_select(self, advice: ChampSelectAdvice | None) -> None:
        t = self.cs_table
        t.setRowCount(0)
        if advice is None:
            return
        self.cs_summary.setText(advice.summary)
        rows = ([advice.current] if advice.current else []) + list(advice.bench) + list(advice.teammates)
        for o in rows:
            r = t.rowCount()
            t.insertRow(r)
            color = QColor(255, 128, 0) if o.recommended else (QColor(64, 160, 255) if o.source == "current" else None)
            t.setItem(r, 0, _item(o.name, color=color, bold=o.recommended or o.source == "current"))
            t.setItem(r, 1, _item(SOURCE_LABELS.get(o.source, o.source)))
            t.setItem(r, 2, _item(f"{o.win_rate:.1%}", True))
            t.setItem(r, 3, _item("-" if o.source == "current" else _pp(o.delta_pp), True,
                                  QColor(0, 150, 0) if o.delta_pp > 0 else QColor(200, 0, 0) if o.delta_pp < 0 else None))
            t.setItem(r, 4, _item("-" if o.raw_win_rate is None else f"{o.raw_win_rate:.1%}", True))
            t.setItem(r, 5, _item(_games(o.games), True))
        parts = []
        if advice.reroll_gain_pp is not None:
            parts.append(f"掷骰子：若旧英雄还能从替补席换回，期望 {_pp(advice.reroll_gain_pp)}；"
                         f"若换不回，平均 {_pp(advice.reroll_mean_pp)}")
        self.cs_reroll.setText("\n".join(parts))
        if advice.current and self.c.champion_id != advice.current.champion_id:
            self._select_champion_in_combo(advice.current.champion_id)

    # ================================================================== 海克斯
    def _build_augment_tab(self) -> QWidget:
        w = QWidget()
        lay = QVBoxLayout(w)

        top = QHBoxLayout()
        top.addWidget(QLabel("我的英雄："))
        self.champ_combo = QComboBox()
        self.champ_combo.setEditable(True)
        self.champ_combo.setInsertPolicy(QComboBox.NoInsert)
        self.champ_combo.completer().setFilterMode(Qt.MatchContains)
        self.champ_combo.completer().setCompletionMode(QCompleter.PopupCompletion)
        self.champ_combo.setMinimumWidth(160)
        self.champ_combo.activated.connect(self._on_champ_combo)
        top.addWidget(self.champ_combo)
        self.btn_scan = QPushButton(f"立即识别（{self.c.settings.hotkey.upper()}）")
        self.btn_scan.clicked.connect(lambda: self.c.scan_now(manual=True))
        top.addWidget(self.btn_scan)
        top.addStretch(1)
        lay.addLayout(top)

        self.aug_summary = QLabel("游戏中出现海克斯三选一时自动识别（需要无边框/窗口模式）")
        self.aug_summary.setFont(QFont(self.font().family(), 12, QFont.Bold))
        self.aug_summary.setWordWrap(True)
        lay.addWidget(self.aug_summary)

        self.cards_table = _table(["海克斯", "稀有度", "档位", "Δ胜率", "胜率（90%区间）", "本英雄局数", "建议", "依据"])
        self.cards_table.setMaximumHeight(150)
        lay.addWidget(self.cards_table)

        sim = QHBoxLayout()
        self.sim_input = QLineEdit()
        self.sim_input.setPlaceholderText("手动模拟：输入 2~3 个海克斯名，用逗号或空格分隔，回车")
        self.sim_input.returnPressed.connect(self._simulate)
        self.btn_mark = QPushButton("把选中的标记为已拿")
        self.btn_mark.clicked.connect(self._mark_selected)
        sim.addWidget(self.sim_input, 1)
        sim.addWidget(self.btn_mark)
        lay.addLayout(sim)

        mid = QHBoxLayout()
        owned_box = QGroupBox("本局已拿的海克斯（用于出装联动和重随卡池）")
        ob = QVBoxLayout(owned_box)
        self.owned_list = QListWidget()
        btn_remove = QPushButton("移除")
        btn_remove.clicked.connect(self._remove_owned)
        ob.addWidget(self.owned_list)
        ob.addWidget(btn_remove)
        hist_box = QGroupBox("本局出现过的三选一")
        hb = QVBoxLayout(hist_box)
        self.history_list = QListWidget()
        hb.addWidget(self.history_list)
        mid.addWidget(owned_box, 1)
        mid.addWidget(hist_box, 2)
        owned_box.setMaximumHeight(170)
        hist_box.setMaximumHeight(170)
        lay.addLayout(mid)

        ref = QHBoxLayout()
        ref.addWidget(QLabel("本英雄海克斯排行："))
        self.rarity_combo = QComboBox()
        for key in ("prismatic", "gold", "silver"):
            self.rarity_combo.addItem(RARITY_LABELS[key], key)
        self.rarity_combo.currentIndexChanged.connect(self._refresh_ranking)
        ref.addWidget(self.rarity_combo)
        ref.addStretch(1)
        lay.addLayout(ref)
        self.rank_table = _table(["名次", "海克斯", "档位", "Δ胜率", "胜率", "本英雄局数", "依据"])
        lay.addWidget(self.rank_table, 2)
        return w

    def _on_champ_combo(self, index: int) -> None:
        cid = self.champ_combo.itemData(index)
        if cid is not None:
            self.c.set_champion(int(cid))
            self._refresh_ranking()

    def _select_champion_in_combo(self, champion_id: int) -> None:
        idx = self.champ_combo.findData(champion_id)
        if idx >= 0:
            self.champ_combo.setCurrentIndex(idx)
        self.c.set_champion(champion_id)
        self._refresh_ranking()

    def _fill_scores(self, t: QTableWidget, rows: list[tuple[AugmentScore, str]], with_rank: bool) -> None:
        t.setRowCount(0)
        for s, advice_text in rows:
            r = t.rowCount()
            t.insertRow(r)
            cols: list[QTableWidgetItem] = []
            if with_rank:
                cols.append(_item(s.rank, True))
            cols.append(_item(s.augment.name, bold=True))
            if not with_rank:
                cols.append(_item(s.augment.rarity_label))
            cols.append(_item(s.tier, color=TIER_COLORS.get(s.tier), bold=True))
            cols.append(_item(_pp(s.delta_pp), True))
            if with_rank:
                cols.append(_item(f"{s.win_rate:.1%}", True))
            else:
                lo, hi = s.interval
                cols.append(_item(f"{s.win_rate:.1%}（{lo:.1%}~{hi:.1%}）", True))
            cols.append(_item(_games(s.games), True))
            if not with_rank:
                cols.append(_item(advice_text))
            reasons = list(s.reasons) + ([f"注意：{s.unreliable}"] if s.unreliable else [])
            cols.append(_item("；".join(reasons)))
            for i, it in enumerate(cols):
                it.setData(Qt.UserRole, s.augment.id)
                t.setItem(r, i, it)

    def _refresh_ranking(self) -> None:
        model, cid = self.c.model, self.c.champion_id
        if model is None or cid is None:
            self.rank_table.setRowCount(0)
            return
        rarity = self.rarity_combo.currentData()
        self._fill_scores(self.rank_table, [(s, "") for s in model.ranking(cid, rarity)], with_rank=True)

    def _on_selection(self, view: SelectionView | None) -> None:
        if view is None:
            if self.overlay:
                self.overlay.clear()
            return
        a = view.advice
        self.aug_summary.setText(a.summary)
        self._fill_scores(self.cards_table, [(card.score, card.label) for card in a.cards], with_rank=False)
        if self.overlay and self.c.settings.overlay_enabled and view.window is not None:
            self.overlay.show_advice(view.window, a, [c.box for c in view.cards])

    def _simulate(self) -> None:
        ds = self.c.dataset
        if ds is None:
            return
        if self.c.champion_id is None:
            self.aug_summary.setText("请先在上方选择你的英雄")
            return
        matcher = AugmentMatcher(ds.augment_names())
        tokens = [t for t in self.sim_input.text().replace("，", ",").replace(",", " ").split() if t]
        cards: list[DetectedCard] = []
        for i, tok in enumerate(tokens[:3]):
            m = matcher.match_text(tok)
            if m:
                cards.append(DetectedCard(m[0], matcher.name_of(m[0]), m[1], Box(i * 100.0, 0, 80, 20), tok))
        if not cards:
            self.aug_summary.setText("没有匹配到海克斯名称")
            return
        self.c.handle_cards(cards, None)

    def _mark_selected(self) -> None:
        row = self.cards_table.currentRow()
        if row < 0:
            return
        aid = self.cards_table.item(row, 0).data(Qt.UserRole)
        if aid is not None:
            self.c.mark_owned(int(aid))
            self._refresh_owned()

    def _remove_owned(self) -> None:
        it = self.owned_list.currentItem()
        if it is not None:
            self.c.unmark_owned(int(it.data(Qt.UserRole)))
            self._refresh_owned()

    def _refresh_owned(self) -> None:
        self.owned_list.clear()
        ds = self.c.dataset
        for aid in self.c.owned_augments:
            aug = ds.augments.get(aid) if ds else None
            it = QListWidgetItem(f"{aug.name}（{aug.rarity_label}）" if aug else str(aid))
            it.setData(Qt.UserRole, aid)
            self.owned_list.addItem(it)

    def _on_history(self, history: list[SelectionView]) -> None:
        self.history_list.clear()
        for i, v in enumerate(history, 1):
            names = " / ".join(f"{c.score.augment.name}({c.score.tier})" for c in v.advice.cards)
            best = v.advice.cards[v.advice.best_index].score.augment.name
            self.history_list.addItem(f"第 {i} 次：{names} → 推荐 {best}")
        self._refresh_owned()

    # ================================================================== 出装
    def _build_items_tab(self) -> QWidget:
        w = QWidget()
        lay = QVBoxLayout(w)
        self.build_title = QLabel("选择英雄后显示出装")
        self.build_title.setFont(QFont(self.font().family(), 12, QFont.Bold))
        lay.addWidget(self.build_title)
        self.routes_table = _table(["路线", "第一件", "第二件", "第三件", "胜率", "局数", "占比"], stretch=(1, 2, 3))
        lay.addWidget(self.routes_table, 1)
        self.destiny_table = _table(["命运之武器 首件参考", "胜率", "相对本英雄", "局数"], stretch=(0,))
        self.destiny_table.setMaximumHeight(130)
        lay.addWidget(self.destiny_table)
        self.hints_label = QLabel("")
        self.hints_label.setWordWrap(True)
        lay.addWidget(self.hints_label)
        note = QLabel("三件套为前三件传说装备的先后顺序（优先前 5% 玩家），已做出的装备显示为绿色。")
        note.setStyleSheet("color: gray")
        note.setWordWrap(True)
        lay.addWidget(note)
        return w

    def _on_build(self, advice: BuildAdvice | None) -> None:
        self.routes_table.setRowCount(0)
        self.destiny_table.setRowCount(0)
        if advice is None:
            self.build_title.setText("选择英雄后显示出装")
            self.hints_label.setText("")
            return
        ds = self.c.dataset
        self.build_title.setText(f"{ds.champion_name(advice.champion_id)} 的出装" if ds else "出装")
        for i, route in enumerate(advice.routes, 1):
            r = self.routes_table.rowCount()
            self.routes_table.insertRow(r)
            self.routes_table.setItem(r, 0, _item(f"路线 {i}"))
            for j in range(3):
                if j < len(route.items):
                    it = route.items[j]
                    self.routes_table.setItem(r, 1 + j, _item(it.name, color=QColor(0, 150, 0) if it.owned else None, bold=it.owned))
            self.routes_table.setItem(r, 4, _item("-" if route.win_rate is None else f"{route.win_rate:.1%}", True))
            self.routes_table.setItem(r, 5, _item(_games(route.games), True))
            self.routes_table.setItem(r, 6, _item(f"{route.pick:.1%}", True))
        for d in advice.destiny:
            r = self.destiny_table.rowCount()
            self.destiny_table.insertRow(r)
            self.destiny_table.setItem(r, 0, _item(d.name))
            self.destiny_table.setItem(r, 1, _item("-" if d.win_rate is None else f"{d.win_rate:.1%}", True))
            self.destiny_table.setItem(r, 2, _item(_pp(d.delta_pp), True))
            self.destiny_table.setItem(r, 3, _item(_games(d.games), True))
        self.hints_label.setText("\n".join(advice.hints))

    # ================================================================== 设置
    def _build_settings_tab(self) -> QWidget:
        s = self.c.settings
        w = QWidget()
        lay = QVBoxLayout(w)
        form = QFormLayout()

        self.band_combo = QComboBox()
        for key, label in BANDS.items():
            self.band_combo.addItem(label, key)
        self.band_combo.setCurrentIndex(max(0, self.band_combo.findData(s.band)))
        self.band_combo.currentIndexChanged.connect(lambda _: self.c.set_band(self.band_combo.currentData()))
        form.addRow("统计分段", self.band_combo)

        self.ocr_combo = QComboBox()
        for key, label in OCR_BACKENDS.items():
            self.ocr_combo.addItem(label, key)
        self.ocr_combo.setCurrentIndex(max(0, self.ocr_combo.findData(s.ocr_backend)))
        self.ocr_combo.currentIndexChanged.connect(self._on_ocr_changed)
        form.addRow("OCR 引擎", self.ocr_combo)

        self.chk_auto = QCheckBox("游戏中自动识别海克斯三选一")
        self.chk_auto.setChecked(s.auto_scan)
        self.chk_auto.toggled.connect(lambda v: self._set("auto_scan", v))
        form.addRow("", self.chk_auto)

        self.chk_overlay = QCheckBox("在游戏画面上显示悬浮提示")
        self.chk_overlay.setChecked(s.overlay_enabled)
        self.chk_overlay.toggled.connect(self._on_overlay_toggled)
        form.addRow("", self.chk_overlay)

        self.spin_swap = QDoubleSpinBox()
        self.spin_swap.setRange(0.0, 10.0)
        self.spin_swap.setSingleStep(0.5)
        self.spin_swap.setSuffix(" 个百分点")
        self.spin_swap.setValue(s.swap_threshold_pp)
        self.spin_swap.valueChanged.connect(lambda v: self._set("swap_threshold_pp", float(v)))
        form.addRow("换人提示阈值", self.spin_swap)
        lay.addLayout(form)

        btns = QHBoxLayout()
        b1 = QPushButton("立即更新数据")
        b1.clicked.connect(self.c.update_data)
        b2 = QPushButton("从本地 aramhex-data 目录导入…")
        b2.clicked.connect(self._import_local)
        b3 = QPushButton("打开数据目录")
        b3.clicked.connect(lambda: _open_folder(str(self.c.settings.resolved_data_dir())))
        for b in (b1, b2, b3):
            btns.addWidget(b)
        btns.addStretch(1)
        lay.addLayout(btns)

        about = QLabel(
            f"数据来源：{ATTRIBUTION}。数据不可商用，本工具免费开源。<br>"
            "本工具只读取屏幕画面和客户端本地接口，不读写游戏内存、不注入、不自动操作；"
            "第三方工具存在账号风险，请自行判断。<br>"
            "本项目与腾讯、Riot Games 无关。"
        )
        about.setWordWrap(True)
        about.setTextFormat(Qt.RichText)
        about.setStyleSheet("color: gray")
        lay.addStretch(1)
        lay.addWidget(about)
        return w

    def _set(self, key: str, value) -> None:
        setattr(self.c.settings, key, value)
        self.c.settings.save()

    def _on_ocr_changed(self, _index: int) -> None:
        self._set("ocr_backend", self.ocr_combo.currentData())
        self.c.init_ocr()

    def _on_overlay_toggled(self, value: bool) -> None:
        self._set("overlay_enabled", value)
        if not value and self.overlay:
            self.overlay.clear()

    def _import_local(self) -> None:
        path = QFileDialog.getExistingDirectory(self, "选择 aramhex-data 仓库根目录（包含 latest.json）")
        if path:
            self.c.import_local_data(path)

    # ================================================================== 通用
    def _on_status(self, key: str, message: str) -> None:
        label = {"data": self.lbl_data, "lcu": self.lbl_lcu, "ocr": self.lbl_ocr, "scan": self.lbl_scan}.get(key)
        if label is not None:
            prefix = {"data": "数据：", "lcu": "", "ocr": "", "scan": ""}[key]
            label.setText(prefix + message)

    def _on_dataset(self, ds: Dataset) -> None:
        current = self.c.champion_id
        self.champ_combo.blockSignals(True)
        self.champ_combo.clear()
        for champ in sorted(ds.champions.values(), key=lambda c: c.name):
            self.champ_combo.addItem(f"{champ.name}（{champ.title}）" if champ.title else champ.name, champ.id)
        self.champ_combo.setCurrentIndex(self.champ_combo.findData(current) if current else -1)
        self.champ_combo.blockSignals(False)
        self._refresh_ranking()
        self._refresh_owned()

    def _on_client(self, snap: ClientSnapshot) -> None:
        if self.c.champion_id is not None and self.champ_combo.currentData() != self.c.champion_id:
            idx = self.champ_combo.findData(self.c.champion_id)
            if idx >= 0:
                self.champ_combo.setCurrentIndex(idx)
                self._refresh_ranking()

    def closeEvent(self, event) -> None:  # noqa: N802
        if self.overlay:
            self.overlay.close()
        super().closeEvent(event)


def _open_folder(path: str) -> None:
    os.makedirs(path, exist_ok=True)
    if sys.platform == "win32":
        os.startfile(path)  # type: ignore[attr-defined]
    elif sys.platform == "darwin":
        subprocess.Popen(["open", path])
    else:
        subprocess.Popen(["xdg-open", path])
