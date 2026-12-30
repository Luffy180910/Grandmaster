"""海克斯卡片、排行、已拿的那几张。"""

from __future__ import annotations

from PySide6.QtCore import QRect, QRectF, Qt, Signal
from PySide6.QtGui import QFontMetrics, QPainter
from PySide6.QtWidgets import QGridLayout, QHBoxLayout, QSizePolicy, QToolTip, QVBoxLayout, QWidget

from grandmaster.engine.aram import CardAdvice
from grandmaster.ui.icons import IconCache
from grandmaster.ui.theme import Theme
from grandmaster.ui.theme.shapes import fill, paint_tier
from grandmaster.ui.widgets.aram.tags import Tag, TierMark
from grandmaster.ui.widgets.aram.wording import augment_tip, band_text, edge_text
from grandmaster.ui.widgets.bars import delta_axis, paint_delta_bar
from grandmaster.ui.widgets.basic import label, link_button
from grandmaster.ui.widgets.icons import IconWidget, Portrait, paint_augment
from grandmaster.ui.widgets.prose import fold
from grandmaster.ui.wording import games_text


class AugmentCardView(QWidget):
    """一张卡：图标和档位，名字，拿了之后胜率变多少，现在该怎么办。推荐的那张图标放在强调色的方块上。"""

    ownedClicked = Signal(int)

    def __init__(self, theme: Theme, icons: IconCache | None = None) -> None:
        super().__init__()
        self.theme, self.icons = theme, icons
        self.augment_id: int | None = None
        self.card: CardAdvice | None = None
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(16, 16, 16, 12)
        lay.setSpacing(4)

        top = QHBoxLayout()
        self.icon = Portrait(theme, icons, 56, augment=True)
        self.tier = TierMark(theme, 30)
        top.addWidget(self.icon, 0, Qt.AlignTop)
        top.addStretch(1)
        top.addWidget(self.tier, 0, Qt.AlignTop)
        lay.addLayout(top)
        lay.addSpacing(10)

        tags = QHBoxLayout()  # 状态和分类紧挨着，共用一条边
        tags.setSpacing(0)
        self.best_tag = Tag(theme, "推荐", solid=True)
        self.rarity = Tag(theme)
        self.rank = label("", "faint")
        tags.addWidget(self.best_tag)
        tags.addWidget(self.rarity)
        tags.addSpacing(10)
        tags.addWidget(self.rank)
        tags.addStretch(1)
        lay.addLayout(tags)
        lay.addSpacing(4)

        self.name = label("", "feature", wrap=True)
        self.delta = label()
        self.stats = label("", "faint")
        self.advice = label("", "strong", wrap=True)
        self.link = label("", "small", wrap=True)  # 双卡协同 / 流派适配 / 核心装升级联动
        self.link.hide()
        self.band = label("", "faint", wrap=True)  # 前 5% 和娱乐局差得明显时才显示
        self.band.hide()
        self.note = label("", "faint", wrap=True)  # 数据口径有偏差时的提醒
        self.note.hide()
        lay.addWidget(self.name)
        lay.addSpacing(6)
        lay.addWidget(self.delta)
        lay.addWidget(self.stats)
        lay.addSpacing(8)
        for w in (self.advice, self.link, self.band, self.note):
            lay.addWidget(w)
        lay.addStretch(1)
        lay.addSpacing(6)

        self.btn_owned = link_button("我选了这张", lambda: self.augment_id is not None and self.ownedClicked.emit(self.augment_id))
        lay.addWidget(self.btn_owned, 0, Qt.AlignLeft)

    def set_card(self, card: CardAdvice, band_gap=None) -> None:
        s = card.score
        self.card = card
        self.augment_id = s.augment.id
        self.icon.set_icon(self.icons.augment_url(s.augment.id) if self.icons else "", s.augment.name, card.is_best)
        self.tier.set_tier(s.tier)
        self.best_tag.setVisible(card.is_best)
        self.rarity.set_text(s.augment.rarity_label)
        self.rank.setText(f"本英雄第 {s.rank}/{s.rank_total}" if s.rank else "")
        self.name.setText(s.augment.name)
        self.delta.setText(f"{s.delta_pp:+.1f}%")
        self.stats.setText(f"胜率 {s.win_rate:.1%} · {games_text(s.games)}" if s.games else "无本英雄样本 · 按全英雄估算")
        self.advice.setText(card.label)
        self.link.setText(" · ".join(s.links[:2]))
        self.link.setVisible(bool(s.links))
        self.set_band_gap(band_gap)
        edge = edge_text(card)
        notes = [f"{edge}，按 {s.delta_pp + card.edge_pp:+.1f}% 比较" if edge else "", f"注意：{s.unreliable}" if s.unreliable else ""]
        self.note.setText("\n".join(t for t in notes if t))
        self.note.setVisible(any(notes))
        self.setToolTip(fold(augment_tip("", s.augment.text, *s.reasons), self.theme.font("note")))
        self.recolor()

    def recolor(self) -> None:
        """数字按变高变低上色，写在控件自己的样式里，换深浅时要重写。"""
        if self.card is None:
            return
        t = self.theme
        self.delta.setStyleSheet(f"{t.font_css('stat')} font-size: 28px; color: {t.delta_color(self.card.score.delta_pp).name()};")
        self.link.setStyleSheet(f"color: {t.color('accent' if self.card.is_best else 'ink-2').name()};")

    def set_band_gap(self, gap) -> None:
        """gap 为 grandmaster.engine.BandGap 或 None。"""
        if gap is None:
            self.band.hide()
            return
        self.band.setText(band_text(gap))
        self.band.setToolTip(f"{gap.text}\n{gap.detail}")
        self.band.show()


class CardGrid(QWidget):
    """几张卡并排，中间只有一条细线。有卡收起来时，别的卡位置不变，自己那一格的线还在。"""

    def __init__(self, theme: Theme) -> None:
        super().__init__()
        self.theme = theme
        self.grid = QGridLayout(self)
        self.grid.setContentsMargins(1, 1, 1, 1)
        self.grid.setSpacing(1)

    def paintEvent(self, event) -> None:
        color = self.theme.color("line-soft")
        p = QPainter(self)
        lines = set()  # 相邻的卡共用一条线，只画一次，不然半透明的颜色会变深
        for w in self.findChildren(AugmentCardView, options=Qt.FindDirectChildrenOnly):
            if not w.isHidden():
                g = w.geometry()
                x, y, right, bottom = g.x() - 1, g.y() - 1, g.x() + g.width(), g.y() + g.height()
                lines |= {("h", y, x, right), ("h", bottom, x, right), ("v", x, y, bottom), ("v", right, y, bottom)}
        for kind, at, start, end in lines:
            if kind == "h":
                fill(p, start, at, end - start + 1, 1, color)
            else:
                fill(p, at, start + 1, 1, end - start - 1, color)
        p.end()


class RankList(IconWidget):
    """本英雄某个稀有度的海克斯排行。变化用以 0 为中心的横条表示，长短可以直接比。"""

    ROW_H = 40
    HEAD_H = 30
    ICON, NAME_X = 26, 38

    def __init__(self, theme: Theme, icons: IconCache | None) -> None:
        super().__init__(theme, icons)
        self.rows: list[tuple[object, object]] = []  # (AugmentScore, BandGap | None)
        self.total = 0
        self.spotlight = True  # 第一名用强调色；上面有推荐的卡时让给它
        self._hover = -1
        self.setMinimumWidth(420)
        self.setMouseTracking(True)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.setFixedHeight(self.HEAD_H)

    def _on_icon(self, url: str) -> None:
        if "augments" in url:
            self.update()

    def set_rows(self, rows: list[tuple[object, object]], total: int) -> None:
        self.rows, self.total = rows, total
        self.setFixedHeight(self.HEAD_H + len(rows) * self.ROW_H)
        self.setVisible(bool(rows))
        self.update()

    def set_spotlight(self, on: bool) -> None:
        self.spotlight = on
        self.update()

    def _columns(self) -> dict[str, QRectF]:
        w = self.width()
        num, tier, wr, games = 30, 34, 60, 84
        band = 104 if any(gap is not None for _, gap in self.rows) else 0
        name = max(170, min(236, w * 0.27))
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

    def name_room(self) -> int:
        """名字最多写多宽。"""
        return int(self._columns()["name"].width()) - self.NAME_X - 4

    def _point(self, i: int) -> None:
        if i != self._hover:
            self._hover = i
            self.update()

    def leaveEvent(self, event) -> None:
        self._point(-1)

    def tip(self, i: int) -> str:
        s, gap = self.rows[i]
        facts = [f"胜率 {s.win_rate:.1%}，{games_text(s.games)}", *s.reasons, f"注意：{s.unreliable}" if s.unreliable else ""]
        return fold(augment_tip(s.augment.name, s.augment.text, *facts, *((gap.text, gap.detail) if gap else ())), self.theme.font("note"))

    def mouseMoveEvent(self, event) -> None:
        i = int((event.position().y() - self.HEAD_H) // self.ROW_H)
        inside = 0 <= i < len(self.rows)
        self._point(i if inside else -1)
        if inside:
            QToolTip.showText(event.globalPosition().toPoint(), self.tip(i), self)

    def paintEvent(self, event) -> None:
        t = self.theme
        p = QPainter(self)
        col = self._columns()
        p.setFont(t.font("fig-meta"))
        p.setPen(t.color("fig-cap-ink"))
        for key, text, align in (("name", "海克斯", Qt.AlignLeft), ("tier", "档位", Qt.AlignHCenter),
                                 ("bar", "拿了之后胜率变化", Qt.AlignLeft), ("wr", "胜率", Qt.AlignRight),
                                 ("games", "局数", Qt.AlignRight), ("band", "谁更会用", Qt.AlignRight)):
            if key not in col:
                continue
            r = QRectF(col[key])
            r.setHeight(self.HEAD_H - 6)
            p.drawText(r, align | Qt.AlignVCenter, text)

        zero, per = delta_axis(col["bar"], [s.delta_pp for s, _ in self.rows])
        for i, (s, gap) in enumerate(self.rows):
            y = self.HEAD_H + i * self.ROW_H
            if not event.rect().intersects(QRect(0, y - 1, self.width(), self.ROW_H + 1)):
                continue

            def cell(key: str, y=y) -> QRectF:
                return col[key].translated(0, y)

            hot = i == self._hover
            fill(p, 0, y - 1, self.width(), 1, t.color("line-soft"))
            if hot:
                fill(p, 0, y, self.width(), self.ROW_H - 1, t.color("hover-row"))
            p.setFont(t.font("fig-meta"))
            p.setPen(t.color("fig-cap-ink"))
            p.drawText(cell("num"), Qt.AlignLeft | Qt.AlignVCenter, str(s.rank))
            nx = col["name"].x()
            paint_augment(p, t, self.icons, self.icons.augment_url(s.augment.id) if self.icons else "",
                          QRectF(nx, y + (self.ROW_H - self.ICON) // 2, self.ICON, self.ICON), s.augment.name)
            p.setFont(t.font("cell"))
            p.setPen(t.color("ink"))
            p.drawText(cell("name").adjusted(self.NAME_X, 0, 0, 0), Qt.AlignLeft | Qt.AlignVCenter,
                       QFontMetrics(p.font()).elidedText(s.augment.name, Qt.ElideRight, self.name_room()))
            tier = cell("tier")
            paint_tier(p, t, QRectF(tier.center().x() - 10, y + 10, 20, 20), s.tier)
            paint_delta_bar(p, t, cell("bar"), s.delta_pp, zero, per, "accent" if self.spotlight and i == 0 else "ink-3")
            p.setFont(t.font("data", 13))
            p.setPen(t.color("ink"))
            p.drawText(cell("wr"), Qt.AlignRight | Qt.AlignVCenter, f"{s.win_rate:.1%}")
            p.setFont(t.font("small"))
            if "games" in col:
                p.setPen(t.color("fig-cap-ink"))
                p.drawText(cell("games"), Qt.AlignRight | Qt.AlignVCenter, games_text(s.games) if s.games else "无样本")
            if gap is not None and "band" in col:
                p.setPen(t.color("ink-2"))
                p.drawText(cell("band"), Qt.AlignRight | Qt.AlignVCenter, gap.short)
        p.end()


class OwnedRow(QWidget):
    """本局已经拿到的一张，可以移除。"""

    removed = Signal(int)

    def __init__(self, theme: Theme, icons: IconCache | None, key: int, text: str, rarity: str, effect: str = "") -> None:
        super().__init__()
        self.setToolTip(fold(effect, theme.font("note")))
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 8, 0, 8)
        lay.setSpacing(10)
        icon = Portrait(theme, icons, 30, augment=True)
        icon.set_icon(icons.augment_url(key) if icons else "", text)
        lay.addWidget(icon)
        names = QVBoxLayout()
        names.setSpacing(0)
        names.addWidget(label(text))
        names.addWidget(label(rarity, "faint"))
        lay.addLayout(names, 1)
        lay.addWidget(link_button("移除", lambda: self.removed.emit(key)))
