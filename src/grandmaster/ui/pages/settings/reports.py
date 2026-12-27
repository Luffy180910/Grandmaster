"""设置「通用」里的「出错记录」：要不要自动存、存了几份，打包好自己发出去。"""

from __future__ import annotations

import time

from PySide6.QtCore import Qt

from grandmaster.system.elevation import is_admin
from grandmaster.ui.context import UiContext
from grandmaster.ui.pages.settings.group import SettingsGroup, in_row, open_folder
from grandmaster.ui.widgets.basic import button, label

NOTE = (
    "程序发现自己出错时（卡读不出来、功能报错、上次崩溃），会在后台把当时的画面、状态和最近的运行日志存一份，不会弹东西出来。"
    "连不上网、没开客户端不算。程序看不出来的问题，比如推荐得不对、面板挡住了东西，在游戏或客户端里按 {} 也能存一份。{}<br>"
    "只截游戏和客户端，最前面是别的程序时不截。都只存在本机，最多留最近 30 份；要分析时点「打包」，把打开的文件夹里那个压缩包发出去。"
    "截图上看得到队友和对手的名字，不要发到公开的地方。"
)
NEEDS_ADMIN = "现在没有用管理员身份打开，国服的游戏里按了收不到，在上面的「快捷发话」里可以换。"
CLEAR, SURE = "全部删掉", "再点一下就全部删掉"


class ReportSettings(SettingsGroup):
    def __init__(self, ctx: UiContext) -> None:
        super().__init__(ctx)
        self.feedback = self.c.feedback
        form = self.section("出错记录")
        form.row("自动截图", self.toggle("发现出错时截图存一份", "error_reports"))
        self.status = label("", "muted", wrap=True)
        self.status.setTextFormat(Qt.PlainText)  # 报错里会有尖括号
        form.row("存了", self.status)
        self.btn_pack = button("打包", self._pack)
        self.btn_clear = button(CLEAR, self._clear, "link")
        form.row("", in_row(self.btn_pack, button("打开文件夹", self._open), self.btn_clear))
        form.note(NOTE.format(self.s.feedback_hotkey.upper(), "" if is_admin() else NEEDS_ADMIN))
        self._asked_to_pack = False
        self.feedback.changed.connect(self.refresh)
        self.refresh()

    def _open(self) -> None:
        open_folder(self.feedback.reports.folder)

    def _pack(self) -> None:
        self._asked_to_pack = True
        self.feedback.pack()

    def _clear(self) -> None:
        """删掉找不回来，点两下才删。"""
        if self.btn_clear.text() == SURE:
            self.feedback.clear()
        else:
            self.btn_clear.setText(SURE)

    def refresh(self) -> None:
        f = self.feedback
        items = f.reports.items
        text = "还没有出过错"
        if items:
            last = items[0]
            text = f"{len(items)} 份，最近一份是 {time.strftime('%m-%d %H:%M', time.localtime(last.at))} {last.where}：{last.what}"
        self.status.setText(f"{text}\n{f.message}" if f.message else text)
        self.btn_pack.setText("正在打包" if f.packing else "打包")
        self.btn_pack.setEnabled(bool(items) and not f.packing)
        self.btn_clear.setText(CLEAR)
        self.btn_clear.setVisible(bool(items))
        if self._asked_to_pack and not f.packing:
            self._asked_to_pack = False
            if f.packed is not None:
                self._open()
