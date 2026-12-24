"""赛后小结里一边的五个人：页面里的一列，和悬浮面板里的小列表。分高的在上面。

「C」这类说法写在小方框里，好的实心、差的空心，和输赢方块一个道理；不用红绿色，红绿只表示胜率变高变低。
"""

from __future__ import annotations

from dataclasses import dataclass

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QFont, QFontMetrics, QPainter, QPen
from PySide6.QtWidgets import QSizePolicy, QToolTip

from hexaram.data.icon_urls import champion_icon_url
from hexaram.engine.post_game import BRAVE, CARRY, Grade
from hexaram.ui.icons import IconCache
from hexaram.ui.theme import Theme
from hexaram.ui.widgets.basic import paint_text
from hexaram.ui.widgets.icons import IconWidget, paint_hex_icon
from hexaram.ui.wording import MARKS, reasons_text

MOST_SHARE = 0.5  # 横条画满是占全队一半


@dataclass(frozen=True)
class GradeLine:
    grade: Grade
    hero: str

    @property
    def fight(self) -> str:
        f = self.grade.fighter
        return f"{f.kills} / {f.deaths} / {f.assists}"


def mark_width(theme: Theme, mark: str, px: int) -> int:
    return QFontMetrics(theme.font("ui", px, QFont.DemiBold)).horizontalAdvance(MARKS[mark]) + px if mark else 0


def paint_mark(p: QPainter, theme: Theme, x: float, cy: float, mark: str, px: int) -> None:
    box = QRectF(x, cy - px * 0.75, mark_width(theme, mark, px), px * 1.5).adjusted(0.5, 0.5, -0.5, -0.5)
    good = mark in (CARRY, BRAVE)
    p.setPen(QPen(theme.color("chalk" if good else "dim"), 1))
    p.setBrush(theme.color("chalk") if good else Qt.NoBrush)
    p.drawRoundedRect(box, 3, 3)
    p.setBrush(Qt.NoBrush)
    p.setFont(theme.font("ui", px, QFont.DemiBold))
    p.setPen(theme.color("ink" if good else "chalk"))
    p.drawText(box, Qt.AlignCenter, MARKS[mark])


class _Grades(IconWidget):
    ICON_R, LEFT, SCORE_W = 11, 32, 40

    def __init__(self, theme: Theme, icons: IconCache | None) -> None:
        super().__init__(theme, icons)
        self.lines: list[GradeLine] = []
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)

    def _who(self, p: QPainter, line: GradeLine, y: float, h: float, middle: float, px: int, room: float) -> None:
        """头像、英雄名和后面的说法；自己那一行左边画一条竖线。"""
        grade, r = line.grade, self.ICON_R
        if grade.fighter.me:
            p.fillRect(QRectF(0, y + 6, 3, h - 12), self.theme.color("accent"))
        url = champion_icon_url(grade.fighter.champion)
        paint_hex_icon(p, self.theme, self.icons, url, QPointF(r + 8, y + h / 2), r, line.hero, zoom=1.1)
        mark_w = mark_width(self.theme, grade.mark, px - 3)
        font = self.theme.font("ui", px, QFont.DemiBold)
        name_w = min(room - mark_w - 6 * bool(mark_w), QFontMetrics(font).horizontalAdvance(line.hero) + 1)
        paint_text(p, self.theme, QRectF(self.LEFT, middle - px, name_w, 2 * px), line.hero, px, "chalk", True)
        if grade.mark:
            paint_mark(p, self.theme, self.LEFT + name_w + 6, middle, grade.mark, px - 3)


class GradeList(_Grades):
    """悬浮面板里的：每人一行，左边英雄，右边战绩和分数；有说法的下面再写一行为什么。"""

    ROW_H, WHY_H, FIGHT_W, LEFT, SCORE_W = 27, 17, 82, 36, 36

    def heights(self) -> list[int]:
        return [self.ROW_H + self.WHY_H * bool(line.grade.mark) for line in self.lines]

    def set_lines(self, lines: list[GradeLine]) -> None:
        self.lines = lines
        self.setFixedHeight(sum(self.heights()))
        self.update()

    def why_room(self) -> int:
        return self.width() - self.LEFT

    def paintEvent(self, event) -> None:  # noqa: N802
        t, w, y = self.theme, self.width(), 0
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        for line, h in zip(self.lines, self.heights()):
            fight_x = w - self.SCORE_W - self.FIGHT_W
            self._who(p, line, y, self.ROW_H, y + self.ROW_H / 2, 13, fight_x - self.LEFT - 4)
            paint_text(p, t, QRectF(fight_x, y, self.FIGHT_W, self.ROW_H), line.fight, 12, "fog", right=True, role="num")
            paint_text(p, t, QRectF(w - self.SCORE_W, y, self.SCORE_W, self.ROW_H), f"{line.grade.score:.1f}", 15, "chalk",
                       bool(line.grade.mark), True, "num")
            if line.grade.mark:
                paint_text(p, t, QRectF(self.LEFT, y + self.ROW_H - 4, self.why_room(), self.WHY_H),
                           reasons_text(line.grade, line.hero), 11, "fog")
            y += h
        p.end()


class GradeTable(_Grades):
    """页面里的一列：标题在上面；每人左边是英雄和战绩，中间两条横条，右边分数，下面一行写为什么。"""

    ROW_H, ICON_R, TOP = 86, 21, 38
    LEFT, SCORE_W, BARS_W, LABEL_W, PERCENT_W = 62, 46, 132, 32, 36

    def __init__(self, theme: Theme, icons: IconCache | None) -> None:
        super().__init__(theme, icons)
        self.title = self.caption = ""
        self.best = (0, 0)  # 十个人里伤害、承伤最高的各是多少，横条画亮一点
        self.setMinimumWidth(self.LEFT + 300)
        self.setMouseTracking(True)

    def set_side(self, title: str, caption: str, lines: list[GradeLine], best: tuple[int, int]) -> None:
        self.title, self.caption, self.lines, self.best = title, caption, lines, best
        self.setFixedHeight(self.TOP + len(lines) * self.ROW_H)
        self.update()

    def why_room(self) -> int:
        return self.width() - self.LEFT

    def fight_text(self, line: GradeLine) -> str:
        return f"{line.fight.replace(' ', '')}　参团 {line.grade.fights:.0%}"

    def fight_room(self) -> int:
        return self.width() - self.LEFT - self.SCORE_W - self.BARS_W - 10

    def mouseMoveEvent(self, event) -> None:  # noqa: N802
        i = int((event.position().y() - self.TOP) // self.ROW_H)
        if 0 <= i < len(self.lines):
            line = self.lines[i]
            f = line.grade.fighter
            QToolTip.showText(event.globalPosition().toPoint(), "\n".join((
                line.hero, reasons_text(line.grade, line.hero), f"对英雄伤害 {f.damage:,}", f"承受伤害 {f.taken:,}，减免 {f.blocked:,}",
                f"治疗 {f.heal:,}，控制 {f.control} 秒")), self)
        else:
            QToolTip.hideText()

    def _bar(self, p: QPainter, x: float, cy: float, name: str, value: float, best: bool) -> None:
        t, room = self.theme, self.BARS_W - self.LABEL_W - self.PERCENT_W
        paint_text(p, t, QRectF(x, cy - 9, self.LABEL_W, 18), name, 11, "dim")
        p.fillRect(QRectF(x + self.LABEL_W, cy - 3, room, 6), t.color("hair"))
        p.fillRect(QRectF(x + self.LABEL_W, cy - 3, room * min(1.0, value / MOST_SHARE), 6), t.color("chalk" if best else "dim"))
        paint_text(p, t, QRectF(x + self.LABEL_W + room, cy - 9, self.PERCENT_W, 18), f"{value:.0%}", 11,
                   "chalk" if best else "fog", best, True, "num")

    def paintEvent(self, event) -> None:  # noqa: N802
        t, w = self.theme, self.width()
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        paint_text(p, t, QRectF(0, 0, w / 2, self.TOP - 8), self.title, 15, "chalk", True)
        paint_text(p, t, QRectF(w / 2, 0, w / 2, self.TOP - 8), self.caption, 12, "fog", right=True)
        bars = w - self.SCORE_W - self.BARS_W
        for i, line in enumerate(self.lines):
            y, grade, f = self.TOP + i * self.ROW_H, line.grade, line.grade.fighter
            p.setPen(QPen(t.color("hair"), 1))
            p.drawLine(QPointF(0, y - 0.5), QPointF(w, y - 0.5))
            self._who(p, line, y, self.ROW_H, y + 22, 15, self.fight_room())
            paint_text(p, t, QRectF(self.LEFT, y + 33, self.fight_room(), 18), self.fight_text(line), 12, "fog")
            self._bar(p, bars, y + 22, "伤害", grade.damage, f.damage == self.best[0])
            self._bar(p, bars, y + 42, "承伤", grade.soak, f.taken + f.blocked == self.best[1])
            paint_text(p, t, QRectF(w - self.SCORE_W, y + 12, self.SCORE_W, 30), f"{grade.score:.1f}", 21, "chalk",
                       bool(grade.mark), True, "num")
            paint_text(p, t, QRectF(self.LEFT, y + 56, self.why_room(), 18), reasons_text(grade, line.hero), 12,
                       "chalk" if grade.mark else "dim")
        p.end()
