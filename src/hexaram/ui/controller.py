"""后台调度：轮询客户端、触发截屏识别、计算建议，通过 Qt 信号通知界面。

所有网络 / OCR 调用都在线程池里执行，结果经由信号回到主线程；推荐计算很快，直接在主线程做。
"""

from __future__ import annotations

import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field

from PySide6.QtCore import QObject, QTimer, Signal

from hexaram import MAYHEM_GAME_MODE
from hexaram.config import Settings
from hexaram.data import Dataset, DataSource, DataSourceError, DatasetError
from hexaram.data.bundled import bundled_data_root, bundled_dataset_dir, bundled_manifest
from hexaram.engine import AugmentModel, ChampionAdvisor, ChampSelectAdvice, SelectionAdvice, advise_selection
from hexaram.engine.items import BuildAdvice, build_advice
from hexaram.lcu import ChampSelectState, LcuAccessDenied, LcuClient, find_credentials
from hexaram.live import AUGMENT_LEVELS, LiveClient, LiveState
from hexaram.vision.matcher import AugmentMatcher, DetectedCard

POLL_IDLE_MS = 1000
POLL_CHAMP_SELECT_MS = 400
IN_GAME_PHASES = {"GameStart", "InProgress", "Reconnect"}
PHASE_LABELS = {
    "Lobby": "在房间里", "Matchmaking": "排队中", "ReadyCheck": "确认对局", "ChampSelect": "选人中",
    "GameStart": "进入游戏", "InProgress": "游戏中", "Reconnect": "重新连接", "WaitingForStats": "结算中",
    "PreEndOfGame": "结算中", "EndOfGame": "对局结束", "None": "空闲",
}
POST_GAME_PHASES = {"WaitingForStats", "PreEndOfGame", "EndOfGame", "Lobby", "None", None}


@dataclass
class ClientSnapshot:
    lcu_connected: bool = False
    lcu_message: str = "未连接客户端"
    phase: str | None = None
    queue_id: int | None = None
    champ_select: ChampSelectState | None = None
    live: LiveState | None = None
    owned_champions: set[int] | None = None


@dataclass
class SelectionView:
    advice: SelectionAdvice
    cards: tuple[DetectedCard, ...]
    window: object  # vision.capture.Rect
    timestamp: float = field(default_factory=time.time)


class Controller(QObject):
    datasetChanged = Signal(object)  # Dataset
    clientChanged = Signal(object)  # ClientSnapshot
    champSelectChanged = Signal(object)  # ChampSelectAdvice | None
    selectionChanged = Signal(object)  # SelectionView | None
    buildChanged = Signal(object)  # BuildAdvice | None
    historyChanged = Signal(object)  # list[SelectionView]
    statusChanged = Signal(str, str)  # key（data / lcu / ocr / scan），消息
    hotkeyPressed = Signal()  # 可从任意线程发出
    ocrDetailChanged = Signal(str)  # 完整的 OCR 错误（空字符串表示正常）
    updateChanged = Signal(object)  # 程序更新状态 dict(state, text, update)
    bandGapsChanged = Signal()  # 分段对比（前 5% vs 娱乐局）算好了

    _clientResult = Signal(object)
    _scanResult = Signal(object, bool)
    _dataResult = Signal(object, str)
    _ocrResult = Signal(object, str)
    _updateResult = Signal(object)
    _bandResult = Signal(object, object)

    def __init__(self, settings: Settings, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self.settings = settings
        # 三个独立的线程池：联网（数据、程序更新）再慢，也不会耽误读客户端和截屏识别
        self._net = ThreadPoolExecutor(max_workers=2, thread_name_prefix="hexaram-net")
        self._poll = ThreadPoolExecutor(max_workers=1, thread_name_prefix="hexaram-poll")
        self.executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="hexaram-ocr")  # OCR 初始化和截屏识别
        self.source = DataSource(settings.resolved_data_dir(), mirrors=settings.manifest_mirrors or None)

        self.dataset: Dataset | None = None
        self._manifest: dict | None = None
        self._data_source = ""
        self.model: AugmentModel | None = None
        self.advisor: ChampionAdvisor | None = None
        self.band_gaps = None  # hexaram.engine.BandComparison，后台读取
        self._band_dir = None
        self.scanner = None
        self._ocr_backend = None
        self.ocr_error = ""  # 完整的 OCR 错误信息，设置页显示

        self.snapshot = ClientSnapshot()
        self.champion_id: int | None = None
        self.owned_augments: list[int] = []
        self.history: list[SelectionView] = []
        self.current_selection: SelectionView | None = None

        self._lcu: LcuClient | None = None
        self._live = LiveClient()
        self._last_cred_try = 0.0
        self._client_busy = False
        self._scan_busy = False
        self._last_scan = 0.0
        self._scan_misses = 0
        self._last_level = 0
        self._fast_until = 0.0
        self._queue_checked_for_select = False
        self._last_build_key: tuple | None = None
        self._last_cs_key: tuple | None = None

        self._client_timer = QTimer(self)
        self._client_timer.setInterval(POLL_IDLE_MS)
        self._client_timer.timeout.connect(self._poll_clients)
        self._scan_timer = QTimer(self)
        self._scan_timer.setInterval(300)
        self._scan_timer.timeout.connect(self._maybe_scan)

        self._clientResult.connect(self._on_client)
        self._scanResult.connect(self._on_scan)
        self._dataResult.connect(self._on_data)
        self._ocrResult.connect(self._on_ocr)
        self.hotkeyPressed.connect(lambda: self.scan_now(manual=True))
        self._updateResult.connect(self._on_update_state)
        self._bandResult.connect(self._on_band_gaps)
        self.updater = None  # hexaram.updater.AppUpdater，start() 时创建
        self.update_state: dict = {"state": "idle", "text": "", "update": None}

    # ================================================================== 启动
    def start(self) -> None:
        """优先直接读取安装包自带的数据（不复制、不联网）；手动更新过、本地缓存更新时用缓存。"""
        local = self.source.current()
        root = bundled_data_root()
        bundled_dir = bundled_dataset_dir(root) if root is not None else None
        if bundled_dir is not None:
            manifest = bundled_manifest(root)
            if local is None or (local.seq or 0) <= int(manifest.get("seq") or 0):
                self._load_dataset(bundled_dir, manifest, source="安装包自带")
            else:
                self._load_dataset(local.directory, source="手动更新")
        elif local is not None:
            self._load_dataset(local.directory)
        if self.dataset is None:
            self.statusChanged.emit("data", "没有找到数据，正在下载…")
        if self.settings.auto_update_data or self.dataset is None:
            self.update_data()
        self.init_ocr()
        if self.settings.auto_update_app:
            self.check_app_update(auto=True)
        self._client_timer.start()
        self._scan_timer.start()
        self._poll_clients()  # 不用等第一个定时周期

    def shutdown(self) -> None:
        self._client_timer.stop()
        self._scan_timer.stop()
        # 已经下载好但还没安装的更新：退出后静默安装，下次打开就是新版本
        if self.update_state.get("state") == "ready" and self.updater is not None:
            try:
                self.updater.apply_on_exit(self.update_state["update"])
            except Exception:
                pass
        for pool in (self._net, self._poll, self.executor):
            pool.shutdown(wait=False, cancel_futures=True)

    # ================================================================== 数据
    def _load_dataset(self, directory, manifest: dict | None = None, source: str | None = None) -> None:
        try:
            ds = Dataset.load(directory, band=self.settings.band, manifest=manifest)
        except (DatasetError, OSError, ValueError) as exc:
            self.statusChanged.emit("data", f"数据加载失败：{exc}")
            return
        self._manifest = manifest
        if source is not None:
            self._data_source = source
        self.dataset = ds
        self.model = AugmentModel(ds, strength=self.settings.augment_prior_strength,
                                  champion_strength=self.settings.champion_prior_strength)
        self.advisor = ChampionAdvisor(ds, strength=self.settings.champion_prior_strength)
        if self.scanner is not None:
            self.scanner.matcher = AugmentMatcher(ds.augment_names())
        suffix = f"（{self._data_source}）" if getattr(self, "_data_source", "") else ""
        self.statusChanged.emit("data", ds.describe() + suffix)
        self._load_band_gaps(ds)
        self.datasetChanged.emit(ds)
        self._refresh_champ_select()
        self._refresh_build()

    def _load_band_gaps(self, ds: Dataset) -> None:
        """后台读取前 5% 和娱乐局两个分段做对比；切换分段不用重读（同一个数据目录）。"""
        directory = ds.directory
        if directory is None or directory == self._band_dir:
            return
        self._band_dir = directory
        self.band_gaps = None
        excluded = tuple(ds.meta.excluded_augments)

        def job():
            from hexaram.engine.bands import BandComparison

            try:
                result = BandComparison.load(directory, excluded=excluded)
            except (OSError, ValueError, KeyError):
                result = None
            self._bandResult.emit(directory, result)

        self.executor.submit(job)

    def _on_band_gaps(self, directory, result) -> None:
        if directory != self._band_dir:
            return  # 期间又换了数据
        self.band_gaps = result
        self.bandGapsChanged.emit()

    def band_gap(self, champion_id: int | None, augment_id: int):
        if self.band_gaps is None or champion_id is None:
            return None
        return self.band_gaps.get(champion_id, augment_id)

    def set_band(self, band: str) -> None:
        self.settings.band = band
        self.settings.save()
        if self.dataset and self.dataset.directory:
            self._load_dataset(self.dataset.directory, getattr(self, "_manifest", None))

    def update_data(self) -> None:
        # 手上的数据（例如安装包自带的）已经是线上最新一期时，只读一下 latest.json，不再下载
        have = self.dataset.meta.seq if self.dataset is not None else None

        def job():
            try:
                local = self.source.sync(
                    progress=lambda name, i, n: self.statusChanged.emit("data", f"下载新数据 {i}/{n}"),
                    newer_than=have,
                )
                self._dataResult.emit(local, "")
            except (DataSourceError, OSError) as exc:
                self._dataResult.emit(None, str(exc) or exc.__class__.__name__)

        self._net.submit(job)

    def import_local_data(self, path: str) -> None:
        def job():
            try:
                self._dataResult.emit(self.source.import_local(path), "")
            except (DataSourceError, OSError, ValueError, KeyError) as exc:
                self._dataResult.emit(None, f"导入失败：{exc}")

        self._net.submit(job)

    def _on_data(self, local, error: str) -> None:
        if local is None and not error and self.dataset is not None:
            self.statusChanged.emit("data", self.dataset.describe() + "（已是最新）")
            return
        if local is None:
            if self.dataset is not None:
                # 连不上更新源很常见（例如国内访问 GitHub），继续用本地或安装包自带的数据
                self.statusChanged.emit("data", self.dataset.describe() + "（暂时无法在线更新）")
                return
            first_line = error.splitlines()[0] if error else "未知错误"
            self.statusChanged.emit("data", "数据下载失败：" + first_line)
            return
        current_seq = self.dataset.meta.seq if self.dataset else None
        if self.dataset is None or (local.seq or 0) > (current_seq or 0):
            self._load_dataset(local.directory, source="在线更新")
        else:
            self.statusChanged.emit("data", self.dataset.describe() + "（已是最新）")

    # ================================================================== OCR
    def init_ocr(self) -> None:
        if self.settings.ocr_backend == "none":
            self.scanner = None
            self.statusChanged.emit("ocr", "截屏识别已关闭")
            return
        self.statusChanged.emit("ocr", "正在初始化 OCR…")

        def job():
            try:
                from hexaram.vision.ocr import create_backend

                self._ocrResult.emit(create_backend(self.settings.ocr_backend, self.settings.ocr_language), "")
            except Exception as exc:
                self._ocrResult.emit(None, str(exc))

        self.executor.submit(job)

    def _on_ocr(self, backend, error: str) -> None:
        if backend is None:
            self.scanner = None
            self.ocr_error = error
            self.statusChanged.emit("ocr", "OCR 不可用，详情见「设置 → 识别与提示」")
            self.ocrDetailChanged.emit(error)
            return
        self.ocr_error = ""
        self.ocrDetailChanged.emit("")
        from hexaram.vision.scanner import AugmentScanner

        names = self.dataset.augment_names() if self.dataset else {}
        self._ocr_backend = backend
        self.scanner = AugmentScanner(backend, AugmentMatcher(names), self.settings.scan_region)
        self.statusChanged.emit("ocr", f"OCR：{backend.name}")

    # ================================================================== 客户端轮询
    def _poll_clients(self) -> None:
        if self._client_busy:
            return
        self._client_busy = True
        self._poll.submit(self._poll_job)

    def _poll_job(self) -> None:
        snap = ClientSnapshot(owned_champions=self.snapshot.owned_champions)
        try:
            if self._lcu is None and time.time() - self._last_cred_try > 2:
                self._last_cred_try = time.time()
                try:
                    creds = find_credentials(self.settings.extra_lockfile_dirs)
                    if creds:
                        self._lcu = LcuClient(creds)
                except LcuAccessDenied as exc:
                    snap.lcu_message = str(exc)
            if self._lcu is not None:
                try:
                    snap.phase = self._lcu.gameflow_phase()
                    snap.lcu_connected = True
                    snap.lcu_message = "客户端已连接"
                    if snap.phase == "ChampSelect":
                        snap.champ_select = self._lcu.champ_select()
                        if not self._queue_checked_for_select:
                            snap.queue_id = self._lcu.queue_id()
                            if snap.owned_champions is None:
                                snap.owned_champions = self._lcu.owned_champion_ids()
                    elif snap.phase in IN_GAME_PHASES:
                        # 中途打开本程序时选人阶段没拿到队列，这里补一次
                        snap.queue_id = self.snapshot.queue_id or self._lcu.queue_id()
                except Exception:
                    self._lcu = None
                    snap.lcu_message = "客户端连接断开，重新查找中"
            # 游戏内数据不依赖 LCU（客户端被关掉时游戏仍可能在运行）
            if snap.phase in IN_GAME_PHASES or snap.phase is None:
                snap.live = self._live.state()
        finally:
            self._clientResult.emit(snap)

    def _on_client(self, snap: ClientSnapshot) -> None:
        self._client_busy = False
        prev = self.snapshot
        if snap.queue_id is None and snap.phase == "ChampSelect":
            snap.queue_id = prev.queue_id
        if snap.queue_id is not None and snap.phase == "ChampSelect":
            self._queue_checked_for_select = True
        self.snapshot = snap
        # 选人阶段读得勤一点，换英雄、重随后胜率马上跟上
        self._client_timer.setInterval(POLL_CHAMP_SELECT_MS if snap.phase == "ChampSelect" else POLL_IDLE_MS)

        if snap.phase == "ChampSelect" and prev.phase != "ChampSelect":
            self._new_game_reset()
        if snap.phase == "ChampSelect" and snap.champ_select and snap.champ_select.my_champion_id:
            self.champion_id = snap.champ_select.my_champion_id
        if snap.phase in POST_GAME_PHASES and prev.phase in IN_GAME_PHASES:
            self._end_game()
        if snap.phase != "ChampSelect":
            self._queue_checked_for_select = False

        live = snap.live
        if live and self.dataset:
            if self.champion_id is None and live.champion_name:
                champ = self.dataset.champion_by_name(live.champion_name)
                if champ:
                    self.champion_id = champ.id
            if any(self._last_level < lvl <= live.level for lvl in AUGMENT_LEVELS):
                self._fast_until = time.time() + 120
            self._last_level = live.level

        self.clientChanged.emit(snap)
        phase = PHASE_LABELS.get(snap.phase or "", snap.phase or "")
        self.statusChanged.emit("lcu", snap.lcu_message + (f"，{phase}" if phase else ""))
        if snap.phase == "ChampSelect":
            self._refresh_champ_select()
        self._refresh_build()

    def _new_game_reset(self) -> None:
        self.champion_id = None
        self.owned_augments = []
        self.history = []
        self._last_level = 0
        self._fast_until = 0.0
        self._set_selection(None)
        self.historyChanged.emit(self.history)

    def _end_game(self) -> None:
        self._set_selection(None)

    # ================================================================== 选人
    def _refresh_champ_select(self, force: bool = False) -> None:
        cs = self.snapshot.champ_select
        key = (id(self.advisor), cs, self.settings.swap_threshold_pp)
        if not force and key == self._last_cs_key:
            return
        self._last_cs_key = key
        if not self.advisor or cs is None:
            self.champSelectChanged.emit(None)
            return
        advice: ChampSelectAdvice = self.advisor.advise(
            cs.my_champion_id,
            cs.bench_champion_ids,
            cs.teammate_champion_ids,
            rerolls_remaining=cs.rerolls_remaining,
            reroll_pool_ids=self.snapshot.owned_champions,
            threshold_pp=self.settings.swap_threshold_pp,
        )
        self.champSelectChanged.emit(advice)

    # ================================================================== 识别
    def is_mayhem(self) -> bool:
        """当前对局是否为海克斯大乱斗：游戏模式为 KIWI，或队列 ID 在设置的列表里。"""
        live = self.snapshot.live
        if live and live.game_mode == MAYHEM_GAME_MODE:
            return True
        q = self.snapshot.queue_id
        if q is not None:
            return q in self.settings.queue_ids
        return not (live and live.game_mode)  # 都不知道时照常识别

    def _maybe_scan(self) -> None:
        if not self.settings.auto_scan or self.scanner is None or self._scan_busy:
            return
        snap = self.snapshot
        in_game = snap.phase in IN_GAME_PHASES or (snap.phase is None and snap.live is not None)
        if not in_game or not self.is_mayhem():
            return
        now = time.time()
        live = snap.live
        fast = (
            self.current_selection is not None
            or now < self._fast_until
            or (live is not None and live.game_time < 150)
        )
        interval = self.settings.scan_interval_ms / 1000 if fast else 4.0
        if now - self._last_scan >= interval:
            self.scan_now(manual=False)

    def scan_now(self, manual: bool = True) -> None:
        if self.scanner is None:
            self.statusChanged.emit("scan", "OCR 未就绪，无法识别")
            return
        if self._scan_busy:
            return
        self._scan_busy = True
        self._last_scan = time.time()
        scanner = self.scanner

        def job():
            try:
                result = scanner.scan(require_window=not manual)
            except Exception as exc:
                self.statusChanged.emit("scan", f"识别出错：{exc.__class__.__name__}: {exc}")
                result = None
            self._scanResult.emit(result, manual)

        self.executor.submit(job)

    def _on_scan(self, result, manual: bool) -> None:
        self._scan_busy = False
        if result is None:
            if manual:
                self.statusChanged.emit("scan", "没有找到游戏窗口")
            return
        cards = [c for c in result.cards]
        if len(cards) >= 2:
            self._scan_misses = 0
            self.handle_cards(cards, result.window)
            self.statusChanged.emit("scan", f"识别到 {len(cards)} 张卡（{result.elapsed_ms:.0f} ms）")
        else:
            self._scan_misses += 1
            if manual:
                texts = "、".join(ln.text for ln in result.lines[:6]) or "无文字"
                self.statusChanged.emit("scan", f"没有识别到海克斯卡片（OCR 读到：{texts}）")
            if self._scan_misses >= 2 and self.current_selection is not None:
                self._set_selection(None)

    def handle_cards(self, cards: list[DetectedCard], window) -> None:
        """根据识别到的卡片计算建议（也供测试和手动模拟调用）。"""
        if not self.model:
            return
        champ = self.champion_id
        if champ is None:
            self.statusChanged.emit("scan", "识别到海克斯，但还不知道你的英雄（请在主面板手动选择）")
            return
        advice = advise_selection(self.model, champ, [c.augment_id for c in cards], self.owned_augments)
        if advice is None:
            return
        prev = self.current_selection
        view = SelectionView(advice, tuple(cards), window)
        same_cards = prev is not None and [c.score.augment.id for c in prev.advice.cards] == [
            c.score.augment.id for c in advice.cards
        ]
        if not same_cards:
            self.history.append(view)
            self.historyChanged.emit(self.history)
        self._set_selection(view)

    def _set_selection(self, view: SelectionView | None) -> None:
        self.current_selection = view
        self.selectionChanged.emit(view)

    # ================================================================== 程序更新
    def _updater(self):
        if self.updater is None:
            from hexaram.updater import AppUpdater

            self.updater = AppUpdater()
        return self.updater

    def check_app_update(self, auto: bool = False) -> None:
        """检查新版本；auto=True 时发现更新直接在后台下载。"""
        if self.update_state.get("state") in ("checking", "downloading"):
            return
        self._on_update_state({"state": "checking", "text": "正在检查新版本…", "update": None})
        updater = self._updater()

        def job():
            from hexaram.updater import UpdaterUnavailable

            try:
                upd = updater.check()
            except UpdaterUnavailable as exc:
                self._updateResult.emit({"state": "unavailable", "text": str(exc), "update": None})
                return
            except Exception as exc:
                self._updateResult.emit({"state": "error", "text": f"检查更新失败：{exc}", "update": None})
                return
            if upd is None:
                self._updateResult.emit({"state": "none", "text": "已是最新版本", "update": None})
                return
            kind = "增量" if upd.is_delta else "完整"
            text = f"发现新版本 v{upd.version}（{kind}更新 {upd.download_text}）"
            self._updateResult.emit({"state": "available", "text": text, "update": upd})
            if auto:
                self._download_job(upd)

        self._net.submit(job)

    def download_app_update(self) -> None:
        upd = self.update_state.get("update")
        if upd is None or self.update_state.get("state") != "available":
            return
        self._net.submit(self._download_job, upd)

    def _download_job(self, upd) -> None:
        self._updateResult.emit({"state": "downloading", "text": f"正在下载 v{upd.version}…", "update": upd})
        try:
            self._updater().download(
                upd,
                lambda pct: self._updateResult.emit(
                    {"state": "downloading", "text": f"正在下载 v{upd.version}：{int(pct)}%", "update": upd}
                ),
            )
        except Exception as exc:
            self._updateResult.emit({"state": "error", "text": f"下载更新失败：{exc}", "update": upd})
            return
        self._updateResult.emit(
            {"state": "ready", "text": f"v{upd.version} 已下载，重启后生效（不重启的话关闭程序时自动安装）", "update": upd}
        )

    def apply_app_update(self) -> None:
        upd = self.update_state.get("update")
        if upd is None or self.update_state.get("state") != "ready":
            return
        try:
            self._updater().apply_and_restart(upd)
        except Exception as exc:
            self._on_update_state({"state": "error", "text": f"安装更新失败：{exc}", "update": upd})

    def _on_update_state(self, state: dict) -> None:
        self.update_state = state
        self.updateChanged.emit(state)

    # ================================================================== 手动操作
    def set_champion(self, champion_id: int | None) -> None:
        self.champion_id = champion_id
        self._refresh_build()

    def mark_owned(self, augment_id: int) -> None:
        if augment_id not in self.owned_augments:
            self.owned_augments.append(augment_id)
        self._refresh_build()

    def unmark_owned(self, augment_id: int) -> None:
        if augment_id in self.owned_augments:
            self.owned_augments.remove(augment_id)
        self._refresh_build()

    def _refresh_build(self, force: bool = False) -> None:
        items = self.snapshot.live.item_ids if self.snapshot.live else ()
        key = (id(self.dataset), self.champion_id, tuple(self.owned_augments), tuple(items))
        if not force and key == self._last_build_key:
            return
        self._last_build_key = key
        if not self.dataset or self.champion_id is None:
            self.buildChanged.emit(None)
            return
        advice: BuildAdvice = build_advice(self.dataset, self.champion_id, self.owned_augments, items, self.model)
        self.buildChanged.emit(advice)
