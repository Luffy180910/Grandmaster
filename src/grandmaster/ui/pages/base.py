"""页面骨架：统一的边距、最大宽度、页首和页尾。"""

from __future__ import annotations

from typing import Callable

from PySide6.QtCore import QCoreApplication, QEvent, Qt, QTimer
from PySide6.QtWidgets import QHBoxLayout, QLabel, QScrollArea, QVBoxLayout, QWidget

from grandmaster.ui.context import UiContext
from grandmaster.ui.widgets.basic import TEXT_WIDTH, label

PAGE_MAX_WIDTH = 1080
PAGE_LEFT = 36


class Page(QWidget):
    """每一页都是：最上面一句结论，右边放搜索之类的工具；中间是内容；数据口径和来源放最后。

    左边导航已经写了是哪一页，所以页面里不再重复标题。要显示的数据变了，由页面自己接上服务的信号，主窗口不管。
    """

    def __init__(self, ctx: UiContext, name: str, top: int = 30, max_width: int = PAGE_MAX_WIDTH) -> None:
        """name：侧栏里写的名字。"""
        super().__init__()
        self.name = name
        self.ctx, self.c, self.theme, self.icons = ctx, ctx.controller, ctx.theme, ctx.icons
        self.setObjectName("page")
        self.setAttribute(Qt.WA_StyledBackground, True)
        self.setAccessibleName(name)
        self.setMaximumWidth(max_width)
        self.body = QVBoxLayout(self)
        self.body.setContentsMargins(PAGE_LEFT, top, PAGE_LEFT, 32)
        self.body.setSpacing(14)
        self._scroll_goal: Callable[[], int] | None = None
        self._scroll_timer = QTimer(self)
        self._scroll_timer.setSingleShot(True)
        self._scroll_timer.timeout.connect(self._scroll_now)

    def add_head(self, verdict: QWidget, *tools: QWidget) -> None:
        head = QHBoxLayout()
        head.setSpacing(24)
        head.addWidget(verdict, 1)
        for w in tools:
            head.addWidget(w, 0, Qt.AlignTop)
        self.body.addLayout(head)

    def add_note(self, text: str = "") -> QLabel:
        """页尾的小字。"""
        note = label(text, "faint", wrap=True)
        note.setMaximumWidth(TEXT_WIDTH)
        self.body.addWidget(note)
        return note

    def scroll_area(self) -> QScrollArea | None:
        area = self.parentWidget()
        while area is not None and not isinstance(area, QScrollArea):
            area = area.parentWidget()
        return area

    def scroll_to(self, y: Callable[[], int]) -> None:
        """滚到某个位置。刚换过内容时页面还没排好版，所以位置等排完再算。"""
        self._scroll_goal = y
        self._scroll_timer.start(0)

    def _scroll_now(self) -> None:
        area, goal = self.scroll_area(), self._scroll_goal
        if area is not None and goal is not None:
            QCoreApplication.sendPostedEvents(None, QEvent.LayoutRequest)
            area.verticalScrollBar().setValue(goal())
