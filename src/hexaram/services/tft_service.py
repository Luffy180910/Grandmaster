"""云顶资料和统计数据：第一次切到云顶时才读，先用本地缓存，再在后台联网更新。"""

from __future__ import annotations

from PySide6.QtCore import QObject, Signal

from hexaram.config import Settings
from hexaram.data.tft import Catalog, TftDataError, TftSource
from hexaram.data.tft.stats import TftStats
from hexaram.data.tft.stats_source import StatsSource, choose
from hexaram.services.workers import Workers


class TftService(QObject):
    changed = Signal()  # 资料或统计数据变了
    status = Signal(str)

    _loaded = Signal(object, object, str)  # 资料、各来源的统计、说明

    def __init__(self, settings: Settings, workers: Workers, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self.settings, self.workers = settings, workers
        root = settings.resolved_data_dir() / "tft"
        self.source = TftSource(root)
        self.stats_source = StatsSource(root / "stats")
        self.catalog: Catalog | None = None
        self.available: dict[str, TftStats] = {}
        self._started = False
        self._loaded.connect(self._on_loaded)

    @property
    def stats(self) -> TftStats | None:
        """正在用的那一份。两个来源是同一批高分段对局，不能相加，只能选一个。"""
        return choose(self.available, self.catalog, self.settings.tft_stats_source) if self.catalog else None

    def start(self) -> None:
        if self._started:
            return
        self._started = True
        self.status.emit("正在读取云顶资料…")
        self.workers.net.submit(self._load)

    def update(self) -> None:
        """重新联网检查。"""
        self.status.emit("正在检查云顶新数据…")
        self.workers.net.submit(self._sync)

    def _load(self) -> None:
        catalog = self.source.load()
        if catalog is not None:
            self._loaded.emit(catalog, self.stats_source.load_all(catalog), "")
        if catalog is None or self.settings.auto_update_data:
            self._sync()

    def _sync(self) -> None:
        try:
            catalog = self.source.sync().catalog
        except (TftDataError, OSError):
            catalog = self.source.load()
        if catalog is None:
            self._loaded.emit(None, {}, "云顶资料下载失败，检查一下网络")
            return
        available, errors = self.stats_source.sync(catalog)
        self._loaded.emit(catalog, available, "统计数据下载失败" if errors and not available else "")

    def _on_loaded(self, catalog: Catalog | None, available: dict, problem: str) -> None:
        if catalog is not None:
            same = catalog == self.catalog and available == self.available
            self.catalog, self.available = catalog, available
            if not same:
                self.changed.emit()
        stats = self.stats
        if problem and stats is None:
            self.status.emit(problem)
        elif stats is not None:
            self.status.emit(f"云顶 {stats.patch}，{stats.games:,} 局")
