"""分档的列表共用的部分：右边几列放在哪、列名、每一组左边的标签。阵容、装备、海克斯都用。"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Sequence

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QPainter
from PySide6.QtWidgets import QHBoxLayout, QWidget

from grandmaster.ui.theme import Theme
from grandmaster.ui.theme.shapes import paint_tier

CHEVRON = 30  # 行的最右边有展开箭头时，给它留的地方
NARROW = 760  # 行比这还窄时省掉不要紧的列。列特别多的表自己另外定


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
    tail: int = 0  # 最右边留多少
    narrow: int = NARROW

    def place(self, width: float) -> list[tuple[int, QRectF]]:
        """返回 (第几列, 位置)，只有横向有意义。"""
        shown = [i for i, c in enumerate(self.cols) if width >= self.narrow or not c.optional]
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
    """列表上方的列名，和下面每一行对齐。左边叠放标签页或标题，省得多占一行。"""

    LINE, GAP = 28, 6  # 字这一行多高，离下面的线多远

    def __init__(self, theme: Theme, columns: Columns, left: QWidget, indent: int = 0) -> None:
        """indent：下面的行比列名靠右多少（左边有一栏标签时）。"""
        super().__init__()
        self.theme, self.columns, self.indent, self.named = theme, columns, indent, True
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, self.GAP)
        lay.addWidget(left, 0, Qt.AlignLeft | Qt.AlignVCenter)
        lay.addStretch(1)
        self.setFixedHeight(self.LINE + self.GAP)

    def show_names(self, on: bool) -> None:
        """列表是空的时候只留左边的标签页。"""
        self.named = on
        self.update()

    def paintEvent(self, event) -> None:  # noqa: N802
        if not self.named:
            return
        t = self.theme
        p = QPainter(self)
        p.setFont(t.font("fig-meta"))
        p.setPen(t.color("fig-cap-ink"))
        for i, r in self.columns.place(self.width() - self.indent):
            c = self.columns.cols[i]
            align = Qt.AlignLeft if c.kind == "text" else Qt.AlignRight
            p.drawText(QRectF(self.indent + r.x(), 1, r.width(), self.LINE), align | Qt.AlignVCenter, c.caption)
        p.end()


class GroupLabel(QWidget):
    """一组左边的标签：上面是档位或者组名，下面几行小字是范围和数量。"""

    W, TOP = 96, 16

    def __init__(self, theme: Theme, lines: Sequence[str], tier: str = "", title: str = "") -> None:
        """tier 和 title 给一个。"""
        super().__init__()
        self.theme, self.lines, self.tier, self.title = theme, tuple(lines), tier, title
        self.lines_y = self.TOP + (38 if tier else 24)
        self.setFixedSize(self.W, self.lines_y + 18 * len(self.lines) + 8)
        self.setAccessibleName(f"{tier + ' 档' if tier else title}，" + "，".join(self.lines))

    def paintEvent(self, event) -> None:  # noqa: N802
        t = self.theme
        p = QPainter(self)
        if self.tier:
            paint_tier(p, t, QRectF(0, self.TOP, 30, 30), self.tier)
        else:
            p.setFont(t.font("row-title"))
            p.setPen(t.color("ink"))
            p.drawText(QRectF(0, self.TOP, self.W, 20), Qt.AlignLeft | Qt.AlignVCenter, self.title)
        p.setFont(t.font("fig-meta"))
        p.setPen(t.color("fig-cap-ink"))
        for i, text in enumerate(self.lines):
            p.drawText(QRectF(0, self.lines_y + 18 * i, self.W, 18), Qt.AlignLeft | Qt.AlignVCenter, text)
        p.end()
