"""文字、分隔线、结论、分段按钮、开关等通用控件。"""

from __future__ import annotations

from PySide6.QtCore import QPointF, QRectF, QSize, Qt, Signal
from PySide6.QtGui import QColor, QFont, QFontMetrics, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import (
    QAbstractButton,
    QButtonGroup,
    QCheckBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLayout,
    QLineEdit,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from hexaram.ui.theme import Theme, hex_path


def label(text: str = "", role: str | None = None, wrap: bool = False) -> QLabel:
    lb = QLabel(text)
    lb.setIndent(0)  # 样式表里的 QLabel 默认会缩进几个像素，和下面的内容对不齐
    if role:
        lb.setProperty("role", role)
    lb.setWordWrap(wrap)
    return lb


def rule() -> QFrame:
    f = QFrame()
    f.setObjectName("rule")
    return f


def search_box(placeholder: str) -> QLineEdit:
    """页面右上角的搜索框，每页一样宽。"""
    ed = QLineEdit()
    ed.setPlaceholderText(placeholder)
    ed.setClearButtonEnabled(True)
    ed.setFixedWidth(220)
    return ed


def link_button(text: str = "") -> QPushButton:
    """没有边框的文字按钮。"""
    b = QPushButton(text)
    b.setProperty("kind", "link")
    b.setCursor(Qt.PointingHandCursor)
    return b


def paint_text(p: QPainter, theme: Theme, box: QRectF, text: str, px: int, color: str, bold: bool = False,
               right: bool = False, role: str = "ui") -> None:
    """自绘控件里的一行字，放不下就省略。"""
    font = theme.font(role, px, QFont.DemiBold if bold else QFont.Normal)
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
    """每页最上面的一句话结论（文楷），下面一行补充说明。"""

    def __init__(self, theme: Theme, placeholder: str) -> None:
        super().__init__()
        self.theme = theme
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(6)
        self.quiet = True
        self.main = label(placeholder, wrap=True)
        self.sub = label("", "muted", wrap=True)
        self.sub.hide()
        lay.addWidget(self.main)
        lay.addWidget(self.sub)
        self.set_placeholder(placeholder)

    def set_placeholder(self, text: str, sub: str = "") -> None:
        """还没有结论时：写现在是什么情况，下面一行写可以怎么做。"""
        self.quiet = True
        self.main.setText(text)
        self.sub.setText(sub)
        self.sub.setVisible(bool(sub))
        self.recolor()

    def set_text(self, main: str, sub: str = "") -> None:
        self.quiet = False
        self.main.setText(main)
        self.sub.setText(sub)
        self.sub.setVisible(bool(sub))
        self.recolor()

    def recolor(self) -> None:
        """字体和颜色都写在控件自己的样式里：用 setFont 的话，换主题重新应用样式表时会被还原。"""
        t = self.theme
        self.main.setStyleSheet(
            f'font-family: "{t.fonts.kai}"; font-size: {20 if self.quiet else 27}px; '
            f'color: {t.color("fog" if self.quiet else "chalk").name()};')

    def text(self) -> str:
        return self.main.text()


class Figures(QWidget):
    """并排的几个数字：上面是数，下面写是什么。分成几组，组之间用竖线隔开；第一个数字最醒目。"""

    COL, GAP = 74, 22

    def __init__(self, theme: Theme, groups: list[list[tuple[str, str]]]) -> None:
        super().__init__()
        self.theme, self.groups = theme, [g for g in groups if g]
        self.setFixedSize(sum(len(g) for g in self.groups) * self.COL + self.GAP * max(0, len(self.groups) - 1), 52)

    def paintEvent(self, event) -> None:  # noqa: N802
        t = self.theme
        p = QPainter(self)
        x = 0.0
        for k, group in enumerate(self.groups):
            if k:
                p.setPen(QPen(t.color("line"), 1))
                p.drawLine(QPointF(x + self.GAP - 0.5, 8), QPointF(x + self.GAP - 0.5, 46))
                x += self.GAP
            for i, (value, caption) in enumerate(group):
                lead = k == 0 and i == 0
                p.setFont(t.font("num", 22 if lead else 16, QFont.DemiBold))
                p.setPen(t.color("chalk" if lead else "fog"))
                p.drawText(QRectF(x, 2, self.COL, 28), Qt.AlignRight | Qt.AlignVCenter, value)
                p.setFont(t.font("ui", 12))
                p.setPen(t.color("dim"))
                p.drawText(QRectF(x, 31, self.COL, 18), Qt.AlignRight | Qt.AlignVCenter, caption)
                x += self.COL
        p.end()


class Segmented(QWidget):
    changed = Signal(str)

    def __init__(self, options: list[tuple[str, str]], current: str, track: bool = False) -> None:
        """track：几个按钮平分整行，放在一条底槽里，用来切换整个界面。"""
        super().__init__()
        lay = QHBoxLayout(self)
        lay.setContentsMargins(*((3, 3, 3, 3) if track else (0, 0, 0, 0)))
        lay.setSpacing(2)
        if track:
            self.setObjectName("track")
            self.setAttribute(Qt.WA_StyledBackground, True)
        self.group = QButtonGroup(self)
        self.group.setExclusive(True)
        self.buttons: dict[str, QPushButton] = {}
        for key, text in options:
            b = QPushButton(text)
            b.setProperty("kind", "track" if track else "seg")
            b.setCheckable(True)
            b.setCursor(Qt.PointingHandCursor)
            b.setChecked(key == current)
            b.clicked.connect(lambda _=False, k=key: self._pick(k))
            self.group.addButton(b)
            self.buttons[key] = b
            lay.addWidget(b, 1 if track else 0)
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
    """开关。行为和勾选框一样，只是画成滑动开关。"""

    def __init__(self, theme: Theme, text: str) -> None:
        super().__init__(text)
        self.theme = theme
        self.setCursor(Qt.PointingHandCursor)
        self.setMinimumHeight(28)

    def sizeHint(self) -> QSize:  # noqa: N802
        fm = QFontMetrics(self.theme.font("ui", 13))
        return QSize(46 + fm.horizontalAdvance(self.text()) + 6, 28)

    def hitButton(self, pos) -> bool:  # noqa: N802
        return self.rect().contains(pos)

    def paintEvent(self, event) -> None:  # noqa: N802
        t = self.theme
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        on = self.isChecked()
        track = QRectF(1, self.height() / 2 - 9, 34, 18)
        path = QPainterPath()
        path.addRoundedRect(track, 9, 9)
        p.fillPath(path, t.color("accent") if on else t.color("line"))
        if self.hasFocus():
            p.setPen(QPen(t.color("accent"), 1.2))
            p.drawRoundedRect(track.adjusted(-1, -1, 1, 1), 10, 10)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor("#FFFFFF") if on or t.mode == "light" else t.color("fog"))
        p.drawEllipse(QPointF(track.right() - 9 if on else track.left() + 9, track.center().y()), 6.2, 6.2)
        p.setFont(t.font("ui", 13))
        p.setPen(t.color("chalk"))
        p.drawText(QRectF(46, 0, self.width() - 46, self.height()), Qt.AlignVCenter | Qt.AlignLeft, self.text())
        p.end()


class SwatchButton(QAbstractButton):
    def __init__(self, theme: Theme, color: str, name: str) -> None:
        super().__init__()
        self.theme = theme
        self.color = color
        self.setCheckable(True)
        self.setToolTip(name)
        self.setCursor(Qt.PointingHandCursor)
        self.setFixedSize(30, 30)

    def sizeHint(self) -> QSize:  # noqa: N802
        return QSize(30, 30)

    def paintEvent(self, event) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        c = QPointF(15, 15)
        p.fillPath(hex_path(c, 10), QColor(self.theme.accent_for(self.color)))
        if self.isChecked() or self.hasFocus():
            p.setPen(QPen(self.theme.color("chalk"), 1.6))
            p.drawPath(hex_path(c, 14))
        p.end()
