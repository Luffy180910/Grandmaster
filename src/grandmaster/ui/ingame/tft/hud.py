"""云顶局内叠加层总控：双两星追三强提醒横幅 + 站位优化屏幕投影 / 悬浮示意卡。

与 ``AramHud`` 并列挂在 ``InGameLayer`` 中；全部窗口均为点击穿透且不入截屏。
"""

from __future__ import annotations

import time

from PySide6.QtCore import QObject, QTimer, Signal

from grandmaster.engine.tft.double_two_star import DoubleTwoStarAlert
from grandmaster.engine.tft.pos_diff import PosMove, compute_pos_moves
from grandmaster.engine.tft.pos_search import PositioningCandidate, PositioningResult
from grandmaster.geometry import Rect
from grandmaster.system.windows import GAME_WINDOW_CLASS, window_info
from grandmaster.ui.icons import IconCache
from grandmaster.ui.ingame.passthrough import PassthroughWindow
from grandmaster.ui.ingame.tft.alert import DoubleTwoStarBanner
from grandmaster.ui.ingame.tft.pos_overlay import BoardProjectionOverlay, FloatingPosCard
from grandmaster.ui.theme import Theme

POS_DISPLAY_MS = 25000  # 站位投影最长停留 25 秒（备战时间），可随时在界面点「收起显示」
TRACK_MS = 250


def _valid_rect(rect: Rect | None) -> bool:
    return rect is not None and rect.width >= 640 and rect.height >= 360 and rect.left > -8000 and rect.top > -8000


class TftHud(QObject):
    """管理云顶专属的两个局内叠加功能：追三强提醒与最优站位屏幕投影。"""

    alertShown = Signal(object)  # DoubleTwoStarAlert（供路飞桌宠同步搭话）

    def __init__(self, controller, theme: Theme, icons: IconCache | None = None, window_finder=window_info) -> None:
        super().__init__()
        self.c = controller
        self.s = controller.settings
        self.window_finder = window_finder
        self.alert = DoubleTwoStarBanner(theme, icons)
        self.board_overlay = BoardProjectionOverlay(theme, icons)
        self.floating_card = FloatingPosCard(theme, icons)

        self._last_game_rect: Rect | None = None
        self._pos_plan: tuple[PositioningResult, PositioningCandidate, tuple[PosMove, ...]] | None = None
        self._pos_started_at: float = 0.0

        self._timer = QTimer(self)
        self._timer.setInterval(TRACK_MS)
        self._timer.timeout.connect(self._tick_pos)

        controller.journal.seen.connect(self._on_seen)
        controller.journal.doubleTwoStarAlert.connect(self._on_alert)
        controller.tft_sim.doubleTwoStarAlert.connect(self._on_alert)
        controller.tft_sim.pos.overlayRequested.connect(self._on_overlay_requested)

    # ------------------------------------------------------------------ 游戏窗口跟踪
    def _on_seen(self, look) -> None:
        if look is not None and _valid_rect(look.window):
            self._last_game_rect = look.window
            self.alert.set_game_window(look.window)
            if self._pos_plan is not None:
                self._refresh_pos_overlay()
        elif look is None:
            # 切出游戏窗口时，保留最近窗口矩形以便 window_finder 二次核验
            if self._pos_plan is not None:
                self._refresh_pos_overlay()

    def _find_game_rect(self) -> Rect | None:
        info = self.window_finder(GAME_WINDOW_CLASS)
        if info is not None and _valid_rect(info.rect):
            self._last_game_rect = info.rect
            return info.rect
        if self._last_game_rect is not None and _valid_rect(self._last_game_rect):
            return self._last_game_rect
        return None

    # ------------------------------------------------------------------ 双两星追三强提醒
    def _on_alert(self, alert: DoubleTwoStarAlert) -> None:
        if alert.source != "demo" and not self.s.tft_double_two_star_alert:
            return
        self.alert.show_alert(alert, self._find_game_rect())
        self.alertShown.emit(alert)

    # ------------------------------------------------------------------ 最优站位屏幕投影
    def _on_overlay_requested(self, result: PositioningResult | None, cand: PositioningCandidate | None) -> None:
        if result is None or cand is None:
            self.hide_pos()
            return
        moves = compute_pos_moves(self.c.tft.catalog, result.baseline.board, cand.board)
        self._pos_plan = (result, cand, moves)
        self._pos_started_at = time.monotonic()
        self._refresh_pos_overlay()
        if not self._timer.isActive():
            self._timer.start()
        self.c.tft_sim.pos.set_overlay_visible(True)

    def _tick_pos(self) -> None:
        if self._pos_plan is None:
            self._timer.stop()
            return
        elapsed_ms = (time.monotonic() - self._pos_started_at) * 1000.0
        if elapsed_ms >= POS_DISPLAY_MS:
            self.hide_pos()
            return
        self._refresh_pos_overlay()

    def _refresh_pos_overlay(self) -> None:
        if self._pos_plan is None:
            return
        result, cand, moves = self._pos_plan
        remain = max(0.0, 1.0 - ((time.monotonic() - self._pos_started_at) * 1000.0) / POS_DISPLAY_MS)
        game_rect = self._find_game_rect()
        if game_rect is not None:
            self.floating_card.clear()
            self.board_overlay.set_plan(game_rect, result, cand, moves, remain)
        else:
            self.board_overlay.clear()
            self.floating_card.set_plan(result, cand, moves, remain)

    def hide_pos(self) -> None:
        self._timer.stop()
        self._pos_plan = None
        self.board_overlay.clear()
        self.floating_card.clear()
        self.c.tft_sim.pos.set_overlay_visible(False)

    def apply(self) -> None:
        if not self.s.tft_double_two_star_alert:
            self.alert.dismiss()
        if not self.s.tft_pos_overlay and self._pos_plan is not None:
            self.hide_pos()

    def windows(self) -> tuple[PassthroughWindow, ...]:
        return (self.alert, self.board_overlay, self.floating_card)

    def close(self) -> None:
        self._timer.stop()
        for w in self.windows():
            w.close()
