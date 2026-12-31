"""快捷发话的短语面板：按住那个键时出现在鼠标旁边，像右键菜单一样往下挑，松开就收起。两个模式都能用。

- 对局中开启「所有人互动」时，左栏「发给队友」、右栏「发给所有人（/all）」并排显示，防误发；选人时只留左栏。
- 刚出来时鼠标停在标题上，没有指着哪一句：不小心碰了一下键，不会发出去。
- 面板点不到，鼠标照样归游戏；只看鼠标现在在哪，不移动它。
- 没发出去的原因写在聊天框上面一点，过几秒自己收起，不挡鼠标附近。
"""

from __future__ import annotations

from collections.abc import Callable, Sequence

from PySide6.QtCore import QObject, QPoint, QRect, QRectF, QSize, Qt, QTimer
from PySide6.QtGui import QCursor, QPainter
from PySide6.QtWidgets import QGridLayout, QSizePolicy, QWidget

from grandmaster.services.quick_chat import ALL, TEAM
from grandmaster.system.chat_keys import GAME
from grandmaster.system.windows import CLIENT_WINDOW_CLASS, GAME_WINDOW_CLASS, window_info
from grandmaster.ui.ingame.panel import GAP, HudPanel
from grandmaster.ui.ingame.passthrough import PassthroughWindow, locate
from grandmaster.ui.theme import Theme
from grandmaster.ui.theme.shapes import fill
from grandmaster.ui.widgets.basic import paint_text

USAGE = "移到要说的那句上，松开就发；移开就不发"
USAGE_DUAL = "左栏发给队友，右栏自动加 /all 发给所有人，松开就发；移开就不发"
EMPTY = "还没有短语。在「设置 → 通用 → 快捷发话」里写几句"
MOVED = 6  # 鼠标动了这么多才算在挑，手抖一下不算
FOLLOW_MS = 15


class _VRule(QWidget):
    """两栏之间的 1 像素竖分隔线。"""

    def __init__(self, theme: Theme) -> None:
        super().__init__()
        self.theme = theme
        self.setFixedWidth(1)
        self.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Expanding)

    def paintEvent(self, event) -> None:
        p = QPainter(self)
        fill(p, 0, 0, 1, self.height(), self.theme.color("line"))
        p.end()


class PhraseList(QWidget):
    """一句一行，鼠标指着的那句垫一块强调色。"""

    ROW_H, PAD = 30, 10

    def __init__(self, theme: Theme) -> None:
        super().__init__()
        self.theme = theme
        self.phrases: list[str] = []
        self.marked = -1
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)

    def set_phrases(self, phrases: Sequence[str]) -> None:
        self.phrases = list(phrases)
        self.setFixedHeight(len(self.phrases) * self.ROW_H)
        self.setHidden(not self.phrases)
        self.update()

    def mark(self, row: int) -> None:
        if row != self.marked:
            self.marked = row
            self.update()

    def row_at(self, y: int) -> int:
        """第几行；不在任何一行上是 -1。"""
        row = y // self.ROW_H
        return row if 0 <= row < len(self.phrases) else -1

    def paintEvent(self, event) -> None:
        t = self.theme
        p = QPainter(self)
        for i, phrase in enumerate(self.phrases):
            row = QRectF(0, i * self.ROW_H, self.width(), self.ROW_H)
            if i == self.marked:
                fill(p, row.x(), row.y(), row.width(), row.height(), t.color("tile"))
            paint_text(p, t, row.adjusted(self.PAD, 0, -self.PAD, 0), phrase, "cell", "tile-ink" if i == self.marked else "ink")
        p.end()


def menu_rect(screen: QRect, size: QSize, mouse: QPoint) -> QRect:
    """在鼠标旁边：鼠标落在标题上，短语往下排；下面放不下就往上放，鼠标落在最下面的说明上。不超出屏幕。"""
    right, bottom = screen.left() + screen.width(), screen.top() + screen.height()
    y = mouse.y() - 20
    if y + size.height() > bottom:
        y = min(mouse.y() + 14, bottom) - size.height()
    x = max(screen.left(), min(mouse.x() - 24, right - size.width()))
    return QRect(QPoint(x, max(screen.top(), y)), size)


def note_rect(window: QRect, size: QSize, taken: QRect | None) -> QRect:
    """窗口里面靠左、偏下，在聊天框上面一点。出装面板正开着的话，放到它右边。"""
    x = window.left() + 16
    if taken is not None:
        x = taken.left() + taken.width() + GAP
    y = window.top() + int(window.height() * 0.7) - size.height()
    return QRect(QPoint(x, max(window.top(), y)), size)


class ChatPanel(HudPanel):
    WIDTH = 300
    DUAL_WIDTH = 520

    def __init__(self, theme: Theme, on_point: Callable[..., None], mouse: Callable[[], QPoint] = QCursor.pos) -> None:
        """on_point(第几句, 频道)：鼠标指着的那句变了就告诉它，没指着是 -1。"""
        super().__init__(theme)
        self.on_point, self.mouse = on_point, mouse
        self.title.setText("发给队友")
        self.team_head = self._label("micro", "fig-cap-ink", wrap=False)
        self.team_head.setText("发给队友")
        self.all_head = self._label("micro", "fig-cap-ink", wrap=False)
        self.all_head.setText("发给所有人  /all")
        self.phrases = PhraseList(theme)
        self.all_phrases = PhraseList(theme)
        self.divider = _VRule(theme)

        self.grid = QGridLayout()
        self.grid.setContentsMargins(0, 0, 0, 0)
        self.grid.setHorizontalSpacing(10)
        self.grid.setVerticalSpacing(4)
        self.grid.addWidget(self.team_head, 0, 0)
        self.grid.addWidget(self.all_head, 0, 2)
        self.grid.addWidget(self.phrases, 1, 0, Qt.AlignTop)
        self.grid.addWidget(self.divider, 0, 1, 2, 1)
        self.grid.addWidget(self.all_phrases, 1, 2, Qt.AlignTop)
        self.grid.setColumnStretch(0, 1)
        self.grid.setColumnStretch(2, 1)
        self.lay.addLayout(self.grid)

        self.note = self._label("note", "ink-2")
        self.lay.addWidget(self.note)
        self._dual = False
        self._marked_channel = TEAM
        self._start: QPoint | None = None  # 打开时鼠标在哪；动过以后是空的
        self._timer = QTimer(self)
        self._timer.setInterval(FOLLOW_MS)
        self._timer.timeout.connect(self.follow)
        self._set_dual(False)

    @property
    def choosing(self) -> bool:
        return self._timer.isActive()

    def _set_dual(self, dual: bool) -> None:
        self._dual = dual
        self.WIDTH = self.DUAL_WIDTH if dual else 300
        self.setFixedWidth(self.WIDTH)
        self.title.setText("快捷发话" if dual else "发给队友")
        for w in (self.team_head, self.all_head, self.divider):
            w.setVisible(dual)
        self.grid.setHorizontalSpacing(10 if dual else 0)
        self.grid.setColumnStretch(2, 1 if dual else 0)

    def open_menu(self, phrases: Sequence[str], screen: QRect, all_phrases: Sequence[str] = ()) -> None:
        """按住了：在鼠标旁边列出短语；对局且开启所有人短语时左右双栏。"""
        dual = bool(all_phrases)
        self._set_dual(dual)
        self.phrases.set_phrases(phrases)
        self.all_phrases.set_phrases(all_phrases if dual else ())
        self.phrases.mark(-1)
        self.all_phrases.mark(-1)
        self._marked_channel = TEAM
        has_any = bool(phrases) or bool(all_phrases)
        self.note.setText((USAGE_DUAL if dual else USAGE) if has_any else EMPTY)
        self._start = self.mouse()
        self.setGeometry(menu_rect(screen, self.fitted(), self._start))
        self._timer.start()

    def show_note(self, text: str, window: QRect, taken: QRect | None) -> None:
        """没发出去之类的话，不列短语。"""
        self._set_dual(False)
        self.phrases.set_phrases([])
        self.all_phrases.set_phrases([])
        self.note.setText(text)
        self.setGeometry(note_rect(window, self.fitted(), taken))

    def follow(self) -> None:
        """看鼠标指着哪一栏的哪一句。"""
        at = self.mouse()
        if self._start is not None and (at - self._start).manhattanLength() < MOVED:
            return
        self._start = None
        local = at - self.pos()
        row, channel = -1, TEAM
        if self.rect().contains(local):
            if not self.phrases.isHidden() and self.phrases.geometry().contains(local):
                row, channel = self.phrases.row_at(local.y() - self.phrases.y()), TEAM
            elif not self.all_phrases.isHidden() and self.all_phrases.geometry().contains(local):
                row, channel = self.all_phrases.row_at(local.y() - self.all_phrases.y()), ALL
        prev_row = self.all_phrases.marked if self._marked_channel == ALL else self.phrases.marked
        if row != prev_row or (row >= 0 and channel != self._marked_channel):
            self.phrases.mark(row if channel == TEAM else -1)
            self.all_phrases.mark(row if channel == ALL else -1)
            self._marked_channel = channel
            self.on_point(row, channel)

    def hideEvent(self, event) -> None:
        super().hideEvent(event)
        self._timer.stop()


class ChatHud(QObject):
    """什么时候出来、放在哪。按住时马上出来，不等定时刷新。"""

    def __init__(self, controller, theme: Theme, window_finder=window_info, taken: Callable[[], QRect | None] = lambda: None) -> None:
        """taken：画面左边已经被出装面板占了的那一块，没有就是空的。"""
        super().__init__()
        self.chat, self.window_finder, self.taken = controller.chat, window_finder, taken
        self.panel = ChatPanel(theme, controller.chat.point)
        self.chat.changed.connect(self.show)

    def show(self) -> None:
        chat, panel = self.chat, self.panel
        window = self.window_finder(GAME_WINDOW_CLASS if chat.where == GAME else CLIENT_WINDOW_CLASS) if chat.where else None
        if window is None or not (chat.holding or window.foreground):
            panel.hide()
            return
        rect, screen = locate(window.rect)
        if not chat.holding:
            panel.show_note(chat.note, rect, self.taken())
        elif not panel.choosing:  # 已经在挑了就不动它
            all_lines = chat.all_lines if chat.where == GAME else []
            panel.open_menu(chat.lines, screen, all_lines)
        panel.show()
        panel.update()

    def refresh(self) -> None:
        """正写着没发出去的原因：切走了收起来，切回来还在；出装面板开关了要让位置。"""
        if self.chat.where:
            self.show()

    def windows(self) -> tuple[PassthroughWindow, ...]:
        return (self.panel,)

    def close(self) -> None:
        self.panel.close()
