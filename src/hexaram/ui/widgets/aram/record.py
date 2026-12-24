"""自己的战绩：英雄、海克斯各一列，每行是打了几局、自己的胜率、大家的胜率。"""

from __future__ import annotations

from dataclasses import dataclass

from PySide6.QtCore import QPointF, QRect, QRectF, Qt
from PySide6.QtGui import QFont, QFontMetrics, QPainter, QPen
from PySide6.QtWidgets import QSizePolicy, QToolTip, QVBoxLayout, QWidget

from hexaram.engine.my_record import Tally
from hexaram.ui.icons import IconCache
from hexaram.ui.theme import Theme
from hexaram.ui.widgets.basic import link_button
from hexaram.ui.widgets.icons import IconWidget, paint_hex_icon

TOP = 12  # 默认只列打得最多的几个，其余点「显示全部」


@dataclass(frozen=True)
class RecordLine:
    tally: Tally
    name: str
    icon: str
    rarity: str = ""  # 海克斯的稀有度；英雄没有

    @property
    def tip(self) -> str:
        t = self.tally
        lines = [self.name, f"{t.wins} 胜 {t.games - t.wins} 负，{t.games} 局光靠运气就能上下差 {t.swing:.0%}"]
        if t.usual is not None:
            lines.append(("用同样的英雄拿它" if self.rarity else "用这个英雄") + f"，大家的胜率是 {t.usual:.1%}")
        return "\n".join(lines)


class RecordList(IconWidget):
    ROW_H, HEAD_H, NAME_X = 40, 34, 36
    COLS = (("局数", 52), ("我的胜率", 74), ("大家", 66))

    def __init__(self, theme: Theme, icons: IconCache | None, title: str) -> None:
        super().__init__(theme, icons)
        self.title = title
        self.lines: list[RecordLine] = []
        self.setMinimumWidth(self.NAME_X + 130 + sum(w for _, w in self.COLS))
        self.setMouseTracking(True)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)

    def set_lines(self, lines: list[RecordLine]) -> None:
        self.lines = lines
        self.setFixedHeight(self.HEAD_H + len(lines) * self.ROW_H)
        self.update()

    def name_width(self) -> int:
        return self.width() - self.NAME_X - sum(w for _, w in self.COLS)

    def mouseMoveEvent(self, event) -> None:  # noqa: N802
        i = int((event.position().y() - self.HEAD_H) // self.ROW_H)
        if 0 <= i < len(self.lines):
            QToolTip.showText(event.globalPosition().toPoint(), self.lines[i].tip, self)
        else:
            QToolTip.hideText()

    def paintEvent(self, event) -> None:  # noqa: N802
        t = self.theme
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        right = self.width() - sum(w for _, w in self.COLS)
        p.setFont(t.font("ui", 15, QFont.DemiBold))
        p.setPen(t.color("chalk"))
        p.drawText(QRectF(0, 0, right, self.HEAD_H - 6), Qt.AlignLeft | Qt.AlignVCenter, self.title)
        p.setFont(t.font("ui", 12))
        p.setPen(t.color("dim"))
        x = right
        for caption, w in self.COLS:
            p.drawText(QRectF(x, 0, w, self.HEAD_H - 6), Qt.AlignRight | Qt.AlignVCenter, caption)
            x += w
        for i, line in enumerate(self.lines):
            y = self.HEAD_H + i * self.ROW_H
            if event.rect().intersects(QRect(0, y - 1, self.width(), self.ROW_H + 1)):
                p.setPen(QPen(t.color("hair"), 1))
                p.drawLine(QPointF(0, y - 0.5), QPointF(self.width(), y - 0.5))
                self._paint_line(p, line, y, right)
        p.end()

    def _paint_line(self, p: QPainter, line: RecordLine, y: int, right: float) -> None:
        t, tally = self.theme, line.tally
        ring, look = None, {}
        if line.rarity:  # 海克斯图标是浅色线条，要放在深色底上
            ring, look = t.rarity_color(line.rarity), {"zoom": 0.86, "fill": t.hud().color("deck")}
        paint_hex_icon(p, t, self.icons, line.icon, QPointF(14, y + self.ROW_H / 2), 13, line.name, ring, 1.3, **look)
        p.setFont(t.font("ui", 14))
        p.setPen(t.color("chalk"))
        room = self.name_width() - 6
        p.drawText(QRectF(self.NAME_X, y, room, self.ROW_H), Qt.AlignLeft | Qt.AlignVCenter,
                   QFontMetrics(p.font()).elidedText(line.name, Qt.ElideRight, room))
        rate_color = "chalk" if tally.enough else "fog"  # 局数少的不突出，免得把运气当成规律
        cells = ((f"{tally.games}", 13, QFont.Normal, "fog"), (f"{tally.rate:.0%}", 15, QFont.DemiBold, rate_color),
                 ("" if tally.usual is None else f"{tally.usual:.1%}", 13, QFont.Normal, "dim"))
        x = right
        for (text, px, weight, color), (_, w) in zip(cells, self.COLS):
            p.setFont(t.font("num", px, weight))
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
        self.btn_all = link_button()
        self.btn_all.clicked.connect(self._toggle)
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
