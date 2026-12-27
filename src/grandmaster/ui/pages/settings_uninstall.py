"""设置页「通用」最后的「卸载」一组。安装版点两下就卸载，免安装版只说明怎么删。"""

from __future__ import annotations

from PySide6.QtCore import QObject, QUrl, Signal
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import QHBoxLayout, QWidget

from grandmaster.config import app_config_dir, app_data_dir
from grandmaster.system.uninstall import PORTABLE, how_installed
from grandmaster.system.updater import install_root
from grandmaster.ui.widgets.basic import Toggle, button, label

NOTE = "不打开上面这个开关，设置、战绩和对局记录都会留着，以后重新装上还能接着用。在 Windows 设置的「应用」里也能卸载，记录同样留着。"
SURE = "程序会马上关掉，然后开始卸载"
SURE_ALL = "程序会马上关掉，然后开始卸载。设置、战绩和对局记录也会删掉，找不回来"
PORTABLE_NOTE = "你用的是免安装版，不用卸载：关掉程序，把它所在的文件夹删掉就行。设置和记录在另外两个文件夹里，不要了也可以删。"


class UninstallSettings(QObject):
    """用设置页的排版方法（``page._section``、``page._row``）搭出这一组。"""

    requested = Signal(bool)  # 要卸载了；True 是连设置和记录一起删

    def __init__(self, page) -> None:
        super().__init__(page)
        self.form = None
        kind = how_installed()
        if not kind:  # 从源码运行
            return
        self.form = page._section("卸载")
        if kind == PORTABLE:
            page._row(self.form, "免安装版", label(PORTABLE_NOTE, "muted", wrap=True))
            page._row(self.form, "", _row(*(button(text, lambda f=folder: _open(f())) for text, folder in (
                ("打开程序文件夹", install_root), ("打开设置文件夹", app_config_dir), ("打开记录文件夹", app_data_dir)))))
            return
        self.remove_data = Toggle(page.theme, "把设置、战绩和对局记录也一起删掉")
        self.remove_data.toggled.connect(lambda _on: self._ask(False))  # 改了主意，重新问一遍
        page._row(self.form, "记录", self.remove_data)
        self.btn_start = button("卸载 Grandmaster", lambda: self._ask(True))
        self.sure = label("", wrap=True)
        self.btn_yes = button("确定卸载", lambda: self.requested.emit(self.remove_data.isChecked()))
        self.btn_no = button("不卸载了", lambda: self._ask(False))
        self.first, self.second = _row(self.btn_start), _row(self.btn_yes, self.btn_no)
        for name, field in (("卸载", self.first), ("确定吗", self.sure), ("", self.second)):
            page._row(self.form, name, field)
        page._text(self.form, NOTE)
        self._ask(False)

    def _ask(self, on: bool) -> None:
        """点了卸载先问一句，免得误点。"""
        self.sure.setText(SURE_ALL if self.remove_data.isChecked() else SURE)
        self.form.setRowVisible(self.first, not on)
        self.form.setRowVisible(self.sure, on)
        self.form.setRowVisible(self.second, on)


def _row(*widgets: QWidget) -> QHBoxLayout:
    row = QHBoxLayout()
    row.setSpacing(12)
    for w in widgets:
        row.addWidget(w)
    row.addStretch(1)
    return row


def _open(folder) -> None:
    if folder is not None:
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(folder)))
