"""截屏识别选海克斯的界面：初始化 OCR、按 :mod:`~grandmaster.services.aram.scan_policy` 的节奏看屏幕、保存排查截图。"""

from __future__ import annotations

import time
from pathlib import Path

from PySide6.QtCore import QObject, QTimer, Signal

from grandmaster.config import Settings, app_data_dir
from grandmaster.services.aram import scan_policy as policy
from grandmaster.services.aram.card_tracker import CardTracker, Gone, Show, Waiting
from grandmaster.services.aram.lasting import Lasting
from grandmaster.services.game_watcher import GameWatcher
from grandmaster.services.workers import Workers
from grandmaster.system.log import log, unexpected
from grandmaster.vision.aram.scanner import CardScanner, ScanResult
from grandmaster.vision.matcher import AugmentMatcher

DEBUG_GAP_S = 30  # 同一种原因的排查截图至少隔这么久
UNREAD_S = 2.0  # 卡摆着这么久还没认全，就是真的认不出来


class ScanService(QObject):
    cardsFound = Signal(object, object, int)  # list[DetectedCard]、游戏窗口 Rect、有几张没认出来
    cardsChanging = Signal(object)  # 有卡正在换：还没变的海克斯编号
    cardsGone = Signal()  # 选卡界面已经关掉
    status = Signal(str, str)  # "ocr"（引擎状态）或 "scan"（识别结果）、消息
    ocrErrorChanged = Signal(str)  # 完整的 OCR 错误，空字符串表示正常

    _ocrReady = Signal(object, str)
    _scanned = Signal(object, bool)

    def __init__(self, settings: Settings, workers: Workers, game: GameWatcher, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self.settings, self.workers, self.game = settings, workers, game
        self.scanner: CardScanner | None = None
        self.tracker, self._unread = CardTracker(), Lasting(UNREAD_S)
        self.ocr_error = ""
        self.latest: ScanResult | None = None  # 上一次看到的，出错时存下来
        self._names: dict[int, str] = {}

        self._busy = False
        self._last_start = 0.0
        self._last_deep = 0.0
        self._last_ms = 0.0
        self._boost_until = 0.0  # 手动识别后一小段时间内看得更勤
        self._debug_saved: dict[str, float] = {}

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
        self.tracker.reset()
        self._debug_saved.clear()
        if self.scanner is not None:
            self.workers.ocr.submit(self.scanner.reset)

    def set_names(self, names: dict[int, str]) -> None:
        self._names = names
        if self.scanner is not None:
            self.workers.ocr.submit(self.scanner.set_matcher, AugmentMatcher(names))

    # ------------------------------------------------------------------ OCR 引擎
    def backend(self) -> object | None:
        """文字识别的引擎，云顶的记录也用它；没有装好或者关掉了时是 None。"""
        return self.scanner.backend if self.scanner is not None else None

    def init_ocr(self) -> None:
        if self.settings.ocr_backend == "none":
            self.scanner = None
            self.status.emit("ocr", "截屏识别已关闭")
            return
        self.status.emit("ocr", "正在初始化 OCR…")

        def job() -> None:
            try:
                from grandmaster.vision.ocr import create_backend

                self._ocrReady.emit(create_backend(self.settings.ocr_backend, self.settings.ocr_language), "")
            except Exception as exc:
                self._ocrReady.emit(None, str(exc))

        self.workers.ocr.submit(job)

    def _on_ocr_ready(self, backend, error: str) -> None:
        self.ocr_error = error
        if backend is None:
            self.scanner = None
            log.error("文字识别用不了：%s", error)
            self.status.emit("ocr", "OCR 不可用，详情见「设置 → 大乱斗」")
            self.ocrErrorChanged.emit(error)
            return
        self.ocrErrorChanged.emit("")
        self.scanner = CardScanner(backend, AugmentMatcher(self._names), self.settings.scan_region)
        self.status.emit("ocr", f"OCR：{backend.name}")

    def diagnostics(self) -> dict:
        """「复制诊断信息」用。"""
        from grandmaster.vision.ocr import ocr_diagnostics

        return {"ocr_backend": self.settings.ocr_backend, "error": self.ocr_error, **ocr_diagnostics()}

    # ------------------------------------------------------------------ 时机
    def mode(self) -> str:
        snap = self.game.snapshot
        live = snap.live
        return policy.scan_mode(policy.ScanContext(
            enabled=self.settings.auto_scan and self.scanner is not None,
            playing=snap.in_game and snap.is_mayhem(self.settings.queue_ids),
            cards_shown=self.tracker.active,
            boosted=time.time() < self._boost_until,
            has_live=live is not None,
            is_dead=bool(live and live.is_dead),
            game_time=live.game_time if live else 0.0,
        ))

    def tick(self) -> None:
        if self._busy:
            return
        mode, now = self.mode(), time.time()
        if policy.is_due(mode, now, self._last_start, self._last_ms):
            self._scan(False, policy.wants_deep(mode, self.tracker.active, now, self._last_deep))

    # ------------------------------------------------------------------ 看屏幕
    def scan(self) -> None:
        """手动识别一次，之后一小段时间看得更勤。"""
        if self.scanner is None:
            self.status.emit("scan", "OCR 未就绪，无法识别")
            return
        self._boost_until = time.time() + policy.MANUAL_BOOST_S
        if not self._busy:
            self._scan(True, True)

    def _scan(self, manual: bool, deep: bool) -> None:
        self._busy = True
        self._last_start = time.time()
        if deep:
            self._last_deep = self._last_start
        scanner = self.scanner

        def job() -> None:
            try:
                result = scanner.scan(deep=deep, require_window=not manual)
            except Exception as exc:
                unexpected("截屏识别", exc)
                self.status.emit("scan", f"识别出错：{exc.__class__.__name__}: {exc}")
                result = None
            self._scanned.emit(result, manual)

        self.workers.ocr.submit(job)

    def on_result(self, result: ScanResult | None, manual: bool = False) -> None:
        self._busy = False
        if result is None:
            if manual:
                self.status.emit("scan", "没有找到游戏窗口")
            return
        self.latest, self._last_ms = result, result.elapsed_ms
        self._check_unread(result)
        event = self.tracker.update(result.slots, time.time())
        if isinstance(event, Show):
            missing = f"，还有 {event.missing} 张没认出来" if event.missing else ""
            self.status.emit("scan", f"认出 {len(event.cards)} 张卡{missing}（{result.elapsed_ms:.0f} ms）")
            self.cardsFound.emit(list(event.cards), result.window, event.missing)
            if event.missing:
                self._save_debug(result, "unread")
            elif result.layout is not None and not result.layout.framed:
                self._save_debug(result, "newframe")  # 没见过的卡框样式
            elif len(result.slots) > 3:
                self._save_debug(result, "four")
        elif isinstance(event, Waiting):
            self.cardsChanging.emit(event.valid)
        elif isinstance(event, Gone):
            self.cardsGone.emit()
        if manual:
            if not result.slots:
                self.status.emit("scan", "现在没有看到选海克斯的界面，接下来 20 秒会一直看着")
            self._save_debug(result, "manual")

    def _check_unread(self, result: ScanResult) -> None:
        """卡摆在那里却一直读不出来，算出错。刚翻开时读不出来是正常的，等一会儿再说。"""
        unread = [s for s in result.slots if s.card is None] if all(s.visible for s in result.slots) else []
        if self._unread.see(bool(unread), time.time()):
            log.error("有 %s 张海克斯没认出来，读到的是：%s", len(unread), "；".join(_brief_texts(s.texts) for s in unread))

    # ------------------------------------------------------------------ 排查用的截图
    @staticmethod
    def debug_dir() -> Path:
        return app_data_dir() / "scan-debug"

    def _save_debug(self, result: ScanResult, reason: str) -> None:
        """有卡没认出来、卡框样式没见过、见到四选一、手动识别时存一张，用来对照真实画面校准（设置里可以关）。"""
        now, scanner = time.time(), self.scanner
        if not self.settings.scan_debug or scanner is None or now - self._debug_saved.get(reason, 0.0) < DEBUG_GAP_S:
            return
        self._debug_saved[reason] = now
        directory = self.debug_dir()

        def job() -> None:
            from grandmaster.vision.aram.debug import save_scan_debug

            try:
                save_scan_debug(directory, result, *scanner.snapshot(result.window), reason)
            except Exception as exc:  # 存不下来不影响识别
                unexpected("存排查截图", exc)

        self.workers.ocr.submit(job)


def _brief_texts(texts: tuple[str, ...]) -> str:
    """去重、去空后再写进日志，避免 7 种变体的重复读数把报错塞满。"""
    seen = list(dict.fromkeys(t.strip() for t in texts if t.strip()))
    return " / ".join(seen) or "没有字"
