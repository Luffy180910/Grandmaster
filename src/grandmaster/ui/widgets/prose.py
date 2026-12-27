"""会换行的文字。Qt 的样式表没有行高，中文一多就挤，所以自己排，行距按设计稿放宽。"""

from __future__ import annotations

import re
from math import ceil

from PySide6.QtCore import QPointF, QSize, Qt
from PySide6.QtGui import QFont, QFontMetrics, QPainter, QTextCharFormat, QTextLayout, QTextOption
from PySide6.QtWidgets import QLabel

LOOSE, TIGHT = 1.55, 1.25  # 行高是字号的几倍：正文、大标题
TIGHT_FROM = 20  # 这么大的字算标题
TIP_WIDTH = 400  # 悬停提示一行最宽多少


def line_height(font: QFont) -> int:
    """写中文时一行真的有多高。自带的两种字体里没有中文，QFontMetrics 只看得到它们自己的高度。"""
    layout = QTextLayout("国", font)
    layout.beginLayout()
    line = layout.createLine()
    layout.endLayout()
    return ceil(line.height())


def _split(text: str) -> tuple[str, list[tuple[int, int]]]:
    """认两种标记：``<br>`` 换行，``<b>`` 加粗。返回纯文字和加粗的（开始，长度）。"""
    plain, bold = "", []
    for i, part in enumerate(re.split(r"</?b>", re.sub(r"<br\s*/?>", "\n", text))):
        if i % 2 and part:
            bold.append((len(plain), len(part)))
        plain += part
    return plain, bold


def _break_after(marks: str, text: str, fm: QFontMetrics, width: int) -> list[str]:
    """一行放不下时只在这些符号后面断开，免得第二行只剩半句、名字断成两半。有一段自己就比一行长的话，照常换行。"""
    lines = [""]
    for part in re.findall(f"[^{marks}]*[{marks}] ?|[^{marks}]+$", text):
        if fm.horizontalAdvance(part.rstrip()) > width:
            return [text]
        if lines[-1] and fm.horizontalAdvance((lines[-1] + part).rstrip()) > width:
            lines.append("")
        lines[-1] += part
    return lines


def fold(text: str, font: QFont, width: int = TIP_WIDTH) -> str:
    """悬停提示里可能有长句子的，先折好再给 Qt：它不会自己换行，一长就横跨整个屏幕。"""
    option, lines = QTextOption(), []
    option.setWrapMode(QTextOption.WrapAtWordBoundaryOrAnywhere)
    for paragraph in text.split("\n"):
        layout = QTextLayout(paragraph, font)
        layout.setTextOption(option)
        layout.beginLayout()
        while (line := layout.createLine()).isValid():
            line.setLineWidth(width)
            lines.append(paragraph[line.textStart():line.textStart() + line.textLength()])
        layout.endLayout()
    return "\n".join(lines)


class Prose(QLabel):
    """用法和 QLabel 一样，只是行距更宽。能选中复制的还是交给 QLabel 自己画。"""

    break_after = ""  # 短文字用：放不下时只在这些符号后面换行，比如两三句话的「。」、一串名字的「、」

    def __init__(self, text: str = "") -> None:
        super().__init__(text)
        self._key: tuple | None = None
        self._layouts: list[QTextLayout] = []
        self._height = 0

    def _native(self) -> bool:
        return not self.wordWrap() or bool(self.textInteractionFlags() & Qt.TextSelectableByMouse)

    def _arrange(self, width: int) -> int:
        """按这个宽度排好，返回一共多高。宽度和文字没变时不重排。"""
        font = self.font()
        key = (self.text(), width, font.key())
        if key == self._key:
            return self._height
        px = font.pixelSize()
        line_h = round(px * (TIGHT if px >= TIGHT_FROM else LOOSE))
        option = QTextOption(Qt.AlignLeft)
        option.setWrapMode(QTextOption.WrapAtWordBoundaryOrAnywhere)
        strong = QTextCharFormat()
        strong.setFontWeight(QFont.Weight.DemiBold)
        plain, bold = _split(self.text())
        self._layouts, y, at = [], 0, 0
        fm = QFontMetrics(font)
        pieces = []  # (这一段, 后面有没有一个换行符)
        for paragraph in plain.split("\n"):
            parts = _break_after(self.break_after, paragraph, fm, width) if self.break_after else [paragraph]
            pieces += [(part, part is parts[-1]) for part in parts]
        for line_text, ends in pieces:
            layout = QTextLayout(line_text, font)
            layout.setTextOption(option)
            ranges = []
            for start, length in bold:
                r = QTextLayout.FormatRange()
                r.start, r.length, r.format = start - at, length, strong
                if 0 <= r.start < len(line_text):
                    ranges.append(r)
            layout.setFormats(ranges)
            layout.beginLayout()
            while (line := layout.createLine()).isValid():
                line.setLineWidth(max(1, width))
                line.setPosition(QPointF(0, y + (line_h - line.height()) / 2))
                y += line_h
            layout.endLayout()
            self._layouts.append(layout)
            at += len(line_text) + ends
        self._key, self._height = key, y
        return y

    # ------------------------------------------------------------------ 尺寸
    def heightForWidth(self, width: int) -> int:  # noqa: N802
        width = min(width, self.maximumWidth())  # 布局问的是整栏的宽度，不管这里最宽只能到多少
        if self._native():
            return super().heightForWidth(width)
        m = self.contentsMargins()
        return self._arrange(width - m.left() - m.right()) + m.top() + m.bottom()

    def sizeHint(self) -> QSize:  # noqa: N802
        hint = super().sizeHint()
        return hint if self._native() else QSize(hint.width(), self.heightForWidth(hint.width()))

    def minimumSizeHint(self) -> QSize:  # noqa: N802
        hint = super().minimumSizeHint()
        return hint if self._native() else QSize(hint.width(), self.heightForWidth(10_000))

    # ------------------------------------------------------------------ 绘制
    def paintEvent(self, event) -> None:  # noqa: N802
        if self._native():
            super().paintEvent(event)
            return
        box = self.contentsRect()
        height = self._arrange(box.width())
        spare = max(0, box.height() - height) // 2 if self.alignment() & Qt.AlignVCenter else 0
        p = QPainter(self)
        p.setPen(self.palette().color(self.foregroundRole()))
        for layout in self._layouts:
            layout.draw(p, QPointF(box.x(), box.y() + spare))
        p.end()
