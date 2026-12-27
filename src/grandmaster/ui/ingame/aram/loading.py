"""加载界面两边的战绩：左边是队友，右边是对面。游戏一开始就消失。

加载界面中间是十张英雄卡，面板只放在两边空着的地方，放不下就不显示，不压在卡上。
"""

from __future__ import annotations

from PySide6.QtCore import QPoint, QRect, QSize

from grandmaster.geometry import Rect
from grandmaster.ui.icons import IconCache
from grandmaster.ui.ingame.panel import GAP, HudPanel
from grandmaster.ui.ingame.passthrough import locate
from grandmaster.ui.theme import Theme
from grandmaster.ui.widgets.aram.players import PlayerLine, PlayerList

CARDS = 1.2  # 每排五张卡加起来大约是窗口高度的这么多倍
NARROWEST, WIDEST = 200, 300


def side_width(window: QRect) -> int:
    """两边各能放多宽的面板；放不下时是 0。"""
    free = int((window.width() - CARDS * window.height()) / 2) - GAP
    return min(WIDEST, free) if free >= NARROWEST else 0


def side_rect(window: QRect, size: QSize, right: bool) -> QRect:
    """贴着窗口的左边或右边，上下居中。"""
    x = window.left() + (window.width() - size.width() - GAP // 2 if right else GAP // 2)
    return QRect(QPoint(x, window.top() + max(0, (window.height() - size.height()) // 2)), size)


class LoadingPanel(HudPanel):
    def __init__(self, theme: Theme, icons: IconCache | None, right: bool) -> None:
        super().__init__(theme)
        self.right = right
        self.title.setText("对面" if right else "队友")
        self.players = PlayerList(theme, icons, roomy=True)
        self.lay.addWidget(self.players)

    def set_lines(self, lines: list[PlayerLine]) -> None:
        self.players.set_lines(lines)

    def place(self, game: Rect) -> bool:
        """放到游戏窗口的一边。放不下、没有人可显示时返回 False。"""
        window = locate(game)[0]
        width = side_width(window)
        if not width or not self.players.lines:
            return False
        self.WIDTH = width
        self.setFixedWidth(width)
        self.setGeometry(side_rect(window, self.fitted(), self.right))
        return True
