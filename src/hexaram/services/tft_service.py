"""云顶资料和统计数据：第一次切到云顶时才读，先用本地的（安装包自带或上次更新的），再在后台联网更新。"""

from __future__ import annotations

from PySide6.QtCore import QObject, Signal

from hexaram.config import Settings
from hexaram.data.tft import Catalog, TftDataError, TftSource
from hexaram.data.tft.bundled import install_bundled
from hexaram.data.tft.stats import StatsFormatError, TftStats
from hexaram.data.tft.stats_source import StatsSource, StatsUnavailable
from hexaram.services.workers import Workers


class TftService(QObject):
    changed = Signal()  # 资料或统计数据变了
    status = Signal(str)

    _loaded = Signal(object, object, str)  # 资料、统计、说明

    def __init__(self, settings: Settings, workers: Workers, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self.settings, self.workers = settings, workers
        root = settings.resolved_data_dir() / "tft"
        self.source = TftSource(root)
        self.stats_source = StatsSource(root / "stats")
        self.catalog: Catalog | None = None
        self.by_rank: dict[str, TftStats] = {}  # 段位 → 统计
        self._started = False
        self._loaded.connect(self._on_loaded)

    @property
    def rank(self) -> str:
        """正在看的段位。选过的那个段位没有数据时（例如新赛季刚开始），用最低的一档。"""
        want = self.settings.tft_rank
        return want if want in self.by_rank else next(iter(self.by_rank), "master")

    @property
    def stats(self) -> TftStats | None:
        return self.by_rank.get(self.rank)

    def set_rank(self, rank: str) -> None:
        if rank != self.settings.tft_rank:
            self.settings.tft_rank = rank
            self.settings.save()
            self.changed.emit()
            self._show_status()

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
        try:
            install_bundled(self.source.cache_dir)
        except OSError:
            pass  # 写不进去就用原来的缓存
        catalog = self.source.load()
        if catalog is not None:
            self._loaded.emit(catalog, self.stats_source.load(catalog), "")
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
        try:
            stats = self.stats_source.sync(catalog)
        except (StatsUnavailable, StatsFormatError, OSError):
            stats = self.stats_source.load(catalog)  # 连不上时用本地的
        self._loaded.emit(catalog, stats, "" if stats else "统计数据下载失败")

    def _on_loaded(self, catalog: Catalog | None, by_rank: dict[str, TftStats], problem: str) -> None:
        if catalog is not None:
            same = catalog == self.catalog and by_rank == self.by_rank
            self.catalog, self.by_rank = catalog, by_rank
            if not same:
                self.changed.emit()
        self._show_status(problem)

    def _show_status(self, problem: str = "") -> None:
        if self.stats is not None:
            self.status.emit(f"云顶 {self.stats.patch}，{self.stats.games:,} 局")
        elif problem:
            self.status.emit(problem)
