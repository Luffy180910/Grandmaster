"""快捷发话的短语面板：按住那个键时出现在鼠标旁边，像右键菜单一样往下挑，松开就收起。

- 刚出来时鼠标停在标题上，没有指着哪一句：不小心碰了一下键，不会发出去。
- 面板点不到，鼠标照样归游戏；只看鼠标现在在哪，不移动它。
- 没发出去的原因写在聊天框上面一点，过几秒自己收起，不挡鼠标附近。
"""

from __future__ import annotations

from typing import Callable

from PySide6.QtCore import QPoint, QRect, QRectF, QSize, Qt, QTimer
from PySide6.QtGui import QColor, QCursor, QFontMetrics, QPainter
from PySide6.QtWidgets import QSizePolicy, QWidget

from hexaram.ui.ingame.panel import GAP, HudPanel
from hexaram.ui.theme import Theme

USAGE = "移到要说的那句上，松开就发；移开就不发"
EMPTY = "还没有短语。在「设置 → 通用 → 快捷发话」里写几句"
MOVED = 6  # 鼠标动了这么多才算在挑，手抖一下不算
FOLLOW_MS = 15


class PhraseList(QWidget):
    """一句一行，鼠标指着的那句垫一块强调色。"""

    ROW_H, PAD, PX = 30, 10, 14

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
        p.setRenderHint(QPainter.Antialiasing)
        font = t.font("ui", self.PX)
        room = self.width() - 2 * self.PAD
        for i, phrase in enumerate(self.phrases):
            row = QRectF(0, i * self.ROW_H, self.width(), self.ROW_H)
            if i == self.marked:
                p.setPen(Qt.NoPen)
                p.setBrush(t.color("accent"))
                p.drawRoundedRect(row.adjusted(0, 1, 0, -1), 6, 6)
            p.setPen(QColor(t.on_accent()) if i == self.marked else t.color("chalk"))
            p.setFont(font)
            p.drawText(row.adjusted(self.PAD, 0, -self.PAD, 0), Qt.AlignLeft | Qt.AlignVCenter,
                       QFontMetrics(font).elidedText(phrase, Qt.ElideRight, room))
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


class ChatHud(HudPanel):
    WIDTH = 300

    def __init__(self, theme: Theme, on_point: Callable[[int], None], mouse: Callable[[], QPoint] = QCursor.pos) -> None:
        """on_point(第几句)：鼠标指着的那句变了就告诉它，没指着是 -1。"""
        super().__init__(theme)
        self.on_point, self.mouse = on_point, mouse
        self.title.setText("发给队友")
        self.phrases = PhraseList(theme)
        self.note = self._label(12, "fog")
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
        self._timer.stop()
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
