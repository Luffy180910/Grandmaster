"""主窗口：左侧侧栏 + 右侧的页面，分大乱斗和云顶两个模式。这里只负责拼装，以及把服务的变化分发给各个页面。"""

from __future__ import annotations

from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QKeySequence, QShortcut
from PySide6.QtWidgets import QApplication, QHBoxLayout, QMainWindow, QScrollArea, QStackedWidget, QVBoxLayout, QWidget

from grandmaster.config import app_data_dir
from grandmaster.data.aram import Dataset
from grandmaster.data.bundled import bundled_icons_dir
from grandmaster.engine.aram import ChampSelectAdvice
from grandmaster.services.controller import Controller
from grandmaster.services.models import ClientSnapshot, SelectionView
from grandmaster.ui.context import UiContext
from grandmaster.ui.icons import IconCache
from grandmaster.ui.ingame.overlay import AugmentOverlay
from grandmaster.ui.modes import (
    ARAM,
    AUGMENTS,
    BENCH,
    BUILDS,
    HEROES,
    MODE_PAGES,
    PLAYERS,
    POST_GAME,
    RECORD,
    SETTINGS,
    TFT,
    TFT_AUGMENTS,
    TFT_COMPS,
    TFT_DATA,
    TFT_GAMES,
    TFT_ITEMS,
    TFT_UNITS,
)
from grandmaster.ui.pages.aram.augments import AugmentsPage
from grandmaster.ui.pages.aram.bench import BenchPage
from grandmaster.ui.pages.aram.builds import BuildsPage
from grandmaster.ui.pages.aram.heroes import HeroesPage
from grandmaster.ui.pages.aram.players import PlayersPage
from grandmaster.ui.pages.aram.post_game import PostGamePage
from grandmaster.ui.pages.aram.record import RecordPage
from grandmaster.ui.pages.base import PAGE_MAX_WIDTH, Page
from grandmaster.ui.pages.settings import SettingsPage
from grandmaster.ui.pages.tft.augments import TftAugmentsPage
from grandmaster.ui.pages.tft.comps import TftCompsPage
from grandmaster.ui.pages.tft.data import TftDataPage
from grandmaster.ui.pages.tft.games import TftGamesPage
from grandmaster.ui.pages.tft.items import TftItemsPage
from grandmaster.ui.pages.tft.units import TftUnitsPage
from grandmaster.ui.shell.champion_bar import ChampionBar
from grandmaster.ui.shell.look_fade import LookFade
from grandmaster.ui.shell.sidebar import Sidebar
from grandmaster.ui.theme import Theme, app_icon, motion, resolve_avatar, style_titlebar


def _scrollable(page: Page) -> QScrollArea:
    area = QScrollArea()
    area.setWidgetResizable(True)
    area.setWidget(page)
    area.setFrameShape(QScrollArea.NoFrame)
    area.setAlignment(Qt.AlignLeft | Qt.AlignTop)
    return area


class MainWindow(QMainWindow):
    def __init__(self, controller: Controller, overlay: AugmentOverlay | None = None, theme: Theme | None = None) -> None:
        super().__init__()
        self.c = controller
        self.s = controller.settings
        self.overlay = overlay
        self.hud = None  # HudManager，由 app/gui.py 创建后挂上
        self.theme = theme or Theme.create(self.s.accent, self.s.appearance)
        self.icons = IconCache(app_data_dir() / "icons", self, bundled_dir=bundled_icons_dir())
        ctx = UiContext(controller, self.theme, self.icons)
        self.resize(1180, 800)
        self.setMinimumSize(1080, 640)

        self.heroes = HeroesPage(ctx)
        self.augments = AugmentsPage(ctx)
        self.builds = BuildsPage(ctx)
        self.players = PlayersPage(ctx)
        self.post_game = PostGamePage(ctx)
        self.record = RecordPage(ctx)
        self.tft_comps = TftCompsPage(ctx)
        self.tft_units = TftUnitsPage(ctx)
        self.tft_items = TftItemsPage(ctx)
        self.bench = BenchPage(ctx)
        self.tft_augments = TftAugmentsPage(ctx)
        self.tft_games = TftGamesPage(ctx)
        self.tft_data = TftDataPage(ctx)
        self.settings_page = SettingsPage(ctx)
        by_index = {HEROES: self.heroes, AUGMENTS: self.augments, BUILDS: self.builds, PLAYERS: self.players,
                    POST_GAME: self.post_game, RECORD: self.record, TFT_COMPS: self.tft_comps, TFT_UNITS: self.tft_units,
                    TFT_ITEMS: self.tft_items, TFT_AUGMENTS: self.tft_augments, TFT_GAMES: self.tft_games,
                    SETTINGS: self.settings_page, BENCH: self.bench, TFT_DATA: self.tft_data}
        pages: list[Page] = [by_index[i] for i in sorted(by_index)]
        self.sidebar = Sidebar(ctx, [p.accessibleName() for p in pages])
        self.game_mode = ""
        self._client_mode: str | None = None  # 客户端里上一次看到的模式
        self.champion_bar = ChampionBar(ctx)

        root = QWidget()
        h = QHBoxLayout(root)
        h.setContentsMargins(0, 0, 0, 0)
        h.setSpacing(0)
        h.addWidget(self.sidebar)
        stage = QWidget()
        stage.setObjectName("stage")
        stage.setAttribute(Qt.WA_StyledBackground, True)
        v = QVBoxLayout(stage)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(0)
        v.addWidget(self.champion_bar)
        self.stack = QStackedWidget()
        v.addWidget(self.stack, 1)
        h.addWidget(stage, 1)
        self.setCentralWidget(root)
        root.setFocusPolicy(Qt.ClickFocus)  # 点空白处取消输入框焦点；打开时焦点也放在这里
        root.setFocus()
        for page in pages:
            area = _scrollable(page)
            area.verticalScrollBar().rangeChanged.connect(lambda *_: self._align_header())
            self.stack.addWidget(area)

        self._connect_pages()
        self._connect_services()
        for key in {b.key for b in self.sidebar.nav_buttons}:
            QShortcut(QKeySequence(key), self).activated.connect(lambda k=key: self._open_by_key(k))
        self.set_game_mode(self.s.mode)
        self.apply_profile()
        self.apply_look()
        if controller.dataset:
            self._on_dataset(controller.dataset)

    def _connect_pages(self) -> None:
        self.sidebar.pageClicked.connect(self._on_nav)
        self.sidebar.gameModeClicked.connect(self._pick_game_mode)
        self.sidebar.modeClicked.connect(
            lambda: self.settings_page.set_appearance("light" if self.theme.mode == "dark" else "dark"))
        self.heroes.picked.connect(self._open_champion)
        self.tft_comps.unitPicked.connect(lambda unit: self._open_unit(unit, TFT_COMPS))
        self.tft_items.unitPicked.connect(lambda unit: self._open_unit(unit, TFT_ITEMS))
        self.tft_units.compPicked.connect(self._open_comp)
        self.tft_units.compsSearched.connect(self._search_comps)
        self.tft_units.backTo.connect(self.show_page)
        self.tft_data.gamePicked.connect(self._open_game)
        self.tft_games.backToTable.connect(lambda: self.show_page(TFT_DATA))
        self.champion_bar.picked.connect(self.select_champion)
        self.settings_page.lookChanged.connect(self.apply_look)
        self.settings_page.profileChanged.connect(self.apply_profile)
        self.settings_page.hudChanged.connect(lambda: self.hud is not None and self.hud.refresh())
        self.settings_page.overlayToggled.connect(self._on_overlay_toggled)

    def _connect_services(self) -> None:
        c = self.c
        c.statusChanged.connect(self._on_status)
        c.datasetChanged.connect(self._on_dataset)
        c.clientChanged.connect(self._on_client)
        c.champSelectChanged.connect(self._on_champ_select)
        c.selectionChanged.connect(self._on_selection)
        c.selectionWaiting.connect(self._on_waiting)
        c.historyChanged.connect(self.augments.show_history)
        c.buildChanged.connect(self.builds.show_advice)
        c.record.changed.connect(self.record.refresh)
        c.players.changed.connect(self.players.refresh)
        c.bench.changed.connect(self.bench.refresh)
        c.bench.changed.connect(self.heroes.refresh_bench)
        c.post_game.changed.connect(self.post_game.refresh)
        c.data.bandGapsChanged.connect(self._on_band_gaps)
        for page in (self.tft_comps, self.tft_units, self.tft_items, self.tft_augments, self.tft_games, self.tft_data):
            c.tft.changed.connect(page.refresh)
        c.tft.changed.connect(self.sidebar.show_ranks)
        for page in (self.tft_games, self.tft_data):
            c.journal.changed.connect(page.refresh)
        c.scan.ocrErrorChanged.connect(self.settings_page.show_ocr_error)
        c.updates.changed.connect(self.sidebar.show_update)
        c.updates.changed.connect(self.settings_page.show_update)

    # ================================================================== 模式
    def set_game_mode(self, mode: str) -> None:
        mode = mode if mode in MODE_PAGES else ARAM
        if mode == self.game_mode:
            return
        self.game_mode = mode
        self.sidebar.set_game_mode(mode)
        self.show_page(MODE_PAGES[mode][0])
        if mode == TFT:
            self.c.tft.start()

    def _pick_game_mode(self, mode: str) -> None:
        self.s.mode = mode  # 自己点的才记住，下次打开还是这个；跟着客户端切过去的不记
        self.s.save()
        self.set_game_mode(mode)

    def _follow_client(self, mode: str | None) -> None:
        """客户端进了另一个模式的房间就跟过去。只在变化的那一下切，之后自己点回来不会又被切走。"""
        if mode != self._client_mode:
            self._client_mode = mode
            if self.s.follow_client and mode in MODE_PAGES:
                self.set_game_mode(mode)

    # ================================================================== 翻页和外观
    def _on_nav(self, index: int) -> None:
        if index == TFT_UNITS == self.stack.currentIndex():  # 正在看一个弈子时再点一次「弈子」，回到全部弈子
            self.tft_units.show_wall()
        if index == TFT_GAMES:  # 从「数据」页点进来时只看那一局，自己点「对局」就是要看全部
            self.tft_games.show_all()
        self.show_page(index)

    def _open_by_key(self, key: str) -> None:
        """按侧栏里写着的键打开那一页。在输入框里打字时不会触发：Qt 先把键给输入框。"""
        for b in self.sidebar.nav_buttons:
            if b.key == key and not b.isHidden():
                b.click()

    def show_page(self, index: int) -> None:
        self.stack.setCurrentIndex(index)
        self.champion_bar.setVisible(index in (AUGMENTS, BUILDS))
        self.champion_bar.btn_scan.setVisible(index == AUGMENTS)
        self._align_header()
        self.sidebar.set_page(index)

    def _align_header(self) -> None:
        area = self.stack.currentWidget()
        bar = area.verticalScrollBar() if area is not None else None
        extra = bar.sizeHint().width() if bar is not None and bar.maximum() > 0 else 0
        # 页面没有占满时不受滚动条影响
        self.champion_bar.align_right(max(0, extra - max(0, self.stack.width() - PAGE_MAX_WIDTH)))

    def apply_look(self) -> None:
        """强调色或深浅模式变了：换调色板、样式表、标题栏，再让所有自绘控件重画。"""
        t = self.theme
        fade = LookFade(self) if self.isVisible() and motion.allowed() else None
        t.set_look(self.s.accent, self.s.appearance)
        app = QApplication.instance()
        if app is not None:
            t.apply(app)
            app.setWindowIcon(app_icon())
        style_titlebar(self, t)
        for w in self.findChildren(QWidget):
            if hasattr(w, "recolor"):  # 颜色写在控件自己的样式里，要重新写一遍
                w.recolor()
            w.update()
        for ingame in (self.overlay, self.hud):
            if ingame is not None:
                ingame.set_accent(self.s.accent)
        if fade is not None:
            fade.start()

    def apply_profile(self) -> None:
        nickname = self.s.nickname.strip() or "召唤师"
        avatar = resolve_avatar(self.s.avatar_path)
        self.setWindowTitle(f"{nickname} 的 Grandmaster")
        self.sidebar.show_profile(nickname, avatar)
        if self.overlay is not None:
            self.overlay.set_profile(nickname, avatar)

    # ================================================================== 英雄
    def select_champion(self, champion_id: int) -> None:
        self.c.set_champion(champion_id)
        self._champion_changed()

    def _open_champion(self, champion_id: int) -> None:
        self.select_champion(champion_id)
        self.show_page(AUGMENTS)

    def _champion_changed(self) -> None:
        cid, ds = self.c.champion_id, self.c.dataset
        self.champion_bar.show_champion(ds.champions.get(cid) if ds and cid is not None else None)
        self.heroes.wall.set_selected(cid)
        self.augments.refresh_ranking()

    # ================================================================== 云顶：几页之间互相跳转
    def _open_unit(self, unit_id: str, origin: int) -> None:
        self.tft_units.open_unit(unit_id, origin)
        self.show_page(TFT_UNITS)

    def _open_comp(self, key: str) -> None:
        self.show_page(TFT_COMPS)
        self.tft_comps.open_comp(key)

    def _search_comps(self, name: str) -> None:
        self.show_page(TFT_COMPS)
        self.tft_comps.search_unit(name)

    def _open_game(self, game_id: str) -> None:
        self.tft_games.show_only(game_id)
        self.show_page(TFT_GAMES)

    # ================================================================== 服务的变化
    def _on_status(self, key: str, message: str) -> None:
        if key == "scan":
            self.augments.show_scan_status(message)
        else:
            self.sidebar.show_status(key, message)
            self.settings_page.show_status(key, message)

    def _on_dataset(self, ds: Dataset) -> None:
        self.champion_bar.set_dataset(ds, self.c.champion_id)
        self.heroes.set_dataset(ds)
        self._champion_changed()
        self.augments.refresh_owned()
        self.record.refresh()
        self.players.refresh()
        self.post_game.refresh()

    def _on_client(self, snap: ClientSnapshot) -> None:
        self._follow_client(snap.mode)
        self.record.show_client()
        self.players.show_client(snap)
        self.tft_games.show_client()
        combo, cid = self.champion_bar.combo, self.c.champion_id
        if cid is not None and combo.currentData() != cid and combo.findData(cid) >= 0:
            self._champion_changed()

    def _on_champ_select(self, advice: ChampSelectAdvice | None) -> None:
        self.heroes.show_advice(advice)
        if advice is not None and advice.current and self.c.champion_id != advice.current.champion_id:
            self.select_champion(advice.current.champion_id)

    def _on_selection(self, view: SelectionView | None) -> None:
        if view is None:
            self.augments.end_waiting()
            if self.overlay is not None:
                self.overlay.clear()
            return
        gaps = [self.c.data.band_gap(card.score.champion_id, card.score.augment.id) for card in view.advice.cards]
        self.augments.show_selection(view, gaps)
        if self.overlay is not None and self.s.overlay_enabled and view.window is not None:
            self.overlay.show_advice(view.window, view.advice, view.cards, gaps, view.missing)

    def _on_waiting(self, valid: tuple[int, ...]) -> None:
        self.augments.show_waiting(valid)
        if self.overlay is not None:
            self.overlay.show_waiting(valid)

    def _on_band_gaps(self) -> None:
        """分段对比在后台算好后补上（启动时数据先出来，这一列稍后出现）。"""
        self.augments.refresh_ranking()
        if self.c.selection is not None:
            self._on_selection(self.c.selection)

    def _on_overlay_toggled(self, on: bool) -> None:
        if not on and self.overlay is not None:
            self.overlay.clear()

    # ================================================================== 窗口事件
    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        self._align_header()

    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        QTimer.singleShot(0, lambda: style_titlebar(self, self.theme))  # 窗口句柄创建后才能改标题栏颜色

    def closeEvent(self, event) -> None:  # noqa: N802
        if self.overlay is not None:
            self.overlay.close()
        super().closeEvent(event)
