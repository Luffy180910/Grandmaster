"""云顶资料和统计数据：第一次切到云顶时才读，先用本地缓存，再在后台联网更新。"""

from __future__ import annotations

from PySide6.QtCore import QObject, Signal

from hexaram.config import Settings
from hexaram.data.tft import Catalog, TftDataError, TftSource
from hexaram.data.tft.stats import StatsFormatError, TftStats
from hexaram.data.tft.stats_source import StatsSource, StatsUnavailable
from hexaram.engine.tft import CompRating, rate_comps
from hexaram.services.workers import Workers


class TftService(QObject):
    changed = Signal()  # 资料或统计数据变了，或者没下载下来（看 problem）
    status = Signal(str)

    _loaded = Signal(object, object, str)  # 资料、统计、说明

    def __init__(self, settings: Settings, workers: Workers, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self.settings, self.workers = settings, workers
        root = settings.resolved_data_dir() / "tft"
        self.source = TftSource(root)
        self.stats_source = StatsSource(root / "stats")
        self.catalog: Catalog | None = None
        self.stats: TftStats | None = None
        self.ratings: list[CompRating] = []  # 阵容从好到坏，阵容页和弈子页都用
        self.problem = ""  # 资料或统计没下载下来的原因，正常时为空
        self._started = False
        self._loaded.connect(self._on_loaded)

    def start(self) -> None:
        if self._started:
            return
        self._started = True
        self.status.emit("正在读取云顶资料…")
        self.workers.net.submit(self._load)

    def update(self) -> None:
        """重新联网检查。"""
        self.status.emit("正在检查云顶新数据…")
        if self.problem:  # 上次没下载下来：页面先改成「正在下载」
            self.problem = ""
            self.changed.emit()
        self.workers.net.submit(self._sync)

    def _load(self) -> None:
        catalog = self.source.load()
        stats = self.stats_source.load(catalog) if catalog is not None else None
        if catalog is not None:
            self._loaded.emit(catalog, stats, "")
        if stats is None or self.settings.auto_update_data:  # 关了自动更新，第一次也要下载
            self._sync()

    def _sync(self) -> None:
        try:
            catalog = self.source.sync().catalog
        except (TftDataError, OSError):
            catalog = self.source.load()
        if catalog is None:
            self._loaded.emit(None, None, "云顶资料下载失败，检查一下网络")
            return
        try:
            stats = self.stats_source.sync(catalog)
        except (StatsUnavailable, StatsFormatError, OSError):
            stats = self.stats_source.load(catalog)  # 连不上时用缓存里的
        self._loaded.emit(catalog, stats, "" if stats else "统计数据下载失败")

    def _on_loaded(self, catalog: Catalog | None, stats: TftStats | None, problem: str) -> None:
        same = problem == self.problem
        self.problem = problem
        if catalog is not None:
            same = same and catalog == self.catalog and stats == self.stats
            self.catalog, self.stats = catalog, stats
            if not same:
                self.ratings = rate_comps(stats, catalog) if stats else []
        if not same:
            self.changed.emit()
        if problem and self.stats is None:
            self.status.emit(problem)
        elif self.stats is not None:
            self.status.emit(f"云顶 {self.stats.patch}，{self.stats.games:,} 局")
