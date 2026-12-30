"""大乱斗叠在客户端和游戏上的几块面板什么时候出来、放在哪：

- 选海克斯的提示（:mod:`~grandmaster.ui.ingame.aram.overlay`）：画在每张卡底部。
- 选人面板（:mod:`~grandmaster.ui.ingame.aram.champ_select`）：放在客户端窗口外面，默认右边，不挡客户端；
  屏幕上放不下时才往里挪。打开了「查战绩」时，下面再列四个队友最近的战绩。
- 加载界面（:mod:`~grandmaster.ui.ingame.aram.loading`）：两边各一块，队友和对面最近的战绩，进了游戏就消失。
- 出装面板（:mod:`~grandmaster.ui.ingame.aram.build`）：贴在游戏画面左侧，默认在能买装备的时候（开局、阵亡）显示，
  也可以用热键常驻。正在选海克斯时让开，选完再出来。
- 赛后小结（:mod:`~grandmaster.ui.ingame.aram.post_game`）：结算时放在客户端外面，和选人面板同一边，离开结算画面就收起来。

都只在目标窗口处于最前面时显示，切到别的程序会自动隐藏；打别的模式时也不显示，数据对不上。
"""

from __future__ import annotations

import time
from dataclasses import dataclass

from PySide6.QtCore import QObject, QTimer, Signal

from grandmaster.engine.aram.items import BuildAdvice, first_buys
from grandmaster.services.aram.players import HIDDEN, NOBODY
from grandmaster.services.aram.post_game import SCREENS
from grandmaster.services.models import IN_GAME_PHASES
from grandmaster.system.windows import CLIENT_WINDOW_CLASS, GAME_WINDOW_CLASS, WindowInfo, window_info
from grandmaster.ui.icons import IconCache
from grandmaster.ui.ingame.aram.build import BuildPanel
from grandmaster.ui.ingame.aram.champ_select import ChampSelectPanel
from grandmaster.ui.ingame.aram.loading import LoadingPanel
from grandmaster.ui.ingame.aram.overlay import AugmentOverlay
from grandmaster.ui.ingame.aram.post_game import PostGamePanel
from grandmaster.ui.ingame.passthrough import PassthroughWindow
from grandmaster.ui.theme import Theme
from grandmaster.ui.widgets.aram.players import PlayerLine

LOADING_MAX_S = 240  # 加载再慢也不会超过这么久。读不到游戏里的状态时，靠它保证面板不会一直留在画面上


@dataclass(frozen=True)
class HudState:
    phase: str | None
    has_champ_advice: bool
    has_build_advice: bool
    client: WindowInfo | None
    game: WindowInfo | None
    is_dead: bool
    pinned: bool  # 用热键叫出来的，一直显示
    opening: bool = False  # 刚开局，在买第一批装备
    choosing: bool = False  # 屏幕上正摆着几张海克斯
    closed: bool = False  # 用热键收起来了
    ours: bool = True  # 是海克斯大乱斗，或者说不准是什么模式
    loading: bool = False  # 在加载界面，游戏还没开始
    reviewed: bool = False  # 刚打完的这一局评好了


def champ_hud_visible(enabled: bool, s: HudState) -> bool:
    return bool(enabled and s.ours and s.phase == "ChampSelect" and s.has_champ_advice
                and s.client and s.client.foreground)


def build_hud_visible(mode: str, s: HudState) -> bool:
    if mode == "off" or s.closed or not s.ours or not s.has_build_advice or not s.game or not s.game.foreground:
        return False
    in_game = s.phase in IN_GAME_PHASES or s.phase is None
    if not in_game:
        return False
    return mode == "always" or s.pinned or ((s.is_dead or s.opening) and not s.choosing)


def loading_hud_visible(enabled: bool, s: HudState) -> bool:
    return bool(enabled and s.ours and s.loading and s.game and s.game.foreground)


def post_game_hud_visible(enabled: bool, s: HudState) -> bool:
    return bool(enabled and s.reviewed and s.phase in SCREENS and s.client and s.client.foreground)


class AramHud(QObject):
    """根据游戏阶段、窗口位置和设置，决定几块面板显示在哪、是否显示。"""

    toggleRequested = Signal()  # 热键线程发出，显示或收起出装面板
    refreshed = Signal()  # 重新看过一遍了，面板可能开了、关了或者挪了

    def __init__(self, controller, theme: Theme, icons: IconCache | None, window_finder=window_info) -> None:
        """theme：叠在画面上用的那份，始终是深色。"""
        super().__init__()
        self.c = controller
        self.s = controller.settings
        self.window_finder = window_finder
        self.overlay = AugmentOverlay(self.s.overlay_offset_y, theme)
        self.champ = ChampSelectPanel(theme, icons)
        self.champ.bars.swapClicked.connect(controller.bench.swap)
        self.build = BuildPanel(theme, icons, self.s.hud_build_hotkey)
        self.loading = tuple(LoadingPanel(theme, icons, right) for right in (False, True))
        self.post_game = PostGamePanel(theme, icons)
        self._game_since: float | None = None  # 什么时候进的游戏（加载界面）
        self._has_champ = False
        self._has_build = False
        self._advice: BuildAdvice | None = None
        self.pinned = self.closed = False
        coach = controller.coach
        coach.champSelectChanged.connect(self._on_champ)
        coach.buildChanged.connect(self._on_build)
        coach.selectionChanged.connect(self._on_selection)
        coach.selectionWaiting.connect(self.overlay.show_waiting)
        controller.bench.changed.connect(self._on_bench)
        controller.players.changed.connect(self._on_players)
        controller.post_game.changed.connect(self._on_post_game)
        controller.clientChanged.connect(lambda _snap: self.refresh())  # 阶段、阵亡状态变化时立即刷新
        self.toggleRequested.connect(self.toggle_build)
        self.timer = QTimer(self)
        self.timer.setInterval(400)
        self.timer.timeout.connect(self.refresh)
        self.timer.start()

    def apply(self) -> None:
        """设置里开关了哪一块：马上换过来，不等下一次选海克斯。"""
        self._show_overlay(self.c.coach.selection)
        self.refresh()

    def _on_selection(self, view) -> None:
        self._show_overlay(view)
        self.refresh()  # 正在选海克斯时，出装面板要让开

    def _show_overlay(self, view) -> None:
        if view is None or not self.s.overlay_enabled:
            self.overlay.clear()
        elif view.window is not None:  # 自己输入名字比较的，没有画面可以叠
            self.overlay.show_advice(view.window, view.advice, view.cards, view.gaps, view.missing)

    def _on_champ(self, advice) -> None:
        name = self.c.dataset.champion_name if self.c.dataset else str
        self._has_champ = self.champ.set_advice(advice, self.c.bench.latest, name)
        self.refresh()

    def _on_bench(self) -> None:
        name = self.c.dataset.champion_name if self.c.dataset else str
        self.champ.set_swap(self.c.bench.latest, name)
        self.refresh()

    def _on_build(self, advice) -> None:
        name = self.c.dataset.champion_name(advice.champion_id) if (advice and self.c.dataset) else ""
        self._has_build = self.build.set_advice(advice, name)
        self._advice = advice
        self.refresh()

    def _on_players(self) -> None:
        ds, sides = self.c.dataset, []
        for ally in (True, False):
            rows = self.c.players.rows(ally)
            if all(r.state in (HIDDEN, NOBODY) for r in rows):
                rows = []  # 全都藏了名字、全是电脑：没什么可看的，不占地方
            sides.append([PlayerLine(r, ds.champion_name(r.champion) if ds and r.champion else "") for r in rows])
        self.champ.set_mates(sides[0])
        for panel, lines in zip(self.loading, sides):
            panel.set_lines(lines)
        self.refresh()

    def _on_post_game(self) -> None:
        review, ds = self.c.post_game.review, self.c.dataset
        if review is not None and ds is not None:
            self.post_game.set_review(review, ds.champion_name)
        self.refresh()

    def toggle_build(self) -> None:
        """看得见就收起来，看不见就叫出来。"""
        self.closed = self.build.isVisible()
        self.pinned = not self.closed
        self.refresh()

    def _first_names(self) -> list[str]:
        """开局先买的装备：优先用实测出门装组合，缺少时按第一件大件的配件价格推算。"""
        live, ds, advice = self.c.snapshot.live, self.c.dataset, self._advice
        if live is None or not live.opening or live.gold is None or ds is None or advice is None or not advice.full_build:
            return []
        if not advice.destiny and advice.starters:
            unowned = [i for i in advice.starters[0].items if not i.owned]
            cost = sum((it.total_cost if (it := ds.items.get(i.item_id)) else 0) for i in unowned)
            if unowned and cost <= live.gold:
                return [i.name for i in unowned]
        first = advice.destiny[0].item_id if advice.destiny else advice.full_build[0].item_id
        return [ds.item_name(i) for i in first_buys(ds, first, live.gold, live.item_ids)]

    def _loading(self) -> bool:
        """在加载界面：已经进了游戏，但游戏里的接口还没有回应。"""
        snap = self.c.snapshot
        if snap.phase not in ("GameStart", "InProgress"):
            self._game_since = None
            return False
        if self._game_since is None:
            self._game_since = time.monotonic()
        return snap.live is None and time.monotonic() - self._game_since < LOADING_MAX_S

    def state(self) -> HudState:
        snap = self.c.snapshot
        live, select, offered = snap.live, snap.champ_select, self.c.coach.selection
        return HudState(
            phase=snap.phase,
            has_champ_advice=self._has_champ,
            has_build_advice=self._has_build,
            client=self.window_finder(CLIENT_WINDOW_CLASS),
            game=self.window_finder(GAME_WINDOW_CLASS),
            is_dead=bool(live and live.is_dead),
            pinned=self.pinned,
            opening=bool(live and live.opening),
            choosing=offered is not None and offered.window is not None,
            closed=self.closed,
            ours=snap.is_mayhem(self.s.queue_ids) or bool(select and select.bench_enabled),
            loading=self._loading(),
            reviewed=self.c.post_game.review is not None,
        )

    def refresh(self) -> None:
        st = self.state()
        if champ_hud_visible(self.s.hud_champ_select, st):
            self.champ.place(st.client.rect, self.s.hud_champ_side)
            self.champ.show()
            self.champ.update()
        else:
            self.champ.hide()
        if self.s.hud_build == "dead" and not (st.is_dead or st.opening):
            self.closed = False  # 收起来只管这一次，下次阵亡照常出现
        if build_hud_visible(self.s.hud_build, st):
            self.build.set_first(self._first_names())
            self.build.place(st.game.rect)
            self.build.show()
            self.build.update()
        else:
            self.build.hide()
        if post_game_hud_visible(self.s.hud_post_game, st):
            self.post_game.place(st.client.rect, self.s.hud_champ_side)
            self.post_game.show()
            self.post_game.update()
        else:
            self.post_game.hide()
        loading = loading_hud_visible(self.s.hud_loading, st)
        for panel in self.loading:
            panel.setVisible(loading and panel.place(st.game.rect))
        self.refreshed.emit()

    def windows(self) -> tuple[PassthroughWindow, ...]:
        return (self.overlay, self.champ, self.build, *self.loading, self.post_game)

    def close(self) -> None:
        self.timer.stop()
        for w in self.windows():
            w.close()
