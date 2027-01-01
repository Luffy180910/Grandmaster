"""云顶小局实时胜负预测、帧级回放与离线读屏服务：后台调用 tft-sim、棋盘识别与 3D 视觉 Few-shot 检索。"""

from __future__ import annotations

import time
from collections.abc import Callable, Sequence
from pathlib import Path

from PySide6.QtCore import QObject, Signal

from grandmaster.config import Settings
from grandmaster.data.bundled import bundled_icons_dir, bundled_tft_gallery, bundled_tft_vision_model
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
from grandmaster.engine.tft.board_infer import InferredMatch, RawPanelUnit, RawSlot, infer_match
from grandmaster.engine.tft.double_two_star import detect_double_two_star_on_board
from grandmaster.engine.tft.pool_tracker import LivePoolTracker
from grandmaster.services.tft.pos_optimizer import TftPosOptimizer
from grandmaster.services.tft.service import TftService
from grandmaster.services.workers import Workers
from grandmaster.system.windows import find_game_window
from grandmaster.vision.capture import grab, primary_monitor
from grandmaster.services.tft.capture_extras import embed_board_and_bench, resolve_icon_paths
from grandmaster.vision.tft.bench_shop import scan_bench, scan_shop
from grandmaster.vision.tft.board import DetectedSlot, IconTemplates, extract_game_frame, normalize_frame, scan_board
from grandmaster.vision.tft.embedder import MODEL_FILE, BoardEmbedder, UnitFeature, resolve_model_path
from grandmaster.vision.tft.gallery import UnitGallery
from grandmaster.vision.tft.lobby import LobbySnapshot, read_lobby_snapshot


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
    _scanned = Signal(int, object, str, str, object, object)  # scan_seq, InferredMatch|None, target, message, feature_map, scan_meta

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
        self._tpl_key: tuple[str, str, int, int] | None = None
        self._templates: IconTemplates | None = None
        self._embedder: BoardEmbedder | None = None
        self._gallery_set: int | None = None
        self._gallery: UnitGallery | None = None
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
        emb = self._get_embedder()
        catalog = self.tft.catalog
        if catalog is None:
            return emb.available(), 0, 0
        gal = self._get_gallery(catalog.set_no)
        units, total = gal.stats()
        return emb.available(), units, total

    def confirm_unit(self, side: str, row: int, col: int, unit_id: str) -> bool:
        """通道 ②（人工确认 / 修正入库）：把最近一次扫描对应槽位的 3D 特征以最高优先级存入本地库。"""
        catalog = self.tft.catalog
        feat = self._slot_features.get((side, row, col))
        if catalog is None or feat is None or catalog.unit(unit_id) is None:
            return False
        gal = self._get_gallery(catalog.set_no)
        changed = gal.add(unit_id, feat, source="manual")
        if changed:
            gal.save(self._gallery_path(catalog.set_no))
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
                rep = simulate_replay(catalog, team_a, team_b, stage=stage, seed=rep_seed, sample_ticks=2, ruleset_json=ruleset)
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
                    res = predict_battle(catalog, team_a, eb, stage=stage, runs=runs, seed=seed + idx * 997, ruleset_json=ruleset)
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
            rep = simulate_replay(catalog, team_a, team_b, stage=stage, seed=rep_seed, sample_ticks=2, ruleset_json=ruleset)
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
                from PIL import Image

                img = image
                win = None
                if img is None and image_path is not None:
                    with Image.open(image_path) as loaded:
                        img = loaded.convert("RGB")
                elif img is None:
                    win = find_game_window() or primary_monitor()
                    img = grab(win)
                templates = self._templates_for(catalog)
                raw = scan_board(img, templates, window=win, ocr=ocr)
                if not raw.team_a and not raw.team_b:
                    self._scanned.emit(seq, None, target, "画面里没有看到云顶棋盘上的弈子血条，请在备战或刚开打时识别", {}, {})
                    return

                native_img = extract_game_frame(img, win)
                norm_img = normalize_frame(native_img)
                bench_raw = scan_bench(norm_img, native=native_img)
                shop_cards = scan_shop(norm_img, templates.traits, catalog, native=native_img) if templates.traits else ()
                lobby = read_lobby_snapshot(norm_img, native=native_img)

                all_slots: list[DetectedSlot] = [*raw.team_a, *raw.team_b]
                gallery = self._get_gallery(catalog.set_no)
                feats, matches, bench_units = embed_board_and_bench(all_slots, bench_raw, self._get_embedder(), gallery)
                na_raw = len(raw.team_a)
                feats_a, feats_b = feats[:na_raw], feats[na_raw:]
                matches_a, matches_b = matches[:na_raw], matches[na_raw:]

                inferred = infer_match(
                    catalog,
                    stats,
                    stage=raw.stage,
                    slots_a=[RawSlot(s.row, s.col, s.star, s.items, m.candidates, m.confident) for s, m in zip(raw.team_a, matches_a)],
                    slots_b=[RawSlot(s.row, s.col, s.star, s.items, m.candidates, m.confident) for s, m in zip(raw.team_b, matches_b)],
                    panel_units=[RawPanelUnit(p.unit_id, p.star) for p in raw.panel_units],
                    raw_traits=raw.traits,
                )

                learned = self._auto_learn_from_panel(catalog, gallery, raw.panel_units, inferred, feats_a)
                feat_map = self._build_feature_map(target, inferred, feats_a, feats_b)
                scan_meta = {"bench": bench_units, "shop": tuple(c.unit_id for c in shop_cards), "lobby": lobby}

                na, nb = len(inferred.team_a.units), len(inferred.team_b.units)
                unsure = sum(1 for m in (*inferred.meta_a, *inferred.meta_b) if not m.confident)
                note = (
                    f"已从画面识别对手 {na or nb} 名弈子" if (target == "enemy" or target.startswith("enemy"))
                    else (f"已从画面识别己方 {na} 人、敌方 {nb} 人" if (na and nb) else f"已从画面识别己方 {na} 人")
                )
                if unsure:
                    note += f"（{unsure} 处标黄待确认，点选即可教会视觉库）"
                if learned:
                    note += f" · 自动记入 {learned} 张样本"
                self._scanned.emit(seq, inferred, target, note, feat_map, scan_meta)
            except Exception as exc:
                self._scanned.emit(seq, None, target, f"读屏识别失败：{exc}", {}, {})

        self.workers.ocr.submit(job)

    def _auto_learn_from_panel(
        self,
        catalog: Catalog,
        gallery: UnitGallery,
        panel_units,
        inferred: InferredMatch,
        feats_a: list[UnitFeature | None],
    ) -> int:
        if not panel_units or len(panel_units) < len(inferred.team_a.units) or not feats_a:
            return 0
        added = 0
        for u, meta, feat in zip(inferred.team_a.units, inferred.meta_a, feats_a):
            if feat is not None and meta.confident and meta.source.startswith("panel"):
                if gallery.add(u.unit_id, feat, source="panel"):
                    added += 1
        if added:
            gallery.save(self._gallery_path(catalog.set_no))
        return added

    @staticmethod
    def _build_feature_map(
        target: str,
        inferred: InferredMatch,
        feats_a: list[UnitFeature | None],
        feats_b: list[UnitFeature | None],
    ) -> dict[tuple[str, int, int], UnitFeature]:
        out: dict[tuple[str, int, int], UnitFeature] = {}
        if target == "enemy" or target.startswith("enemy"):
            units = inferred.team_a.units or inferred.team_b.units
            feats = feats_a if inferred.team_a.units else feats_b
            for u, f in zip(units, feats):
                if f is not None:
                    out[("b", u.row, u.col)] = f
        else:
            for side, units, feats in (("a", inferred.team_a.units, feats_a), ("b", inferred.team_b.units, feats_b)):
                for u, f in zip(units, feats):
                    if f is not None:
                        out[(side, u.row, u.col)] = f
        return out

    def _get_embedder(self) -> BoardEmbedder:
        if self._embedder is None:
            model = resolve_model_path([
                bundled_tft_vision_model(),
                self.settings.resolved_data_dir() / "tft" / "models" / MODEL_FILE,
            ])
            self._embedder = BoardEmbedder(model)
        return self._embedder

    def _gallery_path(self, set_no: int | None) -> Path:
        return self.settings.resolved_data_dir() / "tft" / "vision" / f"gallery_s{set_no or 0}.npz"

    def _get_gallery(self, set_no: int | None) -> UnitGallery:
        if self._gallery is None or self._gallery_set != set_no:
            self._gallery_set = set_no
            self._gallery = UnitGallery.load(self._gallery_path(set_no), bundled_tft_gallery(set_no))
        return self._gallery

    def _templates_for(self, catalog: Catalog) -> IconTemplates:
        key = (catalog.season, catalog.patch, len(catalog.items), len(catalog.traits))
        if key != self._tpl_key or self._templates is None:
            dirs = [d for d in (bundled_icons_dir(), self.settings.resolved_data_dir() / "icons") if d is not None]
            self._tpl_key = key
            self._templates = IconTemplates(
                resolve_icon_paths(dirs, {it.id: it.icon for it in catalog.items.values()}),
                resolve_icon_paths(dirs, {u.id: u.icon for u in catalog.units.values()}),
                resolve_icon_paths(dirs, {t.id: t.icon for t in catalog.traits.values()}),
            )
        return self._templates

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

    def _on_scanned(self, seq: int, inferred: InferredMatch | None, target: str, message: str, feat_map: dict, scan_meta: dict) -> None:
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
                    self.tft.catalog, enemy_board, bench_units=bench_units if is_enemy else (), at=time.time()
                ):
                    self.doubleTwoStarAlert.emit(alert)

    def _set_busy(self, busy: bool) -> None:
        if self._busy != busy:
            self._busy = busy
            self.busyChanged.emit(busy)
