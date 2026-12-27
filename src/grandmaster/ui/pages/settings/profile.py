"""设置「通用」里的「个人」：昵称、签名、主页、头像，和粉丝群号。"""

from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QApplication, QFileDialog, QHBoxLayout, QLineEdit

from grandmaster.ui.context import UiContext
from grandmaster.ui.pages.settings.group import SettingsGroup, in_row
from grandmaster.ui.widgets.basic import button, label


class ProfileSettings(SettingsGroup):
    changed = Signal()

    def __init__(self, ctx: UiContext) -> None:
        super().__init__(ctx)
        self.form = self.section("个人")
        self.ed_nick = self._edit("昵称", "nickname", 24)
        self.ed_motto = self._edit("签名", "motto", 40)
        self.ed_home = self._edit("主页", "homepage")
        self.form.row("头像", in_row(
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
        self.form.row("QQ 粉丝群", group)

    def _edit(self, text: str, key: str, max_len: int = 0) -> QLineEdit:
        ed = QLineEdit(getattr(self.s, key))
        if max_len:
            ed.setMaxLength(max_len)
        ed.editingFinished.connect(lambda: self.set_profile(key, ed.text()))
        self.form.row(text, ed)
        return ed

    def set_profile(self, key: str, value: str) -> None:
        value = value.strip()
        if getattr(self.s, key) != value:
            self.ctx.save(key, value)
            self.changed.emit()

    def _pick_avatar(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self, "选择头像图片", "", "图片 (*.png *.jpg *.jpeg *.bmp *.webp)")
        if path:
            self.set_profile("avatar_path", path)

    def _copy_fan_group(self) -> None:
        QApplication.clipboard().setText(self.s.fan_group)
        self.btn_copy_group.setText("已复制")
