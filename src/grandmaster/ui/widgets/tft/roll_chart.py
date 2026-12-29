"""D 牌命中概率曲线图（预算金币 → 凑齐目标的概率）：纸墨直角细线风格，标出期望、预算和 80%/90% 稳妥线。"""

from __future__ import annotations

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QSizePolicy, QWidget

from grandmaster.engine.tft.roll_odds import RollAnalysis
from grandmaster.ui.theme import Theme
from grandmaster.ui.theme.shapes import fill


class RollCurveChart(QWidget):
    """横轴为纯 D 牌金币，纵轴为累计命中率（0%～100%）。鼠标移上去可看任意金币的精确命中率。"""

    LEFT, RIGHT, TOP, BOTTOM = 42, 24, 16, 26
    H = 176

    def __init__(self, theme: Theme) -> None:
        super().__init__()
        self.theme = theme
        self.analysis: RollAnalysis | None = None
        self._hover_idx: int | None = None
        self.setFixedHeight(self.H)
        self.setMinimumWidth(420)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.setMouseTracking(True)

    def set_analysis(self, analysis: RollAnalysis) -> None:
        self.analysis = analysis
        self._hover_idx = None
        self.setToolTip("")
        self.update()

    def _plot_rect(self) -> QRectF:
        return QRectF(self.LEFT, self.TOP, max(40.0, self.width() - self.LEFT - self.RIGHT), self.H - self.TOP - self.BOTTOM)

    def _max_gold(self) -> int:
        if self.analysis is None or not self.analysis.curve:
            return 100
        a = self.analysis
        cap = max(a.curve[-1][0], a.query.budget, a.p90_gold or 0, int((a.exact_roll_gold or 0) * 1.6), 40)
        return max(40, ((cap + 19) // 20) * 20)

    def _x_of(self, gold: float, rect: QRectF, max_g: int) -> float:
        return rect.left() + rect.width() * min(1.0, max(0.0, gold / max(1, max_g)))

    def _y_of(self, prob: float, rect: QRectF) -> float:
        return rect.bottom() - rect.height() * min(1.0, max(0.0, prob))

    def mouseMoveEvent(self, event) -> None:
        if self.analysis is None or not self.analysis.curve:
            return
        rect, max_g = self._plot_rect(), self._max_gold()
        x = event.position().x()
        if x < rect.left() - 4 or x > rect.right() + 4:
            self._set_hover(None)
            return
        gold = (x - rect.left()) / rect.width() * max_g
        best = min(range(len(self.analysis.curve)), key=lambda i: abs(self.analysis.curve[i][0] - gold))
        self._set_hover(best)

    def leaveEvent(self, event) -> None:
        self._set_hover(None)

    def _set_hover(self, idx: int | None) -> None:
        if idx != self._hover_idx:
            self._hover_idx = idx
            if idx is not None and self.analysis is not None:
                g, p = self.analysis.curve[idx]
                self.setToolTip(f"纯 D 牌 {g}g（{g // 2} 次刷新）\n凑齐命中率：{p:.1%}")
            else:
                self.setToolTip("")
            self.update()

    def paintEvent(self, event) -> None:
        if self.analysis is None or not self.analysis.curve:
            return
        a, t = self.analysis, self.theme
        rect, max_g = self._plot_rect(), self._max_gold()
        p = QPainter(self)

        # 横向参考线：0%、50%、80%、90%、100%
        p.setFont(t.font("micro"))
        for mark in (0.0, 0.5, 0.8, 0.9, 1.0):
            y = round(self._y_of(mark, rect))
            fill(p, round(rect.left()), y, round(rect.width()), 1, t.color("line-soft"))
            p.setPen(t.color("fig-cap-ink"))
            p.drawText(QRectF(0, y - 8, self.LEFT - 6, 16), Qt.AlignRight | Qt.AlignVCenter, f"{int(mark * 100)}%")

        # 横轴刻度（5 等分）
        step_g = max(10, ((max_g // 5 + 9) // 10) * 10)
        for g in range(0, max_g + 1, step_g):
            x = round(self._x_of(g, rect, max_g))
            fill(p, x, round(rect.bottom()), 1, 4, t.color("ink-4"))
            p.setPen(t.color("fig-cap-ink"))
            p.drawText(QRectF(x - 22, rect.bottom() + 6, 44, 16), Qt.AlignCenter, f"{g}g")

        # 曲线下方浅底 + 折线
        pts = [QPointF(self._x_of(g, rect, max_g), self._y_of(pr, rect)) for g, pr in a.curve]
        if len(pts) >= 2:
            area = QPainterPath(QPointF(pts[0].x(), rect.bottom()))
            for pt in pts:
                area.lineTo(pt)
            area.lineTo(QPointF(pts[-1].x(), rect.bottom()))
            area.closeSubpath()
            p.fillPath(area, t.color("ink-3", 28))

            p.setRenderHint(QPainter.Antialiasing, True)
            path = QPainterPath(pts[0])
            for pt in pts[1:]:
                path.lineTo(pt)
            p.setPen(QPen(t.color("ink-2"), 1.6))
            p.drawPath(path)
            p.setRenderHint(QPainter.Antialiasing, False)

        # 期望竖线（墨灰）
        if a.exact_roll_gold is not None and 0 < a.exact_roll_gold <= max_g:
            ex = round(self._x_of(a.exact_roll_gold, rect, max_g))
            fill(p, ex, round(rect.top()), 1, round(rect.height()), t.color("ink-3"))
            p.setFont(t.font("micro"))
            p.setPen(t.color("ink-2"))
            ex_tx = ex + 4 if ex + 66 <= rect.right() else max(rect.left() + 2, ex - 66)
            p.drawText(QRectF(ex_tx, rect.top() + 2, 64, 14), Qt.AlignLeft | Qt.AlignVCenter, f"期望 {a.exact_roll_gold:.0f}g")

        # 当前预算点（强调色，全图唯一一处）或悬停点
        if self._hover_idx is not None:
            hg, hp = a.curve[self._hover_idx]
            hx, hy = round(self._x_of(hg, rect, max_g)), round(self._y_of(hp, rect))
            fill(p, hx, round(rect.top()), 1, round(rect.height()), t.color("accent"))
            fill(p, hx - 3, hy - 3, 7, 7, t.color("accent"))
        elif a.query.budget > 0:
            bx = round(self._x_of(a.query.budget, rect, max_g))
            by = round(self._y_of(a.hit_at_budget, rect))
            fill(p, bx, round(rect.top()), 1, round(rect.height()), t.color("accent", 140))
            fill(p, bx - 3, by - 3, 7, 7, t.color("accent"))
            p.setFont(t.font("micro"))
            p.setPen(t.color("accent"))
            tx = bx + 6 if bx + 78 <= rect.right() else max(rect.left() + 2, bx - 80)
            ty = max(rect.top() + 2, min(rect.bottom() - 16, by - 8))
            p.drawText(QRectF(tx, ty, 76, 16), Qt.AlignLeft | Qt.AlignVCenter, f"{a.query.budget}g · {a.hit_at_budget:.0%}")

        p.end()
