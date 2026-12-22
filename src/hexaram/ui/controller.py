"""后台调度：轮询客户端、触发截屏识别、计算建议，通过 Qt 信号通知界面。

所有网络 / OCR 调用都在线程池里执行，结果经由信号回到主线程；推荐计算很快，直接在主线程做。
"""

from __future__ import annotations

import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from datetime import datetime

from PySide6.QtCore import QObject, QTimer, Signal

from hexaram import MAYHEM_GAME_MODE
from hexaram.config import Settings
from hexaram.data import Dataset, DataSource, DataSourceError, DatasetError
from hexaram.data.bundled import bundled_data_root, bundled_dataset_dir, bundled_manifest
from hexaram.engine import AugmentModel, ChampionAdvisor, ChampSelectAdvice, SelectionAdvice, advise_selection
from hexaram.engine.items import BuildAdvice, build_advice
from hexaram.lcu import ChampSelectState, LcuAccessDenied, LcuClient, find_credentials
from hexaram.live import LiveClient, LiveState
from hexaram.vision.matcher import AugmentMatcher, DetectedCard

POLL_IDLE_MS = 1000
POLL_CHAMP_SELECT_MS = 400
POLL_IN_GAME_MS = 500  # 游戏里读得勤一点，阵亡后尽快开始识别三选一

# 截屏识别的节奏。海克斯三选一只在开局和阵亡时出现（7/11/15 级之后的那次阵亡），
# 所以阵亡、开局和卡片正显示时连续识别，活着的时候只偶尔看一眼
SCAN_TICK_MS = 100
SCAN_FAST_GAP_S = 0.15  # 连续识别时两次之间至少隔这么久
SCAN_IDLE_S = 3.0  # 活着、没有卡片时
SCAN_START_WINDOW_S = 150  # 开局第一次三选一
SCAN_FULL_EVERY = 6  # 复查卡名那一条时，每隔几次做一次完整识别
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
        self._last_scan = 0.0  # 上次识别开始的时间
        self._last_scan_end = 0.0
        self._last_scan_ms = 0.0
        self._scan_misses = 0
        self._strip_scans = 0  # 连续做了几次「只看卡名那一条」
        self._force_full = False
        self._fast_until = 0.0  # 手动识别后一小段时间内连续识别
        self._last_debug_save = 0.0
        self._queue_checked_for_select = False
        self._last_build_key: tuple | None = None
        self._last_cs_key: tuple | None = None

        self._client_timer = QTimer(self)
        self._client_timer.setInterval(POLL_IDLE_MS)
        self._client_timer.timeout.connect(self._poll_clients)
        self._scan_timer = QTimer(self)
        self._scan_timer.setInterval(SCAN_TICK_MS)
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
        self._update_failures = 0
        self._update_timer = QTimer(self)  # 程序常常一开一整天，只在启动时查一次会错过新版本
        self._update_timer.setSingleShot(True)
        self._update_timer.timeout.connect(self._auto_check_update)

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
        self._update_timer.stop()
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
        if snap.phase == "ChampSelect":
            interval = POLL_CHAMP_SELECT_MS
        elif snap.phase in IN_GAME_PHASES or (snap.phase is None and snap.live is not None):
            interval = POLL_IN_GAME_MS
        else:
            interval = POLL_IDLE_MS
        self._client_timer.setInterval(interval)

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
                champ = self.dataset.champion_by_live_name(live.champion_name)
                if champ:
                    self.champion_id = champ.id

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
        self._fast_until = 0.0
        self._force_full = False
        self._strip_scans = 0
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

    def scan_mode(self) -> str:
        """fast：连续识别；idle：偶尔看一眼；normal：拿不到游戏内数据时按设置的间隔；off：不识别。

        三选一只在开局和阵亡时出现，所以阵亡、开局、卡片正显示（等重随和关闭）时连续识别。
        """
        if not self.settings.auto_scan or self.scanner is None:
            return "off"
        snap = self.snapshot
        in_game = snap.phase in IN_GAME_PHASES or (snap.phase is None and snap.live is not None)
        if not in_game or not self.is_mayhem():
            return "off"
        if self.current_selection is not None or time.time() < self._fast_until:
            return "fast"
        live = snap.live
        if live is None:
            return "normal"
        if live.is_dead or live.game_time < SCAN_START_WINDOW_S:
            return "fast"
        return "idle"

    def _maybe_scan(self) -> None:
        if self._scan_busy:
            return
        mode = self.scan_mode()
        if mode == "off":
            return
        now = time.time()
        if mode == "fast":
            # 上一次识别结束后马上开始下一次；机器慢、识别耗时长时多歇一会儿，不把一个核占满
            due = now - self._last_scan_end >= max(SCAN_FAST_GAP_S, self._last_scan_ms / 1000 * 0.5)
        elif mode == "normal":
            due = now - self._last_scan >= self.settings.scan_interval_ms / 1000
        else:
            due = now - self._last_scan >= SCAN_IDLE_S
        if due:
            self.scan_now(manual=False)

    def scan_now(self, manual: bool = True) -> None:
        if self.scanner is None:
            self.statusChanged.emit("scan", "OCR 未就绪，无法识别")
            return
        if self._scan_busy:
            return
        self._scan_busy = True
        self._last_scan = time.time()
        if manual:
            self._fast_until = time.time() + 20  # 手动识别之后连续看一会儿
        # 卡片正显示时只看卡名那一条（重随后换了哪张一眼就能看出来），隔几次做一次完整识别
        strip_boxes = None
        sel = self.current_selection
        if not manual and sel is not None and not self._force_full and self._strip_scans < SCAN_FULL_EVERY:
            strip_boxes = [c.box for c in sel.cards]
            self._strip_scans += 1
        else:
            self._strip_scans = 0
        self._force_full = False
        scanner = self.scanner

        def job():
            try:
                result = scanner.scan(require_window=not manual, strip_boxes=strip_boxes)
            except Exception as exc:
                self.statusChanged.emit("scan", f"识别出错：{exc.__class__.__name__}: {exc}")
                result = None
            self._scanResult.emit(result, manual)

        self.executor.submit(job)

    def _on_scan(self, result, manual: bool) -> None:
        self._scan_busy = False
        self._last_scan_end = time.time()
        if result is None:
            if manual:
                self.statusChanged.emit("scan", "没有找到游戏窗口")
            return
        self._last_scan_ms = result.elapsed_ms
        cards = list(result.cards)
        prev = self.current_selection
        if result.strip and prev is not None and len(cards) < len(prev.cards):
            # 卡名那一条没读全：重随动画还没播完，或者已经选完关掉了。先保留当前提示，马上做一次完整识别
            self._force_full = True
            return
        if len(cards) >= 2:
            self._scan_misses = 0
            self.handle_cards(cards, result.window)
            kind = "复查" if result.strip else "识别"
            self.statusChanged.emit("scan", f"{kind}到 {len(cards)} 张卡（{result.elapsed_ms:.0f} ms）")
        else:
            self._scan_misses += 1
            if manual:
                texts = "、".join(ln.text for ln in result.lines[:6]) or "无文字"
                self.statusChanged.emit("scan", f"没有识别到海克斯卡片（OCR 读到：{texts}）")
            if self._scan_misses >= 2 and self.current_selection is not None:
                self._set_selection(None)
        self._maybe_save_debug(result, manual, len(cards))

    def _maybe_save_debug(self, result, manual: bool, n_cards: int) -> None:
        """保存识别不完整的截图（设置里可以关），用来对照真实画面校准。"""
        if not getattr(self.settings, "scan_debug", True) or result.strip or result.image is None:
            return
        now = time.time()
        live = self.snapshot.live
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

        def job():
            from hexaram.vision.debug import save_scan_debug

            try:
                save_scan_debug(directory, result, reason)
            except OSError:
                pass

        self.executor.submit(job)

    @staticmethod
    def debug_dir():
        from hexaram.config import app_data_dir

        return app_data_dir() / "scan-debug"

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
        if self.update_state.get("state") in ("checking", "downloading", "ready"):
            return  # 已经下载好的等重启安装，不重复下载
        self._update_timer.stop()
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
                self._updateResult.emit({
                    "state": "error", "update": None,
                    "text": f"检查更新失败，可能是连不上 GitHub，过几分钟会自动再试。详细原因：{exc}",
                })
                return
            if upd is None:
                now = datetime.now().strftime("%H:%M")
                self._updateResult.emit({"state": "none", "text": f"已是最新版本（{now} 检查）", "update": None})
                return
            kind = "增量" if upd.is_delta else "完整"
            text = f"发现新版本 v{upd.version}（{kind}更新 {upd.download_text}）"
            self._updateResult.emit({"state": "available", "text": text, "update": upd})
            if auto:
                self._download_job(upd)

        self._net.submit(job)

    def download_app_update(self) -> None:
        upd = self.update_state.get("update")
        # 下载失败后也可以直接重试（完整包会接着上次下好的部分继续）
        if upd is None or self.update_state.get("state") not in ("available", "error"):
            return
        self._net.submit(self._download_job, upd)

    def _download_job(self, upd) -> None:
        self._updateResult.emit({"state": "downloading", "text": f"正在下载 v{upd.version}…", "update": upd})
        try:
            self._updater().download(
                upd,
                lambda pct: self._updateResult.emit(
                    {"state": "downloading", "text": f"正在下载 v{upd.version}：{int(pct)}%", "update": upd,
                     "percent": int(pct)}
                ),
            )
        except Exception as exc:
            text = f"下载更新失败：{exc}"
            if "lock" in str(exc).lower():
                text += "（可能同时开着两个海斗助手，或者上一次更新还在安装，关掉其他窗口后再试）"
            else:
                text += "（国内连 GitHub 不稳定，点「重试下载」会接着下）"
            self._updateResult.emit({"state": "error", "text": text, "update": upd})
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

    UPDATE_RETRY_MIN = (2, 10, 30)  # 检查或下载失败后隔几分钟再试
    UPDATE_EVERY_MIN = 120
    BUSY_PHASES = {"ChampSelect", "GameStart", "InProgress", "Reconnect"}

    def _auto_check_update(self) -> None:
        if not self.settings.auto_update_app:
            return
        if self.snapshot.phase in self.BUSY_PHASES:  # 对局中不占网络，过一会儿再看
            self._update_timer.start(5 * 60_000)
            return
        self.check_app_update(auto=True)

    def _on_update_state(self, state: dict) -> None:
        self.update_state = state
        kind = state.get("state")
        if kind == "error":
            self._update_failures += 1
        elif kind in ("none", "ready"):  # 「发现新版本」不算成功，不然下载反复失败时会每两分钟重来一次
            self._update_failures = 0
        if self.settings.auto_update_app and kind in ("none", "error"):
            step = min(self._update_failures, len(self.UPDATE_RETRY_MIN)) - 1
            minutes = self.UPDATE_RETRY_MIN[step] if kind == "error" else self.UPDATE_EVERY_MIN
            self._update_timer.start(minutes * 60_000)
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

    def enemy_ids(self) -> tuple[int, ...]:
        """游戏内接口给的对面英雄（只用来估算对面伤害偏法术还是物理）。"""
        live = self.snapshot.live
        if not live or not self.dataset:
            return ()
        ids = []
        for name in live.enemy_champions:
            champ = self.dataset.champion_by_live_name(name)
            if champ is not None:
                ids.append(champ.id)
        return tuple(sorted(ids))

    def _refresh_build(self, force: bool = False) -> None:
        items = self.snapshot.live.item_ids if self.snapshot.live else ()
        enemies = self.enemy_ids()
        key = (id(self.dataset), self.champion_id, tuple(self.owned_augments), tuple(items), enemies)
        if not force and key == self._last_build_key:
            return
        self._last_build_key = key
        if not self.dataset or self.champion_id is None:
            self.buildChanged.emit(None)
            return
        advice: BuildAdvice = build_advice(
            self.dataset, self.champion_id, self.owned_augments, items, self.model, enemy_ids=enemies
        )
        self.buildChanged.emit(advice)
