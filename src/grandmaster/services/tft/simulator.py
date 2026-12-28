"""云顶小局实时胜负预测服务：在后台线程调用 tft-sim，自动丢弃过期的预测请求。"""

from __future__ import annotations

from PySide6.QtCore import QObject, Signal

from grandmaster.data.tft.model import Catalog
from grandmaster.engine.tft.battle_sim import (
    BattlePrediction,
    SimBoard,
    SimUnavailable,
    available,
    catalog_ruleset_json,
    predict_battle,
)
from grandmaster.services.tft.service import TftService
from grandmaster.services.workers import Workers


class TftSimulator(QObject):
    predicted = Signal(object)  # BattlePrediction
    failed = Signal(str)
    busyChanged = Signal(bool)

    _done = Signal(int, object, str)  # seq, BattlePrediction | None, error

    def __init__(self, workers: Workers, tft: TftService, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self.workers, self.tft = workers, tft
        self._seq = 0
        self._busy = False
        self._ruleset_key: tuple[str, str, int] | None = None
        self._ruleset_json: str | None = None
        self.latest: BattlePrediction | None = None
        self._done.connect(self._on_done)

    @staticmethod
    def is_available() -> bool:
        return available()

    def predict(self, team_a: SimBoard, team_b: SimBoard, *, stage: str = "4-2", runs: int = 1000, seed: int = 42) -> None:
        """提交一次预测；如果用户正在连续调整站位或星级，旧的后台计算会自动忽略。"""
        catalog = self.tft.catalog
        if catalog is None:
            self.failed.emit("云顶资料尚未就绪")
            return
        if not available():
            self.failed.emit("未安装 tft_sim 模拟内核，请在 tft-sim 仓库执行 maturin develop --release")
            return
        if not team_a.units or not team_b.units:
            self.latest = None
            self.failed.emit("双方至少各上阵 1 个弈子")
            return

        self._seq += 1
        seq = self._seq
        ruleset = self._ruleset_for(catalog)
        self._set_busy(True)

        def job() -> None:
            try:
                res = predict_battle(catalog, team_a, team_b, stage=stage, runs=runs, seed=seed, ruleset_json=ruleset)
                self._done.emit(seq, res, "")
            except (SimUnavailable, ValueError) as exc:
                self._done.emit(seq, None, str(exc))

        self.workers.net.submit(job)

    def _ruleset_for(self, catalog: Catalog) -> str:
        key = (catalog.season, catalog.patch, len(catalog.units))
        if key != self._ruleset_key or self._ruleset_json is None:
            self._ruleset_key = key
            self._ruleset_json = catalog_ruleset_json(catalog)
        return self._ruleset_json

    def _on_done(self, seq: int, result: BattlePrediction | None, error: str) -> None:
        if seq != self._seq:
            return
        self._set_busy(False)
        if error:
            self.failed.emit(error)
            return
        self.latest = result
        self.predicted.emit(result)

    def _set_busy(self, busy: bool) -> None:
        if self._busy != busy:
            self._busy = busy
            self.busyChanged.emit(busy)
