"""侧栏里的导航和状态行。"""

from __future__ import annotations

from PySide6.QtCore import QRectF, QSize, Qt
from PySide6.QtGui import QFontMetrics, QPainter
from PySide6.QtWidgets import QAbstractButton, QHBoxLayout, QWidget

from grandmaster.ui.theme import Theme
from grandmaster.ui.theme.pixels import CHECK, paint_pixels
from grandmaster.ui.theme.shapes import paint_elbow, paint_focus
from grandmaster.ui.widgets.basic import ElidedLabel

RAIL_PAD = 22  # 侧栏里的内容离两边多远


class NavButton(QAbstractButton):
    """侧栏的一项，写成目录的样子：折角、快捷键、名字。当前这一页只是墨色更深，没有底色。"""

    H = 32
    KEY_X, NAME_X = RAIL_PAD + 16, RAIL_PAD + 48

    def __init__(self, theme: Theme, text: str) -> None:
        super().__init__()
        self.theme = theme
        self.key = ""  # 按哪个键能打开这一页；每个模式按先后从 1 开始
        self.setText(text)
        self.setCheckable(True)
        self.setCursor(Qt.PointingHandCursor)
        self.setFixedHeight(self.H)
        self.setFocusPolicy(Qt.TabFocus)

    def set_key(self, key: str) -> None:
        self.key = key
        self.setToolTip(f"按 {key} 打开" if key else "")
        self.update()

    def sizeHint(self) -> QSize:  # noqa: N802
        return QSize(180, self.H)

    def paintEvent(self, event) -> None:  # noqa: N802
        t, h, active = self.theme, self.height(), self.isChecked()
        p = QPainter(self)
        paint_elbow(p, t.color("ink" if active else "ink-4"), RAIL_PAD + 1, h // 2)
        p.setFont(t.font("chrome"))
        p.setPen(t.color("ink-2" if active or self.underMouse() else "fig-cap-ink"))
        p.drawText(QRectF(self.KEY_X, 0, 30, h), Qt.AlignVCenter | Qt.AlignLeft, f"[{self.key}]" if self.key else "")
        font = t.font("row-title", weight=500 if active else 400)
        p.setFont(font)
        p.setPen(t.color("ink" if active or self.underMouse() else "fig-cap-ink"))
        p.drawText(QRectF(self.NAME_X, 0, self.width() - self.NAME_X, h), Qt.AlignVCenter | Qt.AlignLeft, self.text())
        if self.hasFocus():
            room = QFontMetrics(font).horizontalAdvance(self.text())
            paint_focus(p, t, QRectF(self.KEY_X, 6, self.NAME_X - self.KEY_X + room, h - 12))
        p.end()

    def enterEvent(self, event) -> None:  # noqa: N802
        self.update()

    def leaveEvent(self, event) -> None:  # noqa: N802
        self.update()


class StatusRow(QWidget):
    """一行运行状态，像终端里的输出：前面一个符号，后面写现在怎么样。符号不一样，不是只靠颜色分。"""

    MARKS = {"warn": ("●", "ink-3"), "error": ("!", "diff-del"), "off": ("-", "fig-cap-ink")}  # ok 画对勾

    def __init__(self, theme: Theme, title: str) -> None:
        super().__init__()
        self.theme = theme
        self.state = "off"
        self.name = title
        self.setFixedHeight(22)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(RAIL_PAD + 16, 0, RAIL_PAD - 8, 0)
        lay.setSpacing(0)
        self.text = ElidedLabel(title)
        self.text.setProperty("role", "faint")
        lay.addWidget(self.text, 1)

    def set_status(self, text: str, state: str, detail: str = "") -> None:
        self.state = state
        self.text.setText(text)
        self.setToolTip(f"{self.name}：{detail or text}")
        self.update()

    def paintEvent(self, event) -> None:  # noqa: N802
        t = self.theme
        p = QPainter(self)
        if self.state == "ok":
            paint_pixels(p, RAIL_PAD + 1, self.height() // 2 - 2, 1, CHECK, {"#": t.color("ink-2")})
        else:
            mark, color = self.MARKS[self.state]
            p.setFont(t.font("chrome"))
            p.setPen(t.color(color))
            p.drawText(QRectF(RAIL_PAD, 0, 14, self.height()), Qt.AlignVCenter | Qt.AlignLeft, mark)
        p.end()
