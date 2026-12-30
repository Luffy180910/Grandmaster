"""大乱斗的统计数据：启动时读安装包自带的，太久没更新才单独联网，切换分段，读取分段对比。"""

from __future__ import annotations

from PySide6.QtCore import QObject, Signal

from grandmaster.config import Settings
from grandmaster.data.aram import Dataset, DatasetError, DataSource, DataSourceError
from grandmaster.data.bundled import bundled_augment_texts, bundled_data_root, bundled_dataset_dir, bundled_manifest
from grandmaster.data.freshness import CheckLog
from grandmaster.engine.aram import AugmentModel, ChampionAdvisor
from grandmaster.services.workers import Workers
from grandmaster.system.log import log

CHECK_KEY, CHECK_HOURS = "aram", 7 * 24  # 平时跟着新版本一起更新，隔这么久没确认过才单独联网


class DataService(QObject):
    changed = Signal(object)  # Dataset
    bandGapsChanged = Signal()  # 分段对比（前 5% 和娱乐局）算好了
    status = Signal(str)

    _synced = Signal(object, str)
    _bandLoaded = Signal(object, object)

    def __init__(self, settings: Settings, workers: Workers, checks: CheckLog, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self.settings, self.workers, self.checks = settings, workers, checks
        self.source = DataSource(settings.resolved_data_dir(), mirrors=settings.manifest_mirrors or None)
        self.dataset: Dataset | None = None
        self.model: AugmentModel | None = None
        self.advisor: ChampionAdvisor | None = None
        self.band_gaps = None  # grandmaster.engine.BandComparison，后台读取
        self._manifest: dict | None = None
        self._origin = ""  # 数据从哪来的，写在状态里
        self._band_dir = None
        self._asked = False  # 这次打开程序以后联网查过了
        self._synced.connect(self._on_synced)
        self._bandLoaded.connect(self._on_band_loaded)

    def start(self) -> None:
        """优先直接读取安装包自带的数据（不复制、不联网）；手动更新过、本地缓存更新时用缓存。"""
        local = self.source.current()
        root = bundled_data_root()
        bundled_dir = bundled_dataset_dir(root) if root is not None else None
        if bundled_dir is not None:
            manifest = bundled_manifest(root)
            if local is None or (local.seq or 0) <= int(manifest.get("seq") or 0):
                self.load(bundled_dir, manifest, origin="安装包自带")
            else:
                self.load(local.directory, origin="手动更新")
        elif local is not None:
            self.load(local.directory)
        if self.dataset is None:
            self.status.emit("没有找到数据，正在下载…")
            self.update()

    def refresh(self) -> None:
        """太久没确认过时联网查一次。每次打开程序只试一回，没连上就下次再说。"""
        if not self._asked and self.settings.auto_update_data and self.checks.due(CHECK_KEY, CHECK_HOURS):
            self.update()

    def load(self, directory, manifest: dict | None = None, origin: str | None = None) -> None:
        try:
            ds = Dataset.load(directory, band=self.settings.band, manifest=manifest, texts=bundled_augment_texts())
        except (DatasetError, OSError, ValueError) as exc:
            log.error("数据读不出来：%s", exc)
            self.status.emit(f"数据加载失败：{exc}")
            return
        self._manifest = manifest
        if origin is not None:
            self._origin = origin
        self.dataset = ds
        self.model = AugmentModel(ds, strength=self.settings.augment_prior_strength,
                                  champion_strength=self.settings.champion_prior_strength)
        self.advisor = ChampionAdvisor(ds, strength=self.settings.champion_prior_strength)
        self.status.emit(ds.describe() + (f"（{self._origin}）" if self._origin else ""))
        self._load_band_gaps(ds)
        self.changed.emit(ds)

    def set_band(self, band: str) -> None:
        self.settings.band = band
        self.settings.save()
        if self.dataset and self.dataset.directory:
            self.load(self.dataset.directory, self._manifest)

    # ------------------------------------------------------------------ 联网更新、本地导入
    def update(self) -> None:
        """现在就联网更新。"""
        self._asked = True
        # 手上的数据（例如安装包自带的）已经是线上最新一期时，只读一下 latest.json，不再下载
        have = self.dataset.meta.seq if self.dataset is not None else None

        def job() -> None:
            try:
                local = self.source.sync(
                    progress=lambda name, i, n: self.status.emit(f"下载新数据 {i}/{n}"),
                    newer_than=have,
                )
                self._synced.emit(local, "")
            except (DataSourceError, OSError) as exc:
                self._synced.emit(None, str(exc) or exc.__class__.__name__)

        self.workers.net.submit(job)

    def import_local(self, path: str) -> None:
        def job() -> None:
            try:
                self._synced.emit(self.source.import_local(path), "")
            except (DataSourceError, OSError, ValueError, KeyError) as exc:
                self._synced.emit(None, f"导入失败：{exc}")

        self.workers.net.submit(job)

    def _on_synced(self, local, error: str) -> None:
        if not error:
            self.checks.done(CHECK_KEY)
        if local is None and not error and self.dataset is not None:
            self.status.emit(self.dataset.describe() + "（已是最新）")
            return
        if local is None:
            if self.dataset is not None:
                # 连不上更新源很常见（例如国内访问 GitHub），继续用本地或安装包自带的数据
                self.status.emit(self.dataset.describe() + "（暂时无法在线更新）")
                return
            first_line = error.splitlines()[0] if error else "未知错误"
            self.status.emit("数据下载失败：" + first_line)
            return
        current_seq = self.dataset.meta.seq if self.dataset else None
        if self.dataset is not None and self.dataset.meta.mode == "aramkit" and local.patch == self.dataset.meta.patch:
            self.status.emit(self.dataset.describe() + "（已是最新）")
            return
        if self.dataset is None or (local.seq or 0) > (current_seq or 0):
            self.load(local.directory, origin="在线更新")
        else:
            self.status.emit(self.dataset.describe() + "（已是最新）")

    # ------------------------------------------------------------------ 分段对比
    def _load_band_gaps(self, ds: Dataset) -> None:
        """后台读取前 5% 和娱乐局两个分段做对比；切换分段不用重读（同一个数据目录）。"""
        directory = ds.directory
        if directory is None or directory == self._band_dir:
            return
        self._band_dir = directory
        self.band_gaps = None
        excluded = tuple(ds.meta.excluded_augments)

        def job() -> None:
            from grandmaster.engine.aram.bands import BandComparison

            try:
                result = BandComparison.load(directory, excluded=excluded)
            except (OSError, ValueError, KeyError) as exc:
                log.error("分段数据读不出来：%r", exc)
                result = None
            self._bandLoaded.emit(directory, result)

        self.workers.ocr.submit(job)

    def _on_band_loaded(self, directory, result) -> None:
        if directory != self._band_dir:
            return  # 期间又换了数据
        self.band_gaps = result
        self.bandGapsChanged.emit()

    def band_gap(self, champion_id: int | None, augment_id: int):
        if self.band_gaps is None or champion_id is None:
            return None
        return self.band_gaps.get(champion_id, augment_id)
