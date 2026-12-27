"""快捷发话的短语面板：按住那个键时出现在鼠标旁边，像右键菜单一样往下挑，松开就收起。两个模式都能用。

- 刚出来时鼠标停在标题上，没有指着哪一句：不小心碰了一下键，不会发出去。
- 面板点不到，鼠标照样归游戏；只看鼠标现在在哪，不移动它。
- 没发出去的原因写在聊天框上面一点，过几秒自己收起，不挡鼠标附近。
"""

from __future__ import annotations

from typing import Callable

from PySide6.QtCore import QObject, QPoint, QRect, QRectF, QSize, QTimer
from PySide6.QtGui import QCursor, QPainter
from PySide6.QtWidgets import QSizePolicy, QWidget

from grandmaster.system.chat_keys import GAME
from grandmaster.system.windows import CLIENT_WINDOW_CLASS, GAME_WINDOW_CLASS, window_info
from grandmaster.ui.ingame.panel import GAP, HudPanel
from grandmaster.ui.ingame.passthrough import PassthroughWindow, locate
from grandmaster.ui.theme import Theme
from grandmaster.ui.theme.shapes import fill
from grandmaster.ui.widgets.basic import paint_text

USAGE = "移到要说的那句上，松开就发；移开就不发"
EMPTY = "还没有短语。在「设置 → 通用 → 快捷发话」里写几句"
MOVED = 6  # 鼠标动了这么多才算在挑，手抖一下不算
FOLLOW_MS = 15


class PhraseList(QWidget):
    """一句一行，鼠标指着的那句垫一块强调色。"""

    ROW_H, PAD = 30, 10

    def __init__(self, theme: Theme) -> None:
        super().__init__()
        self.theme = theme
        self.phrases: list[str] = []
        self.marked = -1
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)

    def set_phrases(self, phrases: list[str]) -> None:
        self.phrases = phrases
        self.setFixedHeight(len(phrases) * self.ROW_H)
        self.setHidden(not phrases)
        self.update()

    def mark(self, row: int) -> None:
        self.marked = row
        self.update()

    def row_at(self, y: int) -> int:
        """第几行；不在任何一行上是 -1。"""
        row = y // self.ROW_H
        return row if 0 <= row < len(self.phrases) else -1

    def paintEvent(self, event) -> None:  # noqa: N802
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

    def __init__(self, theme: Theme, on_point: Callable[[int], None], mouse: Callable[[], QPoint] = QCursor.pos) -> None:
        """on_point(第几句)：鼠标指着的那句变了就告诉它，没指着是 -1。"""
        super().__init__(theme)
        self.on_point, self.mouse = on_point, mouse
        self.title.setText("发给队友")
        self.phrases = PhraseList(theme)
        self.note = self._label("note", "ink-2")
        self.lay.addWidget(self.phrases)
        self.lay.addWidget(self.note)
        self._start: QPoint | None = None  # 打开时鼠标在哪；动过以后是空的
        self._timer = QTimer(self)
        self._timer.setInterval(FOLLOW_MS)
        self._timer.timeout.connect(self.follow)

    @property
    def choosing(self) -> bool:
        return self._timer.isActive()

    def open_menu(self, phrases: list[str], screen: QRect) -> None:
        """按住了：在鼠标旁边列出短语。"""
        self.phrases.set_phrases(phrases)
        self.phrases.mark(-1)
        self.note.setText(USAGE if phrases else EMPTY)
        self._start = self.mouse()
        self.setGeometry(menu_rect(screen, self.fitted(), self._start))
        self._timer.start()

    def show_note(self, text: str, window: QRect, taken: QRect | None) -> None:
        """没发出去之类的话，不列短语。"""
        self.phrases.set_phrases([])
        self.note.setText(text)
        self.setGeometry(note_rect(window, self.fitted(), taken))

    def follow(self) -> None:
        """看鼠标指着哪一句。"""
        at = self.mouse()
        if self._start is not None and (at - self._start).manhattanLength() < MOVED:
            return
        self._start = None
        inside = self.geometry().contains(at)
        row = self.phrases.row_at(at.y() - self.y() - self.phrases.y()) if inside else -1
        if row != self.phrases.marked:
            self.phrases.mark(row)
            self.on_point(row)

    def hideEvent(self, event) -> None:  # noqa: N802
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
            panel.open_menu(chat.lines, screen)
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
