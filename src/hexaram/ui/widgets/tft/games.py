"""自己的云顶对局：一局一行（名次、阵容），下面是每个回合的金币、等级、血量，和每次选海克斯时给了什么、选了哪张。"""

from __future__ import annotations

import math
import time

from PySide6.QtCore import QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QFont, QFontMetrics, QPainter
from PySide6.QtWidgets import QHBoxLayout, QPushButton, QSizePolicy, QVBoxLayout, QWidget

from hexaram.data.tft import Catalog
from hexaram.data.tft.journal import Offer
from hexaram.engine.tft_review import AugmentRecord, Review
from hexaram.ui.icons import IconCache
from hexaram.ui.theme import Theme
from hexaram.ui.widgets.basic import label
from hexaram.ui.widgets.icons import HexIcon, IconWidget
from hexaram.ui.widgets.tft.augments import RARITY
from hexaram.ui.widgets.tft.rounds import RoundChart
from hexaram.ui.widgets.tft.table import CHEVRON, PAD, paint_chevron
from hexaram.ui.widgets.tft.units import UnitCell, paint_unit, unit_tip
from hexaram.ui.wording import gain_text

QUEUES = {1090: "匹配", 1100: "排位", 1130: "狂暴模式", 1160: "双人作战"}


def unit_cells(review: Review, catalog: Catalog) -> list[UnitCell]:
    """自己的盘面，装备多的、贵的在前。"""
    cells = []
    for p in review.game.pieces:
        unit = catalog.unit(p.unit)
        if unit is not None:
            items = tuple(i.id for raw in p.items if (i := catalog.item(raw)))
            cells.append(UnitCell(unit, p.star, items))
    return sorted(cells, key=lambda c: (-len(c.items), -c.unit.cost, -c.star))


class GameLine(IconWidget):
    """第几名、什么时候、打的哪套阵容，右边是最后的盘面。记到了每个回合的，点一下展开。"""

    clicked = Signal()
    H, NAME_W, R, STEP = 66, 176, 18.0, 43.0

    def __init__(self, theme: Theme, icons: IconCache | None, catalog: Catalog, review: Review) -> None:
        super().__init__(theme, icons)
        self.catalog, self.review = catalog, review
        self.cells = unit_cells(review, catalog)
        game = review.game
        when = time.strftime("%m-%d %H:%M", time.localtime(game.end))
        self.title = f"第 {game.place} 名"
        self.when = f"{when}  {QUEUES.get(game.queue, '其他')}"
        self.comp = f"{review.comp.name}（{review.comp.tier} 档）" if review.comp else ""
        self.opened = False
        if review.rounds:
            self.setCursor(Qt.PointingHandCursor)
            self.setFocusPolicy(Qt.StrongFocus)
        self.setFixedHeight(self.H)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.setMouseTracking(True)
        self.setAccessibleName(f"{self.when}，{self.title}，{self.comp}")

    def _spots(self) -> list[tuple[UnitCell, QPointF]]:
        x = PAD + self.NAME_W
        step = min(self.STEP, (self.width() - (CHEVRON if self.review.rounds else PAD) - x) / max(1, len(self.cells)))
        return [(c, QPointF(x + step * (i + 0.5), 27)) for i, c in enumerate(self.cells)]

    def set_opened(self, on: bool) -> None:
        self.opened = on
        self.update()

    def mousePressEvent(self, event) -> None:  # noqa: N802
        if event.button() == Qt.LeftButton and self.review.rounds:
            self.clicked.emit()

    def keyPressEvent(self, event) -> None:  # noqa: N802
        if event.key() in (Qt.Key_Return, Qt.Key_Enter, Qt.Key_Space) and self.review.rounds:
            self.clicked.emit()
        else:
            super().keyPressEvent(event)

    def enterEvent(self, event) -> None:  # noqa: N802
        self.update()

    def leaveEvent(self, event) -> None:  # noqa: N802
        self.update()

    def mouseMoveEvent(self, event) -> None:  # noqa: N802
        pos = event.position()
        hit = next((c for c, at in self._spots() if math.hypot(at.x() - pos.x(), at.y() - pos.y()) < self.R), None)
        self.setToolTip(unit_tip(self.catalog, hit) if hit else "")

    def paintEvent(self, event) -> None:  # noqa: N802
        t = self.theme
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setFont(t.font("kai", 19))
        p.setPen(t.color("up" if self.review.game.place <= 4 else "fog"))
        p.drawText(QRectF(PAD, 5, 70, 26), Qt.AlignLeft | Qt.AlignVCenter, self.title)
        p.setFont(t.font("ui", 12))
        p.setPen(t.color("dim"))
        p.drawText(QRectF(PAD + 66, 7, self.NAME_W - 70, 24), Qt.AlignLeft | Qt.AlignVCenter, self.when[:11])
        p.setPen(t.color("fog"))
        sub = self.comp or self.when[13:]
        p.drawText(QRectF(PAD, 33, self.NAME_W - 10, 20), Qt.AlignLeft | Qt.AlignVCenter,
                   QFontMetrics(p.font()).elidedText(sub, Qt.ElideRight, self.NAME_W - 10))
        for cell, at in self._spots():
            paint_unit(p, t, self.icons, self.catalog, at, self.R, cell, 12.0)
        if self.review.rounds:
            hot = self.underMouse() or self.hasFocus()
            paint_chevron(p, QPointF(self.width() - 11, 27), self.opened, t.color("accent" if hot else "dim"))
        p.end()


class OfferLine(QWidget):
    """一次选海克斯：三个名字，选中的那个高亮，点一下可以改。"""

    picked = Signal(float, str)

    def __init__(self, theme: Theme, catalog: Catalog, offer: Offer) -> None:
        super().__init__()
        self.offer = offer
        lay = QHBoxLayout(self)
        lay.setContentsMargins(PAD, 0, PAD, 0)
        lay.setSpacing(4)
        stage = label(offer.stage or "海克斯", "faint")
        stage.setFixedWidth(46)
        lay.addWidget(stage)
        self.buttons: list[QPushButton] = []
        for augment in offer.choices:
            b = QPushButton(self._name(catalog, augment) if augment else "没认出来")
            b.setProperty("kind", "seg")
            b.setCheckable(True)
            b.setChecked(bool(augment) and augment == offer.picked)
            b.setEnabled(bool(augment))
            b.setCursor(Qt.PointingHandCursor)
            b.setToolTip(catalog.augments[augment].text if augment in catalog.augments else "")
            b.clicked.connect(lambda _=False, a=augment: self.picked.emit(offer.at, a))
            self.buttons.append(b)
            lay.addWidget(b)
        hint = "" if offer.confirmed else "猜的" if offer.picked else "没记到选了哪张，点一下补上"
        self.hint = label(hint, "faint")
        lay.addSpacing(6)
        lay.addWidget(self.hint)
        lay.addStretch(1)
        if offer.rerolled:
            self.setToolTip("刷新掉的：" + "、".join(self._name(catalog, a) for a in offer.rerolled))

    @staticmethod
    def _name(catalog: Catalog, augment: str) -> str:
        return catalog.augments[augment].name if augment in catalog.augments else augment


class GameCard(QWidget):
    picked = Signal(float, str)
    toggled = Signal(str, bool)  # 哪一局、展开还是收起来

    def __init__(self, theme: Theme, icons: IconCache | None, catalog: Catalog, review: Review, opened: bool = False) -> None:
        super().__init__()
        self.review = review
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 6, 0, 8)
        lay.setSpacing(2)
        self.line = GameLine(theme, icons, catalog, review)
        lay.addWidget(self.line)
        self.chart = RoundChart(theme, review.rounds) if review.rounds else None
        if self.chart is not None:
            lay.addWidget(self.chart)
            self.line.clicked.connect(self._toggle)
            self._show_chart(opened)
        self.offers = [OfferLine(theme, catalog, o) for o in review.offers]
        for line in self.offers:
            line.picked.connect(self.picked)
            lay.addWidget(line)

    def _show_chart(self, on: bool) -> None:
        self.chart.setVisible(on)
        self.line.set_opened(on)

    def _toggle(self) -> None:
        self._show_chart(not self.line.opened)
        self.toggled.emit(self.review.game.id, self.line.opened)


class AugmentScore(QWidget):
    """一个自己选过的海克斯：选过几局、平均第几名。局数少时明说看不出好坏。"""

    def __init__(self, theme: Theme, icons: IconCache | None, catalog: Catalog, r: AugmentRecord) -> None:
        super().__init__()
        a = catalog.augments[r.augment]
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(10)
        icon = HexIcon(theme, icons, 40, zoom=1.0)
        icon.set_icon(a.icon, a.name, f"rarity:{RARITY.get(a.tier, 'silver')}")
        icon.setToolTip(a.text)
        lay.addWidget(icon)
        text = QVBoxLayout()
        text.setSpacing(1)
        name = label(a.name)
        name.setFont(theme.font("ui", 14, QFont.DemiBold))
        text.addWidget(name)
        verdict = f"比自己平均 {gain_text(r.gain)}" if r.enough else "局数还少，看不出好坏"
        text.addWidget(label(f"{r.games} 局，平均第 {r.avg:.1f} 名；{verdict}", "muted"))
        lay.addLayout(text, 1)
