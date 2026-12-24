"""悬浮面板的底子：深色圆角、标题、左上角的小六边形，以及放在窗口的哪里。"""

from __future__ import annotations

from PySide6.QtCore import QPoint, QPointF, QRect, QRectF, QSize
from PySide6.QtGui import QPainter, QPainterPath
from PySide6.QtWidgets import QHBoxLayout, QLabel, QVBoxLayout

from hexaram.ui.ingame.passthrough import PassthroughWindow
from hexaram.ui.theme import Theme, hex_path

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

    def __init__(self, theme: Theme) -> None:
        super().__init__()
        self.theme = theme  # 由 HudManager 传入，始终是深色
        self.setFixedWidth(self.WIDTH)
        self.lay = QVBoxLayout(self)
        self.lay.setContentsMargins(16, 12, 16, 12)
        self.lay.setSpacing(6)

        head = QHBoxLayout()
        head.setSpacing(8)
        self.title = self._label(16, "chalk", kai=True, wrap=False)
        head.addSpacing(16)  # 留给左上角的小六边形
        head.addWidget(self.title, 1)
        self.lay.addLayout(head)

    def _label(self, px: int = 12, color: str = "fog", kai: bool = False, wrap: bool = True) -> QLabel:
        lb = QLabel()
        lb.setFont(self.theme.font("kai" if kai else "ui", px))
        lb.setWordWrap(wrap)
        lb.setStyleSheet(f"color: {getattr(self.theme.palette, color)};")
        return lb

    def fitted(self) -> QSize:
        """内容要占多大。会换行的文字占几行跟着宽度变，所以按现在的宽度重新排一遍。"""
        self.lay.activate()
        return QSize(self.WIDTH, max(self.lay.totalHeightForWidth(self.WIDTH), self.lay.totalMinimumSize().height()))

    def paintEvent(self, event) -> None:  # noqa: N802
        t = self.theme
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        r = QRectF(self.rect()).adjusted(1, 1, -1, -1)
        path = QPainterPath()
        path.addRoundedRect(r, 12, 12)
        p.fillPath(path, t.soft("deck", 240))
        p.fillPath(hex_path(QPointF(22, 12 + self.title.height() / 2), 5), t.color("accent"))
        p.end()
