"""文字、分隔线、按钮、结论、标签页、开关等通用控件。

按钮、标签页、链接都只在按 Tab 键走到时才显示焦点：鼠标点过以后不会一直留着一个框。
"""

from __future__ import annotations

from typing import Callable

from PySide6.QtCore import QRectF, QSize, Qt, Signal
from PySide6.QtGui import QFontMetrics, QPainter, QPalette
from PySide6.QtWidgets import (
    QAbstractButton,
    QButtonGroup,
    QCheckBox,
    QComboBox,
    QHBoxLayout,
    QLabel,
    QLayout,
    QLineEdit,
    QPushButton,
    QStyledItemDelegate,
    QVBoxLayout,
    QWidget,
)

from grandmaster.ui.theme import Theme
from grandmaster.ui.theme.shapes import fill, frame, paint_focus
from grandmaster.ui.widgets.prose import Prose

LEAD_WIDTH = 720  # 结论和下面的补充最宽多少，再宽就不好读了
TEXT_WIDTH = 660  # 说明、页尾这些长一点的文字最宽多少
COLUMN_GAP = 44  # 左右两栏之间留多少


def label(text: str = "", role: str | None = None, wrap: bool = False) -> QLabel:
    """role 决定字体和颜色，见 ``theme/stylesheet.py`` 的 LABELS。"""
    lb = Prose(text) if wrap else QLabel(text)
    lb.setIndent(0)  # 样式表里的 QLabel 默认会缩进几个像素，和下面的内容对不齐
    if role:
        lb.setProperty("role", role)
    lb.setWordWrap(wrap)
    return lb


def restyle(w: QWidget, name: str, value: str) -> None:
    """改一个样式表里用到的属性，马上生效。"""
    if w.property(name) != value:
        w.setProperty(name, value)
        w.style().unpolish(w)
        w.style().polish(w)


class Rule(QWidget):
    """一条分隔线。"""

    def __init__(self) -> None:
        super().__init__()
        self.setFixedHeight(1)

    def paintEvent(self, event) -> None:  # noqa: N802
        p = QPainter(self)
        fill(p, 0, 0, self.width(), 1, self.palette().color(QPalette.Midlight))  # 见 Theme.qpalette
        p.end()


def rule() -> Rule:
    return Rule()


def button(text: str, on_click: Callable[[], object] | None = None, kind: str = "") -> QPushButton:
    """kind：空的是描边按钮，primary 是实心的（一个区域只放一个），link 是没有边的文字。"""
    b = QPushButton(text)
    _dress(b, kind)
    if on_click is not None:
        b.clicked.connect(lambda: on_click())
    return b


def _dress(b: QPushButton, kind: str) -> None:
    if kind:
        b.setProperty("kind", kind)
    b.setCursor(Qt.PointingHandCursor)
    b.setFocusPolicy(Qt.TabFocus)


def link_button(text: str = "", on_click: Callable[[], object] | None = None) -> QPushButton:
    """没有边框的文字按钮。"""
    return button(text, on_click, "link")


class SureButton(QPushButton):
    """做了就找不回来的事：点一下先问，再点一下才做。没有边框的文字按钮。"""

    def __init__(self, text: str, question: str, act: Callable[[], object]) -> None:
        super().__init__(text)
        _dress(self, "link")
        self._text, self._question, self._act = text, question, act
        self.clicked.connect(lambda: self._act() if self.text() == self._question else self.setText(self._question))

    def reset(self) -> None:
        """要清的东西变了，重新问。"""
        self.setText(self._text)


def combo_box() -> QComboBox:
    box = QComboBox()
    box.setItemDelegate(QStyledItemDelegate(box))  # 换掉 Fusion 自己画的那种，样式表才管得到下拉列表的每一行
    box.view().parentWidget().setStyleSheet("* {}")  # 下拉的外框自己也带一份样式表，Qt 才让整个程序的样式表管它
    return box


def search_box(placeholder: str) -> QLineEdit:
    """页面右上角的搜索框，每页一样宽。"""
    ed = QLineEdit()
    ed.setPlaceholderText(placeholder)
    ed.setClearButtonEnabled(True)
    ed.setFixedWidth(220)
    return ed


def paint_text(p: QPainter, theme: Theme, box: QRectF, text: str, style: str, color: str, px: int | None = None,
               weight: int | None = None, right: bool = False) -> None:
    """自绘控件里的一行字，放不下就省略。style 和 color 是设计系统里的名字。"""
    font = theme.font(style, px, weight)
    p.setFont(font)
    p.setPen(theme.color(color))
    p.drawText(box, (Qt.AlignRight if right else Qt.AlignLeft) | Qt.AlignVCenter,
               QFontMetrics(font).elidedText(text, Qt.ElideRight, int(box.width())))


def clear_layout(box: QLayout, keep: int = 0) -> None:
    """清掉布局里第 keep 个之后的控件。"""
    while box.count() > keep:
        item = box.takeAt(keep)
        w = item.widget()
        if w is not None:
            w.hide()
            w.setParent(None)
            w.deleteLater()


class ElidedLabel(QLabel):
    """放不下时末尾显示省略号；text() 仍然是全文，悬停可以看完整内容。"""

    def paintEvent(self, event) -> None:  # noqa: N802
        p = QPainter(self)
        p.setFont(self.font())
        p.setPen(self.palette().color(self.foregroundRole()))
        p.drawText(self.rect(), Qt.AlignVCenter | Qt.AlignLeft,
                   QFontMetrics(self.font()).elidedText(self.text(), Qt.ElideRight, self.width()))
        p.end()

    def minimumSizeHint(self) -> QSize:  # noqa: N802
        return QSize(20, super().minimumSizeHint().height())


class Verdict(QWidget):
    """每页最上面的一句话结论，下面一行补充说明。"""

    def __init__(self, theme: Theme, placeholder: str) -> None:
        super().__init__()
        self.theme = theme
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(6)
        self.main = label(placeholder, "quiet-title", wrap=True)
        self.sub = label("", "lead", wrap=True)
        self.sub.break_after = "。"
        for w in (self.main, self.sub):
            w.setMaximumWidth(LEAD_WIDTH)
            lay.addWidget(w)
        self.sub.hide()

    def _show(self, role: str, main: str, sub: str) -> None:
        self.main.setText(main)
        self.sub.setText(sub)
        self.sub.setVisible(bool(sub))
        restyle(self.main, "role", role)

    def set_placeholder(self, text: str, sub: str = "") -> None:
        """还没有结论时：写现在是什么情况，下面一行写可以怎么做。"""
        self._show("quiet-title", text, sub)

    def set_text(self, main: str, sub: str = "") -> None:
        self._show("title", main, sub)

    def text(self) -> str:
        return self.main.text()


class Figures(QWidget):
    """一排数字，上面是数，下面写是什么。一格一格用细线隔开。"""

    CELL, H = 68, 62

    def __init__(self, theme: Theme, figures: list[tuple[str, str]]) -> None:
        super().__init__()
        self.theme, self.figures = theme, figures
        self.setFixedSize(len(figures) * self.CELL + 1, self.H)

    def paintEvent(self, event) -> None:  # noqa: N802
        t = self.theme
        p = QPainter(self)
        for i, (value, caption) in enumerate(self.figures):
            x = i * self.CELL
            fill(p, x, 0, 1, self.H, t.color("line-soft"))
            p.setFont(t.font("stat", 20 if i == 0 else 16))
            p.setPen(t.color("ink" if i == 0 else "ink-2"))
            p.drawText(QRectF(x + 12, 6, self.CELL - 12, 28), Qt.AlignLeft | Qt.AlignVCenter, value)
            p.setFont(t.font("fig-meta"))
            p.setPen(t.color("fig-cap-ink"))
            p.drawText(QRectF(x + 12, 36, self.CELL - 12, 20), Qt.AlignLeft | Qt.AlignVCenter, caption)
        p.end()


class Segmented(QWidget):
    """一排文字标签，选一个。选中的只是墨色更深，没有底色和下划线。"""

    changed = Signal(str)
    GAP = 22

    def __init__(self, options: list[tuple[str, str]], current: str, large: bool = False) -> None:
        """large：切换整个界面用的，字大一号。"""
        super().__init__()
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(self.GAP)
        self.group = QButtonGroup(self)
        self.group.setExclusive(True)
        self.buttons: dict[str, QPushButton] = {}
        for key, text in options:
            b = button(text, lambda k=key: self._pick(k), "tab")
            b.setProperty("large", "true" if large else "false")
            b.setCheckable(True)
            b.setChecked(key == current)
            self.group.addButton(b)
            self.buttons[key] = b
            lay.addWidget(b)
        self.current = current

    def _pick(self, key: str) -> None:
        self.current = key
        self.changed.emit(key)

    def set_current(self, key: str) -> None:
        """key 是空的时候一个都不选中，比如搜索时几类一起列。"""
        self.current = key
        if key in self.buttons:
            self.buttons[key].setChecked(True)
        elif self.group.checkedButton() is not None:
            self.group.setExclusive(False)
            self.group.checkedButton().setChecked(False)
            self.group.setExclusive(True)


class Toggle(QCheckBox):
    """开关。行为和勾选框一样，只是画成方的滑动开关：关着是空框，开着填满墨色。"""

    TRACK_W, TRACK_H, KNOB, TEXT_X, H = 30, 16, 8, 42, 34

    def __init__(self, theme: Theme, text: str) -> None:
        super().__init__(text)
        self.theme = theme
        self.setCursor(Qt.PointingHandCursor)
        self.setFocusPolicy(Qt.TabFocus)
        self.setMinimumHeight(self.H)

    def _text_width(self) -> int:
        return QFontMetrics(self.theme.font("cell")).horizontalAdvance(self.text())

    def sizeHint(self) -> QSize:  # noqa: N802
        return QSize(self.TEXT_X + self._text_width() + 6, self.H)

    def hitButton(self, pos) -> bool:  # noqa: N802
        return self.rect().contains(pos)

    def paintEvent(self, event) -> None:  # noqa: N802
        t, on = self.theme, self.isChecked()
        p = QPainter(self)
        track = QRectF(0, (self.height() - self.TRACK_H) // 2, self.TRACK_W, self.TRACK_H)
        inset = (self.TRACK_H - self.KNOB) // 2
        if on:
            fill(p, track.x(), track.y(), track.width(), track.height(), t.color("invert"))
        else:
            frame(p, track, t.color("ink" if self.underMouse() else "ink-3"))
        knob_x = track.right() - inset - self.KNOB if on else track.x() + inset
        fill(p, knob_x, track.y() + inset, self.KNOB, self.KNOB, t.color("bg" if on else "ink-3"))
        if self.hasFocus():  # 框住文字：滑块紧贴左边，外面没有地方画
            paint_focus(p, t, QRectF(self.TEXT_X, 8, self._text_width(), self.height() - 16))
        p.setFont(t.font("cell"))
        p.setPen(t.color("ink"))
        p.drawText(QRectF(self.TEXT_X, 0, self.width() - self.TEXT_X, self.height()), Qt.AlignVCenter | Qt.AlignLeft, self.text())
        p.end()

    def enterEvent(self, event) -> None:  # noqa: N802
        self.update()

    def leaveEvent(self, event) -> None:  # noqa: N802
        self.update()


class SwatchButton(QAbstractButton):
    """一种强调色。选中的外面多一圈墨框。"""

    def __init__(self, theme: Theme, color: str, name: str) -> None:
        super().__init__()
        self.theme = theme
        self.color = color
        self.setCheckable(True)
        self.setToolTip(name)
        self.setAccessibleName(name)
        self.setCursor(Qt.PointingHandCursor)
        self.setFixedSize(30, 30)

    def sizeHint(self) -> QSize:  # noqa: N802
        return QSize(30, 30)

    def paintEvent(self, event) -> None:  # noqa: N802
        p = QPainter(self)
        box = QRectF(6, 6, 18, 18)
        p.fillRect(box, self.theme.swatch(self.color))
        if self.isChecked() or self.hasFocus():
            paint_focus(p, self.theme, box)
        p.end()
