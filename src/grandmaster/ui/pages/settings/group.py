"""设置页的排版：左边是组名，右边是一列等宽的输入项。改动立即保存。"""

from __future__ import annotations

from pathlib import Path
from typing import Callable

from PySide6.QtCore import Qt, QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import QComboBox, QFormLayout, QHBoxLayout, QLabel, QLayout, QSizePolicy, QVBoxLayout, QWidget

from grandmaster.ui.context import UiContext
from grandmaster.ui.widgets.basic import TEXT_WIDTH, Toggle, combo_box, label, rule


def in_row(*widgets: QWidget) -> QHBoxLayout:
    """几个控件排成一行，靠左。"""
    row = QHBoxLayout()
    row.setSpacing(12)
    for w in widgets:
        row.addWidget(w)
    row.addStretch(1)
    return row


def open_folder(path: Path | None) -> None:
    if path is not None:
        path.mkdir(parents=True, exist_ok=True)
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(path)))


class Section(QFormLayout):
    """一个组名下面的那一列。"""

    def __init__(self, holder: QWidget) -> None:
        super().__init__(holder)
        self.setContentsMargins(0, 0, 0, 0)
        self.setHorizontalSpacing(12)
        self.setVerticalSpacing(14)
        self.setLabelAlignment(Qt.AlignLeft | Qt.AlignVCenter)
        self.setFieldGrowthPolicy(QFormLayout.ExpandingFieldsGrow)

    def row(self, text: str, field: QWidget | QLayout, spacing: int = 8) -> None:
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
        self.addRow(lb, field)

    def note(self, text: str) -> None:
        """一段说明，占满整行。"""
        lb = label(text, "faint", wrap=True)
        lb.setTextFormat(Qt.RichText)
        self.addRow(lb)


class SettingsGroup(QWidget):
    """一组或几组相关的设置。影响界面其他部分的改动用信号告诉主窗口。"""

    def __init__(self, ctx: UiContext) -> None:
        super().__init__()
        self.ctx, self.c, self.s, self.theme = ctx, ctx.controller, ctx.settings, ctx.theme
        self._lay = QVBoxLayout(self)
        self._lay.setContentsMargins(0, 0, 0, 0)
        self._lay.setSpacing(0)

    def section(self, title: str) -> Section:
        self._lay.addWidget(rule())
        row = QHBoxLayout()
        row.setContentsMargins(0, 18, 0, 26)
        row.setSpacing(24)
        name = label(title, "section")
        name.setFixedWidth(112)
        name.setContentsMargins(0, 6, 0, 0)
        row.addWidget(name, 0, Qt.AlignTop)
        holder = QWidget()
        holder.setMaximumWidth(TEXT_WIDTH)
        section = Section(holder)
        row.addWidget(holder, 1)
        row.addStretch(0)
        self._lay.addLayout(row)
        return section

    def toggle(self, text: str, key: str, after: Callable[[], None] | None = None) -> Toggle:
        """开关：直接对应一项设置。after：存好以后再做什么。"""
        tg = Toggle(self.theme, text)
        tg.setChecked(getattr(self.s, key))

        def changed(on: bool) -> None:
            self.ctx.save(key, on)
            if after is not None:
                after()

        tg.toggled.connect(changed)
        return tg

    def choice(self, options: dict[str, str], key: str, after: Callable[[], None] | None = None) -> QComboBox:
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
