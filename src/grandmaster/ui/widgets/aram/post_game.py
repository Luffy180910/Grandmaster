"""赛后小结里一边的五个人：页面里的一列，和悬浮面板里的小列表。分高的在上面。

「C」这类说法写在小方签里，好的实心、差的空心，和输赢方块一个道理；不用红绿色，红绿只表示胜率变高变低。
强调色只给自己：头像外面一圈。
"""

from __future__ import annotations

from dataclasses import dataclass

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QFontMetrics, QPainter
from PySide6.QtWidgets import QSizePolicy, QToolTip

from grandmaster.data.icon_urls import champion_icon_url
from grandmaster.engine.aram.post_game import BRAVE, CARRY, Grade
from grandmaster.ui.icons import IconCache
from grandmaster.ui.theme import Theme
from grandmaster.ui.theme.shapes import METER_W, fill, frame, paint_meter
from grandmaster.ui.widgets.aram.wording import MARKS, reasons_text
from grandmaster.ui.widgets.basic import paint_text
from grandmaster.ui.widgets.icons import IconWidget, paint_icon

MOST_SHARE = 0.5  # 横条画满是占全队一半


@dataclass(frozen=True)
class GradeLine:
    grade: Grade
    hero: str

    @property
    def fight(self) -> str:
        f = self.grade.fighter
        return f"{f.kills}/{f.deaths}/{f.assists}"


def mark_width(theme: Theme, mark: str, px: int) -> int:
    return QFontMetrics(theme.font("fig-meta", px)).horizontalAdvance(MARKS[mark]) + 10 if mark else 0


def paint_mark(p: QPainter, theme: Theme, x: float, middle: float, mark: str, px: int) -> None:
    h = px + 7
    box = QRectF(round(x), round(middle - h / 2), mark_width(theme, mark, px), h)
    good = mark in (CARRY, BRAVE)
    if good:
        fill(p, box.x(), box.y(), box.width(), box.height(), theme.color("invert"))
    else:
        frame(p, box, theme.color("ink-3"))
    p.setFont(theme.font("fig-meta", px))
    p.setPen(theme.color("bg" if good else "ink"))
    p.drawText(box, Qt.AlignCenter, MARKS[mark])


class _Grades(IconWidget):
    FACE, LEFT, SCORE_W = 22, 32, 40

    def __init__(self, theme: Theme, icons: IconCache | None) -> None:
        super().__init__(theme, icons)
        self.lines: list[GradeLine] = []
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)

    def why_room(self) -> int:
        return self.width() - self.LEFT

    def _who(self, p: QPainter, line: GradeLine, y: float, h: float, middle: float, px: int, room: float) -> None:
        """头像、英雄名和后面的说法。自己那一行的头像外面多一圈强调色，名字粗一点。"""
        t, grade, me = self.theme, line.grade, line.grade.fighter.me
        box = QRectF(0, y + (h - self.FACE) // 2, self.FACE, self.FACE)
        paint_icon(p, t, self.icons, champion_icon_url(grade.fighter.champion), box, line.hero)
        if me:
            frame(p, box, t.color("accent"), 2)
        mark_px = min(12, px - 2)
        mark_w = mark_width(t, grade.mark, mark_px)
        weight, name = 600 if me else 400, line.hero
        fm, left = QFontMetrics(t.font("row-title", px, weight)), room - mark_w - 8 * bool(mark_w)
        if fm.horizontalAdvance(name) > left:
            name = name.split(" · ")[0]  # 「烈娜塔 · 戈拉斯克」写不下时只写名
        name_w = min(left, fm.horizontalAdvance(name) + 1)
        paint_text(p, t, QRectF(self.LEFT, middle - px, name_w, 2 * px), name, "row-title", "ink", px, weight)
        if grade.mark:
            paint_mark(p, t, self.LEFT + name_w + 8, middle, grade.mark, mark_px)


class GradeList(_Grades):
    """悬浮面板里的：每人一行，左边英雄，右边战绩和分数；有说法的下面再写一行为什么。"""

    ROW_H, WHY_H, FIGHT_W, LEFT, SCORE_W = 28, 17, 72, 32, 40

    def heights(self) -> list[int]:
        return [self.ROW_H + self.WHY_H * bool(line.grade.mark) for line in self.lines]

    def set_lines(self, lines: list[GradeLine]) -> None:
        self.lines = lines
        self.setFixedHeight(sum(self.heights()))
        self.update()

    def paintEvent(self, event) -> None:  # noqa: N802
        t, w, y = self.theme, self.width(), 0
        p = QPainter(self)
        for line, h in zip(self.lines, self.heights()):
            fight_x = w - self.SCORE_W - self.FIGHT_W
            self._who(p, line, y, self.ROW_H, y + self.ROW_H / 2, 13, fight_x - self.LEFT - 4)
            paint_text(p, t, QRectF(fight_x, y, self.FIGHT_W, self.ROW_H), line.fight, "fig-meta", "ink-2", right=True)
            paint_text(p, t, QRectF(w - self.SCORE_W, y, self.SCORE_W, self.ROW_H), f"{line.grade.score:.1f}", "data",
                       "ink" if line.grade.mark else "ink-2", 15, right=True)
            if line.grade.mark:
                paint_text(p, t, QRectF(self.LEFT, y + self.ROW_H - 3, self.why_room(), self.WHY_H),
                           reasons_text(line.grade, line.hero), "small", "ink-2", 11)
            y += h
        p.end()


class GradeTable(_Grades):
    """页面里的一列：标题在上面；每人左边是英雄和战绩，中间两排小格子，右边分数，下面一行写为什么。"""

    ROW_H, FACE, TOP = 88, 44, 34
    LEFT, SCORE_W, LABEL_W, PERCENT_W = 58, 50, 34, 40
    BARS_W = LABEL_W + METER_W + PERCENT_W

    def __init__(self, theme: Theme, icons: IconCache | None) -> None:
        super().__init__(theme, icons)
        self.title = self.caption = ""
        self.best = (0, 0)  # 十个人里伤害、承伤最高的各是多少，画深一点
        self.setMinimumWidth(self.LEFT + 300)
        self.setMouseTracking(True)

    def set_side(self, title: str, caption: str, lines: list[GradeLine], best: tuple[int, int]) -> None:
        self.title, self.caption, self.lines, self.best = title, caption, lines, best
        self.setFixedHeight(self.TOP + len(lines) * self.ROW_H)
        self.update()

    def fight_text(self, line: GradeLine) -> str:
        return f"{line.fight}　参团 {line.grade.fights:.0%}"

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

    def _bar(self, p: QPainter, x: float, middle: float, name: str, value: float, best: bool) -> None:
        t = self.theme
        paint_text(p, t, QRectF(x, middle - 9, self.LABEL_W, 18), name, "small", "fig-cap-ink")
        paint_meter(p, t, x + self.LABEL_W, middle, value / MOST_SHARE, "ink" if best else "ink-3")
        paint_text(p, t, QRectF(x + self.LABEL_W + METER_W, middle - 9, self.PERCENT_W, 18), f"{value:.0%}", "fig-meta",
                   "ink" if best else "ink-2", right=True)

    def paintEvent(self, event) -> None:  # noqa: N802
        t, w = self.theme, self.width()
        p = QPainter(self)
        paint_text(p, t, QRectF(0, 0, w / 2, self.TOP - 10), self.title, "section-label", "ink")
        paint_text(p, t, QRectF(w / 2, 0, w / 2, self.TOP - 10), self.caption, "small", "fig-cap-ink", right=True)
        bars = w - self.SCORE_W - self.BARS_W
        for i, line in enumerate(self.lines):
            y, grade, f = self.TOP + i * self.ROW_H, line.grade, line.grade.fighter
            fill(p, 0, y, w, 1, t.color("line-soft"))
            self._who(p, line, y, self.ROW_H, y + 22, 15, self.fight_room())
            paint_text(p, t, QRectF(self.LEFT, y + 34, self.fight_room(), 18), self.fight_text(line), "small", "ink-2")
            self._bar(p, bars, y + 22, "伤害", grade.damage, f.damage == self.best[0])
            self._bar(p, bars, y + 43, "承伤", grade.soak, f.taken + f.blocked == self.best[1])
            paint_text(p, t, QRectF(w - self.SCORE_W, y + 10, self.SCORE_W, 26), f"{grade.score:.1f}", "stat",
                       "ink" if grade.mark else "ink-2", 20, right=True)
            paint_text(p, t, QRectF(self.LEFT, y + 57, self.why_room(), 18), reasons_text(grade, line.hero), "small",
                       "ink" if grade.mark else "fig-cap-ink")
        p.end()
