"""截屏识别三选一：初始化 OCR、按 :mod:`~hexaram.services.scan_policy` 的节奏识别、保存没认全的截图。"""

from __future__ import annotations

import time
from pathlib import Path

from PySide6.QtCore import QObject, QTimer, Signal

from hexaram.config import Settings, app_data_dir
from hexaram.services import scan_policy as policy
from hexaram.services.game_watcher import GameWatcher
from hexaram.services.workers import Workers
from hexaram.vision.matcher import AugmentMatcher, DetectedCard
from hexaram.vision.scanner import AugmentScanner, ScanResult


class ScanService(QObject):
    cardsFound = Signal(object, object)  # list[DetectedCard]、游戏窗口 Rect
    cardsGone = Signal()  # 卡片已经关掉
    status = Signal(str, str)  # "ocr"（引擎状态）或 "scan"（识别结果）、消息
    ocrErrorChanged = Signal(str)  # 完整的 OCR 错误，空字符串表示正常

    _ocrReady = Signal(object, str)
    _scanned = Signal(object, bool)

    def __init__(self, settings: Settings, workers: Workers, game: GameWatcher, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self.settings, self.workers, self.game = settings, workers, game
        self.scanner: AugmentScanner | None = None
        self.ocr_error = ""
        self.shown: tuple[DetectedCard, ...] = ()  # 当前显示着的卡片，由控制器更新
        self._names: dict[int, str] = {}

        self._busy = False
        self._last_start = 0.0
        self._last_end = 0.0
        self._last_ms = 0.0
        self._misses = 0
        self._strip_scans = 0  # 连续做了几次「只看卡名那一条」
        self._force_full = False
        self._boost_until = 0.0  # 手动识别后一小段时间内连续识别
        self._last_debug_save = 0.0

        self._timer = QTimer(self)
        self._timer.setInterval(policy.TICK_MS)
        self._timer.timeout.connect(self.tick)
        self._ocrReady.connect(self._on_ocr_ready)
        self._scanned.connect(self.on_result)

    def start(self) -> None:
        self._timer.start()

    def stop(self) -> None:
        self._timer.stop()

    def reset(self) -> None:
        """新的一局。"""
        self._boost_until = 0.0
        self._force_full = False
        self._strip_scans = 0

    def set_names(self, names: dict[int, str]) -> None:
        self._names = names
        if self.scanner is not None:
            self.scanner.matcher = AugmentMatcher(names)

    # ------------------------------------------------------------------ OCR 引擎
    def init_ocr(self) -> None:
        if self.settings.ocr_backend == "none":
            self.scanner = None
            self.status.emit("ocr", "截屏识别已关闭")
            return
        self.status.emit("ocr", "正在初始化 OCR…")

        def job() -> None:
            try:
                from hexaram.vision.ocr import create_backend

                self._ocrReady.emit(create_backend(self.settings.ocr_backend, self.settings.ocr_language), "")
            except Exception as exc:  # noqa: BLE001
                self._ocrReady.emit(None, str(exc))

        self.workers.ocr.submit(job)

    def _on_ocr_ready(self, backend, error: str) -> None:
        self.ocr_error = error
        if backend is None:
            self.scanner = None
            self.status.emit("ocr", "OCR 不可用，详情见「设置 → 识别」")
            self.ocrErrorChanged.emit(error)
            return
        self.ocrErrorChanged.emit("")
        self.scanner = AugmentScanner(backend, AugmentMatcher(self._names), self.settings.scan_region)
        self.status.emit("ocr", f"OCR：{backend.name}")

    def diagnostics(self) -> dict:
        """「复制诊断信息」用。"""
        from hexaram.vision.ocr import ocr_diagnostics

        return {"ocr_backend": self.settings.ocr_backend, "error": self.ocr_error, **ocr_diagnostics()}

    # ------------------------------------------------------------------ 时机
    def mode(self) -> str:
        snap = self.game.snapshot
        live = snap.live
        return policy.scan_mode(policy.ScanContext(
            enabled=self.settings.auto_scan and self.scanner is not None,
            playing=snap.in_game and snap.is_mayhem(self.settings.queue_ids),
            cards_shown=bool(self.shown),
            boosted=time.time() < self._boost_until,
            has_live=live is not None,
            is_dead=bool(live and live.is_dead),
            game_time=live.game_time if live else 0.0,
        ))

    def tick(self) -> None:
        if not self._busy and policy.is_due(self.mode(), time.time(), self._last_start, self._last_end, self._last_ms,
                                            self.settings.scan_interval_ms / 1000):
            self.scan(manual=False)

    # ------------------------------------------------------------------ 识别
    def scan(self, manual: bool = True) -> None:
        if self.scanner is None:
            self.status.emit("scan", "OCR 未就绪，无法识别")
            return
        if self._busy:
            return
        self._busy = True
        self._last_start = time.time()
        if manual:
            self._boost_until = time.time() + policy.MANUAL_BOOST_S
        # 卡片正显示时只看卡名那一条（重随后换了哪张一眼就能看出来），隔几次做一次完整识别
        strip_boxes = None
        if not manual and self.shown and not self._force_full and self._strip_scans < policy.FULL_SCAN_EVERY:
            strip_boxes = [c.box for c in self.shown]
            self._strip_scans += 1
        else:
            self._strip_scans = 0
        self._force_full = False
        scanner = self.scanner

        def job() -> None:
            try:
                result = scanner.scan(require_window=not manual, strip_boxes=strip_boxes)
            except Exception as exc:  # noqa: BLE001
                self.status.emit("scan", f"识别出错：{exc.__class__.__name__}: {exc}")
                result = None
            self._scanned.emit(result, manual)

        self.workers.ocr.submit(job)

    def on_result(self, result: ScanResult | None, manual: bool) -> None:
        self._busy = False
        self._last_end = time.time()
        if result is None:
            if manual:
                self.status.emit("scan", "没有找到游戏窗口")
            return
        self._last_ms = result.elapsed_ms
        cards = list(result.cards)
        if result.strip and self.shown and len(cards) < len(self.shown):
            # 卡名那一条没读全：重随动画还没播完，或者已经选完关掉了。先保留当前提示，马上做一次完整识别
            self._force_full = True
            return
        if len(cards) >= 2:
            self._misses = 0
            self.cardsFound.emit(cards, result.window)
            kind = "复查" if result.strip else "识别"
            self.status.emit("scan", f"{kind}到 {len(cards)} 张卡（{result.elapsed_ms:.0f} ms）")
        else:
            self._misses += 1
            if manual:
                texts = "、".join(ln.text for ln in result.lines[:6]) or "无文字"
                self.status.emit("scan", f"没有识别到海克斯卡片（OCR 读到：{texts}）")
            if self._misses >= policy.MISSES_TO_CLEAR and self.shown:
                self.cardsGone.emit()
        self._save_debug(result, manual, len(cards))

    # ------------------------------------------------------------------ 排查用的截图
    @staticmethod
    def debug_dir() -> Path:
        return app_data_dir() / "scan-debug"

    def _save_debug(self, result: ScanResult, manual: bool, n_cards: int) -> None:
        """保存识别不完整的截图（设置里可以关），用来对照真实画面校准。"""
        if not self.settings.scan_debug or result.strip or result.image is None:
            return
        now = time.time()
        live = self.game.snapshot.live
        if manual:
            reason = "manual"
        elif 0 < n_cards < 3:
            reason = f"partial{n_cards}"  # 三选一只认出了一两张
            if now - self._last_debug_save < 3:
                return
        elif n_cards == 0 and live is not None and live.is_dead:
            reason = "dead-none"  # 阵亡时什么都没认出来（可能根本没有三选一，所以存得少）
            if now - self._last_debug_save < 20:
                return
        else:
            return
        self._last_debug_save = now
        directory = self.debug_dir()

        def job() -> None:
            from hexaram.vision.debug import save_scan_debug

            try:
                save_scan_debug(directory, result, reason)
            except OSError:
                pass

        self.workers.ocr.submit(job)
