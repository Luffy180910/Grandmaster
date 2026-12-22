"""页面骨架：统一的边距和最大宽度。"""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QVBoxLayout, QWidget

from hexaram.ui.context import UiContext

PAGE_MAX_WIDTH = 1080
PAGE_LEFT = 40


class Page(QWidget):
    """左边导航已经写了是哪一页，所以页面里不再重复标题。"""

    def __init__(self, ctx: UiContext, name: str, top: int = 30, max_width: int = PAGE_MAX_WIDTH) -> None:
        super().__init__()
        self.ctx, self.c, self.theme, self.icons = ctx, ctx.controller, ctx.theme, ctx.icons
        self.setObjectName("page")
        self.setAttribute(Qt.WA_StyledBackground, True)
        self.setAccessibleName(name)
        self.setMaximumWidth(max_width)
        self.body = QVBoxLayout(self)
        self.body.setContentsMargins(PAGE_LEFT, top, PAGE_LEFT, 32)
        self.body.setSpacing(14)
