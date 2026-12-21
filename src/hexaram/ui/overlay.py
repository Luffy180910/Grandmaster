"""游戏上方的透明悬浮窗：在每张海克斯卡片下方显示档位、Δ 胜率和重随建议。

- 鼠标点击穿透（WindowTransparentForInput），不会挡住游戏操作。
- Windows 10 2004+ 上设置 WDA_EXCLUDEFROMCAPTURE，避免下一次截屏把悬浮窗本身识别进去。
- 需要游戏使用「无边框」或「窗口」模式，全屏独占模式下任何悬浮窗都显示不出来。
"""

from __future__ import annotations

import sys
from dataclasses import dataclass

from PySide6.QtCore import QPointF, QRect, QRectF, Qt
from PySide6.QtGui import QColor, QFont, QFontMetrics, QGuiApplication, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QWidget

from hexaram.engine.reroll import SelectionAdvice
from hexaram.ui.theme import Theme, avatar_pixmap, paint_tier_badge
from hexaram.vision.capture import Rect
from hexaram.vision.matcher import Box


@dataclass(frozen=True)
class Badge:
    box: Box  # 卡片名字的位置（屏幕物理像素）
    tier: str
    delta: str
    delta_pp: float
    advice: str
    stats: str
    highlight: bool
    band: str = ""  # 分段对比，例如「高分段 +4.7」；不明显时为空
    band_high: bool = True


def badges_from_advice(advice: SelectionAdvice, boxes: list[Box], band_gaps: list | None = None) -> list[Badge]:
    out = []
    gaps = list(band_gaps or [])
    for i, (card, box) in enumerate(zip(advice.cards, boxes)):
        s = card.score
        stats = f"胜率 {s.win_rate:.1%}"
        if s.games:
            stats += f"，{_fmt_games(s.games)}局"
        gap = gaps[i] if i < len(gaps) else None
        out.append(Badge(
            box, s.tier, f"{s.delta_pp:+.1f}%", s.delta_pp, card.label, stats, card.is_best,
            gap.short if gap is not None else "", bool(gap.favors_high) if gap is not None else True,
        ))
    return out


def _fmt_games(n: int) -> str:
    return f"{n / 10000:.1f}万" if n >= 10000 else str(n)


class AugmentOverlay(QWidget):
    def __init__(self, offset_y: int = 36, theme: Theme | None = None) -> None:
        super().__init__(None)
        self.offset_y = offset_y
        self.theme = theme or Theme.create()
        self._badges: list[Badge] = []
        self._summary = ""
        self._window: Rect | None = None
        self._nickname = ""
        self._avatar = ""
        self.setWindowFlags(
            Qt.FramelessWindowHint
            | Qt.WindowStaysOnTopHint
            | Qt.Tool
            | Qt.WindowTransparentForInput
            | Qt.WindowDoesNotAcceptFocus
        )
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setAttribute(Qt.WA_TransparentForMouseEvents)
        self.setAttribute(Qt.WA_ShowWithoutActivating)

    # ------------------------------------------------------------------ 坐标
    def _dpr(self) -> float:
        screen = self.screen() or QGuiApplication.primaryScreen()
        return screen.devicePixelRatio() if screen else 1.0

    def _to_logical(self, x: float, y: float) -> tuple[float, float]:
        """屏幕物理像素 → 本窗口内的逻辑坐标（假设游戏所在屏幕与主屏缩放一致）。"""
        dpr = self._dpr()
        win = self._window
        ox, oy = (win.left, win.top) if win else (0, 0)
        return (x - ox) / dpr, (y - oy) / dpr

    # ------------------------------------------------------------------ 接口
    def show_advice(self, window: Rect, advice: SelectionAdvice, boxes: list[Box], band_gaps: list | None = None) -> None:
        self._window = window
        self._badges = badges_from_advice(advice, boxes, band_gaps)
        self._summary = advice.summary
        dpr = self._dpr()
        self.setGeometry(QRect(int(window.left / dpr), int(window.top / dpr), int(window.width / dpr), int(window.height / dpr)))
        if not self.isVisible():
            self.show()
        self.update()

    def set_profile(self, nickname: str, avatar_path: str) -> None:
        self._nickname, self._avatar = nickname, avatar_path
        self.update()

    def clear(self) -> None:
        self._badges = []
        self._summary = ""
        self.hide()

    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        if sys.platform == "win32":
            try:
                import ctypes
                from ctypes import wintypes

                WDA_EXCLUDEFROMCAPTURE = 0x11
                fn = ctypes.windll.user32.SetWindowDisplayAffinity
                fn.argtypes = [wintypes.HWND, wintypes.DWORD]
                fn(int(self.winId()), WDA_EXCLUDEFROMCAPTURE)
            except Exception:
                pass

    # ------------------------------------------------------------------ 绘制
    def paintEvent(self, event) -> None:  # noqa: N802
        if not self._badges:
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        for badge in self._badges:
            self._paint_badge(p, badge)
        if self._summary:
            self._paint_summary(p)
        p.end()

    def _paint_badge(self, p: QPainter, b: Badge) -> None:
        t = self.theme
        cx, bottom = self._to_logical(b.box.cx, b.box.bottom)
        f_delta = t.font("num", 22, QFont.DemiBold)
        f_advice = t.font("ui", 12, QFont.DemiBold)
        f_stats = t.font("ui", 11)
        fm_d, fm_a, fm_s = QFontMetrics(f_delta), QFontMetrics(f_advice), QFontMetrics(f_stats)
        text_w = max(fm_d.horizontalAdvance(b.delta), fm_a.horizontalAdvance(b.advice), fm_s.horizontalAdvance(b.stats),
                     fm_s.horizontalAdvance(b.band))
        hex_r = 19
        width = 14 + hex_r * 2 + 12 + text_w + 16
        band_h = fm_s.height() + 1 if b.band else 0
        height = max(hex_r * 2 + 16, fm_d.height() + fm_a.height() + fm_s.height() + band_h + 14)
        rect = QRectF(cx - width / 2, bottom + self.offset_y / self._dpr(), width, height)

        path = QPainterPath()
        path.addRoundedRect(rect, 8, 8)
        p.fillPath(path, QColor(19, 28, 39, 228))
        edge = t.color("brass") if b.highlight else t.color("line")
        p.setPen(QPen(edge, 2.5 if b.highlight else 1.2))
        p.drawPath(path)

        paint_tier_badge(p, t, QPointF(rect.left() + 14 + hex_r, rect.center().y()), hex_r, b.tier)

        x = rect.left() + 14 + hex_r * 2 + 12
        y = rect.top() + 6
        p.setFont(f_delta)
        p.setPen(t.delta_color(b.delta_pp))
        p.drawText(QRectF(x, y, text_w + 4, fm_d.height()), Qt.AlignLeft | Qt.AlignVCenter, b.delta)
        y += fm_d.height()
        p.setFont(f_advice)
        strong = b.highlight or ("重随" in b.advice and "很小" not in b.advice)
        p.setPen(t.color("brass") if strong else t.color("chalk"))
        p.drawText(QRectF(x, y, text_w + 4, fm_a.height()), Qt.AlignLeft | Qt.AlignVCenter, b.advice)
        y += fm_a.height() + 1
        p.setFont(f_stats)
        p.setPen(t.color("fog"))
        p.drawText(QRectF(x, y, text_w + 4, fm_s.height()), Qt.AlignLeft | Qt.AlignVCenter, b.stats)
        if b.band:
            y += fm_s.height() + 1
            p.setPen(t.color("up") if b.band_high else t.color("down"))
            p.drawText(QRectF(x, y, text_w + 4, fm_s.height()), Qt.AlignLeft | Qt.AlignVCenter, b.band)

    def _paint_summary(self, p: QPainter) -> None:
        t = self.theme
        f = t.font("kai", 17)
        fm = QFontMetrics(f)
        width = min(self.width() - 40, fm.horizontalAdvance(self._summary) + 64)
        rect = QRectF((self.width() - width) / 2, 14, width, fm.height() + 16)
        path = QPainterPath()
        path.addRoundedRect(rect, 6, 6)
        p.fillPath(path, QColor(19, 28, 39, 215))
        p.setPen(QPen(t.color("line"), 1))
        p.drawPath(path)
        size = int(rect.height() - 8)
        p.drawPixmap(int(rect.left() + 6), int(rect.top() + 4),
                     avatar_pixmap(t, size, self._nickname, self._avatar, self._dpr()))
        p.setFont(f)
        p.setPen(t.color("chalk"))
        p.drawText(rect.adjusted(size + 14, 0, -12, 0), Qt.AlignVCenter | Qt.AlignLeft,
                   fm.elidedText(self._summary, Qt.ElideRight, int(width - 50)))
