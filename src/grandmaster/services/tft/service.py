"""云顶资料和统计数据：第一次切到云顶时才读，先用安装包自带的和本地缓存的，需要时再联网；现在看哪个段位。"""

from __future__ import annotations

from PySide6.QtCore import QObject, Signal

from grandmaster.config import Settings
from grandmaster.data.bundled import bundled_tft_dir
from grandmaster.data.freshness import CheckLog
from grandmaster.data.tft import Catalog, TftDataError, TftSource
from grandmaster.data.tft.local import load_local
from grandmaster.data.tft.stats import RANKS, StatsFormatError, TftStats
from grandmaster.data.tft.stats_source import ByRank, StatsSource, StatsUnavailable
from grandmaster.engine.tft.comps import AVG_PLACE, CompRating, average_place, rate_comps
from grandmaster.services.workers import Workers
from grandmaster.system.log import log

CHECK_KEY, CHECK_HOURS = "tft", 7 * 24  # 平时跟着新版本一起更新，隔这么久没确认过才单独联网


class TftService(QObject):
    changed = Signal()  # 资料或统计数据变了，换了段位，或者没下载下来（看 problem）
    status = Signal(str)
    localRead = Signal()  # 本地的读完了，要不要联网由 Controller 看情况决定

    _local = Signal(object, object)  # 资料、各段位的统计
    _fetched = Signal(object, object, str, bool)  # 资料、各段位的统计、没下载下来的原因、是不是都连上了

    def __init__(self, settings: Settings, workers: Workers, checks: CheckLog, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self.settings, self.workers, self.checks = settings, workers, checks
        self.cache = settings.resolved_data_dir() / "tft"
        self.source = TftSource(self.cache)
        self.stats_source = StatsSource(self.cache / "stats")
        self.catalog: Catalog | None = None
        self.by_rank: ByRank = {}
        self.ratings: list[CompRating] = []  # 这个段位的阵容从好到坏，阵容页和弈子页都用
        self.average = AVG_PLACE  # 这个段位的玩家平均第几名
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

    # ------------------------------------------------------------------ 段位
    @property
    def rank(self) -> str:
        """正在看的段位。选过的那个这次没有数据时（例如新赛季刚开始），用最低的一档。"""
        want = self.settings.tft_rank
        return want if want in self.by_rank else next(iter(self.by_rank), "master")

    def ranks(self) -> dict[str, str]:
        """有数据的段位：编号和名字。"""
        return {rank: RANKS[rank] for rank in self.by_rank}

    @property
    def stats(self) -> TftStats | None:
        return self.by_rank.get(self.rank)

    def set_rank(self, rank: str) -> None:
        if rank == self.rank:
            return
        self.settings.tft_rank = rank
        self.settings.save()
        self._rate()
        self.changed.emit()
        self._show_status()

    def _rate(self) -> None:
        stats = self.stats
        self.ratings = rate_comps(stats, self.catalog) if stats else []
        self.average = average_place(stats) if stats else AVG_PLACE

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
        self.workers.net.submit(self._sync, self.catalog, self.by_rank, catalog_too)

    def _sync(self, catalog: Catalog | None, stats: ByRank, catalog_too: bool) -> None:
        """后台线程。catalog、stats 是手上在用的，连不上或者没有变化就还用它们。"""
        ok = True
        if catalog_too or catalog is None:
            try:
                catalog = self.source.sync().catalog
            except (TftDataError, OSError):
                ok = False
        if catalog is None:
            self._fetched.emit(None, {}, "云顶资料下载失败，检查一下网络", False)
            return
        if any(s.set_no != catalog.set_no for s in stats.values()):
            stats = {}  # 换赛季了，旧的不能用
        try:
            stats = self.stats_source.sync(catalog, stats)
        except StatsFormatError as exc:  # 网站换了写法，要改程序
            log.error("云顶统计读不懂了：%s", exc)
            ok = False
        except (StatsUnavailable, OSError):
            ok = False
        self._fetched.emit(catalog, stats, "" if stats else "统计数据下载失败", ok)

    # ------------------------------------------------------------------ 回到主线程
    def _on_local(self, catalog: Catalog | None, stats: ByRank) -> None:
        if catalog is not None:
            self._use(catalog, stats, "")
        self._ready = True
        if not stats:  # 安装包里没有、以前也没下载过，关了自动更新也要下载一次
            self._fetch(catalog_too=catalog is None or self.checks.due(CHECK_KEY, CHECK_HOURS))
        self.localRead.emit()

    def _on_fetched(self, catalog: Catalog | None, stats: ByRank, problem: str, ok: bool) -> None:
        if ok:
            self.checks.done(CHECK_KEY)
        self._use(catalog, stats, problem)

    def _use(self, catalog: Catalog | None, stats: ByRank, problem: str) -> None:
        same = problem == self.problem
        self.problem = problem
        if catalog is not None:
            same = same and catalog == self.catalog and stats == self.by_rank
            self.catalog, self.by_rank = catalog, stats
            if not same:
                self._rate()
        if not same:
            self.changed.emit()
        self._show_status()

    def _show_status(self) -> None:
        if self.stats is not None:
            self.status.emit(f"云顶 {self.stats.patch}，{self.stats.games:,} 局")
        elif self.problem:
            self.status.emit(self.problem)
