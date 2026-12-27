"""悬浮面板的底子：深色的方块、外面一条细边、最上面一行小标题，以及放在窗口的哪里。"""

from __future__ import annotations

from PySide6.QtCore import QPoint, QRect, QRectF, QSize
from PySide6.QtGui import QPainter
from PySide6.QtWidgets import QLabel, QVBoxLayout

from grandmaster.ui.ingame.passthrough import PassthroughWindow
from grandmaster.ui.theme import Theme
from grandmaster.ui.theme.shapes import frame
from grandmaster.ui.widgets.basic import label

GAP = 8  # 面板和窗口隔开多少


def inside_rect(window: QRect, size: QSize, top_frac: float, margin: int) -> QRect:
    """贴在窗口里面的左侧，不超出窗口底部。"""
    y = min(window.top() + int(window.height() * top_frac), window.top() + window.height() - size.height() - margin)
    return QRect(QPoint(window.left() + margin, max(window.top(), y)), size)


def beside_rect(window: QRect, screen: QRect, size: QSize, side: str, top_frac: float, gap: int) -> QRect:
    """放在窗口外面的一侧。旁边放不下时往窗口里挪，刚好不超出屏幕，挡住的最少。"""
    x = window.left() + window.width() + gap if side == "right" else window.left() - gap - size.width()
    x = max(screen.left(), min(x, screen.left() + screen.width() - size.width()))
    y = window.top() + int(window.height() * top_frac)
    y = max(screen.top(), min(y, screen.top() + screen.height() - size.height()))
    return QRect(QPoint(x, y), size)


def clear_rect(window: QRect, screen: QRect, size: QSize, side: str, top_frac: float, gap: int) -> QRect:
    """放在窗口外面，先看想要的那一侧，放不下就换另一侧；两侧都放不下时才按 :func:`beside_rect` 往窗口里挪。"""
    other = "left" if side == "right" else "right"
    rects = [beside_rect(window, screen, size, s, top_frac, gap) for s in (side, other)]
    return next((r for r in rects if not r.intersects(window)), rects[0])


class HudPanel(PassthroughWindow):
    WIDTH = 320

    def __init__(self, theme: Theme, interactive: bool = False) -> None:
        super().__init__(interactive=interactive)
        self.theme = theme  # 由 HudManager 传入，始终是深色
        self._inks: list[tuple[QLabel, str, str]] = []  # 标签、字体样式、颜色名
        self.setFixedWidth(self.WIDTH)
        self.lay = QVBoxLayout(self)
        self.lay.setContentsMargins(16, 12, 16, 14)
        self.lay.setSpacing(6)
        self.title = self._label("chrome", "fig-cap-ink", wrap=False)
        self.lay.addWidget(self.title)

    def _label(self, style: str, color: str, wrap: bool = True) -> QLabel:
        """颜色和字体都写在控件自己的样式里：整个程序的样式表跟着浅色外观走，管不了这里。"""
        lb = label(wrap=wrap)
        self._inks.append((lb, style, color))
        self.recolor()
        return lb

    def recolor(self) -> None:
        for lb, style, color in self._inks:
            lb.setStyleSheet(f"{self.theme.font_css(style)} color: {self.theme.css(color)};")

    def fitted(self) -> QSize:
        """内容要占多大。会换行的文字占几行跟着宽度变，所以按现在的宽度重新排一遍。"""
        self.lay.activate()
        return QSize(self.WIDTH, max(self.lay.totalHeightForWidth(self.WIDTH), self.lay.totalMinimumSize().height()))

    def paintEvent(self, event) -> None:  # noqa: N802
        p = QPainter(self)
        box = QRectF(self.rect())
        p.fillRect(box, self.theme.color("bg", 242))
        frame(p, box, self.theme.color("line"))
        p.end()
