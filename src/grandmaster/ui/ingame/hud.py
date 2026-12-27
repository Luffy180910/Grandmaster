"""叠在客户端和游戏画面上的悬浮面板，不用切到助手窗口也能看到建议。

- 选人面板：选人阶段放在客户端窗口外面，默认右边，不挡客户端；屏幕上放不下时才往里挪。
  显示当前英雄、替补席和队友的胜率对比；打开了「查战绩」时，下面再列四个队友最近的战绩。
- 加载界面：两边各一块，队友和对面最近的战绩（:mod:`grandmaster.ui.ingame.loading`），进了游戏就消失。
- 出装面板：局内贴在游戏画面左侧，默认在能买装备的时候（开局、阵亡）显示，也可以用热键常驻。
  正在选海克斯时让开，选完再出来。
- 赛后小结：结算时放在客户端外面，和选人面板同一边（:mod:`grandmaster.ui.ingame.post_game`），离开结算画面就收起来。
- 短语面板：按住快捷发话的键时才出来，在鼠标旁边（:mod:`grandmaster.ui.ingame.chat`）。
- 选海克斯的提示由 :mod:`grandmaster.ui.ingame.overlay` 画在每张卡底部。

都只在目标窗口处于最前面时显示，切到别的程序会自动隐藏；打别的模式时也不显示，数据对不上（发话不用数据，都能用）。
"""

from __future__ import annotations

import time
from dataclasses import dataclass
from typing import Callable

from PySide6.QtCore import QObject, QTimer, Signal

from grandmaster.engine.aram import ChampSelectAdvice
from grandmaster.engine.aram.items import BuildAdvice, first_buys
from grandmaster.geometry import Rect
from grandmaster.services.aram.bench import Try
from grandmaster.services.aram.players import HIDDEN, NOBODY
from grandmaster.services.aram.post_game import SCREENS
from grandmaster.services.models import IN_GAME_PHASES
from grandmaster.system.chat_keys import GAME
from grandmaster.system.windows import CLIENT_WINDOW_CLASS, GAME_WINDOW_CLASS, WindowInfo, window_info
from grandmaster.ui.icons import IconCache
from grandmaster.ui.ingame.chat import ChatHud
from grandmaster.ui.ingame.loading import LoadingHud
from grandmaster.ui.ingame.panel import GAP, HudPanel, beside_rect, inside_rect
from grandmaster.ui.ingame.passthrough import locate
from grandmaster.ui.ingame.post_game import PostGameHud
from grandmaster.ui.theme import Theme
from grandmaster.ui.widgets.aram.builds import BuildStrip
from grandmaster.ui.widgets.aram.champions import ChampionBars, relevant_swap, swap_note_text
from grandmaster.ui.widgets.aram.players import PlayerLine, PlayerList
from grandmaster.ui.wording import reroll_text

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


# ====================================================================== 选人面板
class ChampSelectHud(HudPanel):
    WIDTH = 312  # 1920 宽的屏幕上，1280 宽的客户端居中时，旁边正好放得下

    def __init__(self, theme: Theme, icons: IconCache | None = None) -> None:
        super().__init__(theme, interactive=True)  # 放开鼠标点击，同时保持 WindowDoesNotAcceptFocus 不抢客户端焦点
        self.title.setText("选人建议")
        self.verdict = self._label("row-title", "ink")
        self.bars = ChampionBars(theme, icons, compact=True)
        self.swap_note = self._label("small", "fig-cap-ink")
        self.swap_note.hide()
        self.note = self._label("small", "ink-2")
        self.mates_title = self._label("chrome", "fig-cap-ink", wrap=False)
        self.mates_title.setText("队友最近的战绩")
        self.mates_title.setContentsMargins(0, 8, 0, 0)
        self.mates = PlayerList(theme, icons)
        for w in (self.verdict, self.bars, self.swap_note, self.note, self.mates_title, self.mates):
            self.lay.addWidget(w)
        self.lay.insertSpacing(2, 2)  # 结论和下面第一条线之间
        self.set_mates([])

    def set_advice(
        self, advice: ChampSelectAdvice | None, swap: Try | None = None, name: Callable[[int], str] = str
    ) -> bool:
        if advice is None or advice.current is None:
            return False
        self.verdict.setText(advice.summary)
        rows = [advice.current] + list(advice.bench) + list(advice.teammates)
        self.bars.set_options(rows)
        if advice.reroll_gain_pp is not None:
            self.note.setText(reroll_text(advice))
            self.note.show()
        else:
            self.note.hide()
        self.set_swap(swap, name)
        return True

    def set_swap(self, swap: Try | None, name: Callable[[int], str] = str) -> None:
        swap = relevant_swap(swap, self.bars.options)
        self.bars.set_swap(swap)
        has_bench = any(o.source == "bench" for o in self.bars.options)
        text = swap_note_text(swap, name, has_bench=has_bench)
        self.swap_note.setText(text)
        self.swap_note.setVisible(bool(text))
        self.adjustSize()

    def set_mates(self, lines: list[PlayerLine]) -> None:
        self.mates.set_lines(lines)
        for w in (self.mates_title, self.mates):
            w.setHidden(not lines)

    def place(self, client: Rect, side: str) -> None:
        window, screen = locate(client)
        self.setGeometry(beside_rect(window, screen, self.fitted(), side, 0.16, GAP))


# ====================================================================== 出装面板
class BuildHud(HudPanel):
    """游戏里的出装面板：开局先买什么，一排推荐六件，下面一行后续可换的装备和对面阵容。"""

    WIDTH = 330

    def __init__(self, theme: Theme, icons: IconCache | None, hotkey: str) -> None:
        super().__init__(theme)
        self.icons = icons
        self.first = self._label("row-title", "accent")
        self.first.hide()
        self.lay.addWidget(self.first)
        self.strip = BuildStrip(theme, icons, size=36, names=False)
        self.lay.addWidget(self.strip)
        self.names = self._label("small", "ink-2")
        self.lay.addWidget(self.names)
        self.extra = self._label("note", "ink")
        self.lay.addWidget(self.extra)
        self.footer = self._label("micro", "fig-cap-ink", wrap=False)
        self.footer.setText(f"[{hotkey.upper()}] 显示或隐藏")
        self.lay.addWidget(self.footer)
        for w in (self.first, self.names, self.extra):
            w.break_after = "、→"  # 装备名不拆成两行

    def set_advice(self, advice: BuildAdvice | None, champion_name: str) -> bool:
        if advice is None or not advice.routes:
            return False
        self.title.setText(f"{champion_name}出装")
        core = len(advice.routes[advice.route_index].items)
        self.strip.set_items(advice.full_build, core=core)
        self.names.setText(" → ".join(i.name for i in advice.full_build))
        lines = []
        if advice.enemy is not None:
            lines.append(advice.enemy.label)
        later = [o.name for o in advice.next_items if o.item_id not in {i.item_id for i in advice.full_build}][:3]
        if later:
            lines.append("也可以换：" + "、".join(later))
        if advice.destiny:
            d = advice.destiny[0]
            wr = "" if d.win_rate is None else f" {d.win_rate:.1%}"
            lines.append(f"命运之武器首件：{d.name}{wr}")
        lines += [h for h in advice.hints if not h.startswith("已拿「命运之武器」")]
        self.extra.setText("\n".join(lines))
        self.extra.setVisible(bool(lines))
        self.adjustSize()
        return True

    def set_first(self, names: list[str]) -> None:
        """开局先买的几个配件；不是开局时给空的。"""
        self.first.setText("开局先买 " + "、".join(names) if names else "")
        self.first.setHidden(not names)

    def place(self, game: Rect) -> None:
        self.setGeometry(inside_rect(locate(game)[0], self.fitted(), 0.26, 16))


# ====================================================================== 调度
class HudManager(QObject):
    """根据游戏阶段、窗口位置和设置，决定几个面板显示在哪、是否显示。"""

    toggleRequested = Signal()  # 热键线程发出，显示或收起出装面板

    def __init__(self, controller, theme: Theme, icons: IconCache | None, window_finder=window_info) -> None:
        super().__init__()
        self.c = controller
        self.s = controller.settings
        self.theme = theme = theme.hud()  # 叠在客户端和游戏上，不跟着浅色模式变
        self.window_finder = window_finder
        self.champ = ChampSelectHud(theme, icons)
        self.champ.bars.swapClicked.connect(controller.bench.swap)
        self.build = BuildHud(theme, icons, self.s.hud_build_hotkey)
        self.loading = tuple(LoadingHud(theme, icons, right) for right in (False, True))
        self.post_game = PostGameHud(theme, icons)
        self.chat = ChatHud(theme, controller.chat.point)
        self._game_since: float | None = None  # 什么时候进的游戏（加载界面）
        self._has_champ = False
        self._has_build = False
        self._advice: BuildAdvice | None = None
        self.pinned = self.closed = False
        controller.champSelectChanged.connect(self._on_champ)
        controller.bench.changed.connect(self._on_bench)
        controller.buildChanged.connect(self._on_build)
        controller.players.changed.connect(self._on_players)
        controller.post_game.changed.connect(self._on_post_game)
        controller.chat.changed.connect(self._on_chat)
        controller.clientChanged.connect(lambda _snap: self.refresh())  # 阶段、阵亡状态变化时立即刷新
        controller.selectionChanged.connect(lambda _view: self.refresh())  # 选海克斯时马上让开
        self.toggleRequested.connect(self.toggle_build)
        self.timer = QTimer(self)
        self.timer.setInterval(400)
        self.timer.timeout.connect(self.refresh)
        self.timer.start()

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

    def _on_chat(self) -> None:
        """按下就要马上出来，不等定时刷新。"""
        chat = self.c.chat
        window = self.window_finder(GAME_WINDOW_CLASS if chat.where == GAME else CLIENT_WINDOW_CLASS) if chat.where else None
        if window is None or not (chat.holding or window.foreground):
            self.chat.hide()
            return
        rect, screen = locate(window.rect)
        if not chat.holding:
            self.chat.show_note(chat.note, rect, self.build.geometry() if self.build.isVisible() else None)
        elif not self.chat.choosing:  # 已经在挑了就不动它
            self.chat.open_menu(chat.lines, screen)
        self.chat.show()
        self.chat.update()

    def toggle_build(self) -> None:
        """看得见就收起来，看不见就叫出来。"""
        self.closed = self.build.isVisible()
        self.pinned = not self.closed
        self.refresh()

    def _first_names(self) -> list[str]:
        """开局先买的配件：做第一件装备用得上、身上的钱又买得起的。"""
        live, ds, advice = self.c.snapshot.live, self.c.dataset, self._advice
        if live is None or not live.opening or live.gold is None or ds is None or advice is None or not advice.full_build:
            return []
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
        live, select, offered = snap.live, snap.champ_select, self.c.selection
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
        if self.c.chat.where:  # 正写着没发出去的原因：切走了收起来，切回来还在；出装面板开关了要让位置
            self._on_chat()

    def panels(self) -> tuple[HudPanel, ...]:
        return (self.champ, self.build, *self.loading, self.post_game, self.chat)

    def set_accent(self, accent: str) -> None:
        self.theme.set_look(accent, "dark")
        for w in self.panels():
            w.recolor()
            w.update()

    def close(self) -> None:
        self.timer.stop()
        for w in self.panels():
            w.close()
