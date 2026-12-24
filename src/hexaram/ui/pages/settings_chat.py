"""设置页「通用」里的「快捷发话」一组：开关、管理员身份、按哪个键、短语、最近一次用得怎么样。"""

from __future__ import annotations

from PySide6.QtCore import QObject, Qt, QTimer
from PySide6.QtGui import QFontMetrics
from PySide6.QtWidgets import QHBoxLayout, QPlainTextEdit, QPushButton, QVBoxLayout

from hexaram.config import CHAT_LINES
from hexaram.services.quick_chat import MAX_CHARS, MAX_LINES
from hexaram.system.elevation import is_admin
from hexaram.ui.widgets.basic import label

KEYS = {"f6": "F6", "f7": "F7", "f8": "F8", "mouse4": "鼠标侧键（后退）", "mouse5": "鼠标侧键（前进）", "~": "~（数字 1 左边那个）"}
RISK = (
    "对局里是程序替你按键盘打字，腾讯和 Riot 都没有说过允许。没查到有人因为这个被封，但开了会多一份账号风险。"
    "松开一次只发一句，不会自己发。连着发太多句，可能会被举报刷屏。<br>"
    "先在自定义房间里试一次：游戏要用无边框或窗口模式，聊天框要先关着。短语别写骂人的话，国服有屏蔽词，会被拦下来甚至禁言。<br>"
    "按住的键游戏也收得到，所以要挑游戏里没用到的。F6 到 F8 和鼠标侧键默认都没用到；「~」默认是「仅攻击英雄」，会一起触发。"
)
HINT = f"一行一句，最多 {MAX_LINES} 句，每句最多 {MAX_CHARS} 个字"
TOO_MANY = f"只能用前 {MAX_LINES} 句，后面的不会列出来"
IS_ADMIN = "正在用管理员身份运行"
NOT_ADMIN = "现在用不了：国服的游戏是用管理员身份运行的，助手也要用管理员身份打开，不然在游戏里按了没有反应"
NEVER = "这次打开助手以后，还没有收到过按键"
SAVE_MS = 400  # 停下来不打字这么久就保存


class ChatSettings(QObject):
    """用设置页的排版方法（``page._section``、``page._row``）搭出这一组。"""

    def __init__(self, page) -> None:
        super().__init__(page)
        self.page, self.s, self.chat = page, page.s, page.c.chat
        self.form = page._section("快捷发话")
        self.fields: list = []  # 打开以后才显示的几行
        self.toggle = page._toggle("按住一个键看短语，鼠标移到一句上再松开，替你打字发给队友", "quick_chat", self._switched)
        page._row(self.form, "快捷发话", self.toggle)
        self.admin = label("", wrap=True)
        self.always = page._toggle("以后打开时都用管理员身份，Windows 每次会问一下", "run_as_admin", self.refresh)
        self.key = page._choice(KEYS, "chat_key", lambda: self.chat.set_key(self.s.chat_key))
        self.last = label("", "muted", wrap=True)
        for name, field in (("权限", self.admin), ("", self._reopen()), ("", self.always), ("按住的键", self.key),
                            ("短语", self._phrases()), ("最近一次", self.last)):
            page._row(self.form, name, field)
            self.fields.append(field)
        page._text(self.form, RISK)
        self.chat.changed.connect(self.refresh)
        self.refresh()

    def _phrases(self) -> QVBoxLayout:
        self.lines = QPlainTextEdit("\n".join(self.chat.lines))
        self.lines.setLineWrapMode(QPlainTextEdit.NoWrap)
        self.lines.setTabChangesFocus(True)
        self.lines.setFixedHeight(MAX_LINES * QFontMetrics(self.page.theme.font("ui", 13)).lineSpacing() + 34)
        self.hint = label(HINT, "faint", wrap=True)
        self.btn_reset = QPushButton("恢复默认")
        self.btn_reset.clicked.connect(lambda: self.lines.setPlainText("\n".join(CHAT_LINES)))
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.setInterval(SAVE_MS)
        self._timer.timeout.connect(self._save)
        self.lines.textChanged.connect(self._timer.start)
        under = QHBoxLayout()
        under.setSpacing(12)
        under.addWidget(self.hint, 1)
        under.addWidget(self.btn_reset, 0, Qt.AlignTop)
        box = QVBoxLayout()
        box.setSpacing(8)
        box.addWidget(self.lines)
        box.addLayout(under)
        return box

    def _reopen(self) -> QHBoxLayout:
        self.btn_admin = QPushButton("用管理员身份重新打开")
        self.btn_admin.clicked.connect(self.page.adminRequested.emit)
        self.admin_row = QHBoxLayout()
        self.admin_row.addWidget(self.btn_admin)
        self.admin_row.addStretch(1)
        return self.admin_row

    def _switched(self) -> None:
        self.chat.set_enabled(self.s.quick_chat)
        self.refresh()

    def _save(self) -> None:
        lines = self.lines.toPlainText().splitlines()
        self.chat.set_lines(lines)
        self.hint.setText(TOO_MANY if sum(bool(x.strip()) for x in lines) > MAX_LINES else HINT)

    def refresh(self) -> None:
        """没打开时只留开关和说明；选过「以后都用管理员身份」的，那几行一直留着，不然没有地方关。"""
        on, admin = self.s.quick_chat, is_admin()
        for field in self.fields:
            self.form.setRowVisible(field, on)
        rights = on or self.s.run_as_admin
        self.form.setRowVisible(self.admin, rights)
        self.form.setRowVisible(self.admin_row, rights and not admin)
        self.form.setRowVisible(self.always, rights)
        self.admin.setText(IS_ADMIN if admin else NOT_ADMIN)
        self.last.setText(self.chat.last or NEVER)
