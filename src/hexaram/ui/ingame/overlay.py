"""选海克斯时的提示：每张卡底部显示档位、胜率变化和重随建议，顶端一句总结。

提示画在卡片底部的空白处，不挡卡名和说明文字。
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, replace

from PySide6.QtCore import QPointF, QRect, QRectF, Qt
from PySide6.QtGui import QFont, QFontMetrics, QPainter, QPainterPath, QPen

from hexaram.engine.reroll import SelectionAdvice
from hexaram.geometry import Box, Rect
from hexaram.ui.ingame.passthrough import PassthroughWindow
from hexaram.ui.theme import Theme, avatar_pixmap, paint_tier_badge
from hexaram.ui.wording import edge_text


@dataclass(frozen=True)
class Badge:
    augment_id: int
    box: Box  # 卡片名字的位置（屏幕物理像素）
    frame: Box | None  # 整张卡的位置；不知道时画在名字下面
    tier: str
    delta: str
    delta_pp: float
    advice: str
    stats: str
    highlight: bool
    band: str = ""  # 分段对比，例如「高分段 +4.7」；不明显时为空


def badges_from_advice(advice: SelectionAdvice, cards: Sequence, band_gaps: list | None = None) -> list[Badge]:
    """cards：识别到的卡（:class:`~hexaram.vision.matcher.DetectedCard`），和 advice.cards 顺序一致。"""
    out = []
    gaps = list(band_gaps or [])
    for i, (card, found) in enumerate(zip(advice.cards, cards)):
        s = card.score
        stats = f"胜率 {s.win_rate:.1%}"
        if s.games:
            stats += f"，{_fmt_games(s.games)}局"
        if edge_text(card):
            stats += f"，{edge_text(card)}"
        gap = gaps[i] if i < len(gaps) else None
        out.append(Badge(
            s.augment.id, found.box, found.frame, s.tier, f"{s.delta_pp:+.1f}%", s.delta_pp, card.label, stats, card.is_best,
            gap.short if gap is not None else "",
        ))
    return out


def _fmt_games(n: int) -> str:
    return f"{n / 10000:.1f}万" if n >= 10000 else str(n)


class AugmentOverlay(PassthroughWindow):
    def __init__(self, offset_y: int = 36, theme: Theme | None = None) -> None:
        super().__init__()
        self.offset_y = offset_y
        self.theme = (theme or Theme.create()).hud()  # 叠在游戏画面上，始终用深色
        self._badges: list[Badge] = []
        self._summary = ""
        self._window: Rect | None = None
        self._nickname = ""
        self._avatar = ""

    # ------------------------------------------------------------------ 坐标
    def _to_logical(self, x: float, y: float) -> tuple[float, float]:
        """屏幕物理像素 → 本窗口内的逻辑坐标（假设游戏所在屏幕与主屏缩放一致）。"""
        dpr = self.dpr()
        win = self._window
        ox, oy = (win.left, win.top) if win else (0, 0)
        return (x - ox) / dpr, (y - oy) / dpr

    # ------------------------------------------------------------------ 接口
    def show_advice(self, window: Rect, advice: SelectionAdvice, cards: Sequence, band_gaps: list | None = None,
                    missing: int = 0) -> None:
        self._window = window
        self._badges = badges_from_advice(advice, cards, band_gaps)
        self._summary = (f"有 {missing} 张没认出来，只比较其他的；" if missing else "") + advice.summary
        dpr = self.dpr()
        self.setGeometry(QRect(int(window.left / dpr), int(window.top / dpr), int(window.width / dpr), int(window.height / dpr)))
        if not self.isVisible():
            self.show()
        self.update()

    def show_waiting(self, valid: Sequence[int]) -> None:
        """有卡正在换：收起变了的那张和推荐，等读到新的再比较。"""
        self._badges = [replace(b, highlight=False, advice="等其他卡") for b in self._badges if b.augment_id in valid]
        self._summary = "有卡正在换，读到后重新比较" if self._badges else ""
        self.update()

    def set_profile(self, nickname: str, avatar_path: str) -> None:
        self._nickname, self._avatar = nickname, avatar_path
        self.update()

    def set_accent(self, accent: str) -> None:
        self.theme.set_look(accent, "dark")
        self.update()

    def clear(self) -> None:
        self._badges = []
        self._summary = ""
        self.hide()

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
        if b.frame is not None:
            cx, bottom = self._to_logical(b.frame.cx, b.frame.bottom - b.frame.h * 0.045)  # 让开卡框
            rect = QRectF(cx - width / 2, bottom - height, width, height)
        else:
            cx, bottom = self._to_logical(b.box.cx, b.box.bottom)
            rect = QRectF(cx - width / 2, bottom + self.offset_y / self.dpr(), width, height)

        path = QPainterPath()
        path.addRoundedRect(rect, 10, 10)
        p.fillPath(path, t.soft("deck", 236))
        if b.highlight:
            p.setPen(QPen(t.color("brass"), 2.2))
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
            p.setPen(t.color("fog"))
            p.drawText(QRectF(x, y, text_w + 4, fm_s.height()), Qt.AlignLeft | Qt.AlignVCenter, b.band)

    def _paint_summary(self, p: QPainter) -> None:
        t = self.theme
        f = t.font("kai", 17)
        fm = QFontMetrics(f)
        width = min(self.width() - 40, fm.horizontalAdvance(self._summary) + 64)
        rect = QRectF((self.width() - width) / 2, 14, width, fm.height() + 16)
        path = QPainterPath()
        path.addRoundedRect(rect, 10, 10)
        p.fillPath(path, t.soft("deck", 228))
        size = int(rect.height() - 8)
        p.drawPixmap(int(rect.left() + 6), int(rect.top() + 4),
                     avatar_pixmap(t, size, self._nickname, self._avatar, self.dpr()))
        p.setFont(f)
        p.setPen(t.color("chalk"))
        p.drawText(rect.adjusted(size + 14, 0, -12, 0), Qt.AlignVCenter | Qt.AlignLeft,
                   fm.elidedText(self._summary, Qt.ElideRight, int(width - 50)))
