"""装备：弈子适合带什么，全部装备的强度。"""

from __future__ import annotations

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QFont, QFontMetrics, QPainter
from PySide6.QtWidgets import QSizePolicy, QWidget

from hexaram.data.tft import Catalog
from hexaram.engine.tft import ItemRating, ItemStrength
from hexaram.ui.icons import IconCache
from hexaram.ui.theme import Theme, paint_tier_badge
from hexaram.ui.widgets.bars import delta_axis, paint_delta_bar
from hexaram.ui.widgets.icons import paint_hex_icon, paint_item_icon
from hexaram.ui.wording import games_text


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
