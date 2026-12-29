"""自己的云顶对局：一局一行（名次、阵容），下面是每个回合的金币、等级、血量，和每次选海克斯时给了什么、选了哪张。"""

from __future__ import annotations

import time
from pathlib import Path

from PySide6.QtCore import QPointF, QRectF, QSize, Qt, QUrl, Signal
from PySide6.QtGui import QDesktopServices, QFontMetrics, QPainter, QPixmap
from PySide6.QtWidgets import QHBoxLayout, QPushButton, QSizePolicy, QVBoxLayout, QWidget

from grandmaster.data.tft import Catalog
from grandmaster.data.tft.journal import Offer
from grandmaster.data.tft.shots import Shot
from grandmaster.engine.tft.review import AugmentRecord, Review
from grandmaster.engine.tft.table import queue_name
from grandmaster.ui.icons import IconCache
from grandmaster.ui.theme import Theme
from grandmaster.ui.theme.pixels import CHECK, paint_pixels
from grandmaster.ui.theme.shapes import fill, frame, paint_arrow, paint_focus, paint_row_focus
from grandmaster.ui.widgets.basic import label
from grandmaster.ui.widgets.icons import IconWidget, Portrait
from grandmaster.ui.widgets.prose import fold
from grandmaster.ui.widgets.tft.rounds import RoundChart
from grandmaster.ui.widgets.tft.table import CHEVRON
from grandmaster.ui.widgets.tft.units import UnitCell, paint_unit, unit_tip
from grandmaster.ui.widgets.tft.wording import gain_text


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
    """第几名、打的哪套阵容、什么时候，右边是最后的盘面。记到了每个回合的，点一下展开。"""

    clicked = Signal()
    H, NAME_W, TOP, FACE, STEP = 82, 180, 12, 34, 46

    def __init__(self, theme: Theme, icons: IconCache | None, catalog: Catalog, review: Review) -> None:
        super().__init__(theme, icons)
        self.catalog, self.review = catalog, review
        self.cells = unit_cells(review, catalog)
        game = review.game
        self.when = time.strftime("%Y-%m-%d %H:%M", time.localtime(game.end))
        self.title = f"第 {game.place} 名"
        self.sub = f"{review.comp.name}（{review.comp.tier} 档）" if review.comp else queue_name(game.queue)
        self.opened = False
        if review.rounds:
            self.setCursor(Qt.PointingHandCursor)
            self.setFocusPolicy(Qt.TabFocus)
        self.setFixedHeight(self.H)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.setMouseTracking(True)
        self.setAccessibleName(f"{self.when}，{self.title}，{self.sub}")

    def _spots(self) -> list[tuple[UnitCell, QRectF]]:
        room = self.width() - self.NAME_W - (CHEVRON if self.review.rounds else 0)
        step = min(self.STEP, room / max(1, len(self.cells)))
        return [(c, QRectF(round(self.NAME_W + step * i), self.TOP, self.FACE, self.FACE)) for i, c in enumerate(self.cells)]

    def set_opened(self, on: bool) -> None:
        self.opened = on
        self.update()

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.LeftButton and self.review.rounds:
            self.clicked.emit()

    def keyPressEvent(self, event) -> None:
        if event.key() in (Qt.Key_Return, Qt.Key_Enter, Qt.Key_Space) and self.review.rounds:
            self.clicked.emit()
        else:
            super().keyPressEvent(event)

    def enterEvent(self, event) -> None:
        self.update()

    def leaveEvent(self, event) -> None:
        self.update()

    def mouseMoveEvent(self, event) -> None:
        hit = next((cell for cell, box in self._spots() if box.contains(event.position())), None)
        self.setToolTip(unit_tip(self.catalog, hit) if hit else "")

    def paintEvent(self, event) -> None:
        t, room = self.theme, self.NAME_W - 14
        p = QPainter(self)
        p.setFont(t.font("row-title", 16))
        p.setPen(t.color("ink" if self.review.game.place <= 4 else "fig-cap-ink"))  # 前四名写得深，后四名退一步
        p.drawText(QRectF(0, self.TOP - 3, room, 24), Qt.AlignLeft | Qt.AlignVCenter, self.title)
        p.setFont(t.font("small"))
        p.setPen(t.color("ink-2"))
        p.drawText(QRectF(0, self.TOP + 21, room, 18), Qt.AlignLeft | Qt.AlignVCenter,
                   QFontMetrics(p.font()).elidedText(self.sub, Qt.ElideRight, room))
        p.setFont(t.font("micro"))
        p.setPen(t.color("fig-cap-ink"))
        p.drawText(QRectF(0, self.TOP + 41, room, 16), Qt.AlignLeft | Qt.AlignVCenter, self.when)
        for cell, box in self._spots():
            paint_unit(p, t, self.icons, self.catalog, box, cell, 12)
        if self.review.rounds:
            paint_arrow(p, QPointF(self.width() - 9, self.TOP + self.FACE / 2), "up" if self.opened else "down",
                        t.color("ink" if self.underMouse() or self.opened else "ink-3"))
        if self.hasFocus():
            paint_row_focus(p, t, self.width(), self.H)
        p.end()


class Choice(QPushButton):
    """几个里选的一个：选中的前面打勾，墨色更深。"""

    MARK_W = 14

    def __init__(self, theme: Theme, text: str) -> None:
        super().__init__(text)
        self.theme = theme
        self.setCheckable(True)
        self.setCursor(Qt.PointingHandCursor)
        self.setFocusPolicy(Qt.TabFocus)

    def sizeHint(self) -> QSize:
        return QSize(self.MARK_W + QFontMetrics(self.theme.font("note")).horizontalAdvance(self.text()) + 4, 24)

    def paintEvent(self, event) -> None:
        t, h = self.theme, self.height()
        name = "ink-4" if not self.isEnabled() else "ink" if self.isChecked() else "ink-2" if self.underMouse() else "fig-cap-ink"
        p = QPainter(self)
        if self.isChecked():
            paint_pixels(p, 1, h // 2 - 2, 1, CHECK, {"#": t.color("ink")})
        p.setFont(t.font("note"))
        p.setPen(t.color(name))
        text = QRectF(self.MARK_W, 0, self.width() - self.MARK_W, h)
        p.drawText(text, Qt.AlignLeft | Qt.AlignVCenter, self.text())
        if self.hasFocus():
            paint_focus(p, t, text.adjusted(0, 4, -4, -4))
        p.end()


class OfferLine(QWidget):
    """一次选海克斯：三个名字，选中的那个打勾，点一下可以改。"""

    picked = Signal(float, str)

    def __init__(self, theme: Theme, catalog: Catalog, offer: Offer) -> None:
        super().__init__()
        self.offer = offer
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(18)
        stage = label(f"{offer.stage} 选海克斯" if offer.stage else "选海克斯", "faint")
        stage.setFixedWidth(GameLine.NAME_W - Choice.MARK_W - lay.spacing())  # 名字和上面的头像左边对齐
        lay.addWidget(stage)
        self.buttons: list[Choice] = []
        for augment in offer.choices:
            b = Choice(theme, self._name(catalog, augment) if augment else "没认出来")
            b.setChecked(bool(augment) and augment == offer.picked)
            b.setEnabled(bool(augment))
            b.setToolTip(fold(catalog.augments[augment].text, theme.font("note")) if augment in catalog.augments else "")
            b.clicked.connect(lambda _=False, a=augment: self.picked.emit(offer.at, a))
            self.buttons.append(b)
            lay.addWidget(b)
        hint = "" if offer.confirmed else "猜的" if offer.picked else "没记到选了哪张，点一下补上"
        self.hint = label(hint, "faint")
        lay.addWidget(self.hint)
        lay.addStretch(1)
        if offer.rerolled:
            self.setToolTip("刷新掉的：" + "、".join(self._name(catalog, a) for a in offer.rerolled))

    @staticmethod
    def _name(catalog: Catalog, augment: str) -> str:
        return catalog.augments[augment].name if augment in catalog.augments else augment


class ShotThumb(QPushButton):
    """局内截下的一张小缩略图：角标写回合号，点一下用系统看图打开。"""

    W, H = 96, 54

    def __init__(self, theme: Theme, shot: Shot) -> None:
        super().__init__()
        self.theme = theme
        self.shot = shot
        self.path = Path(shot.file)
        self._pix = QPixmap(str(self.path)) if self.path.is_file() else QPixmap()
        if not self._pix.isNull():
            self._pix = self._pix.scaled(self.W, self.H, Qt.KeepAspectRatioByExpanding, Qt.SmoothTransformation)
        self.setFixedSize(self.W, self.H)
        self.setCursor(Qt.PointingHandCursor)
        self.setFocusPolicy(Qt.TabFocus)
        when = time.strftime("%H:%M:%S", time.localtime(shot.at))
        tip = f"{shot.stage} 截于 {when}" if shot.stage else f"截于 {when}"
        self.setToolTip(f"{tip}，点击打开原图" if self.path.is_file() else f"{tip}（图片已移走或删掉）")
        self.clicked.connect(self._open)

    def _open(self) -> None:
        if self.path.is_file():
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(self.path)))

    def paintEvent(self, event) -> None:
        t = self.theme
        p = QPainter(self)
        box = QRectF(0, 0, self.W, self.H)
        if not self._pix.isNull():
            sx = max(0, (self._pix.width() - self.W) // 2)
            sy = max(0, (self._pix.height() - self.H) // 2)
            p.drawPixmap(0, 0, self._pix, sx, sy, self.W, self.H)
        else:
            fill(p, 0, 0, self.W, self.H, t.color("panel-2"))
            p.setFont(t.font("micro"))
            p.setPen(t.color("fig-cap-ink"))
            p.drawText(box, Qt.AlignCenter, "图已移走")
        tag = self.shot.stage or time.strftime("%H:%M", time.localtime(self.shot.at))
        p.setFont(t.font("micro"))
        tw = QFontMetrics(p.font()).horizontalAdvance(tag) + 8
        badge = QRectF(2, self.H - 17, tw, 15)
        fill(p, badge.x(), badge.y(), badge.width(), badge.height(), t.color("bg", 220))
        p.setPen(t.color("ink"))
        p.drawText(badge, Qt.AlignCenter, tag)
        frame(p, box, t.color("ink" if self.underMouse() or self.hasFocus() else "line"))
        p.end()


class ShotLine(QWidget):
    """这一局里通过路飞截下的几张画面，和上面的海克斯行左边对齐。"""

    MAX_SHOWN = 6

    def __init__(self, theme: Theme, shots: tuple[Shot, ...]) -> None:
        super().__init__()
        self.shots = shots
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 6, 0, 0)
        lay.setSpacing(10)
        title = label(f"局内截图（{len(shots)}）", "faint")
        title.setFixedWidth(GameLine.NAME_W - lay.spacing())
        lay.addWidget(title, 0, Qt.AlignTop)
        self.thumbs = [ShotThumb(theme, s) for s in shots[:self.MAX_SHOWN]]
        for thumb in self.thumbs:
            lay.addWidget(thumb)
        if len(shots) > self.MAX_SHOWN:
            lay.addWidget(label(f"+{len(shots) - self.MAX_SHOWN}", "faint"), 0, Qt.AlignVCenter)
        lay.addStretch(1)


class GameCard(QWidget):
    picked = Signal(float, str)
    toggled = Signal(str, bool)  # 哪一局、展开还是收起来

    def __init__(self, theme: Theme, icons: IconCache | None, catalog: Catalog, review: Review, opened: bool = False) -> None:
        super().__init__()
        self.review = review
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 14)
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
        self.shot_line = ShotLine(theme, review.shots) if review.shots else None
        if self.shot_line is not None:
            lay.addWidget(self.shot_line)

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
        icon = Portrait(theme, icons, 40, augment=True, zoom=0.96)
        icon.set_icon(a.icon, a.name)
        icon.setToolTip(fold(a.text, theme.font("note")))
        lay.addWidget(icon)
        text = QVBoxLayout()
        text.setSpacing(1)
        text.addWidget(label(a.name, "strong"))
        verdict = f"比自己平均 {gain_text(r.gain)}" if r.enough else "局数还少，看不出好坏"
        text.addWidget(label(f"{r.games} 局，平均第 {r.avg:.1f} 名；{verdict}", "faint"))
        lay.addLayout(text, 1)
