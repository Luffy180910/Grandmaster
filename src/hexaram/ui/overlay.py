"""游戏上方的透明悬浮窗：在每张海克斯卡片下方显示档位、Δ 胜率和重随建议。

- 鼠标点击穿透（WindowTransparentForInput），不会挡住游戏操作。
- Windows 10 2004+ 上设置 WDA_EXCLUDEFROMCAPTURE，避免下一次截屏把悬浮窗本身识别进去。
- 需要游戏使用「无边框」或「窗口」模式，全屏独占模式下任何悬浮窗都显示不出来。
"""

from __future__ import annotations

import sys
from dataclasses import dataclass

from PySide6.QtCore import QRect, QRectF, Qt
from PySide6.QtGui import QColor, QFont, QFontMetrics, QGuiApplication, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QWidget

from hexaram.engine.reroll import SelectionAdvice
from hexaram.vision.capture import Rect
from hexaram.vision.matcher import Box

TIER_COLORS = {
    "S": QColor(255, 128, 0),
    "A": QColor(196, 92, 255),
    "B": QColor(64, 160, 255),
    "C": QColor(140, 200, 120),
    "D": QColor(150, 150, 150),
}


@dataclass(frozen=True)
class Badge:
    box: Box  # 卡片名字的位置（屏幕物理像素）
    tier: str
    title: str
    line2: str
    line3: str
    highlight: bool


def badges_from_advice(advice: SelectionAdvice, boxes: list[Box]) -> list[Badge]:
    out = []
    for card, box in zip(advice.cards, boxes):
        s = card.score
        line3 = f"胜率 {s.win_rate:.1%}"
        if s.games:
            line3 += f" · {_fmt_games(s.games)}局"
        out.append(Badge(box, s.tier, f"{s.tier}  {s.delta_pp:+.1f}%", card.label, line3, card.is_best))
    return out


def _fmt_games(n: int) -> str:
    return f"{n / 10000:.1f}万" if n >= 10000 else str(n)


class AugmentOverlay(QWidget):
    def __init__(self, offset_y: int = 36) -> None:
        super().__init__(None)
        self.offset_y = offset_y
        self._badges: list[Badge] = []
        self._summary = ""
        self._window: Rect | None = None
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
        self._title_font = QFont("Microsoft YaHei UI", 13, QFont.Bold)
        self._body_font = QFont("Microsoft YaHei UI", 10)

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
    def show_advice(self, window: Rect, advice: SelectionAdvice, boxes: list[Box]) -> None:
        self._window = window
        self._badges = badges_from_advice(advice, boxes)
        self._summary = advice.summary
        dpr = self._dpr()
        self.setGeometry(QRect(int(window.left / dpr), int(window.top / dpr), int(window.width / dpr), int(window.height / dpr)))
        if not self.isVisible():
            self.show()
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
        cx, bottom = self._to_logical(b.box.cx, b.box.bottom)
        tm, bm = QFontMetrics(self._title_font), QFontMetrics(self._body_font)
        width = max(tm.horizontalAdvance(b.title), bm.horizontalAdvance(b.line2), bm.horizontalAdvance(b.line3)) + 28
        height = tm.height() + bm.height() * 2 + 18
        rect = QRectF(cx - width / 2, bottom + self.offset_y / self._dpr(), width, height)

        color = TIER_COLORS.get(b.tier, TIER_COLORS["D"])
        path = QPainterPath()
        path.addRoundedRect(rect, 8, 8)
        p.fillPath(path, QColor(12, 14, 20, 215))
        p.setPen(QPen(color, 3 if b.highlight else 1.5))
        p.drawPath(path)

        y = rect.top() + 6
        p.setFont(self._title_font)
        p.setPen(color)
        p.drawText(QRectF(rect.left(), y, rect.width(), tm.height()), Qt.AlignHCenter, b.title)
        y += tm.height() + 3
        p.setFont(self._body_font)
        p.setPen(QColor(255, 220, 120) if b.highlight else QColor(230, 230, 230))
        p.drawText(QRectF(rect.left(), y, rect.width(), bm.height()), Qt.AlignHCenter, b.line2)
        y += bm.height() + 2
        p.setPen(QColor(170, 170, 170))
        p.drawText(QRectF(rect.left(), y, rect.width(), bm.height()), Qt.AlignHCenter, b.line3)

    def _paint_summary(self, p: QPainter) -> None:
        bm = QFontMetrics(self._body_font)
        text = "海斗助手：" + self._summary
        width = min(self.width() - 40, bm.horizontalAdvance(text) + 32)
        rect = QRectF((self.width() - width) / 2, 12, width, bm.height() + 14)
        path = QPainterPath()
        path.addRoundedRect(rect, 6, 6)
        p.fillPath(path, QColor(12, 14, 20, 200))
        p.setFont(self._body_font)
        p.setPen(QColor(255, 220, 120))
        p.drawText(rect, Qt.AlignCenter, bm.elidedText(text, Qt.ElideRight, int(width - 20)))
