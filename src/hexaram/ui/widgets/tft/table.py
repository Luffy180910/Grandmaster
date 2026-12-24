"""分档的列表共用的部分：右边几列放在哪、列名、每一组左边的标签。阵容、装备、海克斯都用。"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Sequence

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QFont, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QHBoxLayout, QSizePolicy, QWidget

from hexaram.ui.theme import Theme, paint_tier_badge

PAD = 12  # 行里的内容往里缩一点，鼠标移上去时的底色才不会贴着字
CHEVRON = 26  # 行的最右边有展开箭头时，给它留的地方
NARROW = 760  # 行比这还窄时省掉不要紧的列


def paint_chevron(p: QPainter, c: QPointF, opened: bool, color: QColor) -> None:
    """行最右边的箭头：朝下是能点开，朝上是能收起来。"""
    dy = -2.5 if opened else 2.5
    path = QPainterPath(QPointF(c.x() - 5, c.y() - dy))
    path.lineTo(c.x(), c.y() + dy)
    path.lineTo(c.x() + 5, c.y() - dy)
    p.setBrush(Qt.NoBrush)
    p.setPen(QPen(color, 1.8, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
    p.drawPath(path)


@dataclass(frozen=True)
class Column:
    """右边的一列。"""

    caption: str
    width: int  # 0：占满剩下的地方
    kind: str = "num"  # lead 主要的数字；num 次要的数字；text 靠左对齐的内容
    optional: bool = False  # 窗口窄时先省掉


@dataclass(frozen=True)
class Columns:
    """一张列表右边的几列，靠右对齐。列名只在最上面写一次，每一行都按同样的位置写。"""

    cols: tuple[Column, ...]
    start: int = 0  # 占满剩余地方的那一列从哪里开始
    tail: int = PAD  # 最右边留多少

    def place(self, width: float) -> list[tuple[int, QRectF]]:
        """返回 (第几列, 位置)，只有横向有意义。"""
        shown = [i for i, c in enumerate(self.cols) if width >= NARROW or not c.optional]
        fixed = sum(self.cols[i].width for i in shown)
        rest = max(0.0, width - self.tail - self.start - fixed)
        widths = {i: float(self.cols[i].width or rest) for i in shown}
        x = width - self.tail - sum(widths.values())
        out = []
        for i in shown:
            out.append((i, QRectF(x, 0, widths[i], 0)))
            x += widths[i]
        return out


class ColumnNames(QWidget):
    """列表上方的列名，和下面每一行对齐。左边叠放切换按钮或标题，省得多占一行。"""

    def __init__(self, theme: Theme, columns: Columns, left: QWidget, indent: int = 0) -> None:
        """indent：下面的行比列名靠右多少（左边有一栏标签时）。"""
        super().__init__()
        self.theme, self.columns, self.indent, self.named = theme, columns, indent, True
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.addWidget(left, 0, Qt.AlignLeft | Qt.AlignBottom)
        lay.addStretch(1)
        self.setMinimumHeight(30)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)

    def show_names(self, on: bool) -> None:
        """列表是空的时候只留左边的按钮。"""
        self.named = on
        self.update()

    def paintEvent(self, event) -> None:  # noqa: N802
        if not self.named:
            return
        t = self.theme
        p = QPainter(self)
        p.setFont(t.font("ui", 12))
        p.setPen(t.color("dim"))
        for i, r in self.columns.place(self.width() - self.indent):
            c = self.columns.cols[i]
            align = Qt.AlignLeft if c.kind == "text" else Qt.AlignRight
            p.drawText(QRectF(self.indent + r.x(), self.height() - 25, r.width(), 20), align | Qt.AlignVCenter, c.caption)
        p.end()


class GroupLabel(QWidget):
    """一组左边的标签：上面是档位的六边形或者组名，下面几行小字是范围和数量。"""

    W = 84

    def __init__(self, theme: Theme, lines: Sequence[str], tier: str = "", title: str = "", color: str = "chalk") -> None:
        """tier 和 title 给一个。color：组名的颜色，主题颜色名或 "rarity:gold" 这样的稀有度。"""
        super().__init__()
        self.theme, self.lines, self.tier, self.title, self.color = theme, tuple(lines), tier, title, color
        self.top = 52 if tier else 30
        self.setFixedSize(self.W, self.top + 2 + 18 * len(self.lines))
        self.setAccessibleName(f"{tier + ' 档' if tier else title}，" + "，".join(self.lines))

    def paintEvent(self, event) -> None:  # noqa: N802
        t = self.theme
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        if self.tier:
            paint_tier_badge(p, t, QPointF(20, 28), 19, self.tier)
        else:
            kind, _, name = self.color.partition(":")
            p.setFont(t.font("ui", 14, QFont.DemiBold))
            p.setPen(t.rarity_color(name) if kind == "rarity" else t.color(self.color))
            p.drawText(QRectF(0, 6, self.W, 22), Qt.AlignLeft | Qt.AlignVCenter, self.title)
        p.setFont(t.font("ui", 12))
        p.setPen(t.color("dim"))
        for i, text in enumerate(self.lines):
            p.drawText(QRectF(0, self.top + 18 * i, self.W, 18), Qt.AlignLeft | Qt.AlignVCenter, text)
        p.end()
