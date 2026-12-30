"""一局大乱斗里该怎么选：选人时换不换、几张海克斯选哪张、接下来买什么。

记着这一局用的英雄、拿了哪些海克斯、出现过哪些卡；客户端、屏幕上的卡或者数据一变就重算，通过信号告诉界面。
推荐计算很快，直接在主线程做。
"""

from __future__ import annotations

import time
from dataclasses import dataclass, field, replace

from PySide6.QtCore import QObject, Signal

from grandmaster.config import Settings
from grandmaster.engine.aram import SelectionAdvice, advise_selection
from grandmaster.engine.aram.bands import BandGap
from grandmaster.engine.aram.items import build_advice
from grandmaster.geometry import Box, Rect
from grandmaster.services.aram.data_service import DataService
from grandmaster.services.aram.round_tracker import RoundTracker
from grandmaster.services.aram.scan_service import ScanService
from grandmaster.services.game_watcher import GameWatcher
from grandmaster.services.models import IN_GAME_PHASES, POST_GAME_PHASES, ClientSnapshot
from grandmaster.vision.matcher import AugmentMatcher, DetectedCard


@dataclass(frozen=True)
class SelectionView:
    """一次选海克斯：识别到的卡片和对应的建议。"""

    advice: SelectionAdvice
    cards: tuple[DetectedCard, ...]
    window: Rect | None  # 游戏窗口的位置；手动模拟时为空
    missing: int = 0  # 有几张没认出来
    gaps: tuple[BandGap | None, ...] = ()  # 每张卡的分段对比，和 advice.cards 一样的顺序；还没读好时都是空的
    timestamp: float = field(default_factory=time.time)  # 什么时候认出来的，出错记录里用


class Coach(QObject):
    championChanged = Signal(object)  # 换了英雄：编号
    champSelectChanged = Signal(object)  # ChampSelectAdvice | None
    selectionChanged = Signal(object)  # SelectionView | None
    selectionWaiting = Signal(object)  # 有卡正在换：还没变的海克斯编号
    historyChanged = Signal(object)  # list[SelectionView]
    buildChanged = Signal(object)  # BuildAdvice | None
    status = Signal(str, str)  # "scan"、消息：认出了卡，但算不了

    def __init__(self, settings: Settings, data: DataService, game: GameWatcher, scan: ScanService,
                 parent: QObject | None = None) -> None:
        super().__init__(parent)
        self.settings, self.data, self.game, self.scan = settings, data, game, scan
        self.champion_id: int | None = None
        self.owned_augments: list[int] = []
        self.history: list[SelectionView] = []
        self.selection: SelectionView | None = None
        self._offered: tuple | None = None  # 正在显示的卡（cards、window、missing），英雄或数据变了要重算
        self._rounds = RoundTracker()
        self._game_time = 0.0  # 上一次看到的游戏时间，倒退了就是新的一局
        self._mixed_rarity = False  # 这一局出现过几张卡稀有度不同（有的城邦会这样），重随也可能换稀有度
        self._last_select: tuple | None = None  # 上一次是按什么算的，没变就不重算
        self._last_cards: tuple | None = None
        self._last_build: tuple | None = None

        scan.cardsFound.connect(self.handle_cards)
        scan.cardsChanging.connect(self._on_cards_changing)
        scan.cardsGone.connect(lambda: self._set_selection(None))
        data.bandGapsChanged.connect(self._on_band_gaps)

    # ================================================================== 客户端和数据变了
    def follow(self, snap: ClientSnapshot, prev: ClientSnapshot) -> None:
        """记下现在是哪一局、什么英雄。界面跟着换好了，再用 :meth:`refresh` 重算建议。"""
        if snap.phase == "ChampSelect":
            if prev.phase != "ChampSelect":
                self._new_game()
            if snap.champ_select and snap.champ_select.my_champion_id:
                self._use_champion(snap.champ_select.my_champion_id)
        if snap.phase in POST_GAME_PHASES and prev.phase in IN_GAME_PHASES:
            self._set_selection(None)
        live, ds = snap.live, self.data.dataset
        if live is None:
            return
        if live.game_time < self._game_time - 30:  # 没连上客户端时，只能这样知道换了一局
            self._rounds.reset()
            self._mixed_rarity = False
        self._game_time = live.game_time
        if self.champion_id is None and live.champion_name and ds:
            champ = ds.champion_by_live_name(live.champion_name)
            if champ:
                self._use_champion(champ.id)

    def refresh(self, new_data: bool = False) -> None:
        """重算建议，没变的不算。选人的只在选人时算：进了游戏以后，页面上留着最后一次的。"""
        if new_data or self.game.snapshot.phase == "ChampSelect":
            self._refresh_champ_select()
        self._refresh_build()
        self._refresh_selection()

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
        advisor, cs, threshold = self.data.advisor, self.game.snapshot.champ_select, self.settings.swap_threshold_pp
        key = (id(advisor), cs, threshold)
        if key == self._last_select:
            return
        self._last_select = key
        if not advisor or cs is None:
            self.champSelectChanged.emit(None)
            return
        self.champSelectChanged.emit(advisor.advise(
            cs.my_champion_id,
            cs.bench_champion_ids,
            cs.teammate_champion_ids,
            rerolls_remaining=cs.rerolls_remaining,
            reroll_pool_ids=self.game.snapshot.owned_champions,
            threshold_pp=threshold,
        ))

    # ================================================================== 选海克斯
    def handle_cards(self, cards: list[DetectedCard], window: Rect | None, missing: int = 0) -> None:
        """根据识别到的卡片计算建议。missing：还有几张没认出来。"""
        self._offered = (cards, window, missing)
        self._last_cards = self._cards_key()
        ids, live = [c.augment_id for c in cards], self.game.snapshot.live
        ds = self.data.dataset
        round_no = None
        if window is not None:  # 手动输入的不算这一局的轮次
            aug_stages = ds.augment_stages if ds and ds.augment_stages else None
            round_no = self._rounds.see(ids, live.level if live else 0, augment_stages=aug_stages)
        if not self.data.model:
            return
        if self.champion_id is None:
            self.status.emit("scan", "识别到海克斯，但还不知道你的英雄（请在主面板手动选择）")
            return
        advice = advise_selection(
            self.data.model,
            self.champion_id,
            ids,
            self.owned_augments,
            mixed=self._mixed_rarity,
            round_no=round_no,
            seen_ids=self._rounds.seen if round_no else (),
            prev_rarity=self._rounds.prev_rarity(round_no),
            prev_rarities=self._rounds.prev_rarities(round_no),
        )
        if advice is None:
            return
        if round_no is not None:
            self._rounds.record_rarity(round_no, advice.rarity)
        self._mixed_rarity = advice.mixed
        view = SelectionView(advice, tuple(cards), window, missing, self._gaps(advice))
        # 计分板挡一下再关掉会重新认出同样的卡，不重复记
        if not self.history or [c.augment_id for c in self.history[-1].cards] != ids:
            self.history.append(view)
            self.historyChanged.emit(self.history)
        self._set_selection(view)

    def simulate(self, text: str) -> str:
        """手动输入海克斯名，当作识别到的几张卡。返回空字符串表示成功，否则是要告诉用户的问题。"""
        if self.data.dataset is None:
            return "数据还没有准备好"
        if self.champion_id is None:
            return "先在右上角选好你的英雄"
        matcher = AugmentMatcher(self.data.dataset.augment_names())
        cards: list[DetectedCard] = []
        for i, name in enumerate(text.replace("，", ",").replace(",", " ").split()[:4]):
            m = matcher.match_text(name)
            if m:
                cards.append(DetectedCard(m[0], matcher.name_of(m[0]), m[1], Box(i * 100.0, 0, 80, 20), name))
        if not cards:
            return "没有找到这些海克斯，检查一下名字"
        self.handle_cards(cards, None)
        return ""

    def _cards_key(self) -> tuple:
        return id(self.data.model), self.champion_id, tuple(self.owned_augments)

    def _refresh_selection(self) -> None:
        """卡没变，但英雄刚知道、数据换了或标记了已拿：重算一次。"""
        if self._offered is not None and self._last_cards != self._cards_key():
            self.handle_cards(*self._offered)

    def _on_cards_changing(self, valid: tuple[int, ...]) -> None:
        self._offered = None  # 等新的卡读出来
        self.selectionWaiting.emit(valid)

    def _set_selection(self, view: SelectionView | None) -> None:
        self.selection = view
        if view is None:
            self._offered = None
        self.selectionChanged.emit(view)

    def _gaps(self, advice: SelectionAdvice) -> tuple[BandGap | None, ...]:
        return tuple(self.data.band_gap(card.score.champion_id, card.score.augment.id) for card in advice.cards)

    def _on_band_gaps(self) -> None:
        """分段对比在后台算好了（启动时数据先出来，它稍后才好）：给正在显示的卡补上。"""
        if self.selection is not None:
            self._set_selection(replace(self.selection, gaps=self._gaps(self.selection.advice)))

    # ================================================================== 英雄、已拿的海克斯、出装
    def set_champion(self, champion_id: int) -> None:
        self._use_champion(champion_id)
        self._refresh_build()
        self._refresh_selection()

    def _use_champion(self, champion_id: int) -> None:
        if champion_id != self.champion_id:
            self.champion_id = champion_id
            self.championChanged.emit(champion_id)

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
        live, ds = self.game.snapshot.live, self.data.dataset
        if not live or not ds:
            return ()
        champs = (ds.champion_by_live_name(name) for name in live.enemy_champions)
        return tuple(sorted(c.id for c in champs if c is not None))

    def _refresh_build(self) -> None:
        live, ds = self.game.snapshot.live, self.data.dataset
        items = tuple(live.item_ids) if live else ()
        enemies = self.enemy_ids()
        key = (id(ds), self.champion_id, tuple(self.owned_augments), items, enemies)
        if key == self._last_build:
            return
        self._last_build = key
        if not ds or self.champion_id is None:
            self.buildChanged.emit(None)
            return
        self.buildChanged.emit(build_advice(ds, self.champion_id, self.owned_augments, items, self.data.model, enemy_ids=enemies))
