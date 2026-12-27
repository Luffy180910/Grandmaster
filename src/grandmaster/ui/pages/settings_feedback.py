"""设置页的「反馈」：记一个问题、给记下的补说明、传到自己的私有仓库。"""

from __future__ import annotations

import time

from PySide6.QtCore import QObject, Qt, QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import QHBoxLayout, QLineEdit, QVBoxLayout, QWidget

from grandmaster.data.feedback.reports import Report
from grandmaster.system.elevation import is_admin
from grandmaster.ui.own_windows import own_windows
from grandmaster.ui.widgets.basic import button, clear_layout, label

HOTKEY = "在游戏或客户端里按 {}，连当时的画面一起记，不用写字，打完再到下面补一句。{}"
NEEDS_ADMIN = "<br>现在没有用管理员身份打开，国服的游戏里按了收不到，在「通用 → 快捷发话」里可以换。"
WHAT = (
    "每次会记下：当时的状态（在哪个阶段、什么英雄、认出了哪些卡、各项设置）、最近的运行日志、自己开着的窗口。"
    "在这里点的不截屏幕，免得截到别的程序。<br>"
    "队友和对手的名字不写进文字里，但截图上看得到。都只存在本机，点了上传才会传出去。"
)
CLOUD = (
    "在 cnb.cool 上新建一个私有仓库，建的时候勾上 README，仓库里要先有文件。再到个人设置里建一个访问令牌，"
    "给代码和 Release 的读写权限，能选仓库的话只选这一个。令牌只存在这台电脑上，不会跟着问题一起传。仓库是公开的话不会传。"
)
WRITE, PLACEHOLDER = "当时在做什么，哪里不对", "补一句：当时在做什么，哪里不对"
SHOWN = 20  # 列出最近几个，更早的在文件夹里


class ReportRow(QWidget):
    """记下的一个问题：什么时候、在哪里、传了没有，下面写说明。"""

    def __init__(self, feedback, report: Report) -> None:
        super().__init__()
        self.feedback, self.report = feedback, report
        self.about = label("", "muted")
        self.btn_delete = button("删掉", self._delete, "link")
        self.note = QLineEdit(report.note)
        self.note.setPlaceholderText(PLACEHOLDER)
        self.note.setAccessibleName("哪里不对")
        self.note.editingFinished.connect(lambda: feedback.write_note(report.id, self.note.text()))
        top = QHBoxLayout()
        top.addWidget(self.about, 1)
        top.addWidget(self.btn_delete)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 14)
        lay.setSpacing(2)
        lay.addLayout(top)
        lay.addWidget(self.note)
        self._sure = False

    def show_report(self, report: Report, sending: bool) -> None:
        self.report = report
        state = "正在传" if sending else "已上传" if report.sent else "没上传"
        self.about.setText(f"{time.strftime('%Y-%m-%d %H:%M', time.localtime(report.at))}  {report.where}  {state}")

    def _delete(self) -> None:
        """删掉找不回来，点两下才删。"""
        if self._sure:
            self.feedback.delete(self.report.id)
            return
        self._sure = True
        self.btn_delete.setText("再点一下就删掉")


class FeedbackSettings(QObject):
    """用设置页的排版方法（``page._section``、``page._row``）搭出这几组。"""

    def __init__(self, page) -> None:
        super().__init__(page)
        self.s, self.feedback, self.page = page.s, page.c.feedback, page
        self.feedback.own_windows = own_windows
        self.rows: dict[str, ReportRow] = {}
        self._build_record()
        self._build_list()
        self._build_cloud()
        self.feedback.changed.connect(self.refresh)
        self.refresh()

    # ------------------------------------------------------------------ 三组
    def _build_record(self) -> None:
        form = self.page._section("记一个问题")
        self.note = QLineEdit()
        self.note.setPlaceholderText(WRITE)
        self.note.returnPressed.connect(self._capture)
        self.page._row(form, "哪里不对", self.note)
        self.btn_capture = button("记下来", self._capture, "primary")
        self.page._row(form, "", _in_row(self.btn_capture))
        self.page._text(form, HOTKEY.format(self.s.feedback_hotkey.upper(), "" if is_admin() else NEEDS_ADMIN))
        self.page._text(form, WHAT)

    def _build_list(self) -> None:
        form = self.page._section("记下的")
        self.status = label("", "muted", wrap=True)
        self.page._row(form, "状态", self.status)
        self.btn_upload = button("", self.feedback.upload)
        self.page._row(form, "", _in_row(self.btn_upload, button("打开文件夹", self._open_folder)))
        holder = QWidget()
        self.list = QVBoxLayout(holder)
        self.list.setContentsMargins(0, 10, 0, 0)
        self.list.setSpacing(0)
        form.addRow(holder)

    def _build_cloud(self) -> None:
        form = self.page._section("上传到")
        self.repo = QLineEdit(self.s.feedback_repo)
        self.repo.editingFinished.connect(lambda: self.page.ctx.save("feedback_repo", self.repo.text().strip()))
        self.page._row(form, "CNB 仓库", self.repo)
        self.token = QLineEdit()
        self.token.setEchoMode(QLineEdit.Password)
        self.token.editingFinished.connect(self._save_token)
        self.page._row(form, "访问令牌", self.token)
        self.page._text(form, CLOUD)

    # ------------------------------------------------------------------ 操作
    def _capture(self) -> None:
        if not self.feedback.saving:
            self.feedback.capture(self.note.text())
            self.note.clear()

    def _save_token(self) -> None:
        text = self.token.text().strip()
        if text:
            self.feedback.set_token(text)
            self.token.clear()  # 填好就不再显示

    def _open_folder(self) -> None:
        folder = self.feedback.reports.folder
        folder.mkdir(parents=True, exist_ok=True)
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(folder)))

    # ------------------------------------------------------------------ 显示
    def refresh(self) -> None:
        f = self.feedback
        items, waiting, ready = f.reports.items[:SHOWN], len(f.waiting), bool(f.token)
        if [r.id for r in items] != list(self.rows):  # 多了、少了才重新排，不然正在写的说明会丢
            typed = {i: row.note.text() for i, row in self.rows.items()}
            clear_layout(self.list)
            self.rows = {r.id: ReportRow(f, r) for r in items}
            for i, row in self.rows.items():
                row.note.setText(typed.get(i, row.note.text()))
                self.list.addWidget(row)
        for r in items:
            self.rows[r.id].show_report(r, r.id in f.sending)
        self.btn_capture.setEnabled(not f.saving)
        self.btn_upload.setText(f"上传 {waiting} 个" if waiting else "都传过了" if items else "还没有要传的")
        self.btn_upload.setEnabled(bool(waiting) and not f.sending and ready)
        count = f"一共记了 {len(f.reports.items)} 个，{waiting} 个没上传" if items else "还没有记过"
        if waiting and not ready:
            count += "。要先在下面填好仓库和令牌才能上传"
        self.status.setText(f"{f.message}。{count}" if f.message else count)
        self.token.setPlaceholderText("已经填好了，要换就粘贴新的" if ready else "粘贴在这里")


def _in_row(*widgets: QWidget) -> QHBoxLayout:
    row = QHBoxLayout()
    row.setSpacing(12)
    for w in widgets:
        row.addWidget(w, 0, Qt.AlignLeft)
    row.addStretch(1)
    return row
