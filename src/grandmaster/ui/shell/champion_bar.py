"""海克斯页和出装页共用的顶部：现在看的是哪个英雄，右边可以换。滚动时它不动。"""

from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QComboBox, QCompleter, QSizePolicy, QVBoxLayout, QWidget

from grandmaster.data.aram import Dataset
from grandmaster.ui.context import UiContext
from grandmaster.ui.pages.base import PAGE_LEFT, PAGE_MAX_WIDTH
from grandmaster.ui.widgets.aram.champions import ChampionHeader
from grandmaster.ui.widgets.basic import button, combo_box, rule


class ChampionBar(QWidget):
    picked = Signal(int)  # 在下拉框里换了英雄

    def __init__(self, ctx: UiContext) -> None:
        super().__init__()
        self.setMaximumWidth(PAGE_MAX_WIDTH)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(PAGE_LEFT, 24, PAGE_LEFT, 0)
        lay.setSpacing(16)
        self.header = ChampionHeader(ctx.theme, ctx.icons)
        lay.addWidget(self.header)
        lay.addWidget(rule())  # 下面的内容会从这条线后面滚过去

        self.combo = combo_box()
        self.combo.setEditable(True)
        self.combo.setInsertPolicy(QComboBox.NoInsert)
        self.combo.completer().setFilterMode(Qt.MatchContains)
        self.combo.completer().setCompletionMode(QCompleter.PopupCompletion)
        self.combo.lineEdit().setPlaceholderText("搜索英雄")
        self.combo.setMinimumWidth(130)  # 窗口窄时先缩它，不挤按钮
        self.combo.setMaximumWidth(210)
        self.combo.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        self.combo.setMinimumContentsLength(16)
        self.combo.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Fixed)
        self.combo.currentIndexChanged.connect(lambda _i: self.combo.lineEdit().setCursorPosition(0))
        self.combo.activated.connect(self._on_activated)

        self.btn_scan = button(f"识别屏幕 [{ctx.settings.hotkey.upper()}]", lambda: ctx.controller.scan.scan(), "primary")
        self.header.actions.addWidget(self.combo)
        self.header.actions.addWidget(self.btn_scan)

    def _on_activated(self, index: int) -> None:
        cid = self.combo.itemData(index)
        if cid is not None:
            self.picked.emit(int(cid))

    def set_dataset(self, ds: Dataset, current: int | None) -> None:
        self.combo.blockSignals(True)
        self.combo.clear()
        for champ in sorted(ds.champions.values(), key=lambda c: c.name):
            self.combo.addItem(f"{champ.name}  {champ.title}" if champ.title else champ.name, champ.id)
        self.combo.setCurrentIndex(self.combo.findData(current) if current else -1)
        self.combo.blockSignals(False)

    def show_champion(self, champ) -> None:
        """champ 为 None 表示还没有选英雄。"""
        index = self.combo.findData(champ.id) if champ is not None else -1
        if index >= 0:
            self.combo.setCurrentIndex(index)
        self.header.set_champion(champ)

    def align_right(self, extra: int) -> None:
        """页面出现滚动条时会变窄，页头右边让出同样的宽度，保持对齐。"""
        lay = self.layout()
        m = lay.contentsMargins()
        lay.setContentsMargins(m.left(), m.top(), PAGE_LEFT + extra, m.bottom())
