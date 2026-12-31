"""主窗口：左边侧栏，右边页面，分大乱斗和云顶两个模式。这里只管拼装、翻页、几页之间的跳转，和外观。

加一页：写一个 :class:`~grandmaster.ui.pages.base.Page` 的子类，要显示的数据由它自己接上服务的信号，再在下面造出来、
放进 ``pages``，侧栏和快捷键会自己带上。
"""

from __future__ import annotations

from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QKeySequence, QShortcut
from PySide6.QtWidgets import QApplication, QHBoxLayout, QMainWindow, QScrollArea, QStackedWidget, QVBoxLayout, QWidget

from grandmaster.config import ARAM, TFT, app_data_dir
from grandmaster.data.bundled import bundled_icons_dir
from grandmaster.services.controller import Controller
from grandmaster.ui.context import UiContext
from grandmaster.ui.icons import IconCache
from grandmaster.ui.ingame.layer import InGameLayer
from grandmaster.ui.own_windows import own_windows
from grandmaster.ui.pages.aram.augments import AugmentsPage
from grandmaster.ui.pages.aram.bench import BenchPage
from grandmaster.ui.pages.aram.builds import BuildsPage
from grandmaster.ui.pages.aram.champion_bar import ChampionBar
from grandmaster.ui.pages.aram.heroes import HeroesPage
from grandmaster.ui.pages.aram.players import PlayersPage
from grandmaster.ui.pages.aram.post_game import PostGamePage
from grandmaster.ui.pages.aram.record import RecordPage
from grandmaster.ui.pages.aram.settings import AramSettings
from grandmaster.ui.pages.base import PAGE_MAX_WIDTH, Page
from grandmaster.ui.pages.settings.page import SettingsPage
from grandmaster.ui.pages.tft.augments import TftAugmentsPage
from grandmaster.ui.pages.tft.comps import TftCompsPage
from grandmaster.ui.pages.tft.data import TftDataPage
from grandmaster.ui.pages.tft.games import TftGamesPage
from grandmaster.ui.pages.tft.items import TftItemsPage
from grandmaster.ui.pages.tft.odds import TftRollPage
from grandmaster.ui.pages.tft.settings import TftSettings
from grandmaster.ui.pages.tft.sim import TftSimPage
from grandmaster.ui.pages.tft.units import TftUnitsPage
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
    def __init__(self, controller: Controller, theme: Theme | None = None) -> None:
        super().__init__()
        self.c = controller
        self.s = controller.settings
        self.theme = theme or Theme.create(self.s.accent, self.s.appearance)
        self.icons = IconCache(app_data_dir() / "icons", self, bundled_dir=bundled_icons_dir())
        self.ingame: InGameLayer | None = None  # 叠在客户端和游戏上的那一层，见 attach
        ctx = UiContext(controller, self.theme, self.icons)
        self.resize(1180, 800)
        self.setMinimumSize(1080, 640)

        self.heroes = HeroesPage(ctx)
        self.augments = AugmentsPage(ctx)
        self.builds = BuildsPage(ctx)
        self.players = PlayersPage(ctx)
        self.post_game = PostGamePage(ctx)
        self.record = RecordPage(ctx)
        self.bench = BenchPage(ctx)
        self.tft_comps = TftCompsPage(ctx)
        self.tft_units = TftUnitsPage(ctx)
        self.tft_items = TftItemsPage(ctx)
        self.tft_augments = TftAugmentsPage(ctx)
        self.tft_games = TftGamesPage(ctx)
        self.tft_data = TftDataPage(ctx)
        self.tft_sim = TftSimPage(ctx)
        self.tft_odds = TftRollPage(ctx)
        self.aram_settings, self.tft_settings = AramSettings(ctx), TftSettings(ctx)
        self.settings_page = SettingsPage(ctx, {ARAM: self.aram_settings, TFT: self.tft_settings})
        self.pages: dict[str, tuple[Page, ...]] = {  # 按侧栏里的先后；第一个是切过来时打开的
            ARAM: (self.heroes, self.augments, self.builds, self.players, self.post_game, self.record, self.bench),
            TFT: (self.tft_comps, self.tft_units, self.tft_items, self.tft_augments, self.tft_sim, self.tft_odds, self.tft_games, self.tft_data),
        }
        self.sidebar = Sidebar(ctx, self.pages, self.settings_page)
        self.champion_bar = ChampionBar(ctx)
        self.stack = QStackedWidget()
        self._lay_out()

        self.game_mode = ""
        self._client_mode: str | None = None  # 客户端里上一次看到的模式
        self._connect()
        self.set_game_mode(self.s.mode)
        self.apply_profile()
        self.apply_look()

    def _lay_out(self) -> None:
        root, stage = QWidget(), QWidget()
        h = QHBoxLayout(root)
        h.setContentsMargins(0, 0, 0, 0)
        h.setSpacing(0)
        h.addWidget(self.sidebar)
        h.addWidget(stage, 1)
        stage.setObjectName("stage")
        stage.setAttribute(Qt.WA_StyledBackground, True)
        v = QVBoxLayout(stage)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(0)
        v.addWidget(self.champion_bar)
        v.addWidget(self.stack, 1)
        for page in self.all_pages():
            area = _scrollable(page)
            area.verticalScrollBar().rangeChanged.connect(lambda *_: self._align_header())
            self.stack.addWidget(area)
        self.setCentralWidget(root)
        root.setFocusPolicy(Qt.ClickFocus)  # 点空白处取消输入框焦点；打开时焦点也放在这里
        root.setFocus()

    def _connect(self) -> None:
        self.c.clientChanged.connect(lambda snap: self._follow_client(snap.mode))
        self.sidebar.pageClicked.connect(self._on_nav)
        self.sidebar.gameModeClicked.connect(self._pick_game_mode)
        self.sidebar.modeClicked.connect(
            lambda: self.settings_page.look.set_appearance("light" if self.theme.mode == "dark" else "dark"))
        for key in {b.key for b in self.sidebar.buttons.values()}:
            QShortcut(QKeySequence(key), self).activated.connect(lambda k=key: self._open_by_key(k))
        self.settings_page.look.changed.connect(self.apply_look)
        self.settings_page.profile.changed.connect(self.apply_profile)
        self.c.feedback.own_windows = own_windows  # 出错时，自己开着的窗口由界面来画
        # 几页之间的跳转
        self.heroes.picked.connect(self._open_champion)
        self.tft_comps.unitPicked.connect(lambda unit: self._open_unit(unit, self.tft_comps))
        self.tft_items.unitPicked.connect(lambda unit: self._open_unit(unit, self.tft_items))
        self.tft_units.compPicked.connect(self._open_comp)
        self.tft_units.compsSearched.connect(self._search_comps)
        self.tft_units.backTo.connect(self.show_page)
        self.tft_data.gamePicked.connect(self._open_game)
        self.tft_games.backToTable.connect(lambda: self.show_page(self.tft_data))

    def attach(self, ingame: InGameLayer) -> None:
        """接上叠在客户端和游戏上的那一层：外观、昵称和开关跟着设置走，关窗口时一起关。"""
        self.ingame = ingame
        self.aram_settings.hudChanged.connect(ingame.aram.apply)
        self.aram_settings.petChanged.connect(ingame.pet.apply)
        self.tft_settings.hudChanged.connect(ingame.tft.apply)
        self.tft_settings.petChanged.connect(ingame.pet.apply)
        self.tft_settings.petTried.connect(ingame.pet.demo)
        ingame.showWindowRequested.connect(self.bring_to_front)
        self.apply_profile()

    def bring_to_front(self, target: str = "") -> None:
        """从路飞菜单唤起主窗口，必要时切到对应模式或对局预测页。"""
        if target == "tft_sim":
            self.set_game_mode(TFT)
            self.show_page(self.tft_sim)
        elif target in self.pages:
            self.set_game_mode(target)
        self.showNormal()
        self.raise_()
        self.activateWindow()

    # ================================================================== 模式
    def set_game_mode(self, mode: str) -> None:
        mode = mode if mode in self.pages else ARAM
        if mode == self.game_mode:
            return
        self.game_mode = mode
        self.sidebar.set_game_mode(mode)
        self.show_page(self.pages[mode][0])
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
            if self.s.follow_client and mode in self.pages:
                self.set_game_mode(mode)

    # ================================================================== 翻页
    def all_pages(self) -> list[Page]:
        return [*(page for pages in self.pages.values() for page in pages), self.settings_page]

    @property
    def page(self) -> Page:
        """正在看的那一页。"""
        return self.stack.currentWidget().widget()

    def show_page(self, page: Page) -> None:
        self.stack.setCurrentWidget(page.scroll_area())
        self.champion_bar.setVisible(page in (self.augments, self.builds))
        self.champion_bar.btn_scan.setVisible(page is self.augments)
        self._align_header()
        self.sidebar.set_page(page)

    def _on_nav(self, page: Page) -> None:
        if page is self.tft_units and page is self.page:  # 正在看一个弈子时再点一次「弈子」，回到全部弈子
            self.tft_units.show_wall()
        if page is self.tft_games:  # 从「数据」页点进来时只看那一局，自己点「对局」就是要看全部
            self.tft_games.show_all()
        self.show_page(page)

    def _open_by_key(self, key: str) -> None:
        """按侧栏里写着的键打开那一页。在输入框里打字时不会触发：Qt 先把键给输入框。"""
        for b in self.sidebar.buttons.values():
            if b.key == key and not b.isHidden():
                b.click()

    def _align_header(self) -> None:
        area = self.stack.currentWidget()
        bar = area.verticalScrollBar() if area is not None else None
        extra = bar.sizeHint().width() if bar is not None and bar.maximum() > 0 else 0
        # 页面没有占满时不受滚动条影响
        self.champion_bar.align_right(max(0, extra - max(0, self.stack.width() - PAGE_MAX_WIDTH)))

    # ================================================================== 几页之间的跳转
    def _open_champion(self, champion_id: int) -> None:
        self.c.coach.set_champion(champion_id)
        self.show_page(self.augments)

    def _open_unit(self, unit_id: str, origin: Page) -> None:
        self.tft_units.open_unit(unit_id, origin)
        self.show_page(self.tft_units)

    def _open_comp(self, key: str) -> None:
        self.show_page(self.tft_comps)
        self.tft_comps.open_comp(key)

    def _search_comps(self, name: str) -> None:
        self.show_page(self.tft_comps)
        self.tft_comps.search_unit(name)

    def _open_game(self, game_id: str) -> None:
        self.tft_games.show_only(game_id)
        self.show_page(self.tft_games)

    # ================================================================== 外观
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
        if self.ingame is not None:
            self.ingame.set_accent(self.s.accent)
        if fade is not None:
            fade.start()

    def apply_profile(self) -> None:
        nickname = self.s.nickname.strip() or "召唤师"
        avatar = resolve_avatar(self.s.avatar_path)
        self.setWindowTitle(f"{nickname} 的 Grandmaster")
        self.sidebar.show_profile(nickname, avatar)
        if self.ingame is not None:
            self.ingame.set_profile(nickname, avatar)

    # ================================================================== 窗口事件
    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self._align_header()

    def showEvent(self, event) -> None:
        super().showEvent(event)
        QTimer.singleShot(0, lambda: style_titlebar(self, self.theme))  # 窗口句柄创建后才能改标题栏颜色

    def closeEvent(self, event) -> None:
        if self.ingame is not None:
            self.ingame.close()
        super().closeEvent(event)
