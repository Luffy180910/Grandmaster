"""海克斯卡片、排行、已拿的标签。"""

from __future__ import annotations

from PySide6.QtCore import QPointF, QRect, QRectF, Qt, Signal
from PySide6.QtGui import QFont, QFontMetrics, QPainter, QPen
from PySide6.QtWidgets import QFrame, QHBoxLayout, QPushButton, QSizePolicy, QToolTip, QVBoxLayout, QWidget

from hexaram.engine import CardAdvice
from hexaram.ui.icons import IconCache
from hexaram.ui.theme import Theme, hex_path, paint_facets
from hexaram.ui.widgets.bars import delta_axis, paint_delta_bar
from hexaram.ui.widgets.basic import label
from hexaram.ui.widgets.icons import HexIcon, paint_hex_icon
from hexaram.ui.wording import band_text, edge_text, games_text


class AugmentCardView(QFrame):
    ownedClicked = Signal(int)

    def __init__(self, theme: Theme, icons: IconCache | None = None) -> None:
        super().__init__()
        self.theme, self.icons = theme, icons
        self.setObjectName("card")
        self.augment_id: int | None = None
        self.card: CardAdvice | None = None
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(16, 16, 16, 12)
        lay.setSpacing(4)

        top = QHBoxLayout()
        top.setSpacing(9)
        self.icon = HexIcon(theme, icons, 56, zoom=0.86)
        names = QVBoxLayout()
        names.setSpacing(2)
        self.name = label(wrap=True)
        self.name.setFont(theme.font("ui", 16, QFont.DemiBold))
        self.rarity = label("", "faint")
        names.addStretch(1)
        names.addWidget(self.name)
        names.addWidget(self.rarity)
        names.addStretch(1)
        self.tier = label()
        self.tier.setFont(theme.font("num", 30, QFont.DemiBold))
        top.addWidget(self.icon, 0, Qt.AlignTop)
        top.addLayout(names, 1)
        top.addWidget(self.tier, 0, Qt.AlignTop)
        lay.addLayout(top)
        lay.addSpacing(12)

        self.delta = label()
        self.delta.setFont(theme.font("num", 34, QFont.DemiBold))
        self.stats = label("", "muted")
        lay.addWidget(self.delta)
        lay.addWidget(self.stats)
        lay.addSpacing(8)

        self.advice = label(wrap=True)
        self.advice.setFont(theme.font("ui", 14, QFont.DemiBold))
        self.band = label("", "faint", wrap=True)  # 前 5% 和娱乐局差得明显时才显示
        self.band.hide()
        self.note = label("", "faint", wrap=True)  # 数据口径有偏差时的提醒
        self.note.hide()
        lay.addWidget(self.advice)
        lay.addWidget(self.band)
        lay.addWidget(self.note)
        lay.addStretch(1)
        lay.addSpacing(6)

        self.btn_owned = QPushButton("我选了这张")
        self.btn_owned.setProperty("kind", "link")
        self.btn_owned.setCursor(Qt.PointingHandCursor)
        self.btn_owned.clicked.connect(lambda: self.augment_id is not None and self.ownedClicked.emit(self.augment_id))
        lay.addWidget(self.btn_owned, 0, Qt.AlignLeft)

    def set_card(self, card: CardAdvice, band_gap=None) -> None:
        s = card.score
        self.card = card
        self.augment_id = s.augment.id
        self.icon.set_icon(self.icons.augment_url(s.augment.id) if self.icons else "", s.augment.name,
                           f"rarity:{s.augment.rarity}")
        self.name.setText(s.augment.name)
        rank = f"，本英雄第 {s.rank}/{s.rank_total}" if s.rank else ""
        self.rarity.setText(f"{s.augment.rarity_label}{rank}")
        self.tier.setText(s.tier)
        self.delta.setText(f"{s.delta_pp:+.1f}%")
        self.stats.setText(f"拿了之后胜率 {s.win_rate:.1%}，{games_text(s.games)}" if s.games else "本英雄还没有样本，按其他英雄估算")
        self.advice.setText(card.label)
        self.set_band_gap(band_gap)
        edge = edge_text(card)
        notes = [f"{edge}，按 {s.delta_pp + card.edge_pp:+.1f}% 比较" if edge else "", f"注意：{s.unreliable}" if s.unreliable else ""]
        self.note.setText("\n".join(t for t in notes if t))
        self.note.setVisible(any(notes))
        self.setToolTip("\n".join(s.reasons))
        self.setProperty("best", "true" if card.is_best else "false")
        self.recolor()

    def recolor(self) -> None:
        if self.card is None:
            return
        t, s = self.theme, self.card.score
        self.tier.setStyleSheet(f"color: {t.tier_color(s.tier).name()};")
        self.delta.setStyleSheet(f"color: {t.delta_color(s.delta_pp).name()};")
        strong = self.card.is_best or self.card.action == "reroll"
        self.advice.setStyleSheet(f"color: {t.color('brass' if strong else 'fog').name()};")
        self.style().unpolish(self)
        self.style().polish(self)

    def set_band_gap(self, gap) -> None:
        """gap 为 hexaram.engine.BandGap 或 None。"""
        if gap is None:
            self.band.hide()
            return
        self.band.setText(band_text(gap))
        self.band.setToolTip(f"{gap.text}\n{gap.detail}")
        self.band.show()


class EmptyHint(QFrame):
    """还没有三选一时：三个空的六边形，加一句话说明会发生什么。"""

    def __init__(self, theme: Theme, text: str) -> None:
        super().__init__()
        self.theme = theme
        self.setObjectName("empty")
        self.setMinimumHeight(118)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(214, 10, 24, 10)
        self.text = label(text, "muted", wrap=True)
        lay.addWidget(self.text)

    def paintEvent(self, event) -> None:  # noqa: N802
        super().paintEvent(event)
        t = self.theme
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        for i, rarity in enumerate(("silver", "gold", "prismatic")):
            c = QPointF(34 + i * 60, self.height() / 2)
            color = t.rarity_color(rarity)
            color.setAlpha(150)
            p.setPen(QPen(color, 1.6))
            p.setBrush(Qt.NoBrush)
            p.drawPath(hex_path(c, 28))
            paint_facets(p, c, 28, color, 55)
        p.end()


class RankList(QWidget):
    """本英雄某个稀有度的海克斯排行。变化用以 0 为中心的横条表示，长短可以直接比。"""

    ROW_H = 40
    HEAD_H = 30

    def __init__(self, theme: Theme, icons: IconCache | None) -> None:
        super().__init__()
        self.theme, self.icons = theme, icons
        self.rows: list[tuple[object, object]] = []  # (AugmentScore, BandGap | None)
        self.total = 0
        self.setMinimumWidth(420)
        self.setMouseTracking(True)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.setFixedHeight(self.HEAD_H)
        if icons is not None:
            icons.loaded.connect(lambda url: "augments" in url and self.update())

    def set_rows(self, rows: list[tuple[object, object]], total: int) -> None:
        self.rows, self.total = rows, total
        self.setFixedHeight(self.HEAD_H + len(rows) * self.ROW_H)
        self.setVisible(bool(rows))
        self.update()

    def _columns(self) -> dict[str, QRectF]:
        w = self.width()
        num, tier, wr, games = 30, 34, 60, 84
        band = 96 if any(gap is not None for _, gap in self.rows) else 0
        name = max(166, min(230, w * 0.27))
        if w - 48 - num - name - tier - wr - games - band < 130:
            games = 0  # 地方不够时先省掉局数，悬停仍然能看到
        bar = max(110, w - 48 - num - name - tier - wr - games - band)
        out, x = {}, 0.0
        for key, cw in (("num", num), ("name", name), ("tier", tier), ("bar", bar), ("wr", wr), ("games", games), ("band", band)):
            if not cw:
                continue
            out[key] = QRectF(x, 0, cw, self.ROW_H)
            x += cw + (12 if key in ("tier", "bar") else 0)
        return out

    def mouseMoveEvent(self, event) -> None:  # noqa: N802
        i = int((event.position().y() - self.HEAD_H) // self.ROW_H)
        if 0 <= i < len(self.rows) and event.position().y() >= self.HEAD_H:
            s, gap = self.rows[i]
            tip = [f"胜率 {s.win_rate:.1%}，{games_text(s.games)}", *s.reasons] + ([f"注意：{s.unreliable}"] if s.unreliable else []) + ([gap.text, gap.detail] if gap else [])
            QToolTip.showText(event.globalPosition().toPoint(), "\n".join([s.augment.name, *tip]), self)

    def paintEvent(self, event) -> None:  # noqa: N802
        t = self.theme
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        col = self._columns()
        p.setFont(t.font("ui", 12))
        p.setPen(t.color("dim"))
        for key, text, align in (("name", "海克斯", Qt.AlignLeft), ("tier", "档位", Qt.AlignHCenter),
                                 ("bar", "拿了之后胜率变化", Qt.AlignLeft), ("wr", "胜率", Qt.AlignRight),
                                 ("games", "局数", Qt.AlignRight), ("band", "谁更会用", Qt.AlignRight)):
            if key not in col:
                continue
            r = QRectF(col[key])
            r.setHeight(self.HEAD_H - 6)
            p.drawText(r, align | Qt.AlignVCenter, text)
        p.setPen(QPen(t.color("hair"), 1))
        p.drawLine(QPointF(0, self.HEAD_H - 0.5), QPointF(self.width(), self.HEAD_H - 0.5))

        zero, per = delta_axis(col["bar"], [s.delta_pp for s, _ in self.rows])
        dark = t.hud().color("deck")
        for i, (s, gap) in enumerate(self.rows):
            y = self.HEAD_H + i * self.ROW_H
            if not event.rect().intersects(QRect(0, y, self.width(), self.ROW_H)):
                continue

            def cell(key: str, y=y) -> QRectF:
                return col[key].translated(0, y)

            cy = y + self.ROW_H / 2
            p.setFont(t.font("num", 12))
            p.setPen(t.color("dim"))
            p.drawText(cell("num"), Qt.AlignLeft | Qt.AlignVCenter, str(s.rank))
            nx = col["name"].x()
            paint_hex_icon(p, t, self.icons, self.icons.augment_url(s.augment.id) if self.icons else "",
                           QPointF(nx + 14, cy), 13, s.augment.name, t.rarity_color(s.augment.rarity), 1.3,
                           zoom=0.86, fill=dark)
            p.setFont(t.font("ui", 14))
            p.setPen(t.color("chalk"))
            nr = cell("name").adjusted(36, 0, -4, 0)
            p.drawText(nr, Qt.AlignLeft | Qt.AlignVCenter,
                       QFontMetrics(p.font()).elidedText(s.augment.name, Qt.ElideRight, int(nr.width())))
            p.setFont(t.font("num", 15, QFont.DemiBold))
            p.setPen(t.tier_color(s.tier))
            p.drawText(cell("tier"), Qt.AlignCenter, s.tier)
            paint_delta_bar(p, t, cell("bar"), s.delta_pp, zero, per)
            p.setFont(t.font("num", 13))
            p.setPen(t.color("chalk"))
            p.drawText(cell("wr"), Qt.AlignRight | Qt.AlignVCenter, f"{s.win_rate:.1%}")
            p.setFont(t.font("ui", 12))
            if "games" in col:
                p.setPen(t.color("dim"))
                p.drawText(cell("games"), Qt.AlignRight | Qt.AlignVCenter, games_text(s.games) if s.games else "无样本")
            if gap is not None and "band" in col:
                p.setPen(t.color("fog"))
                p.drawText(cell("band"), Qt.AlignRight | Qt.AlignVCenter, gap.short)
            if i < len(self.rows) - 1:
                p.setPen(QPen(t.color("hair"), 1))
                p.drawLine(QPointF(0, y + self.ROW_H - 0.5), QPointF(self.width(), y + self.ROW_H - 0.5))
        p.end()


class Chip(QFrame):
    removed = Signal(int)

    def __init__(self, theme: Theme, icons: IconCache | None, key: int, text: str, rarity: str = "silver") -> None:
        super().__init__()
        self.setObjectName("chip")
        lay = QHBoxLayout(self)
        lay.setContentsMargins(8, 4, 12, 4)
        lay.setSpacing(8)
        icon = HexIcon(theme, icons, 34, zoom=0.86)
        icon.set_icon(icons.augment_url(key) if icons else "", text, f"rarity:{rarity}")
        lay.addWidget(icon)
        lay.addWidget(label(text), 1)
        x = QPushButton("移除")
        x.setProperty("kind", "link")
        x.setCursor(Qt.PointingHandCursor)
        x.clicked.connect(lambda: self.removed.emit(key))
        lay.addWidget(x)
