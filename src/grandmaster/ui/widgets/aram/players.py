"""队友和对手最近的战绩：页面里的一列，和悬浮面板里的小列表。

每一局的输赢画成一个小方块，实心是赢、空心是输，左边最新。不用红绿色：红绿只表示胜率变高变低。
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Sequence

from PySide6.QtCore import QRectF
from PySide6.QtGui import QFontMetrics, QPainter
from PySide6.QtWidgets import QSizePolicy

from grandmaster.data.icon_urls import champion_icon_url
from grandmaster.services.aram.players import PlayerRow
from grandmaster.ui.icons import IconCache
from grandmaster.ui.theme import Theme
from grandmaster.ui.theme.shapes import fill, frame
from grandmaster.ui.widgets.aram.wording import champion_record_text, kda_text, player_text, record_text
from grandmaster.ui.widgets.basic import paint_text
from grandmaster.ui.widgets.icons import IconWidget, paint_icon


@dataclass(frozen=True)
class PlayerLine:
    row: PlayerRow
    hero: str  # 这一局用的英雄叫什么；还没定下来时为空


def marks_width(count: int, size: int, gap: int) -> int:
    return count * size + max(0, count - 1) * gap


def paint_marks(p: QPainter, theme: Theme, x: float, y: float, marks: Sequence[bool], size: int, gap: int) -> None:
    """一排输赢，左上角在 (x, y)。"""
    for i, won in enumerate(marks):
        at = x + i * (size + gap)
        if won:
            fill(p, at, y, size, size, theme.color("ink"))
        else:
            frame(p, QRectF(at, y, size, size), theme.color("ink-3"))


class _Players(IconWidget):
    """两种列表共用：放几行、画头像。"""

    ROW_H, FACE, TOP = 30, 22, 0

    def __init__(self, theme: Theme, icons: IconCache | None) -> None:
        super().__init__(theme, icons)
        self.lines: list[PlayerLine] = []
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)

    def set_lines(self, lines: list[PlayerLine]) -> None:
        self.lines = lines
        self.setFixedHeight(self.TOP + len(lines) * self.ROW_H)
        self.update()

    def _face(self, p: QPainter, line: PlayerLine, y: float) -> None:
        url = champion_icon_url(line.row.champion) if line.row.champion else ""
        paint_icon(p, self.theme, self.icons, url, QRectF(0, y + (self.ROW_H - self.FACE) // 2, self.FACE, self.FACE), line.hero)


class PlayerList(_Players):
    """悬浮面板里的：每人一行，左边名字，右边打了几局、赢了几局。roomy 时分成两行，再画最近几局的输赢。"""

    MARK, MARK_GAP, MARKS_W = 7, 3, 240  # 比 MARKS_W 窄就不画输赢了，名字要紧

    def __init__(self, theme: Theme, icons: IconCache | None, roomy: bool = False) -> None:
        super().__init__(theme, icons)
        self.roomy = roomy
        self.ROW_H, self.FACE = (46, 32) if roomy else (30, 22)
        self.left = self.FACE + 10

    def record_room(self) -> int:
        """右边（分成两行时是下面）写战绩的地方有多宽。"""
        return self.width() - self.left if self.roomy else int((self.width() - self.left) * 0.56)

    def paintEvent(self, event) -> None:  # noqa: N802
        t, w, left, room = self.theme, self.width(), self.left, self.record_room()
        p = QPainter(self)
        for i, line in enumerate(self.lines):
            y, row = i * self.ROW_H, line.row
            self._face(p, line, y)
            name, record = player_text(row), record_text(row, short=True)
            color = "ink" if row.name else "fig-cap-ink"
            told = "ink" if row.form is not None and row.form.mayhem else "ink-2"
            if not self.roomy:
                name_w = w - left - (room if record else 0)
                paint_text(p, t, QRectF(left, y, name_w - 6, self.ROW_H), name, "note", color)
                paint_text(p, t, QRectF(w - room, y, room, self.ROW_H), record, "small", told, right=True)
                continue
            marks = row.form.marks if row.form is not None and w >= self.MARKS_W else ()
            marks_w = marks_width(len(marks), self.MARK, self.MARK_GAP)
            paint_marks(p, t, w - marks_w, y + 11, marks, self.MARK, self.MARK_GAP)
            name_box = QRectF(left, y + (4 if record else 0), w - left - marks_w - 8, 22 if record else self.ROW_H)
            paint_text(p, t, name_box, name, "note", color, weight=600)
            paint_text(p, t, QRectF(left, y + 24, room, 18), record, "small", told)
        p.end()


class PlayerTable(_Players):
    """页面里的一列：标题在上面，每人三行字。"""

    ROW_H, FACE, TOP = 76, 44, 34
    LEFT, MARK, MARK_GAP, MARKS_W = 58, 8, 3, 116

    def __init__(self, theme: Theme, icons: IconCache | None, title: str) -> None:
        super().__init__(theme, icons)
        self.title = title
        self.setMinimumWidth(self.LEFT + 270)

    def record_width(self, line: PlayerLine) -> int:
        return QFontMetrics(self.theme.font("strong")).horizontalAdvance(record_text(line.row)) + 2

    def paintEvent(self, event) -> None:  # noqa: N802
        t, w = self.theme, self.width()
        p = QPainter(self)
        paint_text(p, t, QRectF(0, 0, w, self.TOP - 10), self.title, "section-label", "ink")
        for i, line in enumerate(self.lines):
            y, row = self.TOP + i * self.ROW_H, line.row
            fill(p, 0, y, w, 1, t.color("line-soft"))
            self._face(p, line, y)
            record_w = self.record_width(line)
            text_h = 22 if row.form is not None else self.ROW_H - 18  # 没有战绩的只有一行，放在中间
            paint_text(p, t, QRectF(self.LEFT, y + 10, w - self.LEFT - record_w - 10, text_h), player_text(row), "cell",
                       "ink" if row.name else "fig-cap-ink")
            paint_text(p, t, QRectF(w - record_w, y + 10, record_w, text_h), record_text(row), "strong",
                       "ink" if row.form is not None and row.form.mayhem else "ink-2",
                       weight=600 if row.form is not None else 400, right=True)
            if row.form is None:
                continue
            paint_text(p, t, QRectF(self.LEFT, y + 31, w - self.LEFT - self.MARKS_W, 18), kda_text(row.form), "small", "ink-2")
            marks_w = marks_width(len(row.form.marks), self.MARK, self.MARK_GAP)
            paint_marks(p, t, w - marks_w, y + 37, row.form.marks, self.MARK, self.MARK_GAP)
            paint_text(p, t, QRectF(self.LEFT, y + 49, w - self.LEFT, 18), champion_record_text(row.form, line.hero),
                       "small", "fig-cap-ink")
        p.end()
