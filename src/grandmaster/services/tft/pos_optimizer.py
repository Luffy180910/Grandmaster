"""云顶自动站位后台寻优服务：在后台线程池运行两阶段站位搜索，按序号向主线程推送探索帧与终审结果。"""

from __future__ import annotations

from collections.abc import Callable, Sequence

from PySide6.QtCore import QObject, Signal

from grandmaster.data.tft.model import Catalog
from grandmaster.engine.tft.battle_sim import SimBoard
from grandmaster.engine.tft.pos_search import PositioningCandidate, PositioningOptions, PositioningResult, optimize_positioning
from grandmaster.services.tft.service import TftService
from grandmaster.services.workers import Workers


class TftPosOptimizer(QObject):
    progress = Signal(object, str)  # SimBoard, 阶段提示
    optimized = Signal(object)  # PositioningResult
    overlayRequested = Signal(object, object)  # PositioningResult | None, PositioningCandidate | None
    overlayVisibleChanged = Signal(bool)  # 屏幕投影当前是否正在显示
    failed = Signal(str)
    busyChanged = Signal(bool)

    _step = Signal(int, object, str)
    _done = Signal(int, object, str)

    def __init__(
        self,
        workers: Workers,
        tft: TftService,
        ruleset_fn: Callable[[Catalog], str],
        parent: QObject | None = None,
    ) -> None:
        super().__init__(parent)
        self._workers = workers
        self._tft = tft
        self._ruleset_fn = ruleset_fn
        self._seq = 0
        self._busy = False
        self._overlay_visible = False
        self.latest: PositioningResult | None = None
        self._step.connect(self._on_step)
        self._done.connect(self._on_done)

    @property
    def busy(self) -> bool:
        return self._busy

    @property
    def overlay_visible(self) -> bool:
        return self._overlay_visible

    def show_overlay(self, result: PositioningResult, candidate: PositioningCandidate) -> None:
        """通知局内叠加层在屏幕上投影/悬浮展示指定候选站位。"""
        self.overlayRequested.emit(result, candidate)

    def hide_overlay(self) -> None:
        """收起屏幕上的站位投影。"""
        self.overlayRequested.emit(None, None)

    def set_overlay_visible(self, visible: bool) -> None:
        if self._overlay_visible != visible:
            self._overlay_visible = visible
            self.overlayVisibleChanged.emit(visible)

    def cancel(self) -> None:
        """盘面被手动改动或清空时立即作废在途寻优结果。"""
        self._seq += 1
        self._set_busy(False)

    def optimize(
        self,
        team_a: SimBoard,
        team_b: SimBoard | None = None,
        *,
        opponents: Sequence[tuple[str, SimBoard]] | None = None,
        stage: str = "4-2",
        options: PositioningOptions | None = None,
    ) -> None:
        catalog = self._tft.catalog
        if catalog is None:
            self.failed.emit("云顶资料尚未就绪")
            return
        if not team_a.units:
            self.failed.emit("请先添加至少 1 名己方弈子")
            return

        self._seq += 1
        seq = self._seq
        stats = self._tft.stats
        ruleset = self._ruleset_fn(catalog)
        opts = options or PositioningOptions(stage=stage)
        opp_list = tuple(opponents) if opponents else None
        self._set_busy(True)

        def job() -> None:
            try:
                res = optimize_positioning(
                    catalog,
                    team_a,
                    team_b if (team_b and team_b.units) else None,
                    opponents=opp_list,
                    stats=stats,
                    options=opts,
                    ruleset_json=ruleset,
                    on_progress=lambda board, _sc, note: self._step.emit(seq, board, note),
                )
                self._done.emit(seq, res, "")
            except Exception as exc:
                self._done.emit(seq, None, str(exc))

        self._workers.net.submit(job)

    def _on_step(self, seq: int, board: SimBoard, note: str) -> None:
        if seq == self._seq:
            self.progress.emit(board, note)

    def _on_done(self, seq: int, result: PositioningResult | None, error: str) -> None:
        if seq != self._seq:
            return
        self._set_busy(False)
        if error or result is None:
            self.failed.emit(error or "站位寻优失败")
            return
        self.latest = result
        self.optimized.emit(result)

    def _set_busy(self, busy: bool) -> None:
        if self._busy != busy:
            self._busy = busy
            self.busyChanged.emit(busy)
