"""一局里每个回合的金币、等级、血量。上面是金币，中间是升到几级，下面是血量，同一个回合上下对齐。

金币和血量不是一回事，所以分成两条画，不叠在一起。绿、红、黄在别处有固定的意思，这里只用文字的灰色，
强调色留给鼠标指着的那个回合。
"""

from __future__ import annotations

import math
from typing import Sequence

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QFontMetrics, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QSizePolicy, QWidget

from hexaram.data.tft.journal import Round, stage_order
from hexaram.engine.tft_review import level_ups
from hexaram.ui.theme import Theme
from hexaram.ui.widgets.tft.table import PAD

FULL_INTEREST = 50  # 存到这么多，利息就到顶了
FULL_HP = 100


def round_tip(r: Round) -> str:
    """鼠标指着一个回合时写什么。"""
    if r.stage.endswith("-4") and r.gold is None and r.level is None and r.hp is not None:
        return f"{r.stage}\n选秀，画面上没有金币和等级\n血量：{r.hp}"
    gold = "没读出来" if r.gold is None else f"剩 {r.gold}" + (f"，最多时 {r.peak}" if (r.peak or 0) > r.gold else "")
    level, hp = ("没读出来" if v is None else str(v) for v in (r.level, r.hp))
    return f"{r.stage}\n金币：{gold}\n等级：{level}\n血量：{hp}"


class RoundChart(QWidget):
    """从左到右一格一个回合。"""

    LEFT = PAD + 176  # 和上面一行的弈子对齐
    END = 34  # 右边留给最后的血量
    GOLD, LEVELS, HP = QRectF(0, 8, 0, 48), QRectF(0, 58, 0, 18), QRectF(0, 82, 0, 40)  # 各占哪一段高度
    AXIS_Y, H = 125, 146
    STEP, BAR = 24.0, 12.0  # 一格最多多宽，金币的条最多多宽

    def __init__(self, theme: Theme, rounds: Sequence[Round]) -> None:
        super().__init__()
        self.theme, self.rounds = theme, tuple(rounds)
        self.hover: int | None = None
        self.top_gold = max([FULL_INTEREST, *(r.peak or 0 for r in self.rounds)])
        self.setFixedHeight(self.H)
        self.setMinimumWidth(480)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.setMouseTracking(True)
        self.setAccessibleName(f"每个回合的金币、等级、血量，从 {self.rounds[0].stage} 到 {self.rounds[-1].stage}" if self.rounds else "")

    # ------------------------------------------------------------------ 位置
    def step(self) -> float:
        return min(self.STEP, (self.width() - self.LEFT - self.END) / max(1, len(self.rounds)))

    def x(self, i: int) -> float:
        """第 i 个回合的中线。"""
        return self.LEFT + (i + 0.5) * self.step()

    def at(self, x: float) -> int | None:
        i = math.floor((x - self.LEFT) / self.step())
        return i if 0 <= i < len(self.rounds) else None

    def stages(self) -> list[int]:
        """每个阶段从哪一格开始。"""
        firsts = [stage_order(r.stage)[0] for r in self.rounds]
        return [i for i, a in enumerate(firsts) if i == 0 or a != firsts[i - 1]]

    # ------------------------------------------------------------------ 鼠标
    def mouseMoveEvent(self, event) -> None:  # noqa: N802
        self._point(self.at(event.position().x()))

    def leaveEvent(self, event) -> None:  # noqa: N802
        self._point(None)

    def _point(self, i: int | None) -> None:
        if i != self.hover:
            self.hover = i
            self.setToolTip("" if i is None else round_tip(self.rounds[i]))
            self.update()

    # ------------------------------------------------------------------ 绘制
    def paintEvent(self, event) -> None:  # noqa: N802
        if not self.rounds:
            return
        t = self.theme
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        right = self.x(len(self.rounds) - 1) + self.step() / 2
        self._paint_grid(p, right)
        if self.hover is not None:
            p.setPen(QPen(t.color("accent"), 1))
            p.drawLine(QPointF(self.x(self.hover), self.GOLD.top()), QPointF(self.x(self.hover), self.HP.bottom()))
        self._paint_gold(p)
        self._paint_levels(p)
        self._paint_hp(p)
        p.end()

    def _paint_grid(self, p: QPainter, right: float) -> None:
        """左边写这一条是什么，细线标出每个阶段、满利息和满血。"""
        t = self.theme
        full = self.GOLD.bottom() - self.GOLD.height() * FULL_INTEREST / self.top_gold
        p.setPen(QPen(t.color("hair"), 1))
        for y in (full, self.GOLD.bottom(), self.HP.top(), self.HP.bottom()):
            p.drawLine(QPointF(self.LEFT, y), QPointF(right, y))
        for i in self.stages():
            x = self.x(i) - self.step() / 2
            p.drawLine(QPointF(x, self.GOLD.top()), QPointF(x, self.HP.bottom()))
        p.setFont(t.font("ui", 12))
        for name, note, area in (("金币", "浅的一截是花掉的", self.GOLD), ("等级", "", self.LEVELS), ("血量", "", self.HP)):
            middle = area.center().y() - (9 if note else 0)
            p.setPen(t.color("fog"))
            p.drawText(QRectF(PAD, middle - 9, 60, 18), Qt.AlignLeft | Qt.AlignVCenter, name)
            p.setPen(t.color("dim"))
            p.drawText(QRectF(PAD, middle + 9, 120, 18), Qt.AlignLeft | Qt.AlignVCenter, note)
        for y, mark in ((full, FULL_INTEREST), (self.HP.top(), FULL_HP)):
            p.drawText(QRectF(self.LEFT - 44, y - 9, 36, 18), Qt.AlignRight | Qt.AlignVCenter, str(mark))
        free = 0.0
        for i in self.stages():
            left, stage = self.x(i) - self.step() / 2, self.rounds[i].stage
            if left >= free:  # 只看到一两个回合的阶段，挤不下就不写
                p.drawText(QRectF(left, self.AXIS_Y, 60, 18), Qt.AlignLeft | Qt.AlignVCenter, stage)
                free = left + QFontMetrics(p.font()).horizontalAdvance(stage) + 6

    def _paint_gold(self, p: QPainter) -> None:
        """实的一截是回合结束时剩下的，浅的一截是这个回合里花掉的。"""
        t, base, per = self.theme, self.GOLD.bottom(), self.GOLD.height() / self.top_gold
        w = min(self.BAR, self.step() - 2)
        for i, r in enumerate(self.rounds):
            if r.gold is None:
                continue
            name, x, left = "accent" if i == self.hover else "fog", self.x(i) - w / 2, r.gold * per
            spent = ((r.peak or 0) - r.gold) * per - 1.5  # 两截之间空一点
            for y, h, color in ((base - left, left, t.color(name)), (base - left - 1.5 - spent, spent, t.soft(name, 85))):
                if h > 0:
                    path = QPainterPath()
                    path.addRoundedRect(QRectF(x, y, w, h), min(2.0, h / 2), min(2.0, h / 2))
                    p.fillPath(path, color)

    def _paint_levels(self, p: QPainter) -> None:
        """在升级的那个回合写上几级。最前面写一开始是几级。"""
        t = self.theme
        first = next(((i, r.level) for i, r in enumerate(self.rounds) if r.level is not None), None)
        p.setFont(t.font("num", 13))
        p.setPen(t.color("chalk"))
        for i, level in ([first] if first else []) + level_ups(self.rounds):
            p.drawText(QRectF(self.x(i) - 14, self.LEVELS.top(), 28, self.LEVELS.height()), Qt.AlignCenter, str(level))

    def _paint_hp(self, p: QPainter) -> None:
        t, base, per = self.theme, self.HP.bottom(), self.HP.height() / FULL_HP
        points = [(i, QPointF(self.x(i), base - min(r.hp, FULL_HP) * per)) for i, r in enumerate(self.rounds) if r.hp is not None]
        if not points:
            return
        line = QPainterPath(points[0][1])
        for _, at in points[1:]:
            line.lineTo(at)
        area = QPainterPath(line)
        area.lineTo(points[-1][1].x(), base)
        area.lineTo(points[0][1].x(), base)
        area.closeSubpath()
        p.fillPath(area, t.soft("fog", 28))
        p.setPen(QPen(t.color("fog"), 2, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
        p.drawPath(line)
        last, end = points[-1]
        for i, at in points:
            if i in (last, self.hover):
                p.setPen(QPen(t.color("ink"), 2))
                p.setBrush(t.color("accent" if i == self.hover else "fog"))
                p.drawEllipse(at, 5, 5)
        p.setFont(t.font("num", 13))
        p.setPen(t.color("chalk"))
        p.drawText(QRectF(end.x() + 9, end.y() - 9, self.END, 18), Qt.AlignLeft | Qt.AlignVCenter, str(self.rounds[last].hp))
