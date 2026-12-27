"""自己的战绩：英雄、海克斯各一列，每行是打了几局、自己的胜率、大家的胜率。"""

from __future__ import annotations

from dataclasses import dataclass

from PySide6.QtCore import QRect, QRectF, Qt
from PySide6.QtGui import QFontMetrics, QPainter
from PySide6.QtWidgets import QSizePolicy, QToolTip, QVBoxLayout, QWidget

from grandmaster.data.aram import RARITY_LABELS
from grandmaster.engine.aram.my_record import Tally
from grandmaster.ui.icons import IconCache
from grandmaster.ui.theme import Theme
from grandmaster.ui.theme.shapes import fill
from grandmaster.ui.widgets.aram.wording import augment_tip
from grandmaster.ui.widgets.basic import link_button
from grandmaster.ui.widgets.icons import IconWidget, paint_augment, paint_icon
from grandmaster.ui.widgets.prose import fold

TOP = 12  # 默认只列打得最多的几个，其余点「显示全部」


@dataclass(frozen=True)
class RecordLine:
    tally: Tally
    name: str
    icon: str
    rarity: str = ""  # 海克斯的稀有度；英雄没有
    effect: str = ""  # 海克斯的说明

    @property
    def tip(self) -> str:
        t = self.tally
        lines = [f"{t.wins} 胜 {t.games - t.wins} 负，{t.games} 局光靠运气就能上下差 {t.swing:.0%}"]
        if t.usual is not None:
            lines.append(("用同样的英雄拿它" if self.rarity else "用这个英雄") + f"，大家的胜率是 {t.usual:.1%}")
        return augment_tip(self.name, self.effect, *lines)


class RecordList(IconWidget):
    ROW_H, HEAD_H, ICON, NAME_X = 40, 36, 26, 38
    COLS = (("局数", 52), ("我的胜率", 76), ("大家", 66))

    def __init__(self, theme: Theme, icons: IconCache | None, title: str) -> None:
        super().__init__(theme, icons)
        self.title = title
        self.lines: list[RecordLine] = []
        self._hover = -1
        self.setMinimumWidth(self.NAME_X + 130 + sum(w for _, w in self.COLS))
        self.setMouseTracking(True)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)

    def set_lines(self, lines: list[RecordLine]) -> None:
        self.lines = lines
        self.setFixedHeight(self.HEAD_H + len(lines) * self.ROW_H)
        self.update()

    def name_width(self) -> int:
        return self.width() - self.NAME_X - sum(w for _, w in self.COLS)

    def _point(self, i: int) -> None:
        if i != self._hover:
            self._hover = i
            self.update()

    def leaveEvent(self, event) -> None:  # noqa: N802
        self._point(-1)

    def mouseMoveEvent(self, event) -> None:  # noqa: N802
        i = int((event.position().y() - self.HEAD_H) // self.ROW_H)
        if 0 <= i < len(self.lines):
            self._point(i)
            QToolTip.showText(event.globalPosition().toPoint(), fold(self.lines[i].tip, self.theme.font("note")), self)
        else:
            self._point(-1)
            QToolTip.hideText()

    def paintEvent(self, event) -> None:  # noqa: N802
        t = self.theme
        p = QPainter(self)
        right = self.width() - sum(w for _, w in self.COLS)
        p.setFont(t.font("section-label"))
        p.setPen(t.color("ink"))
        p.drawText(QRectF(0, 0, right, self.HEAD_H - 8), Qt.AlignLeft | Qt.AlignVCenter, self.title)
        p.setFont(t.font("fig-meta"))
        p.setPen(t.color("fig-cap-ink"))
        x = right
        for caption, w in self.COLS:
            p.drawText(QRectF(x, 0, w, self.HEAD_H - 8), Qt.AlignRight | Qt.AlignVCenter, caption)
            x += w
        for i, line in enumerate(self.lines):
            y = self.HEAD_H + i * self.ROW_H
            if event.rect().intersects(QRect(0, y - 1, self.width(), self.ROW_H + 1)):
                fill(p, 0, y - 1, self.width(), 1, t.color("line-soft"))
                if i == self._hover:
                    fill(p, 0, y, self.width(), self.ROW_H - 1, t.color("hover-row"))
                self._paint_line(p, line, y, right)
        p.end()

    def _paint_line(self, p: QPainter, line: RecordLine, y: int, right: float) -> None:
        t, tally = self.theme, line.tally
        paint = paint_augment if line.rarity else paint_icon
        paint(p, t, self.icons, line.icon, QRectF(0, y + (self.ROW_H - self.ICON) // 2, self.ICON, self.ICON), line.name)
        p.setFont(t.font("cell"))
        p.setPen(t.color("ink"))
        fm, room = QFontMetrics(p.font()), self.name_width() - 6
        p.drawText(QRectF(self.NAME_X, y, room, self.ROW_H), Qt.AlignLeft | Qt.AlignVCenter,
                   fm.elidedText(line.name, Qt.ElideRight, room))
        p.setPen(t.color("fig-cap-ink"))
        rarity, used = RARITY_LABELS.get(line.rarity, ""), fm.horizontalAdvance(line.name) + 10
        p.setFont(t.font("small"))
        if rarity and used + QFontMetrics(p.font()).horizontalAdvance(rarity) <= room:  # 名字太长时不写，免得挤
            p.drawText(QRectF(self.NAME_X + used, y, room, self.ROW_H), Qt.AlignLeft | Qt.AlignVCenter, rarity)
        rate_color = "ink" if tally.enough else "fig-cap-ink"  # 局数少的不突出，免得把运气当成规律
        cells = ((f"{tally.games}", 13, "ink-2"), (f"{tally.rate:.0%}", 15, rate_color),
                 ("" if tally.usual is None else f"{tally.usual:.1%}", 13, "fig-cap-ink"))
        x = right
        for (text, px, color), (_, w) in zip(cells, self.COLS):
            p.setFont(t.font("data", px))
            p.setPen(t.color(color))
            p.drawText(QRectF(x, y, w, self.ROW_H), Qt.AlignRight | Qt.AlignVCenter, text)
            x += w


class RecordColumn(QWidget):
    """一列加上下面的「显示全部」。"""

    def __init__(self, theme: Theme, icons: IconCache | None, title: str) -> None:
        super().__init__()
        self.lines: list[RecordLine] = []
        self.expanded = False
        self.list = RecordList(theme, icons, title)
        self.btn_all = link_button("", self._toggle)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(6)
        lay.addWidget(self.list)
        lay.addWidget(self.btn_all, 0, Qt.AlignLeft)

    def set_lines(self, lines: list[RecordLine]) -> None:
        self.lines = lines
        extra = len(lines) > TOP + 2  # 只多出一两个时直接列完
        self.list.set_lines(lines if self.expanded or not extra else lines[:TOP])
        self.btn_all.setVisible(extra)
        self.btn_all.setText(f"只看打得最多的 {TOP} 个" if self.expanded else f"显示全部 {len(lines)} 个")

    def _toggle(self) -> None:
        self.expanded = not self.expanded
        self.set_lines(self.lines)
