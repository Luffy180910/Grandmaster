"""设置「通用」里的「快捷发话」：开关、管理员身份、按哪个键、队友/所有人短语、最近一次用得怎么样。"""

from __future__ import annotations

from collections.abc import Callable, Sequence

from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtWidgets import QHBoxLayout, QPlainTextEdit, QVBoxLayout

from grandmaster.config import CHAT_ALL_LINES, CHAT_LINES
from grandmaster.services.quick_chat import MAX_CHARS, MAX_LINES
from grandmaster.system.elevation import is_admin
from grandmaster.ui.context import UiContext
from grandmaster.ui.pages.settings.group import SettingsGroup, in_row
from grandmaster.ui.widgets.basic import button, label
from grandmaster.ui.widgets.prose import line_height

KEYS = {"f6": "F6", "f7": "F7", "f8": "F8", "mouse4": "鼠标侧键（后退）", "mouse5": "鼠标侧键（前进）", "~": "~（数字 1 左边那个）"}
NOTE = (
    "游戏要用无边框或窗口模式，聊天框要先关着。松开一次发一句。<br>"
    "打开「所有人互动」后，对局里右侧会多出一栏「发给所有人」，松开自动加 /all 发给对面（需在游戏「设置 → 界面」里开启所有人聊天）；选人时只显示队友短语。<br>"
    "按住的键游戏也收得到，所以要挑游戏里没用到的。F6 到 F8 和鼠标侧键默认都没用到；「~」默认是「仅攻击英雄」，会一起触发。"
)
HINT = f"一行一句，最多 {MAX_LINES} 句，每句最多 {MAX_CHARS} 个字"
TOO_MANY = f"只能用前 {MAX_LINES} 句，后面的不会列出来"
IS_ADMIN = "正在用管理员身份运行"
NOT_ADMIN = "现在用不了：国服的游戏是用管理员身份运行的，助手也要用管理员身份打开，不然在游戏里按了没有反应"
NEVER = "这次打开助手以后，还没有收到过按键"
SAVE_MS = 400  # 停下来不打字这么久就保存


class ChatSettings(SettingsGroup):
    adminRequested = Signal()  # 用管理员身份重新打开

    def __init__(self, ctx: UiContext) -> None:
        super().__init__(ctx)
        self.chat = self.c.chat
        self.form = self.section("快捷发话")
        self.enabled = self.toggle("按住一个键看短语，鼠标移到一句上再松开，替你打字发进聊天框", "quick_chat", self._switched)
        self.form.row("快捷发话", self.enabled)
        self.admin = label("", wrap=True)
        self.btn_admin = button("用管理员身份重新打开", self.adminRequested.emit)
        self.admin_row = in_row(self.btn_admin)
        self.always = self.toggle("以后打开时都用管理员身份，Windows 每次会问一下", "run_as_admin", self.refresh)
        self.key = self.choice(KEYS, "chat_key", lambda: self.chat.set_key(self.s.chat_key))
        self.all_enabled = self.toggle("对局里右侧显示「发给所有人」，自动加 /all 和对面互动", "chat_all_enabled", self._all_switched)
        self.lines, self.hint, self.btn_reset, self._timer, team_box = self._phrase_editor(
            self.chat.lines, CHAT_LINES, self.chat.set_lines, rows=MAX_LINES,
        )
        self.all_lines, self.all_hint, self.btn_all_reset, self._all_timer, self._all_box = self._phrase_editor(
            self.s.chat_all_lines, CHAT_ALL_LINES, self.chat.set_all_lines, rows=7,
        )
        self.last = label("", "muted", wrap=True)
        self.fields: list = []  # 打开以后才显示的几行
        for name, field in (
            ("权限", self.admin), ("", self.admin_row), ("", self.always), ("按住的键", self.key),
            ("队友短语", team_box), ("所有人互动", self.all_enabled), ("所有人短语", self._all_box), ("最近一次", self.last),
        ):
            self.form.row(name, field)
            self.fields.append(field)
        self.form.note(NOTE)
        self.chat.changed.connect(self.refresh)
        self.refresh()

    def _phrase_editor(
        self,
        initial: Sequence[str],
        defaults: Sequence[str],
        on_save: Callable[[list[str]], None],
        *,
        rows: int,
    ) -> tuple[QPlainTextEdit, object, object, QTimer, QVBoxLayout]:
        editor = QPlainTextEdit("\n".join(initial))
        editor.setLineWrapMode(QPlainTextEdit.NoWrap)
        editor.setTabChangesFocus(True)
        editor.setFixedHeight(rows * line_height(self.theme.font("cell")) + 34)
        hint = label(HINT, "faint", wrap=True)
        btn_reset = button("恢复默认", lambda: editor.setPlainText("\n".join(defaults)))
        timer = QTimer(self)
        timer.setSingleShot(True)
        timer.setInterval(SAVE_MS)

        def save() -> None:
            raw = editor.toPlainText().splitlines()
            on_save(raw)
            hint.setText(TOO_MANY if sum(bool(x.strip()) for x in raw) > MAX_LINES else HINT)

        timer.timeout.connect(save)
        editor.textChanged.connect(timer.start)
        under = QHBoxLayout()
        under.setSpacing(12)
        under.addWidget(hint, 1)
        under.addWidget(btn_reset, 0, Qt.AlignTop)
        box = QVBoxLayout()
        box.setSpacing(8)
        box.addWidget(editor)
        box.addLayout(under)
        return editor, hint, btn_reset, timer, box

    def _switched(self) -> None:
        self.chat.set_enabled(self.s.quick_chat)
        self.refresh()

    def _all_switched(self) -> None:
        self.chat.set_all_enabled(self.s.chat_all_enabled)
        self.refresh()

    def refresh(self) -> None:
        """没打开时只留开关和说明；选过「以后都用管理员身份」的，那几行一直留着，不然没有地方关。"""
        on, admin = self.s.quick_chat, is_admin()
        for field in self.fields:
            self.form.setRowVisible(field, on)
        self.form.setRowVisible(self._all_box, on and self.s.chat_all_enabled)
        rights = on or self.s.run_as_admin
        self.form.setRowVisible(self.admin, rights)
        self.form.setRowVisible(self.admin_row, rights and not admin)
        self.form.setRowVisible(self.always, rights)
        self.admin.setText(IS_ADMIN if admin else NOT_ADMIN)
        self.last.setText(self.chat.last or NEVER)
