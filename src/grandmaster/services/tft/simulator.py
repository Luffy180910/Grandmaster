"""云顶小局实时胜负预测与离线读屏服务：在后台线程调用 tft-sim 和棋盘识别，自动丢弃过期请求。"""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

from PySide6.QtCore import QObject, Signal

from grandmaster.config import Settings
from grandmaster.data.bundled import bundled_icons_dir
from grandmaster.data.icon_urls import icon_file_name
from grandmaster.data.tft.model import Catalog
from grandmaster.engine.tft.battle_sim import (
    BattlePrediction,
    SimBoard,
    SimUnavailable,
    available,
    catalog_ruleset_json,
    predict_battle,
)
from grandmaster.engine.tft.board_infer import InferredMatch, RawPanelUnit, RawSlot, infer_match
from grandmaster.services.tft.service import TftService
from grandmaster.services.workers import Workers
from grandmaster.system.windows import find_game_window
from grandmaster.vision.capture import grab, primary_monitor
from grandmaster.vision.tft.board import IconTemplates, scan_board


class TftSimulator(QObject):
    predicted = Signal(object)  # BattlePrediction
    boardScanned = Signal(object, str, str)  # InferredMatch, target("auto"|"enemy"), summary
    failed = Signal(str)
    busyChanged = Signal(bool)

    _done = Signal(int, object, str)  # seq, BattlePrediction | None, error
    _scanned = Signal(int, object, str, str)  # scan_seq, InferredMatch | None, target, message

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
        self._scan_seq = 0
        self._busy = False
        self._ruleset_key: tuple[str, str, int] | None = None
        self._ruleset_json: str | None = None
        self._tpl_key: tuple[str, str, int] | None = None
        self._templates: IconTemplates | None = None
        self.latest: BattlePrediction | None = None
        self._done.connect(self._on_done)
        self._scanned.connect(self._on_scanned)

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

    def scan_screen(self, target: str = "auto", image=None, image_path: Path | None = None) -> None:
        """一键截屏（或读本地截图）离线识别云顶棋盘。target：'auto' 自动识别双边或己方，'enemy' 记为敌方。"""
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
                    self._scanned.emit(seq, None, target, "画面里没有看到云顶棋盘上的弈子血条，请在备战或刚开打时识别")
                    return
                inferred = infer_match(
                    catalog,
                    stats,
                    stage=raw.stage,
                    slots_a=[RawSlot(s.row, s.col, s.star, s.items) for s in raw.team_a],
                    slots_b=[RawSlot(s.row, s.col, s.star, s.items) for s in raw.team_b],
                    panel_units=[RawPanelUnit(p.unit_id, p.star) for p in raw.panel_units],
                    raw_traits=raw.traits,
                )
                na, nb = len(inferred.team_a.units), len(inferred.team_b.units)
                if target == "enemy":
                    note = f"已从画面识别对手 {na or nb} 名弈子（站位、星级与装备已自动填入）"
                elif na and nb:
                    note = f"已从画面识别己方 {na} 人、敌方 {nb} 人"
                else:
                    note = f"已从画面识别己方 {na} 人"
                self._scanned.emit(seq, inferred, target, note)
            except Exception as exc:
                self._scanned.emit(seq, None, target, f"读屏识别失败：{exc}")

        self.workers.ocr.submit(job)

    def _icon_paths(self, urls: dict[str, str]) -> dict[str, Path]:
        dirs = [d for d in (bundled_icons_dir(), self.settings.resolved_data_dir() / "icons") if d is not None]
        out: dict[str, Path] = {}
        for key, url in urls.items():
            if not url:
                continue
            fname = icon_file_name(url)
            for d in dirs:
                p = d / fname
                if p.is_file():
                    out[key] = p
                    break
        return out

    def _templates_for(self, catalog: Catalog) -> IconTemplates:
        key = (catalog.season, catalog.patch, len(catalog.items))
        if key != self._tpl_key or self._templates is None:
            self._tpl_key = key
            self._templates = IconTemplates(
                self._icon_paths({it.id: it.icon for it in catalog.items.values()}),
                self._icon_paths({u.id: u.icon for u in catalog.units.values()}),
            )
        return self._templates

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

    def _on_scanned(self, seq: int, inferred: InferredMatch | None, target: str, message: str) -> None:
        if seq != self._scan_seq:
            return
        self._set_busy(False)
        if inferred is None:
            self.failed.emit(message)
            return
        self.boardScanned.emit(inferred, target, message)

    def _set_busy(self, busy: bool) -> None:
        if self._busy != busy:
            self._busy = busy
            self.busyChanged.emit(busy)
