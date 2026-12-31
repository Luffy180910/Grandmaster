"""双两星追三强提醒横幅：发现对手持有 2 个两星同弈子时在画面顶部居中弹出醒目警示。

纸墨终端深色叠加风格（直角细边、强警示左侧色条、倒计时进度条、点击穿透、不入截屏）。
"""

from __future__ import annotations

import math
import time
from collections import deque

from PySide6.QtCore import QRect, QRectF, Qt, QTimer
from PySide6.QtGui import QColor, QFontMetrics, QGuiApplication, QPainter
from PySide6.QtWidgets import QApplication

from grandmaster.engine.tft.double_two_star import DoubleTwoStarAlert
from grandmaster.geometry import Rect
from grandmaster.ui.icons import IconCache
from grandmaster.ui.ingame.passthrough import PassthroughWindow, locate
from grandmaster.ui.theme import Theme, motion
from grandmaster.ui.theme.shapes import frame

SHOW_MS = 9000  # 每条强提醒停留 9 秒，确保准备阶段一眼看到
PULSE_S = 2.6  # 前 2.6 秒柔和呼吸高亮，随后稳态展示
TICK_MS = 45
BANNER_W = 456
BANNER_H = 88

# 1~3 费暖琥珀警示色；4~5 费高危三星朱红警示色
WARN_AMBER = QColor("#E5A93C")
WARN_RED = QColor("#E05A47")


def _play_alert_sound() -> None:
    """发出轻脆系统提示音；无头测试环境自动静默。"""
    app = QApplication.instance()
    if app is None:
        return
    if (QGuiApplication.platformName() or "").lower() in ("offscreen", "minimal"):
        return
    try:
        QApplication.beep()
    except Exception:
        pass


class DoubleTwoStarBanner(PassthroughWindow):
    """顶部居中强提醒横幅，自动排队展示连续触发的多条追三预警。"""

    def __init__(self, theme: Theme, icons: IconCache | None = None) -> None:
        super().__init__()
        self.theme = theme
        self.icons = icons
        self._current: DoubleTwoStarAlert | None = None
        self._queue: deque[DoubleTwoStarAlert] = deque(maxlen=6)
        self._window: Rect | None = None
        self._started_at: float = 0.0
        self._tick = QTimer(self)
        self._tick.setInterval(TICK_MS)
        self._tick.timeout.connect(self._on_tick)
        if icons is not None:
            icons.loaded.connect(self._on_icon_loaded)

    @property
    def current_alert(self) -> DoubleTwoStarAlert | None:
        return self._current

    def set_game_window(self, window: Rect | None) -> None:
        self._window = window
        if self.isVisible():
            self._place()

    def show_alert(self, alert: DoubleTwoStarAlert, window: Rect | None = None) -> None:
        if window is not None:
            self._window = window
        if self._current is not None and self.isVisible():
            # 同一弈子更新条数时直接刷新当前条；不同弈子排队顺次展示
            if self._current.unit_id == alert.unit_id and self._current.player_tag == alert.player_tag:
                self._activate(alert)
                return
            self._queue.append(alert)
            return
        self._activate(alert)

    def dismiss(self) -> None:
        self._tick.stop()
        self._queue.clear()
        self._current = None
        self.hide()

    def _activate(self, alert: DoubleTwoStarAlert) -> None:
        self._current = alert
        self._started_at = time.monotonic()
        self._place()
        self.show()
        self.raise_()
        self.update()
        _play_alert_sound()
        if not self._tick.isActive():
            self._tick.start()

    def _place(self) -> None:
        if self._window is not None and self._window.width >= 640 and self._window.height >= 360:
            win, screen = locate(self._window)
            x = win.left() + (win.width() - BANNER_W) // 2
            y = win.top() + max(46, int(win.height() * 0.068))
        else:
            screen = QGuiApplication.primaryScreen().availableGeometry()
            x = screen.left() + (screen.width() - BANNER_W) // 2
            y = screen.top() + 32
        x = max(screen.left() + 8, min(x, screen.right() - BANNER_W - 8))
        y = max(screen.top() + 8, min(y, screen.bottom() - BANNER_H - 8))
        self.setGeometry(QRect(x, y, BANNER_W, BANNER_H))

    def _on_tick(self) -> None:
        elapsed_ms = (time.monotonic() - self._started_at) * 1000.0
        if elapsed_ms >= SHOW_MS:
            if self._queue:
                self._activate(self._queue.popleft())
            else:
                self.dismiss()
            return
        self.update()

    def _on_icon_loaded(self, url: str) -> None:
        if self._current is not None and self._current.icon == url and self.isVisible():
            self.update()

    def paintEvent(self, event) -> None:
        alert = self._current
        if alert is None:
            return
        t = self.theme
        elapsed = max(0.0, time.monotonic() - self._started_at)
        remain = max(0.0, 1.0 - (elapsed * 1000.0) / SHOW_MS)
        high_tier = alert.cost >= 4
        accent = QColor(WARN_RED if high_tier else WARN_AMBER)

        pulse = 0.0
        if motion.allowed() and elapsed < PULSE_S:
            pulse = 0.5 + 0.5 * math.sin(elapsed * 8.5)

        p = QPainter(self)
        box = QRectF(0, 0, self.width(), self.height())
        p.fillRect(box, t.color("bg", 248))

        # 呼吸高亮层（前 2.6 秒极轻的暖色洗底，立刻抓眼球但不刺眼）
        if pulse > 0.02:
            wash = QColor(accent)
            wash.setAlpha(int(26 * pulse))
            p.fillRect(box, wash)

        # 2px 外框 + 左侧 6px 实色警示竖条
        frame(p, box, accent, 2)
        p.fillRect(QRectF(0, 0, 6, self.height()), accent)

        # 弈子头像（48×48 直角框）
        av_rect = QRectF(18, 18, 48, 48)
        pm = self.icons.scaled(alert.icon, 48) if (self.icons is not None and alert.icon) else None
        if pm is not None and not pm.isNull():
            p.drawPixmap(av_rect.toRect(), pm)
        else:
            p.fillRect(av_rect, t.color("bg-raised", 255))
            p.setFont(t.font("row-title", 18))
            p.setPen(accent)
            p.drawText(av_rect, Qt.AlignCenter, (alert.unit_name or "?")[:1])
        frame(p, av_rect, accent, 1)

        # 文本区
        tx = 78.0
        tw = self.width() - tx - 16.0
        cost_txt = f"{alert.cost}费 · " if alert.cost else ""
        kicker = f"追三强提醒 · {cost_txt}{alert.player_tag}"
        if alert.source == "demo":
            kicker += " · 效果演示"
        headline = f"对手持有 {alert.count} 个两星 {alert.unit_name}"
        need = max(1, 9 - alert.count * 3)
        sub = (
            f"棋盘扫描发现 {alert.count} 个两星 · 距三星仅差 {need} 张，建议留意卡牌"
            if alert.source == "board"
            else f"距三星仅差 {need} 张 · 建议立刻侦查并酌情卡牌"
        )

        p.setFont(t.font("chrome", 11))
        p.setPen(accent)
        p.drawText(QRectF(tx, 12, tw, 16), Qt.AlignLeft | Qt.AlignVCenter, kicker)

        h_font = t.font("row-title", 16)
        p.setFont(h_font)
        p.setPen(t.color("ink"))
        p.drawText(
            QRectF(tx, 30, tw, 24),
            Qt.AlignLeft | Qt.AlignVCenter,
            QFontMetrics(h_font).elidedText(headline, Qt.ElideRight, int(tw)),
        )

        s_font = t.font("small", 12)
        p.setFont(s_font)
        p.setPen(t.color("ink-2"))
        p.drawText(
            QRectF(tx, 56, tw, 18),
            Qt.AlignLeft | Qt.AlignVCenter,
            QFontMetrics(s_font).elidedText(sub, Qt.ElideRight, int(tw)),
        )

        # 底部剩余展示时间进度条
        bar_w = max(0.0, (self.width() - 6.0) * remain)
        p.fillRect(QRectF(6.0, self.height() - 3.0, bar_w, 3.0), accent)
        p.end()
