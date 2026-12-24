"""小方签：状态、分类和档位。"""

from __future__ import annotations

from PySide6.QtCore import QRectF, QSize, Qt
from PySide6.QtGui import QFontMetrics, QPainter
from PySide6.QtWidgets import QSizePolicy, QWidget

from grandmaster.ui.theme import Theme
from grandmaster.ui.theme.shapes import fill, frame, paint_tier


class Tag(QWidget):
    """实心的是状态（推荐），描边的是分类（黄金）。不能点，也不用颜色区分。"""

    PAD, H = 7, 22

    def __init__(self, theme: Theme, text: str = "", solid: bool = False) -> None:
        super().__init__()
        self.theme, self.text, self.solid = theme, text, solid
        self.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Fixed)

    def set_text(self, text: str) -> None:
        self.text = text
        self.updateGeometry()
        self.update()

    def sizeHint(self) -> QSize:  # noqa: N802
        return QSize(QFontMetrics(self.theme.font("fig-meta")).horizontalAdvance(self.text) + 2 * self.PAD, self.H)

    def paintEvent(self, event) -> None:  # noqa: N802
        t, box = self.theme, QRectF(self.rect())
        p = QPainter(self)
        if self.solid:
            fill(p, 0, 0, box.width(), box.height(), t.color("invert"))
        else:
            frame(p, box, t.color("line"))
        p.setFont(t.font("fig-meta"))
        p.setPen(t.color("bg" if self.solid else "fig-cap-ink"))
        p.drawText(box, Qt.AlignCenter, self.text)
        p.end()


class TierMark(QWidget):
    """单独放的一个档位。"""

    def __init__(self, theme: Theme, size: int, tier: str = "") -> None:
        super().__init__()
        self.theme, self.tier = theme, tier
        self.setFixedSize(size, size)

    def set_tier(self, tier: str) -> None:
        self.tier = tier
        self.setAccessibleName(f"{tier} 档")
        self.update()

    def paintEvent(self, event) -> None:  # noqa: N802
        if self.tier:
            p = QPainter(self)
            paint_tier(p, self.theme, QRectF(self.rect()), self.tier)
            p.end()
