"""队友和对手最近的战绩：页面里的一列，和悬浮面板里的小列表。

每一局的输赢画成一个小方块，实心是赢、空心是输，左边最新。不用红绿色：红绿只表示胜率变高变低。
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Sequence

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QFont, QFontMetrics, QPainter, QPen
from PySide6.QtWidgets import QSizePolicy

from hexaram.data.icon_urls import champion_icon_url
from hexaram.services.players import PlayerRow
from hexaram.ui.icons import IconCache
from hexaram.ui.theme import Theme
from hexaram.ui.widgets.icons import IconWidget, paint_hex_icon
from hexaram.ui.wording import champion_record_text, kda_text, player_text, record_text


@dataclass(frozen=True)
class PlayerLine:
    row: PlayerRow
    hero: str  # 这一局用的英雄叫什么；还没定下来时为空


def marks_width(count: int, size: float, gap: float) -> float:
    return count * size + max(0, count - 1) * gap


def paint_marks(p: QPainter, theme: Theme, x: float, cy: float, marks: Sequence[bool], size: float, gap: float) -> None:
    for i, won in enumerate(marks):
        box = QRectF(x + i * (size + gap), cy - size / 2, size, size)
        if won:
            p.fillRect(box, theme.color("chalk"))
        else:
            p.setPen(QPen(theme.color("dim"), 1))
            p.setBrush(Qt.NoBrush)
            p.drawRect(box.adjusted(0.5, 0.5, -0.5, -0.5))


class _Players(IconWidget):
    """两种列表共用：放几行、画头像、画一段放不下就省略的字。"""

    ROW_H, ICON_R, TOP = 30, 11, 0

    def __init__(self, theme: Theme, icons: IconCache | None) -> None:
        super().__init__(theme, icons)
        self.lines: list[PlayerLine] = []
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)

    def set_lines(self, lines: list[PlayerLine]) -> None:
        self.lines = lines
        self.setFixedHeight(self.TOP + len(lines) * self.ROW_H)
        self.update()

    def _icon(self, p: QPainter, line: PlayerLine, y: float) -> None:
        r, url = self.ICON_R, champion_icon_url(line.row.champion) if line.row.champion else ""
        paint_hex_icon(p, self.theme, self.icons, url, QPointF(r + 2, y + self.ROW_H / 2), r, line.hero, zoom=1.1)

    def _text(self, p: QPainter, box: QRectF, text: str, px: int, color: str, bold: bool = False,
              right: bool = False) -> None:
        font = self.theme.font("ui", px, QFont.DemiBold if bold else QFont.Normal)
        p.setFont(font)
        p.setPen(self.theme.color(color))
        p.drawText(box, (Qt.AlignRight if right else Qt.AlignLeft) | Qt.AlignVCenter,
                   QFontMetrics(font).elidedText(text, Qt.ElideRight, int(box.width())))


class PlayerList(_Players):
    """悬浮面板里的：每人一行，左边名字，右边打了几局、赢了几局。roomy 时分成两行，再画最近几局的输赢。"""

    MARK, MARK_GAP, MARKS_W = 7, 3, 240  # 比 MARKS_W 窄就不画输赢了，名字要紧

    def __init__(self, theme: Theme, icons: IconCache | None, roomy: bool = False) -> None:
        super().__init__(theme, icons)
        self.roomy = roomy
        self.ROW_H, self.ICON_R = (44, 15) if roomy else (30, 11)

    def record_room(self) -> int:
        """右边（分成两行时是下面）写战绩的地方有多宽。"""
        left = 2 * self.ICON_R + 10
        return self.width() - left if self.roomy else int((self.width() - left) * 0.56)

    def paintEvent(self, event) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        left, room = 2 * self.ICON_R + 10, self.record_room()
        for i, line in enumerate(self.lines):
            y, row = i * self.ROW_H, line.row
            self._icon(p, line, y)
            name, record = player_text(row), record_text(row, short=True)
            color = "chalk" if row.name else "dim"
            quiet = "chalk" if row.form is not None and row.form.mayhem else "fog"
            if not self.roomy:
                name_w = self.width() - left - (room if record else 0)
                self._text(p, QRectF(left, y, name_w - 6, self.ROW_H), name, 13, color)
                self._text(p, QRectF(self.width() - room, y, room, self.ROW_H), record, 12, quiet, right=True)
                continue
            marks = row.form.marks if row.form is not None and self.width() >= self.MARKS_W else ()
            marks_w = marks_width(len(marks), self.MARK, self.MARK_GAP)
            paint_marks(p, self.theme, self.width() - marks_w, y + 14, marks, self.MARK, self.MARK_GAP)
            name_h = 24 if record else self.ROW_H
            self._text(p, QRectF(left, y + (3 if record else 0), self.width() - left - marks_w - 8, name_h), name, 13, color, True)
            self._text(p, QRectF(left, y + 22, room, 20), record, 12, quiet)
        p.end()


class PlayerTable(_Players):
    """页面里的一列：标题在上面，每人三行字。"""

    ROW_H, ICON_R, TOP = 74, 21, 36
    LEFT, MARK, MARK_GAP, MARKS_W = 58, 8, 3, 116

    def __init__(self, theme: Theme, icons: IconCache | None, title: str) -> None:
        super().__init__(theme, icons)
        self.title = title
        self.setMinimumWidth(self.LEFT + 270)

    def record_width(self, line: PlayerLine) -> int:
        return QFontMetrics(self.theme.font("ui", 14, QFont.DemiBold)).horizontalAdvance(record_text(line.row)) + 2

    def paintEvent(self, event) -> None:  # noqa: N802
        t, w = self.theme, self.width()
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        self._text(p, QRectF(0, 0, w, self.TOP - 6), self.title, 15, "chalk", True)
        for i, line in enumerate(self.lines):
            y, row = self.TOP + i * self.ROW_H, line.row
            p.setPen(QPen(t.color("hair"), 1))
            p.drawLine(QPointF(0, y - 0.5), QPointF(w, y - 0.5))
            self._icon(p, line, y)
            record_w = self.record_width(line)
            text_h = 22 if row.form is not None else self.ROW_H - 18  # 没有战绩的只有一行，放在中间
            self._text(p, QRectF(self.LEFT, y + 9, w - self.LEFT - record_w - 10, text_h), player_text(row), 14,
                       "chalk" if row.name else "dim")
            self._text(p, QRectF(w - record_w, y + 9, record_w, text_h), record_text(row), 14,
                       "chalk" if row.form is not None and row.form.mayhem else "fog", row.form is not None, True)
            if row.form is None:
                continue
            self._text(p, QRectF(self.LEFT, y + 30, w - self.LEFT - self.MARKS_W, 18), kda_text(row.form), 12, "fog")
            marks_w = marks_width(len(row.form.marks), self.MARK, self.MARK_GAP)
            paint_marks(p, t, w - marks_w, y + 40, row.form.marks, self.MARK, self.MARK_GAP)
            self._text(p, QRectF(self.LEFT, y + 48, w - self.LEFT, 18), champion_record_text(row.form, line.hero), 12, "dim")
        p.end()
