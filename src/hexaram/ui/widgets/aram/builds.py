"""出装：六件一排、三件套路线、候选装备。"""

from __future__ import annotations

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QFontMetrics, QPainter, QPen
from PySide6.QtWidgets import QSizePolicy

from hexaram.engine.items import BuildRoute
from hexaram.ui.icons import IconCache
from hexaram.ui.theme import Theme
from hexaram.ui.widgets.gear import Gear, GearRow, GearSetRow
from hexaram.ui.widgets.icons import IconWidget, paint_item_icon
from hexaram.ui.wording import games_text


class BuildStrip(IconWidget):
    """完整六件：前三件有先后顺序，用细线连起来；后三件（鞋和补充装备）隔开一段。"""

    def __init__(self, theme: Theme, icons: IconCache | None, size: int = 44, names: bool = True,
                 captions: bool = False) -> None:
        super().__init__(theme, icons)
        self.size, self.names, self.captions = size, names, captions
        self.items: tuple = ()
        self.core = 3
        self.gap = max(8, size // 5)
        self.split = max(16, int(size * 0.7))
        self.top = 24 if captions else 0
        self.setFixedHeight(self.top + size + (26 if names else 4))
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)

    def set_items(self, items, core: int = 3) -> None:
        self.items, self.core = tuple(items), core
        self.setToolTip(" → ".join(i.name for i in self.items[:core])
                        + ("；之后补 " + "、".join(i.name for i in self.items[core:]) if self.items[core:] else ""))
        self.setMinimumWidth(int(self.slot_width() * len(self.items) + self.split))
        self.update()

    def slot_width(self) -> float:
        return self.size + (max(self.gap, 92 - self.size) if self.names else self.gap)

    def paintEvent(self, event) -> None:  # noqa: N802
        if not self.items:
            return
        t = self.theme
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        slot = self.slot_width()
        x = 0.0  # 图标、名字都和页面左边对齐
        for i, it in enumerate(self.items):
            if i == self.core:
                x += self.split
            if self.captions and i in (0, self.core):
                p.setFont(t.font("ui", 12))
                p.setPen(t.color("dim"))
                p.drawText(QRectF(x, 0, 260, 18), Qt.AlignLeft | Qt.AlignVCenter,
                           "按顺序做" if i == 0 else "之后补齐，不分先后")
            box = QRectF(x, self.top + 2, self.size, self.size)
            if i < min(self.core, len(self.items)) - 1:
                p.setPen(QPen(t.color("line"), 1.5))
                p.drawLine(QPointF(box.right() + 4, box.center().y()), QPointF(x + slot - 2, box.center().y()))
            paint_item_icon(p, t, self.icons, box, it.name, it.icon, it.owned, max(6, self.size * 0.16))
            if self.names:
                p.setFont(t.font("ui", 12))
                p.setPen(t.color("up") if it.owned else t.color("fog"))
                p.drawText(QRectF(x, box.bottom() + 5, slot - 6, 18), Qt.AlignLeft | Qt.AlignTop,
                           QFontMetrics(p.font()).elidedText(it.name, Qt.ElideRight, int(slot - 8)))
            x += slot
        p.end()


class RouteRow(GearSetRow):
    """一条三件套路线：右边是胜率和多少人这样出。"""

    def __init__(self, theme: Theme, icons: IconCache | None, route: BuildRoute, best: bool) -> None:
        super().__init__(theme, icons, [Gear(i.name, i.icon, i.owned) for i in route.items],
                         "-" if route.win_rate is None else f"{route.win_rate:.1%}", f"{route.pick:.0%} 的人这样出", best)
        self.setToolTip(" → ".join(i.name for i in route.items))


class ItemRow(GearRow):
    """候选装备：下面写推荐的理由或用途，右边是相对本英雄其他装备的胜率。"""

    def __init__(self, theme: Theme, icons: IconCache | None, option) -> None:
        super().__init__(theme, icons, Gear(option.name, option.icon, option.owned), f"{option.share:.0%} 做过",
                         f"{option.delta_pp:+.1f}%", option.delta_pp, option.reason or "、".join(option.tags), bool(option.reason))
        tip = f"{option.name}：{option.share:.0%} 的对局做过，胜率 {option.win_rate:.1%}（{games_text(option.games)}）"
        self.setToolTip(tip + (f"\n{option.reason}" if option.reason else ""))
