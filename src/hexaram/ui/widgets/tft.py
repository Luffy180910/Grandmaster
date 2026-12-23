"""云顶的控件：阵容行、弈子墙、装备行、装备强度行。"""

from __future__ import annotations

import math
from dataclasses import dataclass

from PySide6.QtCore import QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QFont, QFontMetrics, QPainter
from PySide6.QtWidgets import QSizePolicy, QWidget

from hexaram.data.tft import Catalog, Unit
from hexaram.engine.tft import ItemRating, ItemStrength
from hexaram.ui.icons import IconCache
from hexaram.ui.theme import Theme, paint_tier_badge
from hexaram.ui.widgets.bars import delta_axis, paint_delta_bar
from hexaram.ui.widgets.icons import paint_hex_icon, paint_item_icon
from hexaram.ui.widgets.wall import HexWall
from hexaram.ui.wording import games_text


@dataclass(frozen=True)
class UnitCell:
    unit: Unit
    star: int = 0  # 0：不画星
    items: tuple[str, ...] = ()
    faded: bool = False  # 可换的成员


def paint_unit(p: QPainter, t: Theme, icons: IconCache | None, catalog: Catalog, c: QPointF, r: float, cell: UnitCell) -> None:
    """六边形头像，边框是费用的颜色；上面是星级，下面是装备。"""
    p.save()
    p.setOpacity(0.42 if cell.faded else 1.0)
    color = t.cost_color(cell.unit.cost)
    paint_hex_icon(p, t, icons, cell.unit.icon, c, r, cell.unit.name, color, 2.0, zoom=1.08)
    if cell.star >= 3:  # 只标三星，两星是常态
        p.setFont(t.font("ui", 10))
        p.setPen(t.color("brass"))
        p.drawText(QRectF(c.x() - r, c.y() - r - 14, 2 * r, 12), Qt.AlignCenter, "★★★")
    size = r * 0.62
    x = c.x() - (len(cell.items) * (size + 1.5) - 1.5) / 2
    for i in cell.items:
        item = catalog.items.get(i)
        if item is not None:
            paint_item_icon(p, t, icons, QRectF(x, c.y() + r - size * 0.35, size, size), item.name, item.icon, False, 3)
        x += size + 1.5
    p.restore()


class CompRow(QWidget):
    """一套阵容：档位、名字、弈子，右边是数字。点一下展开。"""

    clicked = Signal()
    H, R, NUM_W = 98, 19.0, 74

    def __init__(self, theme: Theme, icons: IconCache | None, catalog: Catalog, badge: str, title: str, note: str,
                 cells: list[UnitCell], numbers: list[tuple[str, str]]) -> None:
        super().__init__()
        self.theme, self.icons, self.catalog = theme, icons, catalog
        self.badge, self.title, self.note = badge, title, note
        self.cells, self.numbers = cells, numbers
        self.opened = False
        self.setFixedHeight(self.H)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.setCursor(Qt.PointingHandCursor)
        self.setFocusPolicy(Qt.StrongFocus)
        self.setAccessibleName(title)
        self.setMouseTracking(True)
        if icons is not None:
            icons.loaded.connect(lambda _url: self.update())

    def set_opened(self, on: bool) -> None:
        self.opened = on
        self.update()

    def mousePressEvent(self, event) -> None:  # noqa: N802
        if event.button() == Qt.LeftButton:
            self.clicked.emit()

    def keyPressEvent(self, event) -> None:  # noqa: N802
        if event.key() in (Qt.Key_Return, Qt.Key_Enter, Qt.Key_Space):
            self.clicked.emit()
        else:
            super().keyPressEvent(event)

    def _centers(self) -> list[QPointF]:
        step = min(46.0, (self.width() - 52 - self.NUM_W * len(self.numbers) - 24) / max(1, len(self.cells)))
        return [QPointF(52 + self.R + 2 + i * step, 61) for i in range(len(self.cells))]

    def mouseMoveEvent(self, event) -> None:  # noqa: N802
        pos = event.position()
        hit = next((c for c, at in zip(self.cells, self._centers()) if math.hypot(at.x() - pos.x(), at.y() - pos.y()) < self.R), None)
        text = ""
        if hit is not None:
            names = "、".join(self.catalog.items[i].name for i in hit.items if i in self.catalog.items)
            text = f"{hit.unit.name}（{hit.unit.cost} 费）" + (f"\n{names}" if names else "") + ("\n可以换" if hit.faded else "")
        self.setToolTip(text)

    def enterEvent(self, event) -> None:  # noqa: N802
        self.update()

    def leaveEvent(self, event) -> None:  # noqa: N802
        self.update()

    def paintEvent(self, event) -> None:  # noqa: N802
        t = self.theme
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        w = self.width()
        hot = self.underMouse() or self.hasFocus()
        paint_tier_badge(p, t, QPointF(18, 49), 17, self.badge)
        p.setFont(t.font("kai", 17))
        p.setPen(t.color("accent") if self.opened or hot else t.color("chalk"))
        right = w - self.NUM_W * len(self.numbers) - 12
        name = QFontMetrics(p.font()).elidedText(self.title, Qt.ElideRight, int(right - 52))
        p.drawText(QRectF(52, 2, right - 52, 24), Qt.AlignLeft | Qt.AlignVCenter, name)
        if self.note:
            x = 52 + QFontMetrics(p.font()).horizontalAdvance(name) + 12
            p.setFont(t.font("ui", 12))
            p.setPen(t.color("dim"))
            p.drawText(QRectF(x, 3, max(0, right - x), 24), Qt.AlignLeft | Qt.AlignVCenter,
                       QFontMetrics(p.font()).elidedText(self.note, Qt.ElideRight, int(max(0, right - x))))
        for c, cell in zip(self._centers(), self.cells):
            paint_unit(p, t, self.icons, self.catalog, c, self.R, cell)
        for i, (value, caption) in enumerate(reversed(self.numbers)):
            x = w - self.NUM_W * (i + 1)
            lead = i == len(self.numbers) - 1
            p.setFont(t.font("num", 20 if lead else 15, QFont.DemiBold))
            p.setPen(t.color("chalk") if lead else t.color("fog"))
            p.drawText(QRectF(x, 29, self.NUM_W, 26), Qt.AlignRight | Qt.AlignVCenter, value)
            p.setFont(t.font("ui", 12))
            p.setPen(t.color("dim"))
            p.drawText(QRectF(x, 55, self.NUM_W, 18), Qt.AlignRight | Qt.AlignVCenter, caption)
        p.end()


@dataclass(frozen=True)
class WallUnit:
    """弈子墙的一格，字段名和英雄墙的一致，直接复用它的排版和键盘操作。"""

    id: str
    name: str
    title: str  # 羁绊，搜索时也能按它找
    win_rate: float  # 费用，只用来分组
    games: int
    url: str
    detail: str


class UnitWall(HexWall):
    clicked = Signal(str)
    LABEL_W = 72
    NOUN = "弈子"

    def groups(self) -> list[tuple[str, list[WallUnit]]]:
        costs = sorted({int(c.win_rate) for c in self.champions})
        return [(f"{k} 费", [c for c in self.champions if int(c.win_rate) == k]) for k in costs]

    def icon_url(self, champ: WallUnit) -> str:
        return champ.url

    def tip(self, champ: WallUnit) -> str:
        return f"{champ.name}  {champ.title}" + (f"\n{champ.detail}" if champ.detail else "")

    def ring(self, champ: WallUnit):
        return self.theme.cost_color(int(champ.win_rate))


class RatingRow(QWidget):
    """一件装备或一套三件套：图标、名字、多少人做、比平均好多少名。"""

    H, NAME_W = 46, 128

    def __init__(self, theme: Theme, icons: IconCache | None, catalog: Catalog, rating: ItemRating, gains: list[float],
                 best: bool) -> None:
        super().__init__()
        self.theme, self.icons, self.rating, self.gains, self.best = theme, icons, rating, gains, best
        self.items = [catalog.items[i] for i in rating.items]
        self.setFixedHeight(self.H)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        names = " + ".join(i.name for i in self.items)
        self.setToolTip(f"{names}\n平均第 {rating.place.avg:.2f} 名，前四率 {rating.place.top4:.0%}，{games_text(rating.place.n)}")
        if icons is not None:
            icons.loaded.connect(lambda _url: self.update())

    def paintEvent(self, event) -> None:  # noqa: N802
        t = self.theme
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        w, h, size = self.width(), self.H, 32.0
        x = 0.0
        for it in self.items:
            paint_item_icon(p, t, self.icons, QRectF(x, (h - size) / 2, size, size), it.name, it.icon, False, 6)
            x += size + 5
        x += 5
        single = len(self.items) == 1
        room = self.NAME_W if single else 52
        if single:
            p.setFont(t.font("ui", 14))
            p.setPen(t.color("brass") if self.best else t.color("chalk"))
            p.drawText(QRectF(x, 3, room, h / 2), Qt.AlignLeft | Qt.AlignVCenter,
                       QFontMetrics(p.font()).elidedText(self.items[0].name, Qt.ElideRight, room))
        p.setFont(t.font("ui", 12))
        p.setPen(t.color("dim"))
        p.drawText(QRectF(x, h / 2 if single else 0, room, h / 2 - 4 if single else h), Qt.AlignLeft | Qt.AlignVCenter,
                   f"占 {self.rating.share:.0%}")
        x += room
        bar = QRectF(x, 0, max(150.0, w - x), h)
        zero, per = delta_axis(bar, self.gains, min_span=0.4)
        paint_delta_bar(p, t, bar, self.rating.gain, zero, min(per, bar.width() / 0.4), fmt="{:+.2f} 名")
        p.end()


class StrengthRow(QWidget):
    """装备强度排行的一行：名次、档位、图标、名字和配方、谁最常带、强度横条、平均名次和使用率。"""

    H, NAME_W, NUM_W, HOLDER_R = 58, 148, 68, 14.0

    def __init__(self, theme: Theme, icons: IconCache | None, catalog: Catalog, rank: int, strength: ItemStrength,
                 gains: list[float]) -> None:
        super().__init__()
        self.theme, self.icons, self.rank, self.strength, self.gains = theme, icons, rank, strength, gains
        self.item = catalog.items[strength.item]
        self.recipe = " + ".join(catalog.items[r].name for r in self.item.recipe if r in catalog.items)
        self.holders = [catalog.units[u] for u in strength.record.holders[:4] if u in catalog.units]
        self.setFixedHeight(self.H)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        place = strength.record.place
        self.setAccessibleName(f"第 {rank}：{self.item.name}，{strength.tier} 档，{strength.gain:+.2f} 名")
        self.setToolTip(f"{self.item.name}\n{self.item.text}\n\n{games_text(place.n)}，平均第 {place.avg:.2f} 名，前四率 {place.top4:.0%}"
                        + (f"\n最常带的：{'、'.join(u.name for u in self.holders)}" if self.holders else ""))
        if icons is not None:
            icons.loaded.connect(lambda _url: self.update())

    def paintEvent(self, event) -> None:  # noqa: N802
        t, r = self.theme, self.strength
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        w, h = self.width(), self.H
        p.setFont(t.font("num", 13, QFont.DemiBold))
        p.setPen(t.color("dim"))
        p.drawText(QRectF(0, 0, 20, h), Qt.AlignRight | Qt.AlignVCenter, str(self.rank))
        paint_tier_badge(p, t, QPointF(44, h / 2), 14, r.tier)
        paint_item_icon(p, t, self.icons, QRectF(70, (h - 36) / 2, 36, 36), self.item.name, self.item.icon, False, 6)
        p.setFont(t.font("ui", 14))
        p.setPen(t.color("chalk"))
        box = QRectF(116, 8 if self.recipe else 0, self.NAME_W, 22 if self.recipe else h)
        p.drawText(box, Qt.AlignLeft | Qt.AlignVCenter, QFontMetrics(p.font()).elidedText(self.item.name, Qt.ElideRight, self.NAME_W))
        if self.recipe:
            p.setFont(t.font("ui", 12))
            p.setPen(t.color("dim"))
            p.drawText(QRectF(116, 30, self.NAME_W, 18), Qt.AlignLeft | Qt.AlignVCenter,
                       QFontMetrics(p.font()).elidedText(self.recipe, Qt.ElideRight, self.NAME_W))
        x = 116 + self.NAME_W + 4
        for i, u in enumerate(self.holders):
            paint_hex_icon(p, t, self.icons, u.icon, QPointF(x + self.HOLDER_R + i * 30, h / 2), self.HOLDER_R, u.name,
                           t.cost_color(u.cost), 1.5, zoom=1.08)
        x += 4 * 30 + 14
        bar = QRectF(x, 0, max(150.0, w - x - 2 * self.NUM_W), h)
        zero, per = delta_axis(bar, self.gains, min_span=0.4)
        paint_delta_bar(p, t, bar, r.gain, zero, min(per, bar.width() / 0.4), fmt="{:+.2f} 名")
        share = r.record.share
        for i, (value, caption) in enumerate(((f"{share:.0%}" if share >= 0.1 else f"{share:.1%}", "使用率"), (f"{r.record.place.avg:.2f}", "平均名次"))):
            left = w - self.NUM_W * (i + 1)
            p.setFont(t.font("num", 15, QFont.DemiBold))
            p.setPen(t.color("fog"))
            p.drawText(QRectF(left, 8, self.NUM_W, 22), Qt.AlignRight | Qt.AlignVCenter, value)
            p.setFont(t.font("ui", 12))
            p.setPen(t.color("dim"))
            p.drawText(QRectF(left, 30, self.NUM_W, 18), Qt.AlignRight | Qt.AlignVCenter, caption)
        p.end()
