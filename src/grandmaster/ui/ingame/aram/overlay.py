"""选海克斯时的提示：每张卡底部显示档位、胜率变化和重随建议，顶端一句总结。

提示画在卡片底部的空白处，不挡卡名和说明文字。
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, replace

from PySide6.QtCore import QRect, QRectF, Qt
from PySide6.QtGui import QFontMetrics, QPainter

from grandmaster.engine.aram.reroll import SelectionAdvice
from grandmaster.geometry import Box, Rect
from grandmaster.ui.ingame.passthrough import PassthroughWindow
from grandmaster.ui.theme import Theme, paint_avatar
from grandmaster.ui.theme.shapes import fill, frame, paint_tier
from grandmaster.ui.widgets.aram.wording import edge_text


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
    link: str = ""  # 联动简标，例如「联动「大法师」+6.2%」「联动特效流派」


def badges_from_advice(advice: SelectionAdvice, cards: Sequence, band_gaps: list | None = None) -> list[Badge]:
    """cards：识别到的卡（:class:`~grandmaster.vision.matcher.DetectedCard`），和 advice.cards 顺序一致。"""
    out = []
    gaps = list(band_gaps or [])
    for i, (card, found) in enumerate(zip(advice.cards, cards)):
        s = card.score
        stats = f"胜率 {s.win_rate:.1%}"
        if s.games:
            stats += f" · {_fmt_games(s.games)}局"
        if edge_text(card):
            stats += f" · {edge_text(card)}"
        gap = gaps[i] if i < len(gaps) else None
        out.append(Badge(
            s.augment.id, found.box, found.frame, s.tier, f"{s.delta_pp:+.1f}%", s.delta_pp, card.label, stats, card.is_best,
            gap.short if gap is not None else "",
            s.links[0] if s.links else "",
        ))
    return out


def _fmt_games(n: int) -> str:
    return f"{n / 10000:.1f}万" if n >= 10000 else str(n)


class AugmentOverlay(PassthroughWindow):
    def __init__(self, offset_y: int, theme: Theme) -> None:
        """theme：叠在画面上用的那份，始终是深色。"""
        super().__init__()
        self.offset_y = offset_y
        self.theme = theme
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

    def clear(self) -> None:
        self._badges = []
        self._summary = ""
        self.hide()

    # ------------------------------------------------------------------ 绘制
    def paintEvent(self, event) -> None:
        if not self._badges:
            return
        p = QPainter(self)
        for badge in self._badges:
            self._paint_badge(p, badge)
        if self._summary:
            self._paint_summary(p)
        p.end()

    def _paint_badge(self, p: QPainter, b: Badge) -> None:
        """一张卡的提示。推荐的那张：强调色的边框，档位放在强调色的方块上。"""
        t = self.theme
        lines = [(b.delta, t.font("stat"), t.delta_color(b.delta_pp)),
                 (b.advice, t.font("strong", 13), t.color("ink"))]
        if b.link:
            lines.append((b.link, t.font("small", 11), t.color("accent" if b.highlight else "ink")))
        lines.append((b.stats, t.font("small", 11), t.color("ink-2")))
        if b.band:
            lines.append((b.band, t.font("small", 11), t.color("ink-2")))
        metrics = [QFontMetrics(font) for _, font, _ in lines]
        text_w = max(fm.horizontalAdvance(text) for fm, (text, _, _) in zip(metrics, lines))
        mark, pad = 38, 12
        width = pad + mark + 12 + text_w + pad + 4
        height = max(mark + 2 * pad, sum(fm.height() for fm in metrics) + 14)
        if b.frame is not None:
            cx, bottom = self._to_logical(b.frame.cx, b.frame.bottom - b.frame.h * 0.045)  # 让开卡框
            box = QRectF(round(cx - width / 2), round(bottom - height), width, height)
        else:
            cx, bottom = self._to_logical(b.box.cx, b.box.bottom)
            box = QRectF(round(cx - width / 2), round(bottom + self.offset_y / self.dpr()), width, height)

        p.fillRect(box, t.color("bg", 240))
        frame(p, box, t.color("accent" if b.highlight else "line"), 2 if b.highlight else 1)
        tier = QRectF(box.x() + pad, round(box.center().y() - mark / 2), mark, mark)
        if b.highlight:
            fill(p, tier.x(), tier.y(), mark, mark, t.color("tile"))
            p.setFont(t.font("stat"))
            p.setPen(t.color("tile-ink"))
            p.drawText(tier, Qt.AlignCenter, b.tier)
        else:
            paint_tier(p, t, tier, b.tier)
        x, y = tier.right() + 12, box.y() + 6
        for fm, (text, font, color) in zip(metrics, lines):
            p.setFont(font)
            p.setPen(color)
            p.drawText(QRectF(x, y, text_w + 4, fm.height()), Qt.AlignLeft | Qt.AlignVCenter, text)
            y += fm.height()

    def _paint_summary(self, p: QPainter) -> None:
        t = self.theme
        font = t.font("row-title", 16)
        fm = QFontMetrics(font)
        height = fm.height() + 16
        face = height - 12
        width = min(self.width() - 40, fm.horizontalAdvance(self._summary) + face + 34)
        box = QRectF(round((self.width() - width) / 2), 14, width, height)
        p.fillRect(box, t.color("bg", 232))
        frame(p, box, t.color("line"))
        paint_avatar(p, t, QRectF(box.x() + 6, box.y() + 6, face, face), self._nickname, self._avatar)
        p.setFont(font)
        p.setPen(t.color("ink"))
        p.drawText(box.adjusted(face + 18, 0, -12, 0), Qt.AlignVCenter | Qt.AlignLeft,
                   fm.elidedText(self._summary, Qt.ElideRight, int(width - face - 30)))
