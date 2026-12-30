"""出装：六件一排、三件套路线、候选装备。"""

from __future__ import annotations

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QFontMetrics, QPainter
from PySide6.QtWidgets import QSizePolicy

from grandmaster.engine.aram.items import BuildRoute
from grandmaster.ui.icons import IconCache
from grandmaster.ui.theme import Theme
from grandmaster.ui.theme.shapes import paint_arrow
from grandmaster.ui.widgets.gear import Gear, GearRow, GearSetRow
from grandmaster.ui.widgets.icons import IconWidget, paint_item_icon
from grandmaster.ui.wording import games_text

ARROW_W = 16  # 箭头要这么宽的地方


class BuildStrip(IconWidget):
    """完整六件：前三件有先后顺序，中间画箭头；后三件（鞋和补充装备）隔开一段。"""

    def __init__(self, theme: Theme, icons: IconCache | None, size: int = 44, names: bool = True,
                 captions: bool = False) -> None:
        super().__init__(theme, icons)
        self.size, self.names, self.captions = size, names, captions
        self.items: tuple = ()
        self.core = 3
        self.gap = max(8, size // 5)
        self.split = max(16, int(size * 0.7))
        self.top = 28 if captions else 0
        self.setFixedHeight(self.top + size + (28 if names else 4))
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)

    def set_items(self, items, core: int = 3) -> None:
        self.items, self.core = tuple(items), core
        self.setToolTip(" → ".join(i.name for i in self.items[:core])
                        + ("；之后补 " + "、".join(i.name for i in self.items[core:]) if self.items[core:] else ""))
        self.setMinimumWidth(int(self.slot_width() * len(self.items) + self.split))
        self.update()

    def slot_width(self) -> float:
        return self.size + (max(self.gap, 96 - self.size) if self.names else self.gap)

    def paintEvent(self, event) -> None:
        if not self.items:
            return
        t = self.theme
        p = QPainter(self)
        slot = self.slot_width()
        x = 0.0  # 图标、名字都和页面左边对齐
        for i, it in enumerate(self.items):
            if i == self.core:
                x += self.split
            if self.captions and i in (0, self.core):
                p.setFont(t.font("fig-meta"))
                p.setPen(t.color("fig-cap-ink"))
                p.drawText(QRectF(x, 0, 260, 18), Qt.AlignLeft | Qt.AlignVCenter,
                           "按顺序做" if i == 0 else "之后补齐，不分先后")
            box = QRectF(x, self.top + 2, self.size, self.size)
            if i < min(self.core, len(self.items)) - 1 and slot - self.size >= ARROW_W:  # 图标挨得近时放不下箭头
                paint_arrow(p, QPointF((box.right() + x + slot) / 2, box.center().y()), "right", t.color("ink-3"))
            paint_item_icon(p, t, self.icons, box, it.name, it.icon, it.owned)
            if self.names:
                p.setFont(t.font("small"))
                p.setPen(t.color("fig-cap-ink" if it.owned else "ink-2"))
                p.drawText(QRectF(x, box.bottom() + 6, slot - 6, 18), Qt.AlignLeft | Qt.AlignTop,
                           QFontMetrics(p.font()).elidedText(it.name, Qt.ElideRight, int(slot - 8)))
            x += slot
        p.end()


class RouteRow(GearSetRow):
    """一条三件套路线：右边是胜率和多少人这样出（有流派数据时附带流派标签）。"""

    def __init__(self, theme: Theme, icons: IconCache | None, route: BuildRoute, best: bool) -> None:
        sub = f"{route.archetype} · {route.pick:.0%}" if route.archetype else f"{route.pick:.0%} 的人这样出"
        super().__init__(theme, icons, [Gear(i.name, i.icon, i.owned) for i in route.items],
                         "-" if route.win_rate is None else f"{route.win_rate:.1%}", sub, best)
        prefix = f"[{route.archetype}] " if route.archetype else ""
        self.setToolTip(prefix + " → ".join(i.name for i in route.items))


class StarterRow(GearSetRow):
    """一条实测出门装组合：右边是收缩后胜率与出门占比。"""

    def __init__(self, theme: Theme, icons: IconCache | None, starter, best: bool) -> None:
        super().__init__(theme, icons, [Gear(i.name, i.icon, i.owned) for i in starter.items],
                         f"{starter.win_rate:.1%}", f"{starter.share:.0%} 这样出门", best)
        names = " + ".join(i.name for i in starter.items)
        self.setToolTip(f"{names}：胜率 {starter.win_rate:.1%}（较路线均值 {starter.delta_pp:+.1f}%，{games_text(starter.games)}）")


class ItemRow(GearRow):
    """候选装备：下面写推荐的理由或用途，右边是相对本英雄其他装备的胜率。"""

    def __init__(self, theme: Theme, icons: IconCache | None, option) -> None:
        super().__init__(theme, icons, Gear(option.name, option.icon, option.owned), f"{option.share:.0%} 做过",
                         f"{option.delta_pp:+.1f}%", option.delta_pp, option.reason or "、".join(option.tags), bool(option.reason))
        tip = f"{option.name}：{option.share:.0%} 的对局做过，胜率 {option.win_rate:.1%}（{games_text(option.games)}）"
        self.setToolTip(tip + (f"\n{option.reason}" if option.reason else ""))
