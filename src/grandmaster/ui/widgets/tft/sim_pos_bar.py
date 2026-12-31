"""云顶对局预测页的自动站位推演栏：异步展示寻优帧、原站位与 Top-3 候选切换及白话改动理由。"""

from __future__ import annotations

from collections import deque
from collections.abc import Callable

from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QHBoxLayout, QLabel, QVBoxLayout, QWidget

from grandmaster.engine.tft.battle_sim import SimBoard
from grandmaster.engine.tft.pos_search import PositioningCandidate, PositioningResult
from grandmaster.ui.theme import Theme, motion
from grandmaster.ui.widgets.basic import ElidedLabel, Segmented, button, clear_layout, label, link_button


class _DeltaLabel(QLabel):
    """带正负号的胜率增量数字（按设计规范随深浅外观使用 diff-add / diff-del）。"""

    def __init__(self, theme: Theme) -> None:
        super().__init__("")
        self._theme = theme
        self._sign = 0
        self.setProperty("role", "mono")
        self.recolor()

    def set_delta(self, text: str, sign: int) -> None:
        self._sign = sign
        self.setText(text)
        self.setVisible(bool(text))
        self.recolor()

    def recolor(self) -> None:
        key = "diff-add" if self._sign > 0 else ("diff-del" if self._sign < 0 else "fig-cap-ink")
        self.setStyleSheet(f"color: {self._theme.color(key).name()};")


class SimPosBar(QWidget):
    """「优化站位」控制条 + 候选方案切换（方案一 / 方案二 / 方案三 / 原站位）+ 白话理由。"""

    def __init__(
        self,
        theme: Theme,
        *,
        on_optimize: Callable[[], None],
        on_preview_board: Callable[[SimBoard], None],
        on_pick_candidate: Callable[[PositioningCandidate], None],
        on_toggle_overlay: Callable[[PositioningResult, PositioningCandidate], None] | None = None,
    ) -> None:
        super().__init__()
        self._theme = theme
        self._on_preview_board = on_preview_board
        self._on_pick_candidate = on_pick_candidate
        self._on_toggle_overlay = on_toggle_overlay
        self._result: PositioningResult | None = None
        self._current_cand: PositioningCandidate | None = None
        self._overlay_visible = False
        self._by_key: dict[str, PositioningCandidate] = {}
        self._frames: deque[tuple[SimBoard, str]] = deque()
        self._pending_result: PositioningResult | None = None

        self._anim = QTimer(self)
        self._anim.setInterval(65)
        self._anim.timeout.connect(self._pump_frame)

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(4)

        top = QHBoxLayout()
        top.setSpacing(8)
        top.addWidget(label("自动站位", "kicker"))
        self.btn_optimize = button("优化己方站位", on_optimize)
        top.addWidget(self.btn_optimize)

        self._tabs_host = QHBoxLayout()
        self._tabs_host.setContentsMargins(0, 0, 0, 0)
        top.addLayout(self._tabs_host)

        self.delta_lbl = _DeltaLabel(theme)
        self.delta_lbl.hide()
        top.addWidget(self.delta_lbl)
        self.btn_overlay = link_button("屏幕显示", self._click_overlay)
        self.btn_overlay.hide()
        top.addWidget(self.btn_overlay)
        top.addStretch(1)
        self.meta_lbl = ElidedLabel("")
        self.meta_lbl.setProperty("role", "faint")
        top.addWidget(self.meta_lbl)
        outer.addLayout(top)

        self.reason_lbl = ElidedLabel("")
        self.reason_lbl.setProperty("role", "muted")
        self.reason_lbl.setFixedHeight(20)
        self.reason_lbl.hide()
        outer.addWidget(self.reason_lbl)

        self.tabs: Segmented | None = None

    def set_busy(self, busy: bool) -> None:
        self.btn_optimize.setEnabled(not busy)
        self.btn_optimize.setText("寻优中…" if busy else "优化己方站位")
        if busy:
            self._frames.clear()
            self._pending_result = None
            self._anim.stop()
            self.reason_lbl.setText("正在评估多套站位并通过战斗模拟终审…")
            self.reason_lbl.show()

    def set_overlay_visible(self, visible: bool) -> None:
        self._overlay_visible = visible
        self.btn_overlay.setText("收起显示" if visible else "屏幕显示")

    def _click_overlay(self) -> None:
        if self._on_toggle_overlay is not None and self._result is not None and self._current_cand is not None:
            self._on_toggle_overlay(self._result, self._current_cand)

    def clear_result(self) -> None:
        self._anim.stop()
        self._frames.clear()
        self._pending_result = None
        self._result = None
        self._current_cand = None
        self._by_key.clear()
        self.tabs = None
        clear_layout(self._tabs_host)
        self.delta_lbl.set_delta("", 0)
        self.btn_overlay.hide()
        self.meta_lbl.setText("")
        self.reason_lbl.setText("")
        self.reason_lbl.hide()

    def push_progress(self, board: SimBoard, note: str) -> None:
        if not motion.allowed():
            return
        if len(self._frames) >= 6:
            self._frames.popleft()
        self._frames.append((board, note))
        if not self._anim.isActive():
            self._pump_frame()
            self._anim.start()

    def show_result(self, result: PositioningResult) -> None:
        if motion.allowed() and self._frames:
            self._pending_result = result
            if not self._anim.isActive():
                self._anim.start()
            return
        self._finish_result(result)

    def show_error(self, message: str) -> None:
        self._anim.stop()
        self._frames.clear()
        self._pending_result = None
        self.reason_lbl.setText(message)
        self.reason_lbl.show()

    def _pump_frame(self) -> None:
        if self._frames:
            board, note = self._frames.popleft()
            self.reason_lbl.setText(f"推演中：{note}")
            self.reason_lbl.show()
            self._on_preview_board(board)
            return
        self._anim.stop()
        if self._pending_result is not None:
            res, self._pending_result = self._pending_result, None
            self._finish_result(res)

    def _finish_result(self, result: PositioningResult) -> None:
        self._result = result
        self._by_key.clear()
        clear_layout(self._tabs_host)

        items: list[tuple[str, str]] = []
        for idx, cand in enumerate(result.candidates[:3]):
            k = f"c{idx}"
            self._by_key[k] = cand
            items.append((k, cand.label))
        self._by_key["base"] = result.baseline
        items.append(("base", "原站位"))

        default_key = "c0" if (result.improved and "c0" in self._by_key) else "base"
        self.tabs = Segmented(items, default_key)
        self.tabs.changed.connect(self._on_tab_changed)
        self._tabs_host.addWidget(self.tabs)

        if result.mode == "vs_enemy":
            mode_txt = f"对位{result.opponent_labels[0]}" if result.opponent_labels else "对位当前敌方"
        elif result.mode == "vs_scout_pool":
            mode_txt = f"对位侦查池（{' / '.join(result.opponent_labels[:3])}）"
        else:
            mode_txt = f"对位热门阵容池（{' / '.join(result.opponent_labels[:3])}）"
        self.meta_lbl.setText(f"{mode_txt} · {result.elapsed_ms:.0f} ms")
        self._render_candidate(self._by_key[default_key], emit=True)

    def _on_tab_changed(self, key: str) -> None:
        cand = self._by_key.get(key)
        if cand is not None:
            self._render_candidate(cand, emit=True)

    def _render_candidate(self, cand: PositioningCandidate, *, emit: bool) -> None:
        res = self._result
        if res is None:
            return
        self._current_cand = cand
        self.btn_overlay.setVisible(self._on_toggle_overlay is not None)
        if cand.is_baseline:
            if not res.improved:
                self.delta_lbl.set_delta("当前已是最优", 0)
            else:
                self.delta_lbl.set_delta(f"原胜率 {cand.win_rate:.1%}", 0)
            self.reason_lbl.setText("已切回优化前的原站位，可随时点左侧方案对比。")
        else:
            sign = 1 if cand.win_delta > 0.002 else (-1 if cand.win_delta < -0.002 else 0)
            dmg_txt = f" · 净血量 {cand.damage_delta:+.1f}" if abs(cand.damage_delta) >= 0.1 else ""
            self.delta_lbl.set_delta(f"胜率 {cand.win_delta:+.1%}{dmg_txt}", sign)
            per_opp = ""
            if len(cand.opponent_win_rates) >= 2:
                per_opp = " · ".join(f"{n} {wr:.0%}" for n, wr in cand.opponent_win_rates[:3]) + " · "
            self.reason_lbl.setText(f"{per_opp}站位要点：{cand.reason}")
        self.reason_lbl.show()
        if emit:
            self._on_pick_candidate(cand)
