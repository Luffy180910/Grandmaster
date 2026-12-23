"""找到对局、正在倒数自动接受时的小窗。

和别的悬浮面板有两处不同：能点「取消」，所以鼠标点击不会穿过去；切到别的程序时也显示，不然来不及取消。
"""

from __future__ import annotations

from PySide6.QtCore import QPoint, QPointF, QRect, QRectF, QSize, Qt, Signal
from PySide6.QtGui import QFont, QGuiApplication, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QHBoxLayout, QPushButton, QVBoxLayout

from hexaram.geometry import Rect
from hexaram.services.auto_accept import COUNTDOWN_S, AcceptState
from hexaram.ui.ingame.passthrough import FloatingWindow
from hexaram.ui.theme import Theme, hex_path
from hexaram.ui.theme.shapes import hex_points
from hexaram.ui.theme.stylesheet import stylesheet
from hexaram.ui.widgets.basic import label

HEX_R = 21
TOP = 20  # 离窗口顶端多远


def prompt_position(area: QRect, screen: QRect, size: QSize) -> QPoint:
    """area 上方正中。客户端有一部分在屏幕外时往里挪，小窗总要看得见，不然没法取消。"""
    x = area.x() + (area.width() - size.width()) // 2
    y = area.y() + TOP
    return QPoint(max(screen.left(), min(x, screen.right() - size.width())),
                  max(screen.top(), min(y, screen.bottom() - size.height())))


def ring_path(center: QPointF, radius: float, share: float) -> QPainterPath:
    """六边形的边，从顶上顺时针只画前面 share 这么多。"""
    points = hex_points(center, radius)
    path = QPainterPath(points[0])
    left = share * 6
    for a, b in zip(points, points[1:] + points[:1]):
        if left <= 0:
            break
        path.lineTo(a + (b - a) * min(1.0, left))
        left -= 1
    return path


class AcceptPrompt(FloatingWindow):
    cancelled = Signal()

    def __init__(self, theme: Theme) -> None:
        super().__init__()
        self.theme = theme  # 由 HudManager 传入，始终是深色
        self.state = AcceptState()
        self.setFixedSize(372, 70)
        self.title = label()
        self.sub = label("", "muted")
        words = QVBoxLayout()
        words.setSpacing(3)
        words.addStretch(1)
        words.addWidget(self.title)
        words.addWidget(self.sub)
        words.addStretch(1)
        self.btn_cancel = QPushButton("取消")
        self.btn_cancel.setCursor(Qt.PointingHandCursor)
        self.btn_cancel.clicked.connect(lambda: self.cancelled.emit())
        lay = QHBoxLayout(self)
        lay.setContentsMargins(16 + HEX_R * 2 + 12, 0, 16, 0)  # 左边留给画的六边形
        lay.setSpacing(14)
        lay.addLayout(words, 1)
        lay.addWidget(self.btn_cancel, 0, Qt.AlignVCenter)
        self.restyle()

    def restyle(self) -> None:
        """强调色变了。字体写在样式里，不然重新应用样式表时会被还原。"""
        t = self.theme
        self.setStyleSheet(stylesheet(t))
        self.title.setStyleSheet(f'font-family: "{t.fonts.kai}"; font-size: 18px; color: {t.color("chalk").name()};')
        self.update()

    def show_state(self, state: AcceptState, client: Rect | None) -> None:
        """client：客户端窗口的位置（物理像素）；最小化了就是 None，小窗改为放在屏幕上方。"""
        self.state = state
        self.title.setText("没能自动接受" if state.failed else "找到对局，即将自动接受")
        self.sub.setText("请在客户端里自己点一下" if state.failed else "取消后可以自己在客户端里点")
        self.btn_cancel.setHidden(state.failed)
        self._place(client)
        self.show()
        self.update()

    def _place(self, client: Rect | None) -> None:
        screen = QGuiApplication.primaryScreen()
        area = screen.availableGeometry()
        if client is not None:
            dpr = self.dpr()
            rect = QRect(*(int(v / dpr) for v in (client.left, client.top, client.width, client.height)))
            on = QGuiApplication.screenAt(rect.center())
            if on is not None:
                screen, area = on, rect
        self.move(prompt_position(area, screen.availableGeometry(), self.size()))

    def paintEvent(self, event) -> None:  # noqa: N802
        t = self.theme
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        card = QPainterPath()
        card.addRoundedRect(QRectF(self.rect()).adjusted(1, 1, -1, -1), 12, 12)
        p.fillPath(card, t.soft("deck", 246))
        p.setPen(QPen(t.color("line"), 1))
        p.drawPath(card)

        center = QPointF(16 + HEX_R, self.height() / 2)
        p.setPen(QPen(t.color("line"), 3))
        p.drawPath(hex_path(center, HEX_R))
        if not self.state.failed:  # 剩下的时间画在六边形的边上
            p.setPen(QPen(t.color("accent"), 3, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
            p.drawPath(ring_path(center, HEX_R, self.state.left / COUNTDOWN_S))
        p.setPen(t.color("chalk"))
        p.setFont(t.font("num", 20, QFont.DemiBold))
        p.drawText(QRectF(center.x() - HEX_R, center.y() - HEX_R, HEX_R * 2, HEX_R * 2), Qt.AlignCenter,
                   "!" if self.state.failed else str(self.state.left))
        p.end()
