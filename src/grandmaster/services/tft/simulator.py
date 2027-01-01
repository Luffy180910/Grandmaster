"""云顶小局实时胜负预测、帧级回放与离线读屏服务：后台调用 tft-sim、棋盘识别与 3D 视觉 Few-shot 检索。"""

from __future__ import annotations

import time
from collections.abc import Callable, Sequence
from pathlib import Path

from PySide6.QtCore import QObject, Signal

from grandmaster.config import Settings
from grandmaster.data.tft.model import Catalog
from grandmaster.engine.tft.battle_sim import (
    BattlePrediction,
    BattleReplay,
    SimBoard,
    SimUnavailable,
    available,
    catalog_ruleset_json,
    predict_battle,
    simulate_replay,
)
from grandmaster.engine.tft.board_infer import InferredMatch
from grandmaster.engine.tft.double_two_star import detect_double_two_star_on_board
from grandmaster.engine.tft.pool_tracker import LivePoolTracker
from grandmaster.services.tft.pos_optimizer import TftPosOptimizer
from grandmaster.services.tft.scan_pipeline import ScanAssets, run_board_scan
from grandmaster.services.tft.service import TftService
from grandmaster.services.workers import Workers
from grandmaster.vision.tft.embedder import UnitFeature
from grandmaster.vision.tft.lobby import LobbySnapshot


def _pick_replay_seed(pred: BattlePrediction, mode: str) -> tuple[int, str]:
    if mode == "team_a" and pred.seeds.team_a_win is not None:
        return pred.seeds.team_a_win, "team_a"
    if mode == "team_b" and pred.seeds.team_b_win is not None:
        return pred.seeds.team_b_win, "team_b"
    return pred.seeds.representative, "representative"


class TftSimulator(QObject):
    predicted = Signal(object)  # BattlePrediction
    poolPredicted = Signal(object)  # list[tuple[int, BattlePrediction]]（潜在 3 对手各自胜率）
    replayChanged = Signal(object, str)  # BattleReplay | None, mode("representative"|"team_a"|"team_b")
    boardScanned = Signal(object, str, str)  # InferredMatch, target("auto"|"enemy"|"enemy_next"|"enemy:0"..), summary
    doubleTwoStarAlert = Signal(object)  # DoubleTwoStarAlert（敌方棋盘读屏发现双两星）
    galleryChanged = Signal()  # Few-shot 样本库更新（自动入库或人工修正确认）
    failed = Signal(str)
    busyChanged = Signal(bool)

    _done = Signal(int, object, object, str, str)  # seq, BattlePrediction | None, BattleReplay | None, mode, error
    _pool_done = Signal(int, object)  # pool_seq, list[tuple[int, BattlePrediction]]
    _replay_done = Signal(int, object, str)  # replay_seq, BattleReplay | None, mode
    _scanned = Signal(int, object, str, str, object, object)  # scan_seq, InferredMatch|None, target, msg, feat_map, meta

    def __init__(
        self,
        settings: Settings,
        workers: Workers,
        tft: TftService,
        ocr_backend: Callable[[], object | None] = lambda: None,
        parent: QObject | None = None,
    ) -> None:
        super().__init__(parent)
        self.settings, self.workers, self.tft, self._ocr_backend = settings, workers, tft, ocr_backend
        self._seq = 0
        self._pool_seq = 0
        self._replay_seq = 0
        self._scan_seq = 0
        self._busy = False
        self._ruleset_key: tuple[str, str, int] | None = None
        self._ruleset_json: str | None = None
        self._assets = ScanAssets(settings)
        self._slot_features: dict[tuple[str, int, int], UnitFeature] = {}
        self._last_boards: tuple[SimBoard, SimBoard, str] | None = None
        self.pool = LivePoolTracker()
        self.last_lobby: LobbySnapshot | None = None
        self.latest: BattlePrediction | None = None
        self.latest_replay: BattleReplay | None = None
        self.replay_mode: str = "representative"
        self._done.connect(self._on_done)
        self._pool_done.connect(self._on_pool_done)
        self._replay_done.connect(self._on_replay_done)
        self._scanned.connect(self._on_scanned)
        self.pos = TftPosOptimizer(workers, tft, self._ruleset_for, self)

    @staticmethod
    def is_available() -> bool:
        return available()

    def vision_status(self) -> tuple[bool, int, int]:
        """返回 ``(视觉编码器是否就绪, 已学弈子种数, 总样本数)``。"""
        return self._assets.vision_status(self.tft.catalog)

    def confirm_unit(self, side: str, row: int, col: int, unit_id: str) -> bool:
        """通道 ②（人工确认 / 修正入库）：把最近一次扫描对应槽位的 3D 特征以最高优先级存入本地库。"""
        catalog = self.tft.catalog
        feat = self._slot_features.get((side, row, col))
        if catalog is None or feat is None or catalog.unit(unit_id) is None:
            return False
        changed = self._assets.confirm_unit(catalog, feat, unit_id)
        if changed:
            self.galleryChanged.emit()
        return changed

    def predict(
        self,
        team_a: SimBoard,
        team_b: SimBoard,
        *,
        stage: str = "4-2",
        runs: int = 1000,
        seed: int = 42,
        replay_mode: str = "representative",
    ) -> None:
        """提交一次蒙特卡洛预测，并同步导出所选模式（默认代表局）的单局可视化回放。"""
        catalog = self.tft.catalog
        if catalog is None:
            self.failed.emit("云顶资料尚未就绪")
            return
        if not available():
            self.failed.emit("未安装 tft_sim 模拟内核，请在 tft-sim 仓库执行 maturin develop --release")
            return
        if not team_a.units or not team_b.units:
            self.latest = None
            self.latest_replay = None
            self._last_boards = None
            self.failed.emit("双方至少各上阵 1 个弈子")
            return

        self._seq += 1
        seq = self._seq
        self._last_boards = (team_a, team_b, stage)
        ruleset = self._ruleset_for(catalog)
        self._set_busy(True)

        def job() -> None:
            try:
                res = predict_battle(catalog, team_a, team_b, stage=stage, runs=runs, seed=seed, ruleset_json=ruleset)
                rep_seed, actual_mode = _pick_replay_seed(res, replay_mode)
                rep = simulate_replay(
                    catalog, team_a, team_b, stage=stage, seed=rep_seed, sample_ticks=2, ruleset_json=ruleset,
                )
                self._done.emit(seq, res, rep, actual_mode, "")
            except (SimUnavailable, ValueError) as exc:
                self._done.emit(seq, None, None, "representative", str(exc))

        self.workers.net.submit(job)

    def predict_pool(
        self,
        team_a: SimBoard,
        opponents: Sequence[tuple[int, SimBoard]],
        *,
        stage: str = "4-2",
        runs: int = 300,
        seed: int = 42,
    ) -> None:
        """快速批量预测己方对多个潜在侦查对手的各自胜率（不阻塞主界面）。"""
        catalog = self.tft.catalog
        valid = [(idx, b) for idx, b in opponents if b.units]
        if catalog is None or not available() or not team_a.units or not valid:
            return
        self._pool_seq += 1
        pseq = self._pool_seq
        ruleset = self._ruleset_for(catalog)

        def job() -> None:
            out: list[tuple[int, BattlePrediction]] = []
            for idx, eb in valid:
                try:
                    res = predict_battle(
                        catalog, team_a, eb, stage=stage, runs=runs, seed=seed + idx * 997, ruleset_json=ruleset,
                    )
                    out.append((idx, res))
                except (SimUnavailable, ValueError):
                    continue
            self._pool_done.emit(pseq, out)

        self.workers.net.submit(job)

    def request_replay(self, mode: str = "representative") -> None:
        """在不重跑 1000 局统计的前提下，秒切代表局 / 己方胜局 / 敌方胜局的可视化回放。"""
        catalog = self.tft.catalog
        pred = self.latest
        boards = self._last_boards
        if catalog is None or pred is None or boards is None:
            return
        team_a, team_b, stage = boards
        rep_seed, actual_mode = _pick_replay_seed(pred, mode)
        self._replay_seq += 1
        rseq = self._replay_seq
        ruleset = self._ruleset_for(catalog)

        def job() -> None:
            rep = simulate_replay(
                catalog, team_a, team_b, stage=stage, seed=rep_seed, sample_ticks=2, ruleset_json=ruleset,
            )
            self._replay_done.emit(rseq, rep, actual_mode)

        self.workers.net.submit(job)

    def scan_screen(self, target: str = "auto", image=None, image_path: Path | None = None) -> None:
        """一键截屏（或读本地截图）离线识别云顶棋盘，并联合 3D 视觉 Few-shot 样本库推断弈子。"""
        catalog = self.tft.catalog
        if catalog is None:
            self.failed.emit("云顶资料尚未就绪")
            return
        stats = self.tft.stats
        ocr = self._ocr_backend()
        self._scan_seq += 1
        seq = self._scan_seq
        self._set_busy(True)

        def job() -> None:
            try:
                inferred, note, feat_map, scan_meta = run_board_scan(
                    self._assets, catalog, stats, target=target, ocr=ocr, image=image, image_path=image_path,
                )
                self._scanned.emit(seq, inferred, target, note, feat_map, scan_meta)
            except Exception as exc:
                self._scanned.emit(seq, None, target, f"读屏识别失败：{exc}", {}, {})

        self.workers.ocr.submit(job)

    def _ruleset_for(self, catalog: Catalog) -> str:
        key = (catalog.season, catalog.patch, len(catalog.units))
        if key != self._ruleset_key or self._ruleset_json is None:
            self._ruleset_key = key
            self._ruleset_json = catalog_ruleset_json(catalog)
        return self._ruleset_json

    def _on_done(
        self,
        seq: int,
        result: BattlePrediction | None,
        replay: BattleReplay | None,
        mode: str,
        error: str,
    ) -> None:
        if seq != self._seq:
            return
        self._set_busy(False)
        if error:
            self.failed.emit(error)
            return
        self.latest = result
        self.latest_replay = replay
        self.replay_mode = mode
        self.predicted.emit(result)
        self.replayChanged.emit(replay, mode)

    def _on_pool_done(self, pseq: int, results: list) -> None:
        if pseq == self._pool_seq:
            self.poolPredicted.emit(results)

    def _on_replay_done(self, rseq: int, replay: BattleReplay | None, mode: str) -> None:
        if rseq != self._replay_seq:
            return
        self.latest_replay = replay
        self.replay_mode = mode
        self.replayChanged.emit(replay, mode)

    def _on_scanned(
        self,
        seq: int,
        inferred: InferredMatch | None,
        target: str,
        message: str,
        feat_map: dict,
        scan_meta: dict,
    ) -> None:
        if seq != self._scan_seq:
            return
        self._set_busy(False)
        if inferred is None:
            self.failed.emit(message)
            return
        bench_units = tuple(scan_meta.get("bench", ()))
        shop_ids = tuple(scan_meta.get("shop", ()))
        if (lobby := scan_meta.get("lobby")) is not None:
            self.last_lobby = lobby
        is_enemy = target == "enemy" or target.startswith("enemy")
        if is_enemy:
            for k in [k for k in self._slot_features if k[0] == "b"]:
                self._slot_features.pop(k, None)
            enemy_board = inferred.team_a if inferred.team_a.units else inferred.team_b
            scout_idx = int(target.split(":")[1]) if ":" in target and target.split(":")[1].isdigit() else 0
            self.pool.update_scout(scout_idx, enemy_board.units, bench_units)
        else:
            if inferred.team_a.units:
                for k in [k for k in self._slot_features if k[0] == "a"]:
                    self._slot_features.pop(k, None)
                self.pool.update_own_board(inferred.team_a.units)
                if bench_units:
                    self.pool.update_own_bench(bench_units)
            if inferred.team_b.units:
                for k in [k for k in self._slot_features if k[0] == "b"]:
                    self._slot_features.pop(k, None)
                self.pool.update_scout(0, inferred.team_b.units)
        if shop_ids:
            self.pool.update_shop(shop_ids)
        self._slot_features.update(feat_map)
        self.boardScanned.emit(inferred, target, message)
        self.galleryChanged.emit()
        if self.settings.tft_double_two_star_alert and self.tft.catalog is not None:
            enemy_board = (inferred.team_a if inferred.team_a.units else inferred.team_b) if is_enemy else inferred.team_b
            if enemy_board.units or (is_enemy and bench_units):
                for alert in detect_double_two_star_on_board(
                    self.tft.catalog, enemy_board, bench_units=bench_units if is_enemy else (), at=time.time(),
                ):
                    self.doubleTwoStarAlert.emit(alert)

    def _set_busy(self, busy: bool) -> None:
        if self._busy != busy:
            self._busy = busy
            self.busyChanged.emit(busy)
