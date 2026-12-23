"""云顶资料和统计数据：第一次切到云顶时才读，先用安装包自带的和本地缓存的，需要时再联网。"""

from __future__ import annotations

from PySide6.QtCore import QObject, Signal

from hexaram.config import Settings
from hexaram.data.bundled import bundled_tft_dir
from hexaram.data.freshness import CheckLog
from hexaram.data.tft import Catalog, TftDataError, TftSource
from hexaram.data.tft.local import load_local
from hexaram.data.tft.stats import StatsFormatError, TftStats
from hexaram.data.tft.stats_source import StatsSource, StatsUnavailable
from hexaram.engine.tft import CompRating, rate_comps
from hexaram.services.workers import Workers

CHECK_KEY, CHECK_HOURS = "tft", 7 * 24  # 平时跟着新版本一起更新，隔这么久没确认过才单独联网


class TftService(QObject):
    changed = Signal()  # 资料或统计数据变了，或者没下载下来（看 problem）
    status = Signal(str)
    localRead = Signal()  # 本地的读完了，要不要联网由 Controller 看情况决定

    _local = Signal(object, object)  # 资料、统计
    _fetched = Signal(object, object, str, bool)  # 资料、统计、没下载下来的原因、是不是都连上了

    def __init__(self, settings: Settings, workers: Workers, checks: CheckLog, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self.settings, self.workers, self.checks = settings, workers, checks
        self.cache = settings.resolved_data_dir() / "tft"
        self.source = TftSource(self.cache)
        self.stats_source = StatsSource(self.cache / "stats")
        self.catalog: Catalog | None = None
        self.stats: TftStats | None = None
        self.ratings: list[CompRating] = []  # 阵容从好到坏，阵容页和弈子页都用
        self.problem = ""  # 资料或统计没下载下来的原因，正常时为空
        self._started = self._ready = self._asked = False
        self._local.connect(self._on_local)
        self._fetched.connect(self._on_fetched)

    def start(self) -> None:
        if self._started:
            return
        self._started = True
        self.status.emit("正在读取云顶资料…")
        self.workers.net.submit(lambda: self._local.emit(*load_local((bundled_tft_dir(), self.cache))))

    # ------------------------------------------------------------------ 联网
    def refresh(self) -> None:
        """太久没确认过时联网查一次。每次打开程序只试一回，没连上就下次再说。"""
        if self._ready and not self._asked and self.settings.auto_update_data and self._due():
            self.update()

    def _due(self) -> bool:
        folder = bundled_tft_dir()  # 统计不一定在安装包里，不在的话新版本带不来新统计
        return self.checks.due(CHECK_KEY, CHECK_HOURS, packaged=folder is not None and (folder / "stats").is_dir())

    def update(self) -> None:
        """现在就联网更新。"""
        self.status.emit("正在检查云顶新数据…")
        if self.problem:  # 上次没下载下来：页面先改成「正在下载」
            self.problem = ""
            self.changed.emit()
        self._fetch(catalog_too=True)

    def _fetch(self, catalog_too: bool) -> None:
        self._asked = True
        self.workers.net.submit(self._sync, self.catalog, self.stats, catalog_too)

    def _sync(self, catalog: Catalog | None, stats: TftStats | None, catalog_too: bool) -> None:
        """后台线程。catalog、stats 是手上在用的，连不上或者没有变化就还用它们。"""
        ok = True
        if catalog_too or catalog is None:
            try:
                catalog = self.source.sync().catalog
            except (TftDataError, OSError):
                ok = False
        if catalog is None:
            self._fetched.emit(None, None, "云顶资料下载失败，检查一下网络", False)
            return
        if stats is not None and stats.set_no != catalog.set_no:
            stats = None  # 换赛季了，旧的不能用
        try:
            stats = self.stats_source.sync(catalog, stats)
        except (StatsUnavailable, StatsFormatError, OSError):
            ok = False
        self._fetched.emit(catalog, stats, "" if stats else "统计数据下载失败", ok)

    # ------------------------------------------------------------------ 回到主线程
    def _on_local(self, catalog: Catalog | None, stats: TftStats | None) -> None:
        if catalog is not None:
            self._use(catalog, stats, "")
        self._ready = True
        if stats is None:  # 安装包里没有、以前也没下载过，关了自动更新也要下载一次
            self._fetch(catalog_too=catalog is None or self.checks.due(CHECK_KEY, CHECK_HOURS))
        self.localRead.emit()

    def _on_fetched(self, catalog: Catalog | None, stats: TftStats | None, problem: str, ok: bool) -> None:
        if ok:
            self.checks.done(CHECK_KEY)
        self._use(catalog, stats, problem)

    def _use(self, catalog: Catalog | None, stats: TftStats | None, problem: str) -> None:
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
