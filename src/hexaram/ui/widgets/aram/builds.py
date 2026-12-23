"""出装：六件一排、三件套路线、候选装备。"""

from __future__ import annotations

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QFont, QFontMetrics, QPainter, QPen
from PySide6.QtWidgets import QSizePolicy, QWidget

from hexaram.engine.items import BuildRoute
from hexaram.ui.icons import IconCache
from hexaram.ui.theme import Theme
from hexaram.ui.widgets.icons import paint_item_icon
from hexaram.ui.wording import games_text


class BuildStrip(QWidget):
    """完整六件：前三件有先后顺序，用细线连起来；后三件（鞋和补充装备）隔开一段。"""

    def __init__(self, theme: Theme, icons: IconCache | None, size: int = 44, names: bool = True,
                 captions: bool = False) -> None:
        super().__init__()
        self.theme, self.icons = theme, icons
        self.size, self.names, self.captions = size, names, captions
        self.items: tuple = ()
        self.core = 3
        self.gap = max(8, size // 5)
        self.split = max(16, int(size * 0.7))
        self.top = 24 if captions else 0
        self.setFixedHeight(self.top + size + (26 if names else 4))
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        if icons is not None:
            icons.loaded.connect(lambda _url: self.update())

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


def wrap_names(names: list[str], fm: QFontMetrics, room: float) -> str:
    """把几个名字用顿号连起来，放不下时在顿号后面换行，不把一个名字拆成两半。"""
    lines, cur = [], ""
    for i, name in enumerate(names):
        part = name + ("、" if i < len(names) - 1 else "")
        if cur and fm.horizontalAdvance(cur + part) > room:
            lines.append(cur)
            cur = ""
        cur += part
    lines.append(cur)
    return "\n".join(lines) if len(lines) <= 2 else ""  # 太窄时只留图标，名字在悬停提示里


class RouteRow(QWidget):
    """一条三件套路线：图标、名字，右边是胜率和多少人这样出。"""

    def __init__(self, theme: Theme, icons: IconCache | None, route: BuildRoute, best: bool) -> None:
        super().__init__()
        self.theme, self.icons, self.route, self.best = theme, icons, route, best
        self.setFixedHeight(58)
        self.setToolTip(" → ".join(i.name for i in route.items))
        if icons is not None:
            icons.loaded.connect(lambda _url: self.update())

    def paintEvent(self, event) -> None:  # noqa: N802
        t, r = self.theme, self.route
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        w, h = self.width(), self.height()
        x = 0.0
        for it in r.items:
            paint_item_icon(p, t, self.icons, QRectF(x, (h - 34) / 2, 34, 34), it.name, it.icon, it.owned, 6)
            x += 41
        right = 116
        p.setFont(t.font("ui", 13))
        p.setPen(t.color("chalk") if self.best else t.color("fog"))
        room = w - x - 12 - right
        p.drawText(QRectF(x + 8, 0, room, h), Qt.AlignLeft | Qt.AlignVCenter,
                   wrap_names([i.name for i in r.items], QFontMetrics(p.font()), room))
        p.setFont(t.font("num", 18, QFont.DemiBold))
        p.setPen(t.color("brass") if self.best else t.color("chalk"))
        p.drawText(QRectF(w - right, 6, right, 24), Qt.AlignRight | Qt.AlignVCenter,
                   "-" if r.win_rate is None else f"{r.win_rate:.1%}")
        p.setFont(t.font("ui", 12))
        p.setPen(t.color("dim"))
        p.drawText(QRectF(w - right, 31, right, 18), Qt.AlignRight | Qt.AlignVCenter, f"{r.pick:.0%} 的人这样出")
        p.end()


class ItemRow(QWidget):
    """候选装备的一行：图标、名字（和推荐理由）、多少人做、相对本英雄其他装备的胜率。"""

    def __init__(self, theme: Theme, icons: IconCache | None, option) -> None:
        super().__init__()
        self.theme, self.icons, self.option = theme, icons, option
        self.setFixedHeight(46)
        tip = f"{option.name}：{option.share:.0%} 的对局做过，胜率 {option.win_rate:.1%}（{games_text(option.games)}）"
        if option.reason:
            tip += f"\n{option.reason}"
        self.setToolTip(tip)
        if icons is not None:
            icons.loaded.connect(lambda url: url == option.icon and self.update())

    def paintEvent(self, event) -> None:  # noqa: N802
        t, o = self.theme, self.option
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        w, h = self.width(), self.height()
        paint_item_icon(p, t, self.icons, QRectF(0, (h - 34) / 2, 34, 34), o.name, o.icon, o.owned, 6)
        x, right = 46, 132
        room = w - x - right
        name = o.name + ("（已做）" if o.owned else "")
        sub = o.reason or "、".join(o.tags)
        p.setFont(t.font("ui", 14))
        p.setPen(t.color("chalk"))
        name = QFontMetrics(p.font()).elidedText(name, Qt.ElideRight, int(room))
        if sub:
            p.drawText(QRectF(x, 3, room, h / 2), Qt.AlignLeft | Qt.AlignVCenter, name)
            p.setFont(t.font("ui", 12))
            p.setPen(t.color("brass") if o.reason else t.color("dim"))
            p.drawText(QRectF(x, h / 2, room, h / 2 - 4), Qt.AlignLeft | Qt.AlignVCenter,
                       QFontMetrics(p.font()).elidedText(sub, Qt.ElideRight, int(room)))
        else:
            p.drawText(QRectF(x, 0, room, h), Qt.AlignLeft | Qt.AlignVCenter, name)
        p.setFont(t.font("ui", 12))
        p.setPen(t.color("dim"))
        p.drawText(QRectF(w - right, 0, 70, h), Qt.AlignRight | Qt.AlignVCenter, f"{o.share:.0%} 做过")
        p.setFont(t.font("num", 14, QFont.DemiBold))
        p.setPen(t.delta_color(o.delta_pp))
        p.drawText(QRectF(w - 60, 0, 60, h), Qt.AlignRight | Qt.AlignVCenter, f"{o.delta_pp:+.1f}%")
        p.end()
