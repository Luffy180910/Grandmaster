"""路飞桌宠的功能菜单面板：按住菜单键在鼠标旁边展开，鼠标移到要用的按钮上松开即触发，零点击不抢焦点。

与 :mod:`grandmaster.ui.ingame.chat` 相同的安全机制：
- 刚打开时鼠标落在标题栏上，没有指着任何按钮，手抖碰一下不会误触发；
- 面板完全点击穿透，只读取鼠标坐标，鼠标和键盘焦点始终留在游戏里；
- 移出面板再松开即取消。
"""

from __future__ import annotations

from collections.abc import Callable, Sequence

from PySide6.QtCore import QPoint, QRect, QRectF, QTimer
from PySide6.QtGui import QCursor, QPainter
from PySide6.QtWidgets import QSizePolicy, QWidget

from grandmaster.services.pet import PetAction
from grandmaster.ui.ingame.chat import FOLLOW_MS, MOVED, menu_rect
from grandmaster.ui.ingame.panel import HudPanel
from grandmaster.ui.theme import Theme
from grandmaster.ui.theme.shapes import fill
from grandmaster.ui.widgets.basic import paint_text

USAGE = "移到功能上松开执行，移开取消"


class ActionList(QWidget):
    """一行一个动作，左写动作名，右写小说明；鼠标指着的那一行垫强调色。"""

    ROW_H, PAD = 32, 10

    def __init__(self, theme: Theme) -> None:
        super().__init__()
        self.theme = theme
        self.actions: list[PetAction] = []
        self.marked = -1
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)

    def set_actions(self, actions: Sequence[PetAction]) -> None:
        self.actions = list(actions)
        self.setFixedHeight(len(self.actions) * self.ROW_H)
        self.setHidden(not self.actions)
        self.update()

    def mark(self, row: int) -> None:
        self.marked = row
        self.update()

    def row_at(self, y: int) -> int:
        row = y // self.ROW_H
        return row if 0 <= row < len(self.actions) else -1

    def paintEvent(self, event) -> None:
        t = self.theme
        p = QPainter(self)
        for i, action in enumerate(self.actions):
            row = QRectF(0, i * self.ROW_H, self.width(), self.ROW_H)
            hot = i == self.marked
            if hot:
                fill(p, row.x(), row.y(), row.width(), row.height(), t.color("tile"))
            inner = row.adjusted(self.PAD, 0, -self.PAD, 0)
            paint_text(p, t, inner, action.label, "cell", "tile-ink" if hot else "ink")
            if action.hint:
                paint_text(p, t, inner, action.hint, "micro", "tile-ink" if hot else "fig-cap-ink", right=True)
        p.end()


class PetMenu(HudPanel):
    WIDTH = 286

    def __init__(
        self,
        theme: Theme,
        on_point: Callable[[int], None],
        mouse: Callable[[], QPoint] = QCursor.pos,
    ) -> None:
        super().__init__(theme)
        self.on_point, self.mouse = on_point, mouse
        self.title.setText("路飞")
        self.actions = ActionList(theme)
        self.note = self._label("note", "ink-2")
        self.note.setText(USAGE)
        self.lay.addWidget(self.actions)
        self.lay.addWidget(self.note)
        self._start: QPoint | None = None
        self._timer = QTimer(self)
        self._timer.setInterval(FOLLOW_MS)
        self._timer.timeout.connect(self.follow)

    @property
    def choosing(self) -> bool:
        return self._timer.isActive()

    def open_menu(self, actions: Sequence[PetAction], screen: QRect, key_name: str = "") -> None:
        tag = f"路飞  [{key_name.upper()}]" if key_name else "路飞"
        self.title.setText(tag)
        self.actions.set_actions(actions)
        self.actions.mark(-1)
        self.note.setText(USAGE)
        self._start = self.mouse()
        self.setGeometry(menu_rect(screen, self.fitted(), self._start))
        self._timer.start()

    def follow(self) -> None:
        at = self.mouse()
        if self._start is not None and (at - self._start).manhattanLength() < MOVED:
            return
        self._start = None
        inside = self.geometry().contains(at)
        row = self.actions.row_at(at.y() - self.y() - self.actions.y()) if inside else -1
        if row != self.actions.marked:
            self.actions.mark(row)
            self.on_point(row)

    def hideEvent(self, event) -> None:
        super().hideEvent(event)
        self._timer.stop()
