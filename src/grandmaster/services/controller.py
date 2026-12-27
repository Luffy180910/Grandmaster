"""一局游戏的进展：现在是什么英雄、拿了哪些海克斯、该怎么选。

各项后台工作由单独的服务负责，这里把它们接起来，算出建议，通过信号告诉界面：

- ``data``     统计数据（:class:`~grandmaster.services.aram.data_service.DataService`）
- ``game``     读客户端和游戏（:class:`~grandmaster.services.game_watcher.GameWatcher`）
- ``scan``     截屏识别三选一（:class:`~grandmaster.services.aram.scan_service.ScanService`）
- ``updates``  程序更新（:class:`~grandmaster.services.update_service.UpdateService`）
- ``tft``      云顶资料和统计（:class:`~grandmaster.services.tft.service.TftService`），切到云顶时才启动
- ``record``   自己的海斗战绩（:class:`~grandmaster.services.aram.my_record.MyRecord`）
- ``players``  这一局的队友和对手最近的战绩（:class:`~grandmaster.services.aram.players.PlayerLookup`），打开了才查
- ``post_game``  打完一局谁 C 谁坑（:class:`~grandmaster.services.aram.post_game.PostGame`）
- ``chat``     快捷发话（:class:`~grandmaster.services.quick_chat.QuickChat`），打开了才占用按键
- ``bench``    选人时秒换替补席上的英雄（:class:`~grandmaster.services.aram.bench.Bench`），玩家点了才换
- ``journal``  自己的云顶对局（:class:`~grandmaster.services.tft.recorder.TftRecorder`），打开记录才工作
- ``feedback``  自己碰到的问题（:class:`~grandmaster.services.feedback.Feedback`），按了热键或点了才记

耗时的工作都在后台线程里做，结果经由信号回到主线程；推荐计算很快，直接在主线程做。
"""

from __future__ import annotations

from PySide6.QtCore import QObject, Signal

from grandmaster.config import Settings
from grandmaster.data.aram import Dataset
from grandmaster.data.freshness import CheckLog
from grandmaster.engine.aram import ChampSelectAdvice, advise_selection
from grandmaster.engine.aram.items import BuildAdvice, build_advice
from grandmaster.geometry import Box, Rect
from grandmaster.services.aram.bench import Bench
from grandmaster.services.aram.data_service import DataService
from grandmaster.services.aram.my_record import MyRecord
from grandmaster.services.aram.players import PlayerLookup
from grandmaster.services.aram.post_game import PostGame
from grandmaster.services.aram.round_tracker import RoundTracker
from grandmaster.services.aram.scan_service import ScanService
from grandmaster.services.feedback import Feedback
from grandmaster.services.game_watcher import GameWatcher
from grandmaster.services.models import IN_GAME_PHASES, POST_GAME_PHASES, ClientSnapshot, SelectionView
from grandmaster.services.quick_chat import QuickChat
from grandmaster.services.tft.recorder import TftRecorder
from grandmaster.services.tft.service import TftService
from grandmaster.services.update_service import UpdateService
from grandmaster.services.workers import Workers
from grandmaster.version import built_at
from grandmaster.vision.matcher import AugmentMatcher, DetectedCard


class Controller(QObject):
    datasetChanged = Signal(object)  # Dataset
    clientChanged = Signal(object)  # ClientSnapshot
    champSelectChanged = Signal(object)  # ChampSelectAdvice | None
    selectionChanged = Signal(object)  # SelectionView | None
    selectionWaiting = Signal(object)  # 有卡正在换：还没变的海克斯编号
    buildChanged = Signal(object)  # BuildAdvice | None
    historyChanged = Signal(object)  # list[SelectionView]
    statusChanged = Signal(str, str)  # key（data / tft / lcu / ocr / scan），消息
    hotkeyPressed = Signal()  # 可从任意线程发出

    def __init__(self, settings: Settings, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self.settings = settings
        self.workers = Workers()
        self.checks = CheckLog(settings.resolved_data_dir() / "checks.json", built_at())
        self.data = DataService(settings, self.workers, self.checks, self)
        self.game = GameWatcher(settings, self.workers, self)
        self.scan = ScanService(settings, self.workers, self.game, self)
        self.updates = UpdateService(settings, self.workers, self.game, self.checks, self)
        self.record = MyRecord(settings, self.workers, self.game, self)
        self.players = PlayerLookup(settings, self.workers, self.game, self)
        self.post_game = PostGame(settings, self.workers, self.game, self.data, self)
        self.chat = QuickChat(settings, self.workers, self.game, self)
        self.bench = Bench(self.workers, self.game, self)
        self.tft = TftService(settings, self.workers, self.checks, self)
        self.journal = TftRecorder(settings, self.workers, self.game, self.scan.backend, self.tft, self)

        self.champion_id: int | None = None
        self.owned_augments: list[int] = []
        self.history: list[SelectionView] = []
        self.selection: SelectionView | None = None
        self._offered: tuple | None = None  # 正在显示的卡（cards、window、missing），英雄或数据变了要重算
        self._last_advice_key: tuple | None = None
        self._rounds = RoundTracker()
        self._game_time = 0.0  # 上一次看到的游戏时间，倒退了就是新的一局
        self._mixed_rarity = False  # 这一局出现过几张卡稀有度不同（有的城邦会这样），重随也可能换稀有度
        self._last_build_key: tuple | None = None
        self._last_cs_key: tuple | None = None

        self.data.status.connect(self._on_data_status)
        self.data.changed.connect(self._on_dataset)
        self.game.changed.connect(self._on_client)
        self.scan.status.connect(self.statusChanged)
        self.tft.status.connect(lambda message: self.statusChanged.emit("tft", message))
        self.tft.localRead.connect(self._refresh_data)
        self.updates.changed.connect(lambda _state: self._refresh_data())
        self.scan.cardsFound.connect(self.handle_cards)
        self.scan.cardsChanging.connect(self._on_cards_changing)
        self.scan.cardsGone.connect(lambda: self._set_selection(None))
        self.hotkeyPressed.connect(lambda: self.scan.scan())
        self.feedback = Feedback(self)

    @property
    def dataset(self) -> Dataset | None:
        return self.data.dataset

    @property
    def snapshot(self) -> ClientSnapshot:
        return self.game.snapshot

    # ================================================================== 启动和退出
    def start(self) -> None:
        self.data.start()
        self.scan.init_ocr()
        self.updates.start()
        self._refresh_data()
        self.scan.start()
        self.game.start()
        self.chat.start()
        self.journal.start()

    def shutdown(self, install: bool = True) -> None:
        """install：有下载好的新版本时，退出后装上。换成管理员身份重新打开时先不装，免得两边撞上。"""
        self.game.stop()
        self.chat.stop()
        self.bench.stop()
        self.scan.stop()
        self.record.stop()
        self.players.stop()
        self.post_game.stop()
        self.journal.stop()
        self.updates.stop(install)
        self.workers.shutdown()

    def _refresh_data(self) -> None:
        """数据太久没更新时单独联网查一次。新版本里带着新数据，所以正在查或者正在下新版本时不用。"""
        if not self.updates.busy:
            self.data.refresh()
            self.tft.refresh()

    # ================================================================== 各服务的变化
    def _on_data_status(self, message: str) -> None:
        self.statusChanged.emit("data", message)

    def _on_dataset(self, ds: Dataset) -> None:
        self.scan.set_names(ds.augment_names())
        self.datasetChanged.emit(ds)
        self._refresh_champ_select()
        self._refresh_build()
        self._refresh_selection()

    def _on_client(self, snap: ClientSnapshot, prev: ClientSnapshot) -> None:
        if snap.phase == "ChampSelect":
            if prev.phase != "ChampSelect":
                self._new_game()
            if snap.champ_select and snap.champ_select.my_champion_id:
                self.champion_id = snap.champ_select.my_champion_id
        if snap.phase in POST_GAME_PHASES and prev.phase in IN_GAME_PHASES:
            self._set_selection(None)

        live = snap.live
        if live is not None:
            if live.game_time < self._game_time - 30:  # 没连上客户端时，只能这样知道换了一局
                self._rounds.reset()
                self._mixed_rarity = False
            self._game_time = live.game_time
        if self.champion_id is None and live and live.champion_name and self.dataset:
            champ = self.dataset.champion_by_live_name(live.champion_name)
            if champ:
                self.champion_id = champ.id

        self.clientChanged.emit(snap)
        self.statusChanged.emit("lcu", snap.status_text)
        if snap.phase == "ChampSelect":
            self._refresh_champ_select()
        self._refresh_build()
        self._refresh_selection()

    def _on_cards_changing(self, valid: tuple[int, ...]) -> None:
        self._offered = None  # 等新的卡读出来
        self.selectionWaiting.emit(valid)

    def _new_game(self) -> None:
        self.champion_id = None
        self.owned_augments = []
        self.history = []
        self._rounds.reset()
        self._mixed_rarity = False
        self.scan.reset()
        self._set_selection(None)
        self.historyChanged.emit(self.history)

    # ================================================================== 选人
    def _refresh_champ_select(self) -> None:
        advisor, cs = self.data.advisor, self.snapshot.champ_select
        key = (id(advisor), cs, self.settings.swap_threshold_pp)
        if key == self._last_cs_key:
            return
        self._last_cs_key = key
        if not advisor or cs is None:
            self.champSelectChanged.emit(None)
            return
        advice: ChampSelectAdvice = advisor.advise(
            cs.my_champion_id,
            cs.bench_champion_ids,
            cs.teammate_champion_ids,
            rerolls_remaining=cs.rerolls_remaining,
            reroll_pool_ids=self.snapshot.owned_champions,
            threshold_pp=self.settings.swap_threshold_pp,
        )
        self.champSelectChanged.emit(advice)

    # ================================================================== 选海克斯
    def handle_cards(self, cards: list[DetectedCard], window: Rect | None, missing: int = 0) -> None:
        """根据识别到的卡片计算建议。missing：还有几张没认出来。"""
        self._offered = (cards, window, missing)
        self._last_advice_key = self._advice_key()
        ids = [c.augment_id for c in cards]
        round_no = None
        if window is not None:  # 手动输入的不算这一局的轮次
            round_no = self._rounds.see(ids, self.snapshot.live.level if self.snapshot.live else 0)
        if not self.data.model:
            return
        if self.champion_id is None:
            self.statusChanged.emit("scan", "识别到海克斯，但还不知道你的英雄（请在主面板手动选择）")
            return
        advice = advise_selection(self.data.model, self.champion_id, ids, self.owned_augments, mixed=self._mixed_rarity,
                                  round_no=round_no, seen_ids=self._rounds.seen if round_no else ())
        if advice is None:
            return
        self._mixed_rarity = advice.mixed
        view = SelectionView(advice, tuple(cards), window, missing)
        # 计分板挡一下再关掉会重新认出同样的卡，不重复记
        if not self.history or [c.augment_id for c in self.history[-1].cards] != ids:
            self.history.append(view)
            self.historyChanged.emit(self.history)
        self._set_selection(view)

    def _advice_key(self) -> tuple:
        return id(self.data.model), self.champion_id, tuple(self.owned_augments)

    def _refresh_selection(self) -> None:
        """卡没变，但英雄刚知道、数据换了或标记了已拿：重算一次。"""
        if self._offered is not None and self._last_advice_key != self._advice_key():
            self.handle_cards(*self._offered)

    def simulate(self, text: str) -> str:
        """手动输入海克斯名，当作识别到的几张卡。返回空字符串表示成功，否则是要告诉用户的问题。"""
        if self.dataset is None:
            return "数据还没有准备好"
        if self.champion_id is None:
            return "先在右上角选好你的英雄"
        matcher = AugmentMatcher(self.dataset.augment_names())
        cards: list[DetectedCard] = []
        for i, name in enumerate(text.replace("，", ",").replace(",", " ").split()[:4]):
            m = matcher.match_text(name)
            if m:
                cards.append(DetectedCard(m[0], matcher.name_of(m[0]), m[1], Box(i * 100.0, 0, 80, 20), name))
        if not cards:
            return "没有找到这些海克斯，检查一下名字"
        self.handle_cards(cards, None)
        return ""

    def _set_selection(self, view: SelectionView | None) -> None:
        self.selection = view
        if view is None:
            self._offered = None
        self.selectionChanged.emit(view)

    # ================================================================== 英雄、已拿的海克斯、出装
    def set_champion(self, champion_id: int | None) -> None:
        self.champion_id = champion_id
        self._refresh_build()
        self._refresh_selection()

    def mark_owned(self, augment_id: int) -> None:
        if augment_id not in self.owned_augments:
            self.owned_augments.append(augment_id)
        self._refresh_build()
        self._refresh_selection()

    def unmark_owned(self, augment_id: int) -> None:
        if augment_id in self.owned_augments:
            self.owned_augments.remove(augment_id)
        self._refresh_build()
        self._refresh_selection()

    def enemy_ids(self) -> tuple[int, ...]:
        """游戏内接口给的对面英雄（只用来估算对面伤害偏法术还是物理）。"""
        live = self.snapshot.live
        if not live or not self.dataset:
            return ()
        champs = (self.dataset.champion_by_live_name(name) for name in live.enemy_champions)
        return tuple(sorted(c.id for c in champs if c is not None))

    def _refresh_build(self) -> None:
        items = tuple(self.snapshot.live.item_ids) if self.snapshot.live else ()
        enemies = self.enemy_ids()
        key = (id(self.dataset), self.champion_id, tuple(self.owned_augments), items, enemies)
        if key == self._last_build_key:
            return
        self._last_build_key = key
        if not self.dataset or self.champion_id is None:
            self.buildChanged.emit(None)
            return
        advice: BuildAdvice = build_advice(
            self.dataset, self.champion_id, self.owned_augments, items, self.data.model, enemy_ids=enemies
        )
        self.buildChanged.emit(advice)
