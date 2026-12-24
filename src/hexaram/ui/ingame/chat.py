"""快捷发话的短语面板：只在按住那个键的时候出现，松开就收起，不会一直挡着画面。"""

from __future__ import annotations

from PySide6.QtCore import QPoint, QRect, QRectF, QSize, Qt
from PySide6.QtGui import QFont, QFontMetrics, QPainter, QPen
from PySide6.QtWidgets import QSizePolicy, QWidget

from hexaram.ui.ingame.panel import GAP, HudPanel
from hexaram.ui.theme import Theme


USAGE = "按数字发出去，松开收起"
EMPTY = "还没有短语。在「设置 → 通用 → 快捷发话」里写几句"


class PhraseList(QWidget):
    """一句一行，前面是要按的数字。"""

    ROW_H, TEXT_X, PX = 28, 32, 14

    def __init__(self, theme: Theme) -> None:
        super().__init__()
        self.theme = theme
        self.phrases: list[str] = []
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)

    def set_phrases(self, phrases: list[str]) -> None:
        self.phrases = phrases
        self.setFixedHeight(len(phrases) * self.ROW_H)
        self.update()

    def paintEvent(self, event) -> None:  # noqa: N802
        t = self.theme
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        room = self.width() - self.TEXT_X
        for i, phrase in enumerate(self.phrases):
            y = i * self.ROW_H
            cap = QRectF(0.5, y + 3.5, 21, 21)  # 画成一个键帽
            p.setPen(QPen(t.color("line"), 1))
            p.setBrush(t.color("panel"))
            p.drawRoundedRect(cap, 5, 5)
            p.setPen(t.color("chalk"))
            p.setFont(t.font("num", 13, QFont.DemiBold))
            p.drawText(cap, Qt.AlignCenter, str(i + 1))
            font = t.font("ui", self.PX)
            p.setFont(font)
            p.drawText(QRectF(self.TEXT_X, y, room, self.ROW_H), Qt.AlignLeft | Qt.AlignVCenter,
                       QFontMetrics(font).elidedText(phrase, Qt.ElideRight, room))
        p.end()


def chat_rect(window: QRect, size: QSize, taken: QRect | None) -> QRect:
    """窗口里面靠左、偏下，在聊天框上面一点。出装面板正开着的话，放到它右边。"""
    x = window.left() + 16
    if taken is not None:
        x = taken.left() + taken.width() + GAP
    y = window.top() + int(window.height() * 0.7) - size.height()
    return QRect(QPoint(x, max(window.top(), y)), size)


class ChatHud(HudPanel):
    WIDTH = 300

    def __init__(self, theme: Theme) -> None:
        super().__init__(theme)
        self.title.setText("发给队友")
        self.phrases = PhraseList(theme)
        self.note = self._label(12, "fog")
        self.lay.addWidget(self.phrases)
        self.lay.addWidget(self.note)

    def set_content(self, phrases: list[str], note: str) -> None:
        self.phrases.set_phrases(phrases)
        self.note.setText(note or (USAGE if phrases else EMPTY))

    def place(self, window: QRect, taken: QRect | None = None) -> None:
        self.setGeometry(chat_rect(window, self.fitted(), taken))
