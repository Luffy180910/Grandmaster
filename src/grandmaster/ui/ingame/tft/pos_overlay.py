"""云顶站位优化屏幕投影：游戏开启时 1:1 透视叠加在己方 4×7 棋盘上，无游戏窗口时以悬浮 4×7 示意卡展示。

所有窗口均为深色纸墨终端风格、完全点击穿透、不抢焦点、不入截屏。
"""

from __future__ import annotations

import math
import time
from collections.abc import Sequence

from PySide6.QtCore import QPointF, QRect, QRectF, Qt
from PySide6.QtGui import QColor, QFontMetrics, QGuiApplication, QPainter, QPainterPath, QPen, QPolygonF

from grandmaster.engine.tft.pos_diff import PosMove, ally_hex_720, project_720_to_rect
from grandmaster.engine.tft.pos_search import PositioningCandidate, PositioningResult
from grandmaster.geometry import Rect
from grandmaster.ui.icons import IconCache
from grandmaster.ui.ingame.passthrough import PassthroughWindow, locate
from grandmaster.ui.theme import Theme
from grandmaster.ui.theme.shapes import frame

ROW_NAMES = ("前1", "2", "3", "后4")
CARD_W, CARD_H = 548, 304


def _short_name(name: str, limit: int = 4) -> str:
    return name if len(name) <= limit else name[:limit]


def _draw_arrow(
    p: QPainter,
    x1: float,
    y1: float,
    x2: float,
    y2: float,
    color: QColor,
    stop_gap: float = 20.0,
    curve: float = 0.0,
) -> None:
    dx, dy = x2 - x1, y2 - y1
    dist = math.hypot(dx, dy)
    if dist < 6.0:
        return
    ux, uy = dx / dist, dy / dist
    sx, sy = x1 + ux * 7.0, y1 + uy * 7.0
    ex, ey = x2 - ux * min(stop_gap, dist * 0.42), y2 - uy * min(stop_gap, dist * 0.42)
    px, py = -uy, ux
    ctrl_x = (sx + ex) * 0.5 + px * curve
    ctrl_y = (sy + ey) * 0.5 + py * curve

    path = QPainterPath(QPointF(sx, sy))
    if abs(curve) > 1.0:
        path.quadTo(QPointF(ctrl_x, ctrl_y), QPointF(ex, ey))
        tdx, tdy = ex - ctrl_x, ey - ctrl_y
        td = math.hypot(tdx, tdy) or 1.0
        tx, ty = tdx / td, tdy / td
    else:
        path.lineTo(QPointF(ex, ey))
        tx, ty = ux, uy
    tpx, tpy = -ty, tx

    p.save()
    p.setRenderHint(QPainter.Antialiasing, True)
    # 深色底边描边：无论棋盘皮肤多亮，移动箭头和起点圈都清晰可见
    halo = QColor(12, 15, 20, 205)
    p.setBrush(Qt.NoBrush)
    p.setPen(QPen(halo, 4.6, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
    p.drawPath(path)
    p.drawEllipse(QPointF(x1, y1), 5.5, 5.5)

    ring_col = QColor(color)
    ring_col.setAlpha(220)
    p.setPen(QPen(ring_col, 2.0))
    p.drawEllipse(QPointF(x1, y1), 5.5, 5.5)

    p.setPen(QPen(color, 2.6, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
    p.drawPath(path)

    head = 10.0
    tip = QPointF(ex + tx * 3.5, ey + ty * 3.5)
    left = QPointF(ex - tx * head + tpx * (head * 0.54), ey - ty * head + tpy * (head * 0.54))
    right = QPointF(ex - tx * head - tpx * (head * 0.54), ey - ty * head - tpy * (head * 0.54))
    poly = QPolygonF([tip, left, right])
    p.setPen(QPen(halo, 1.5, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
    p.setBrush(color)
    p.drawPolygon(poly)
    p.restore()


def _draw_unit_chip(
    p: QPainter,
    theme: Theme,
    icons: IconCache | None,
    cx: float,
    cy: float,
    m: PosMove,
    *,
    w: float,
    h: float,
    icon_sz: int,
) -> None:
    box = QRectF(round(cx - w / 2), round(cy - h / 2), w, h)
    accent = theme.color("accent")
    border = accent if m.moved else theme.color("line")
    bg_alpha = 242 if m.moved else 198
    p.fillRect(box, theme.color("bg", bg_alpha))
    frame(p, box, border, 2 if m.moved else 1)

    compact = w < 72.0
    ix = box.x() + (3.0 if compact else 4.0)
    iy = box.y() + (box.height() - icon_sz) / 2.0
    icon_rect = QRectF(ix, iy, icon_sz, icon_sz)
    pm = icons.scaled(m.icon, icon_sz) if (icons is not None and m.icon) else None
    if pm is not None and not pm.isNull():
        p.drawPixmap(icon_rect.toRect(), pm)
    else:
        p.fillRect(icon_rect, theme.color("bg-raised", 240))
        p.setFont(theme.font("strong", max(9, icon_sz // 2)))
        p.setPen(accent if m.moved else theme.color("ink-2"))
        p.drawText(icon_rect, Qt.AlignCenter, (m.unit_name or "?")[:1])
    frame(p, icon_rect, theme.color("line"), 1)

    tx = icon_rect.right() + (4.0 if compact else 5.0)
    tw = max(14.0, box.right() - tx - 3.0)
    name_font = theme.font("strong", 10 if compact else 11)
    p.setFont(name_font)
    p.setPen(theme.color("ink") if m.moved else theme.color("ink-2"))
    p.drawText(
        QRectF(tx, box.y() + 2.0, tw, box.height() * 0.54),
        Qt.AlignLeft | Qt.AlignVCenter,
        QFontMetrics(name_font).elidedText(_short_name(m.unit_name, 3 if compact else 4), Qt.ElideRight, int(tw)),
    )

    sub_font = theme.font("micro", 9)
    p.setFont(sub_font)
    p.setPen(accent if m.moved else theme.color("ink-3"))
    stars = "★" * max(1, min(3, m.star))
    coord = f"{ROW_NAMES[max(0, min(3, m.new_row))]}-{m.new_col + 1}"
    meta = f"{stars} {coord}" if not compact else stars
    p.drawText(
        QRectF(tx, box.y() + box.height() * 0.50, tw, box.height() * 0.44),
        Qt.AlignLeft | Qt.AlignVCenter,
        QFontMetrics(sub_font).elidedText(meta, Qt.ElideRight, int(tw)),
    )


def _header_texts(result: PositioningResult, cand: PositioningCandidate, moves: Sequence[PosMove]) -> tuple[str, str, str]:
    moved_n = sum(1 for m in moves if m.moved)
    if cand.is_baseline:
        delta = f"原胜率 {cand.win_rate:.1%}"
        reason = "当前展示优化前的原站位"
    else:
        delta = f"胜率 {cand.win_delta:+.1%}"
        if abs(cand.damage_delta) >= 0.1:
            delta += f" · 净血量 {cand.damage_delta:+.1f}"
        reason = cand.reason or "按最优模拟结果调整站位"
    title = f"更优站位 · {cand.label} · 调整 {moved_n} 人" if moved_n else f"更优站位 · {cand.label} · 保持原位"
    return title, delta, reason


class BoardProjectionOverlay(PassthroughWindow):
    """覆盖在云顶游戏窗口上的 1:1 透视站位投影层，把每个弈子画回真实的 4×7 己方六角格。"""

    def __init__(self, theme: Theme, icons: IconCache | None = None) -> None:
        super().__init__()
        self.theme = theme
        self.icons = icons
        self._result: PositioningResult | None = None
        self._cand: PositioningCandidate | None = None
        self._moves: tuple[PosMove, ...] = ()
        self._remain: float = 1.0
        if icons is not None:
            icons.loaded.connect(lambda _u: self.update() if self.isVisible() else None)

    def set_plan(
        self,
        window: Rect,
        result: PositioningResult,
        cand: PositioningCandidate,
        moves: Sequence[PosMove],
        remain: float = 1.0,
    ) -> None:
        self._result = result
        self._cand = cand
        self._moves = tuple(moves)
        self._remain = max(0.0, min(1.0, remain))
        rect, _screen = locate(window)
        if self.geometry() != rect:
            self.setGeometry(rect)
        if not self.isVisible():
            self.show()
        self.raise_()
        self.update()

    def set_remain(self, remain: float) -> None:
        self._remain = max(0.0, min(1.0, remain))
        if self.isVisible():
            self.update()

    def clear(self) -> None:
        self._result = self._cand = None
        self._moves = ()
        self.hide()

    def _pt(self, row: int, col: int) -> tuple[float, float]:
        x720, y720 = ally_hex_720(row, col)
        return project_720_to_rect(x720, y720, float(self.width()), float(self.height()))

    def paintEvent(self, event) -> None:
        if self._result is None or self._cand is None:
            return
        t = self.theme
        accent = t.color("accent")
        p = QPainter(self)

        # 1. 极淡的 4×7 六角格锚点，辅助定位空格
        dot_col = t.color("line")
        dot_col.setAlpha(115)
        p.save()
        p.setPen(Qt.NoPen)
        p.setBrush(dot_col)
        for r in range(4):
            for c in range(7):
                hx, hy = self._pt(r, c)
                p.drawRect(QRectF(hx - 2.0, hy - 2.0, 4.0, 4.0))
        p.restore()

        # 2. 移动箭头（原格 → 目标格）
        scale = min(self.width() / 1280.0, self.height() / 720.0)
        chip_w = max(76.0, min(108.0, round(92.0 * scale)))
        chip_h = max(32.0, min(44.0, round(38.0 * scale)))
        icon_sz = max(20, min(28, round(24 * scale)))
        moved_idx = 0
        for m in self._moves:
            if m.moved:
                x1, y1 = self._pt(m.old_row, m.old_col)
                x2, y2 = self._pt(m.new_row, m.new_col)
                same_row = m.old_row == m.new_row and abs(m.new_col - m.old_col) >= 2
                arc = (-22.0 if moved_idx % 2 == 0 else 22.0) if same_row else 0.0
                _draw_arrow(p, x1, y1, x2, y2, accent, stop_gap=chip_w * 0.50, curve=arc)
                moved_idx += 1

        # 3. 先画原地不动的弈子，再画需移动的弈子（置顶更醒目）
        for moved_pass in (False, True):
            for m in self._moves:
                if m.moved != moved_pass:
                    continue
                nx, ny = self._pt(m.new_row, m.new_col)
                _draw_unit_chip(p, t, self.icons, nx, ny, m, w=chip_w, h=chip_h, icon_sz=icon_sz)

        # 4. 顶部紧凑提示条（位于棋盘正上方，不遮挡血条和底部商店）
        title, delta, reason = _header_texts(self._result, self._cand, self._moves)
        bar_w = min(self.width() - 40, 620)
        bar_h = 54
        bx = round((self.width() - bar_w) / 2)
        by = max(14, round(self.height() * 0.045))
        box = QRectF(bx, by, bar_w, bar_h)
        p.fillRect(box, t.color("bg", 238))
        frame(p, box, accent, 1)
        p.fillRect(QRectF(bx, by, 4, bar_h), accent)

        t_font = t.font("row-title", 13)
        d_font = t.font("data", 12)
        r_font = t.font("small", 11)
        p.setFont(t_font)
        p.setPen(t.color("ink"))
        p.drawText(QRectF(bx + 14, by + 6, bar_w - 252, 20), Qt.AlignLeft | Qt.AlignVCenter, title)
        p.setFont(d_font)
        p.setPen(t.color("diff-add" if self._cand.win_delta > 0.002 else "ink-2"))
        p.drawText(QRectF(bx + bar_w - 238, by + 6, 224, 20), Qt.AlignRight | Qt.AlignVCenter, delta)
        p.setFont(r_font)
        p.setPen(t.color("ink-2"))
        p.drawText(
            QRectF(bx + 14, by + 28, bar_w - 28, 18),
            Qt.AlignLeft | Qt.AlignVCenter,
            QFontMetrics(r_font).elidedText(f"要点：{reason}", Qt.ElideRight, int(bar_w - 28)),
        )
        p.fillRect(QRectF(bx + 4, by + bar_h - 2.5, (bar_w - 4) * self._remain, 2.5), accent)
        p.end()


class FloatingPosCard(PassthroughWindow):
    """未开启云顶游戏窗口时的桌面悬浮 4×7 错行棋盘示意卡（始终置顶、点击穿透）。"""

    def __init__(self, theme: Theme, icons: IconCache | None = None) -> None:
        super().__init__()
        self.theme = theme
        self.icons = icons
        self._result: PositioningResult | None = None
        self._cand: PositioningCandidate | None = None
        self._moves: tuple[PosMove, ...] = ()
        self._remain: float = 1.0
        self.setFixedSize(CARD_W, CARD_H)
        if icons is not None:
            icons.loaded.connect(lambda _u: self.update() if self.isVisible() else None)

    def set_plan(
        self,
        result: PositioningResult,
        cand: PositioningCandidate,
        moves: Sequence[PosMove],
        remain: float = 1.0,
    ) -> None:
        self._result = result
        self._cand = cand
        self._moves = tuple(moves)
        self._remain = max(0.0, min(1.0, remain))
        screen = QGuiApplication.primaryScreen().availableGeometry()
        x = max(screen.left() + 12, screen.right() - CARD_W - 20)
        y = max(screen.top() + 12, screen.top() + 24)
        self.setGeometry(QRect(x, y, CARD_W, CARD_H))
        if not self.isVisible():
            self.show()
        self.raise_()
        self.update()

    def set_remain(self, remain: float) -> None:
        self._remain = max(0.0, min(1.0, remain))
        if self.isVisible():
            self.update()

    def clear(self) -> None:
        self._result = self._cand = None
        self._moves = ()
        self.hide()

    @staticmethod
    def _cell_center(row: int, col: int) -> tuple[float, float]:
        # 4×7 错行排布：row 0/2 右移半格，与真实云顶棋盘一致
        x0, y0 = 46.0, 58.0
        step_x, step_y = 65.0, 48.0
        shift = step_x * 0.5 if row in (0, 2) else 0.0
        return x0 + col * step_x + shift + 30.0, y0 + row * step_y + 20.0

    def paintEvent(self, event) -> None:
        if self._result is None or self._cand is None:
            return
        t = self.theme
        accent = t.color("accent")
        p = QPainter(self)
        box = QRectF(0, 0, self.width(), self.height())
        p.fillRect(box, t.color("bg", 246))
        frame(p, box, accent, 1)
        p.fillRect(QRectF(0, 0, 4, self.height()), accent)

        # 顶栏
        title, delta, reason = _header_texts(self._result, self._cand, self._moves)
        p.setFont(t.font("row-title", 13))
        p.setPen(t.color("ink"))
        p.drawText(QRectF(14, 10, CARD_W - 246, 20), Qt.AlignLeft | Qt.AlignVCenter, title)
        p.setFont(t.font("data", 12))
        p.setPen(t.color("diff-add" if self._cand.win_delta > 0.002 else "ink-2"))
        p.drawText(QRectF(CARD_W - 234, 10, 220, 20), Qt.AlignRight | Qt.AlignVCenter, delta)

        p.setFont(t.font("chrome", 10))
        p.setPen(t.color("ink-3"))
        p.drawText(QRectF(14, 30, CARD_W - 28, 16), Qt.AlignLeft | Qt.AlignVCenter, "未检测到游戏窗口 · 悬浮示意（进游戏后自动 1:1 投影到棋盘）")

        # 4×7 错行空格与行标
        cw, ch = 60.0, 40.0
        p.setFont(t.font("micro", 9))
        for r in range(4):
            _, cy = self._cell_center(r, 0)
            p.setPen(t.color("ink-3"))
            p.drawText(QRectF(10, cy - 8, 30, 16), Qt.AlignRight | Qt.AlignVCenter, ROW_NAMES[r])
            for c in range(7):
                cx, cy = self._cell_center(r, c)
                cell = QRectF(cx - cw / 2, cy - ch / 2, cw, ch)
                p.fillRect(cell, t.color("bg-raised", 160))
                frame(p, cell, t.color("line"), 1)

        # 移动箭头
        moved_idx = 0
        for m in self._moves:
            if m.moved:
                x1, y1 = self._cell_center(m.old_row, m.old_col)
                x2, y2 = self._cell_center(m.new_row, m.new_col)
                same_row = m.old_row == m.new_row and abs(m.new_col - m.old_col) >= 2
                arc = (-18.0 if moved_idx % 2 == 0 else 18.0) if same_row else 0.0
                _draw_arrow(p, x1, y1, x2, y2, accent, stop_gap=28.0, curve=arc)
                moved_idx += 1

        # 弈子卡片
        for moved_pass in (False, True):
            for m in self._moves:
                if m.moved != moved_pass:
                    continue
                nx, ny = self._cell_center(m.new_row, m.new_col)
                _draw_unit_chip(p, t, self.icons, nx, ny, m, w=62.0, h=38.0, icon_sz=18)

        # 底部白话要点 + 倒计时条
        r_font = t.font("small", 11)
        p.setFont(r_font)
        p.setPen(t.color("ink-2"))
        p.drawText(
            QRectF(14, CARD_H - 36, CARD_W - 28, 24),
            Qt.AlignLeft | Qt.AlignVCenter,
            QFontMetrics(r_font).elidedText(f"要点：{reason}", Qt.ElideRight, CARD_W - 28),
        )
        p.fillRect(QRectF(4, CARD_H - 3, (CARD_W - 4) * self._remain, 3), accent)
        p.end()
