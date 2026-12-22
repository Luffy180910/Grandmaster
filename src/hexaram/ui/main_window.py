"""主窗口：左侧个人侧栏 + 右侧四个页面（英雄 / 海克斯 / 出装 / 设置）。"""

from __future__ import annotations

import os
import subprocess
import sys

from PySide6.QtCore import QPointF, QSize, Qt, QTimer, QUrl
from PySide6.QtGui import QColor, QDesktopServices, QFont, QPainter, QPen
from PySide6.QtWidgets import (
    QAbstractButton,
    QApplication,
    QComboBox,
    QCompleter,
    QDoubleSpinBox,
    QFileDialog,
    QFormLayout,
    QHBoxLayout,
    QLineEdit,
    QMainWindow,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from hexaram.version import app_version
from hexaram.config import BANDS, app_data_dir
from hexaram.data import Dataset
from hexaram.data.bundled import bundled_icons_dir
from hexaram.engine import ChampSelectAdvice
from hexaram.engine.items import BuildAdvice
from hexaram.ui.controller import ClientSnapshot, Controller, SelectionView
from hexaram.ui.icons import IconCache
from hexaram.ui.overlay import AugmentOverlay
from hexaram.ui.theme import ACCENTS, MODES, Theme, app_icon, hex_path, resolve_avatar, style_titlebar
from hexaram.ui.widgets import (
    AugmentCardView,
    BuildStrip,
    ChampionBars,
    ChampionHeader,
    Chip,
    EmptyHint,
    HexAvatar,
    HexWall,
    ItemRow,
    ModeButton,
    NavButton,
    RankList,
    RouteRow,
    Segmented,
    StatusRow,
    Toggle,
    Verdict,
    WallChampion,
    games_text,
    label,
    reroll_text,
    rule,
)
from hexaram.vision.matcher import AugmentMatcher, Box, DetectedCard

OCR_BACKENDS = {"auto": "自动选择", "windows": "Windows OCR", "rapidocr": "RapidOCR", "none": "关闭"}
RARITIES = [("prismatic", "棱彩"), ("gold", "黄金"), ("silver", "白银")]


class SwatchButton(QAbstractButton):
    def __init__(self, theme: Theme, color: str, name: str) -> None:
        super().__init__()
        self.theme = theme
        self.color = color
        self.setCheckable(True)
        self.setToolTip(name)
        self.setCursor(Qt.PointingHandCursor)
        self.setFixedSize(30, 30)

    def sizeHint(self) -> QSize:  # noqa: N802
        return QSize(30, 30)

    def paintEvent(self, event) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        c = QPointF(15, 15)
        p.fillPath(hex_path(c, 10), QColor(self.theme.accent_for(self.color)))
        if self.isChecked() or self.hasFocus():
            p.setPen(QPen(self.theme.color("chalk"), 1.6))
            p.drawPath(hex_path(c, 14))
        p.end()


class MainWindow(QMainWindow):
    def __init__(self, controller: Controller, overlay: AugmentOverlay | None = None, theme: Theme | None = None) -> None:
        super().__init__()
        self.c = controller
        self.s = controller.settings
        self.overlay = overlay
        self.theme = theme or Theme.create(self.s.accent, self.s.appearance)
        self.icons = IconCache(app_data_dir() / "icons", self, bundled_dir=bundled_icons_dir())
        self.route_count = 0
        self.hud = None  # HudManager，由 app.py 创建后挂上
        self.resize(1180, 800)
        self.setMinimumSize(1080, 640)

        root = QWidget()
        h = QHBoxLayout(root)
        h.setContentsMargins(0, 0, 0, 0)
        h.setSpacing(0)
        h.addWidget(self._build_sidebar())
        stage = QWidget()
        stage.setObjectName("stage")
        stage.setAttribute(Qt.WA_StyledBackground, True)
        v = QVBoxLayout(stage)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(0)
        self.header_bar = self._build_champion_header()
        v.addWidget(self.header_bar)
        self.stack = QStackedWidget()
        v.addWidget(self.stack, 1)
        h.addWidget(stage, 1)
        self.setCentralWidget(root)
        root.setFocusPolicy(Qt.ClickFocus)  # 点空白处取消输入框焦点；打开时焦点也放在这里
        root.setFocus()

        self.pages = [
            ("英雄", self._build_champ_page()),
            ("海克斯", self._build_augment_page()),
            ("出装", self._build_build_page()),
            ("设置", self._build_settings_page()),
        ]
        for i, (name, page) in enumerate(self.pages):
            area = self._scroll(page)
            area.verticalScrollBar().rangeChanged.connect(lambda *_: self._align_header())
            self.stack.addWidget(area)
            btn = NavButton(self.theme, name)
            btn.clicked.connect(lambda _=False, k=i: self.show_page(k))
            self.nav_layout.addWidget(btn)
            self.nav_buttons.append(btn)
        self.show_page(0)

        c = controller
        c.statusChanged.connect(self._on_status)
        c.datasetChanged.connect(self._on_dataset)
        c.clientChanged.connect(self._on_client)
        c.champSelectChanged.connect(self._on_champ_select)
        c.selectionChanged.connect(self._on_selection)
        c.buildChanged.connect(self._on_build)
        c.historyChanged.connect(self._on_history)
        c.ocrDetailChanged.connect(self._on_ocr_detail)
        c.updateChanged.connect(self._on_update)
        c.bandGapsChanged.connect(self._on_band_gaps)

        self.apply_profile()
        self.apply_theme()
        if c.dataset:
            self._on_dataset(c.dataset)

    # ================================================================== 框架
    def _scroll(self, page: QWidget) -> QScrollArea:
        page.setObjectName("page")
        area = QScrollArea()
        area.setWidgetResizable(True)
        area.setWidget(page)
        area.setFrameShape(QScrollArea.NoFrame)
        area.setAlignment(Qt.AlignLeft | Qt.AlignTop)
        return area

    PAGE_MAX_WIDTH = 1080
    PAGE_LEFT = 40

    def _page(self, title: str, top: int = 30) -> tuple[QWidget, QVBoxLayout]:
        """页面骨架。左边导航已经写了是哪一页，所以不再重复页标题。"""
        w = QWidget()
        w.setAccessibleName(title)
        w.setMaximumWidth(self.PAGE_MAX_WIDTH)
        lay = QVBoxLayout(w)
        lay.setContentsMargins(self.PAGE_LEFT, top, self.PAGE_LEFT, 32)
        lay.setSpacing(14)
        return w, lay

    def _build_champion_header(self) -> QWidget:
        """海克斯页和出装页共用的顶部：现在看的是哪个英雄，右边可以换。滚动时它不动。"""
        bar = QWidget()
        bar.setMaximumWidth(self.PAGE_MAX_WIDTH)
        lay = QHBoxLayout(bar)
        lay.setContentsMargins(self.PAGE_LEFT - 4, 22, self.PAGE_LEFT, 14)
        self.champ_header = ChampionHeader(self.theme, self.icons)
        lay.addWidget(self.champ_header)
        self.champ_combo = QComboBox()
        self.champ_combo.setEditable(True)
        self.champ_combo.setInsertPolicy(QComboBox.NoInsert)
        self.champ_combo.completer().setFilterMode(Qt.MatchContains)
        self.champ_combo.completer().setCompletionMode(QCompleter.PopupCompletion)
        self.champ_combo.lineEdit().setPlaceholderText("搜索英雄")
        self.champ_combo.setMinimumWidth(130)  # 窗口窄时先缩它，不挤按钮
        self.champ_combo.setMaximumWidth(210)
        self.champ_combo.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        self.champ_combo.setMinimumContentsLength(16)
        self.champ_combo.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Fixed)
        self.champ_combo.currentIndexChanged.connect(lambda _i: self.champ_combo.lineEdit().setCursorPosition(0))
        self.champ_combo.activated.connect(self._on_champ_combo)
        self.btn_scan = QPushButton(f"识别屏幕（{self.s.hotkey.upper()}）")
        self.btn_scan.setProperty("kind", "primary")
        self.btn_scan.setCursor(Qt.PointingHandCursor)
        self.btn_scan.clicked.connect(lambda: self.c.scan_now(manual=True))
        self.champ_header.actions.addWidget(self.champ_combo)
        self.champ_header.actions.addWidget(self.btn_scan)
        return bar

    def _align_header(self) -> None:
        """滚动条出现时页面会变窄，页头右边跟着让出同样的宽度，保持对齐。"""
        area = self.stack.currentWidget()
        bar = area.verticalScrollBar() if area is not None else None
        extra = bar.sizeHint().width() if bar is not None and bar.maximum() > 0 else 0
        extra = max(0, extra - max(0, self.stack.width() - self.PAGE_MAX_WIDTH))  # 页面没有占满时不受滚动条影响
        m = self.header_bar.layout().contentsMargins()
        self.header_bar.layout().setContentsMargins(m.left(), m.top(), self.PAGE_LEFT + extra, m.bottom())

    def show_page(self, index: int) -> None:
        self.stack.setCurrentIndex(index)
        self.header_bar.setVisible(index in (1, 2))
        self.btn_scan.setVisible(index == 1)
        self._align_header()
        for i, b in enumerate(self.nav_buttons):
            b.setChecked(i == index)

    def apply_theme(self) -> None:
        """强调色或深浅模式变了：换调色板、样式表、标题栏，再让所有自绘控件重画。"""
        t = self.theme
        t.set_look(self.s.accent, self.s.appearance)
        app = QApplication.instance()
        if app is not None:
            t.apply(app)
        self.setWindowIcon(app_icon(t))
        style_titlebar(self, t)
        for v in [*self.card_views, *self.findChildren(Verdict)]:
            v.recolor()
        self._color_enemy_label()
        for w in self.findChildren(QWidget):
            w.update()
        if self.overlay is not None:
            self.overlay.set_accent(self.s.accent)
        if self.hud is not None:
            self.hud.set_accent(self.s.accent)

    def _set_appearance(self, mode: str) -> None:
        self._set("appearance", mode)
        self.mode_seg.set_current(mode)
        self.apply_theme()

    def apply_profile(self) -> None:
        nick = self.s.nickname.strip() or "召唤师"
        self.setWindowTitle(f"{nick} 的海斗助手")
        avatar = resolve_avatar(self.s.avatar_path)
        self.avatar.set_profile(nick, avatar)
        if self.overlay is not None:
            self.overlay.set_profile(nick, avatar)
        self.nick_label.setText(nick)
        self.motto_label.setText(self.s.motto)
        self.motto_label.setVisible(bool(self.s.motto.strip()))
        url = self.s.homepage.strip()
        self.home_btn.setText(url.replace("https://", "").replace("http://", "").rstrip("/"))
        self.home_btn.setVisible(bool(url))

    # ================================================================== 侧栏
    def _build_sidebar(self) -> QWidget:
        t = self.theme
        side = QWidget()
        side.setObjectName("rail")
        side.setAttribute(Qt.WA_StyledBackground, True)
        side.setFixedWidth(208)
        lay = QVBoxLayout(side)
        lay.setContentsMargins(0, 26, 0, 16)
        lay.setSpacing(0)

        profile = QHBoxLayout()
        profile.setContentsMargins(14, 0, 12, 0)
        profile.setSpacing(10)
        self.avatar = HexAvatar(t, 50)
        self.nick_label = label()
        self.nick_label.setFont(t.font("kai", 19))
        self.motto_label = label("", "muted", wrap=True)
        self.motto_label.setFont(t.font("kai", 12))
        names = QVBoxLayout()
        names.setSpacing(1)
        names.addStretch(1)
        names.addWidget(self.nick_label)
        names.addWidget(self.motto_label)
        names.addStretch(1)
        profile.addWidget(self.avatar, 0, Qt.AlignTop)
        profile.addLayout(names, 1)
        lay.addLayout(profile)
        lay.addSpacing(26)

        self.nav_buttons: list[NavButton] = []
        self.nav_layout = QVBoxLayout()
        self.nav_layout.setSpacing(2)
        lay.addLayout(self.nav_layout)
        lay.addStretch(1)

        self.st_data = StatusRow(t, "数据")
        self.st_lcu = StatusRow(t, "客户端")
        self.st_ocr = StatusRow(t, "截屏识别")
        for row in (self.st_data, self.st_lcu, self.st_ocr):
            lay.addWidget(row)
        lay.addSpacing(12)
        self.home_btn = QPushButton()
        self.home_btn.setProperty("kind", "link")
        self.home_btn.setCursor(Qt.PointingHandCursor)
        self.home_btn.clicked.connect(lambda: QDesktopServices.openUrl(QUrl(self.s.homepage)))
        home = QHBoxLayout()
        home.setContentsMargins(24, 0, 12, 0)
        home.addWidget(self.home_btn)
        home.addStretch(1)
        lay.addLayout(home)
        foot = QHBoxLayout()
        foot.setContentsMargins(24, 0, 12, 0)
        self.version_btn = QPushButton(f"v{app_version()}")  # 旁边写更新状态，点一下就检查
        self.version_btn.setProperty("kind", "version")
        self.version_btn.setCursor(Qt.PointingHandCursor)
        self.version_btn.setToolTip("点一下检查新版本")
        self.version_btn.clicked.connect(lambda: self.c.check_app_update(auto=True))
        self.btn_mode = ModeButton(t)
        self.btn_mode.clicked.connect(
            lambda: self._set_appearance("light" if self.theme.mode == "dark" else "dark"))
        foot.addWidget(self.version_btn)
        foot.addStretch(1)
        foot.addWidget(self.btn_mode)
        lay.addLayout(foot)
        self.btn_update_side = QPushButton()
        self.btn_update_side.setProperty("kind", "primary")
        self.btn_update_side.setCursor(Qt.PointingHandCursor)
        self.btn_update_side.clicked.connect(self.c.apply_app_update)
        self.btn_update_side.hide()
        wrap = QHBoxLayout()
        wrap.setContentsMargins(14, 8, 12, 0)
        wrap.addWidget(self.btn_update_side)
        lay.addLayout(wrap)
        return side

    # ================================================================== 英雄
    def _build_champ_page(self) -> QWidget:
        w, lay = self._page("英雄")
        w.setMaximumWidth(1480)  # 蜂窝墙在大窗口里可以铺得更宽
        head = QHBoxLayout()
        head.setSpacing(24)
        self.cs_verdict = Verdict(self.theme, "正在读取数据")
        self.wall_search = QLineEdit()
        self.wall_search.setPlaceholderText("搜索英雄，按回车打开")
        self.wall_search.setClearButtonEnabled(True)
        self.wall_search.setFixedWidth(220)
        head.addWidget(self.cs_verdict, 1)
        head.addWidget(self.wall_search, 0, Qt.AlignTop)
        lay.addLayout(head)
        lay.addSpacing(8)

        self.cs_box = QWidget()  # 选人阶段才出现：当前英雄、替补席、队友
        box = QVBoxLayout(self.cs_box)
        box.setContentsMargins(0, 0, 0, 10)
        box.setSpacing(12)
        self.cs_bars = ChampionBars(self.theme, self.icons)
        self.cs_reroll = label("", "muted", wrap=True)
        self.cs_reroll.setTextFormat(Qt.RichText)
        box.addWidget(self.cs_bars)
        box.addWidget(self.cs_reroll)
        box.addWidget(rule())
        self.cs_box.hide()
        lay.addWidget(self.cs_box)

        self.wall = HexWall(self.theme, self.icons)
        self.wall.clicked.connect(self._open_champion)
        self.wall_search.textChanged.connect(self.wall.set_query)
        self.wall_search.returnPressed.connect(self._open_first_match)
        lay.addWidget(self.wall)
        lay.addSpacing(6)
        lay.addWidget(label("胜率已经按局数修正过，冷门英雄不会因为样本少而排得很高。", "faint", wrap=True))
        lay.addStretch(1)
        return w

    def _open_champion(self, champion_id: int) -> None:
        self._select_champion(champion_id)
        self.show_page(1)

    def _open_first_match(self) -> None:
        champ = self.wall.first_match()
        if champ is not None:
            self._open_champion(champ.id)

    def _show_wall_title(self) -> None:
        n = len(self.wall.champions)
        if n:
            self.cs_verdict.set_text(f"{n} 个英雄，按胜率排好了",
                                     "点一个头像看他的海克斯和出装。进入选人后，这里先对比你的英雄和替补席。")

    def _on_champ_select(self, advice: ChampSelectAdvice | None) -> None:
        self.cs_box.setVisible(advice is not None)
        if advice is None:
            self._show_wall_title()
            return
        rows = ([advice.current] if advice.current else []) + list(advice.bench) + list(advice.teammates)
        self.cs_bars.set_options(rows)
        sub = ""
        if advice.current:
            cur = advice.current
            sub = f"当前英雄「{cur.name}」胜率 {cur.win_rate:.1%}，{games_text(cur.games)}"
        self.cs_verdict.set_text(advice.summary, sub)
        if advice.reroll_gain_pp is not None:
            self.cs_reroll.setText(reroll_text(advice, bold=True))
        else:
            self.cs_reroll.setText("")
        self.cs_reroll.setVisible(advice.reroll_gain_pp is not None)
        if advice.current and self.c.champion_id != advice.current.champion_id:
            self._select_champion(advice.current.champion_id)

    # ================================================================== 海克斯
    RANK_TOP = 12  # 排行默认只列前几名，其余点「显示全部」

    def _build_augment_page(self) -> QWidget:
        t = self.theme
        w, lay = self._page("海克斯", top=10)

        self.aug_verdict = Verdict(t, "等待三选一")
        lay.addWidget(self.aug_verdict)

        cards = QHBoxLayout()
        cards.setSpacing(14)
        self.card_views = [AugmentCardView(t, self.icons) for _ in range(3)]
        for v in self.card_views:
            v.ownedClicked.connect(self._mark_owned)
            v.hide()
            cards.addWidget(v)
        self.cards_empty = EmptyHint(t, "游戏里出现三选一时，三张卡的比较会显示在这里，也会直接叠加在游戏画面上"
                                        "（游戏要用无边框或窗口模式）。")
        cards.addWidget(self.cards_empty)
        lay.addLayout(cards)

        self.sim_input = QLineEdit()
        self.sim_input.setPlaceholderText("也可以自己比：输入 2 到 3 个海克斯名，用空格分开，按回车")
        self.sim_input.returnPressed.connect(self._simulate)
        lay.addWidget(self.sim_input)
        self.scan_status = label("", "faint")
        self.scan_status.hide()
        lay.addWidget(self.scan_status)
        lay.addSpacing(14)

        lower = QHBoxLayout()
        lower.setSpacing(32)
        left = QVBoxLayout()
        left.setSpacing(6)
        rank_head = QHBoxLayout()
        self.rank_title = label("海克斯排行", "section")
        self.rarity_seg = Segmented(RARITIES, "prismatic")
        self.rarity_seg.changed.connect(self._on_rarity)
        rank_head.addWidget(self.rank_title)
        rank_head.addStretch(1)
        rank_head.addWidget(self.rarity_seg)
        left.addLayout(rank_head)
        self.rank_empty = label("选好英雄后，这里列出适合他的海克斯。", "muted")
        self.rank_list = RankList(t, self.icons)
        self.rank_list.hide()
        self.btn_rank_all = QPushButton()
        self.btn_rank_all.setProperty("kind", "link")
        self.btn_rank_all.setCursor(Qt.PointingHandCursor)
        self.btn_rank_all.clicked.connect(self._toggle_rank_all)
        self.btn_rank_all.hide()
        self._rank_expanded = False
        left.addWidget(self.rank_empty)
        left.addWidget(self.rank_list)
        left.addWidget(self.btn_rank_all, 0, Qt.AlignLeft)
        left.addStretch(1)
        lower.addLayout(left, 1)

        self.game_box = QWidget()  # 本局记录：有内容时才占一栏
        self.game_box.setFixedWidth(210)
        right = QVBoxLayout(self.game_box)
        right.setContentsMargins(0, 4, 0, 0)
        right.setSpacing(8)
        right.addWidget(label("本局已拿", "section"))
        self.owned_box = QVBoxLayout()
        self.owned_box.setSpacing(6)
        self.owned_empty = label("在卡片上点「我选了这张」，出装建议会跟着调整。", "faint", wrap=True)
        self.owned_box.addWidget(self.owned_empty)
        right.addLayout(self.owned_box)
        right.addSpacing(12)
        right.addWidget(label("本局出现过的三选一", "section"))
        self.history_box = QVBoxLayout()
        self.history_box.setSpacing(10)
        right.addLayout(self.history_box)
        right.addStretch(1)
        self.game_box.hide()
        lower.addWidget(self.game_box, 0, Qt.AlignTop)
        lay.addLayout(lower)
        lay.addStretch(1)
        return w

    def _on_champ_combo(self, index: int) -> None:
        cid = self.champ_combo.itemData(index)
        if cid is not None:
            self.c.set_champion(int(cid))
            self._champion_changed()

    def _select_champion(self, champion_id: int) -> None:
        idx = self.champ_combo.findData(champion_id)
        if idx >= 0:
            self.champ_combo.setCurrentIndex(idx)
        self.c.set_champion(champion_id)
        self._champion_changed()

    def _champion_changed(self) -> None:
        cid, ds = self.c.champion_id, self.c.dataset
        self.champ_header.set_champion(ds.champions.get(cid) if ds and cid is not None else None)
        self.wall.set_selected(cid)
        self._refresh_ranking()

    def _on_rarity(self, _key: str) -> None:
        self._rank_expanded = False
        self._refresh_ranking()

    def _toggle_rank_all(self) -> None:
        self._rank_expanded = not self._rank_expanded
        self._refresh_ranking()

    def _refresh_ranking(self) -> None:
        model, cid = self.c.model, self.c.champion_id
        ready = model is not None and cid is not None
        rows = [(s, self.c.band_gap(cid, s.augment.id)) for s in model.ranking(cid, self.rarity_seg.current)] if ready else []
        extra = len(rows) - self.RANK_TOP
        self.rank_list.set_rows(rows if self._rank_expanded or extra <= 2 else rows[:self.RANK_TOP], len(rows))
        self.rank_empty.setVisible(not rows)
        self.rank_empty.setText("这个稀有度暂时没有足够的数据。" if ready else "选好英雄后，这里列出适合他的海克斯。")
        self.btn_rank_all.setVisible(extra > 2)
        self.btn_rank_all.setText(f"只看前 {self.RANK_TOP} 个" if self._rank_expanded else f"显示全部 {len(rows)} 个")

    def _on_selection(self, view: SelectionView | None) -> None:
        if view is None:
            if self.overlay:
                self.overlay.clear()
            return
        a = view.advice
        head, _, rest = a.summary.partition("；")
        self.aug_verdict.set_text(head, (rest.replace("；", "。") + "。") if rest else "")
        self.cards_empty.hide()
        gaps = [self.c.band_gap(card.score.champion_id, card.score.augment.id) for card in a.cards]
        for i, v in enumerate(self.card_views):
            if i < len(a.cards):
                v.set_card(a.cards[i], gaps[i])
                v.show()
            else:
                v.hide()
        if self.overlay and self.s.overlay_enabled and view.window is not None:
            self.overlay.show_advice(view.window, a, [c.box for c in view.cards], gaps)

    def _on_band_gaps(self) -> None:
        """分段对比在后台算好后补上（启动时数据先出来，这一列稍后出现）。"""
        self._refresh_ranking()
        view = self.c.current_selection
        if view is not None and not self.cards_empty.isVisible():
            self._on_selection(view)

    def visible_cards(self) -> list[AugmentCardView]:
        return [v for v in self.card_views if not v.isHidden()]

    def _simulate(self) -> None:
        ds = self.c.dataset
        if ds is None:
            return
        if self.c.champion_id is None:
            self.aug_verdict.set_placeholder("先在右上角选好你的英雄")
            return
        matcher = AugmentMatcher(ds.augment_names())
        tokens = [t for t in self.sim_input.text().replace("，", ",").replace(",", " ").split() if t]
        cards: list[DetectedCard] = []
        for i, tok in enumerate(tokens[:3]):
            m = matcher.match_text(tok)
            if m:
                cards.append(DetectedCard(m[0], matcher.name_of(m[0]), m[1], Box(i * 100.0, 0, 80, 20), tok))
        if not cards:
            self.aug_verdict.set_placeholder("没有找到这些海克斯，检查一下名字")
            return
        self.c.handle_cards(cards, None)

    def _mark_owned(self, augment_id: int) -> None:
        self.c.mark_owned(augment_id)
        self._refresh_owned()

    def _unmark_owned(self, augment_id: int) -> None:
        self.c.unmark_owned(augment_id)
        self._refresh_owned()

    def _refresh_owned(self) -> None:
        self._clear(self.owned_box, keep=1)
        ds = self.c.dataset
        self.owned_empty.setVisible(not self.c.owned_augments)
        for aid in self.c.owned_augments:
            aug = ds.augments.get(aid) if ds else None
            chip = Chip(self.theme, self.icons, aid, aug.name if aug else str(aid), aug.rarity if aug else "silver")
            chip.removed.connect(self._unmark_owned)
            self.owned_box.addWidget(chip)
        self.game_box.setVisible(bool(self.c.owned_augments) or self.history_box.count() > 0)

    def _on_history(self, history: list[SelectionView]) -> None:
        self._clear(self.history_box)
        for i, v in enumerate(history, 1):
            cards = v.advice.cards
            best = cards[v.advice.best_index].score
            others = "、".join(c.score.augment.name for k, c in enumerate(cards) if k != v.advice.best_index)
            row = label(f"第 {i} 次推荐 {best.augment.name}（{best.tier}）", wrap=True)
            if others:
                row.setText(row.text() + f"\n另外出现：{others}")
            row.setProperty("role", "muted")
            self.history_box.addWidget(row)
        self._refresh_owned()

    # ================================================================== 出装
    BUILD_EMPTY = "选好英雄后，这里是他的六件装备。"
    _enemy_adjusted = False

    def _build_build_page(self) -> QWidget:
        t = self.theme
        w, lay = self._page("出装", top=10)
        self.build_verdict = Verdict(t, self.BUILD_EMPTY)
        lay.addWidget(self.build_verdict)

        self.full_strip = BuildStrip(t, self.icons, size=64, captions=True)
        lay.addWidget(self.full_strip)
        self.enemy_label = label("", "muted", wrap=True)
        lay.addWidget(self.enemy_label)
        lay.addSpacing(14)

        cols = QHBoxLayout()
        cols.setSpacing(48)
        left, right = QVBoxLayout(), QVBoxLayout()
        for col in (left, right):
            col.setSpacing(0)

        def section(col: QVBoxLayout, title: str, first: bool = False):
            lb = label(title, "section")
            lb.setContentsMargins(0, 0 if first else 22, 0, 6)
            col.addWidget(lb)
            box = QVBoxLayout()
            box.setSpacing(0)
            col.addLayout(box)
            return lb, box

        self.routes_title, self.routes_box = section(left, "前三件的几种出法", first=True)
        self.next_title, self.next_box = section(right, "第四到六件可以补", first=True)
        self.boots_title, self.boots_box = section(left, "鞋")
        self.destiny_title, self.destiny_box = section(left, "拿到「命运之武器」时先做哪件")
        self.hints_label = label("", "muted", wrap=True)
        self.hints_label.setContentsMargins(0, 18, 0, 0)
        left.addWidget(self.hints_label)
        left.addStretch(1)
        right.addStretch(1)
        cols.addLayout(left, 11)
        cols.addLayout(right, 9)
        lay.addLayout(cols)
        lay.addStretch(1)
        self.build_note = label("前三件优先参考前 5% 玩家的顺序。其他装备的胜率是和本英雄常做的装备相比，只列至少 3% 的对局做过的。"
                                "进游戏后会按对面英雄常出的装备判断法术多还是物理多，把对应的防装提前。", "faint", wrap=True)
        lay.addWidget(self.build_note)
        for wdg in (self.full_strip, self.routes_title, self.next_title, self.boots_title,
                    self.destiny_title, self.enemy_label, self.hints_label, self.build_note):
            wdg.hide()
        return w

    def _color_enemy_label(self) -> None:
        name = "brass" if self._enemy_adjusted else "fog"
        self.enemy_label.setStyleSheet(f"color: {self.theme.color(name).name()};")

    @staticmethod
    def _clear(box: QVBoxLayout, keep: int = 0) -> None:
        while box.count() > keep:
            item = box.takeAt(keep)
            w = item.widget()
            if w is not None:
                w.hide()
                w.setParent(None)
                w.deleteLater()

    def _on_build(self, advice: BuildAdvice | None) -> None:
        for box in (self.routes_box, self.destiny_box, self.next_box, self.boots_box):
            self._clear(box)
        self.route_count = 0
        has = advice is not None and bool(advice.routes)
        self.full_strip.setVisible(has)
        self.routes_title.setVisible(has)
        self.build_verdict.setVisible(not has)
        self.build_note.setVisible(has)
        self.next_title.setVisible(advice is not None and bool(advice.next_items))
        self.boots_title.setVisible(advice is not None and bool(advice.boots))
        self.destiny_title.setVisible(advice is not None and bool(advice.destiny))
        if advice is None:
            self.build_verdict.set_placeholder(self.BUILD_EMPTY)
            self.hints_label.hide()
            self.enemy_label.hide()
            return
        if has:
            self.full_strip.set_items(advice.full_build, core=len(advice.routes[advice.route_index].items))
        else:
            self.build_verdict.set_placeholder("这个英雄暂时没有出装数据。")
        self._enemy_adjusted = advice.enemy is not None and any(o.reason for o in advice.next_items + advice.boots)
        if advice.enemy is not None:
            self.enemy_label.setText(advice.enemy.label + ("，已把对应的防装提前" if self._enemy_adjusted else ""))
            self._color_enemy_label()
        self.enemy_label.setVisible(advice.enemy is not None)
        for i, route in enumerate(advice.routes):
            if i:
                self.routes_box.addWidget(rule())
            self.routes_box.addWidget(RouteRow(self.theme, self.icons, route, best=i == advice.route_index))
        self.route_count = len(advice.routes)
        for o in advice.next_items:
            self.next_box.addWidget(ItemRow(self.theme, self.icons, o))
        for o in advice.boots:
            self.boots_box.addWidget(ItemRow(self.theme, self.icons, o))
        for d in advice.destiny:
            wr = "" if d.win_rate is None else f"胜率 {d.win_rate:.1%}，"
            delta = "" if d.delta_pp is None else f"比本英雄平均 {d.delta_pp:+.1f}%，"
            self.destiny_box.addWidget(label(f"{d.name}：{wr}{delta}{games_text(d.games)}", "muted"))
        self.hints_label.setText("\n".join(advice.hints))
        self.hints_label.setVisible(bool(advice.hints))

    # ================================================================== 设置
    def _form(self, lay: QVBoxLayout, title: str, first: bool = False) -> QFormLayout:
        """一组设置：左边是组名，右边是一列等宽的输入项。"""
        if not first:
            lay.addWidget(rule())
        row = QHBoxLayout()
        row.setContentsMargins(0, 14, 0, 18)
        row.setSpacing(24)
        name = label(title, "section")
        name.setFixedWidth(104)
        name.setContentsMargins(0, 6, 0, 0)
        row.addWidget(name, 0, Qt.AlignTop)
        holder = QWidget()
        holder.setMaximumWidth(600)
        form = QFormLayout(holder)
        form.setContentsMargins(0, 0, 0, 0)
        form.setHorizontalSpacing(12)
        form.setVerticalSpacing(12)
        form.setLabelAlignment(Qt.AlignLeft | Qt.AlignVCenter)
        form.setFieldGrowthPolicy(QFormLayout.ExpandingFieldsGrow)
        row.addWidget(holder, 1)
        row.addStretch(0)
        lay.addLayout(row)
        return form

    @staticmethod
    def _row(form: QFormLayout, text: str, field) -> None:
        """固定标签宽度，让所有输入框、开关、按钮左边对齐成一条线。"""
        if isinstance(field, QHBoxLayout):
            field.setSpacing(8)
        lb = label(text, "muted")
        lb.setFixedWidth(92)
        lb.setMinimumHeight(30)
        form.addRow(lb, field)

    def _toggle(self, text: str, checked: bool, slot) -> Toggle:
        tg = Toggle(self.theme, text)
        tg.setChecked(checked)
        tg.toggled.connect(slot)
        return tg

    def _build_settings_page(self) -> QWidget:
        s = self.s
        w, lay = self._page("设置", top=22)
        lay.setSpacing(0)

        look = self._form(lay, "外观", first=True)
        self.mode_seg = Segmented(list(MODES.items()), self.theme.mode)
        self.mode_seg.changed.connect(self._set_appearance)
        seg_row = QHBoxLayout()
        seg_row.addWidget(self.mode_seg)
        seg_row.addStretch(1)
        self._row(look, "深浅", seg_row)
        sw = QHBoxLayout()
        self.swatches: list[SwatchButton] = []
        for name, color in ACCENTS.items():
            b = SwatchButton(self.theme, color, name)
            b.setChecked(color.lower() == s.accent.lower())
            b.clicked.connect(lambda _=False, c=color: self._set_accent(c))
            self.swatches.append(b)
            sw.addWidget(b)
        sw.addStretch(1)
        self._row(look, "强调色", sw)
        sw.setSpacing(4)

        form = self._form(lay, "个人")
        self.ed_nick = QLineEdit(s.nickname)
        self.ed_nick.setMaxLength(24)
        self.ed_nick.editingFinished.connect(lambda: self._set_profile("nickname", self.ed_nick.text()))
        self.ed_motto = QLineEdit(s.motto)
        self.ed_motto.setMaxLength(40)
        self.ed_motto.editingFinished.connect(lambda: self._set_profile("motto", self.ed_motto.text()))
        self.ed_home = QLineEdit(s.homepage)
        self.ed_home.editingFinished.connect(lambda: self._set_profile("homepage", self.ed_home.text()))
        self._row(form, "昵称", self.ed_nick)
        self._row(form, "签名", self.ed_motto)
        self._row(form, "主页", self.ed_home)
        av = QHBoxLayout()
        b_pick = QPushButton("选择图片")
        b_pick.clicked.connect(self._pick_avatar)
        b_default = QPushButton("恢复默认")
        b_default.clicked.connect(lambda: self._set_profile("avatar_path", ""))
        b_letter = QPushButton("用字母徽记")
        b_letter.clicked.connect(lambda: self._set_profile("avatar_path", "monogram"))
        av.addWidget(b_pick)
        av.addWidget(b_default)
        av.addWidget(b_letter)
        av.addStretch(1)
        self._row(form, "头像", av)
        group = QHBoxLayout()
        self.fan_group_label = label(self.s.fan_group)
        self.fan_group_label.setFont(self.theme.font("num", 15, QFont.DemiBold))
        self.fan_group_label.setTextInteractionFlags(Qt.TextSelectableByMouse)
        self.btn_copy_group = QPushButton("复制群号")
        self.btn_copy_group.clicked.connect(self._copy_fan_group)
        group.addWidget(self.fan_group_label)
        group.addSpacing(10)
        group.addWidget(self.btn_copy_group)
        group.addStretch(1)
        self._row(form, "QQ 粉丝群", group)

        form2 = self._form(lay, "数据")
        self.band_combo = QComboBox()
        for key, text in BANDS.items():
            self.band_combo.addItem(text, key)
        self.band_combo.setCurrentIndex(max(0, self.band_combo.findData(s.band)))
        self.band_combo.currentIndexChanged.connect(lambda _: self.c.set_band(self.band_combo.currentData()))
        self._row(form2, "统计分段", self.band_combo)
        self.chk_online = self._toggle("启动后在后台检查新数据", s.auto_update_data,
                                       lambda v: self._set("auto_update_data", v))
        self._row(form2, "", self.chk_online)
        btns = QHBoxLayout()
        for text, fn in (("现在更新数据", self.c.update_data), ("从本地目录导入", self._import_local),
                         ("打开数据目录", lambda: _open_folder(str(self.s.resolved_data_dir())))):
            b = QPushButton(text)
            b.clicked.connect(fn)
            btns.addWidget(b)
        btns.addStretch(1)
        self._row(form2, "", btns)

        form3 = self._form(lay, "识别")
        self.ocr_combo = QComboBox()
        for key, text in OCR_BACKENDS.items():
            self.ocr_combo.addItem(text, key)
        self.ocr_combo.setCurrentIndex(max(0, self.ocr_combo.findData(s.ocr_backend)))
        self.ocr_combo.currentIndexChanged.connect(self._on_ocr_changed)
        self._row(form3, "文字识别", self.ocr_combo)
        self.ocr_detail = label("", "muted", wrap=True)
        self.ocr_detail.setTextInteractionFlags(Qt.TextSelectableByMouse)
        self.ocr_detail.hide()
        ocr_btns = QHBoxLayout()
        self.btn_ocr_retry = QPushButton("重新启动识别")
        self.btn_ocr_retry.clicked.connect(self.c.init_ocr)
        self.btn_ocr_diag = QPushButton("复制诊断信息")
        self.btn_ocr_diag.clicked.connect(self._copy_ocr_diagnostics)
        ocr_btns.addWidget(self.btn_ocr_retry)
        ocr_btns.addWidget(self.btn_ocr_diag)
        ocr_btns.addStretch(1)
        self._row(form3, "", self.ocr_detail)
        self._form_ocr = form3
        form3.setRowVisible(self.ocr_detail, False)
        self._row(form3, "", ocr_btns)
        self.chk_auto = self._toggle("游戏中自动识别三选一", s.auto_scan, lambda v: self._set("auto_scan", v))
        self._row(form3, "", self.chk_auto)
        self.chk_debug = self._toggle("保存没认全的截图，最近 40 张，用来排查", s.scan_debug,
                                      lambda v: self._set("scan_debug", v))
        self.btn_debug_dir = QPushButton("打开截图文件夹")
        self.btn_debug_dir.clicked.connect(self._open_debug_dir)
        debug_row = QHBoxLayout()
        debug_row.addWidget(self.chk_debug)
        debug_row.addStretch(1)
        debug_row.addWidget(self.btn_debug_dir)
        self._row(form3, "", debug_row)

        form3 = self._form(lay, "游戏内显示")
        self.chk_overlay = self._toggle("在三张卡下面显示海克斯建议", s.overlay_enabled, self._on_overlay_toggled)
        self._row(form3, "", self.chk_overlay)
        self.chk_hud_champ = self._toggle("选人时在客户端旁边显示胜率", s.hud_champ_select,
                                          lambda v: self._set_hud("hud_champ_select", v))
        self._row(form3, "", self.chk_hud_champ)
        self.side_combo = QComboBox()
        for key, text in (("right", "客户端右侧"), ("left", "客户端左侧")):
            self.side_combo.addItem(text, key)
        self.side_combo.setCurrentIndex(max(0, self.side_combo.findData(s.hud_champ_side)))
        self.side_combo.currentIndexChanged.connect(lambda _: self._set_hud("hud_champ_side", self.side_combo.currentData()))
        self._row(form3, "选人面板", self.side_combo)
        self.build_combo = QComboBox()
        for key, text in (("dead", "阵亡时显示"), ("always", "一直显示"), ("off", "关闭")):
            self.build_combo.addItem(text, key)
        self.build_combo.setCurrentIndex(max(0, self.build_combo.findData(s.hud_build)))
        self.build_combo.currentIndexChanged.connect(lambda _: self._set_hud("hud_build", self.build_combo.currentData()))
        self._row(form3, "出装面板", self.build_combo)
        self._row(form3, "", label(f"游戏中按 {s.hud_build_hotkey.upper()} 可以随时显示或隐藏出装面板。", "faint"))
        self.spin_swap = QDoubleSpinBox()
        self.spin_swap.setRange(0.0, 10.0)
        self.spin_swap.setDecimals(1)
        self.spin_swap.setSingleStep(0.5)
        self.spin_swap.setSuffix(" %")
        self.spin_swap.setButtonSymbols(QDoubleSpinBox.NoButtons)
        self.spin_swap.setValue(s.swap_threshold_pp)
        self.spin_swap.valueChanged.connect(lambda v: self._set("swap_threshold_pp", float(v)))
        self.spin_swap.setPrefix("胜率高出 ")
        self.spin_swap.setToolTip("替补席的英雄比你现在的英雄胜率高出这么多，才建议换")
        self._row(form3, "建议换人", self.spin_swap)

        form4 = self._form(lay, "程序更新")
        self._row(form4, "当前版本", label(f"v{app_version()}"))
        self.update_text = label("还没有检查", "muted", wrap=True)
        self._row(form4, "状态", self.update_text)
        upd_btns = QHBoxLayout()
        self.btn_check_update = QPushButton("检查更新")
        self.btn_check_update.clicked.connect(lambda: self.c.check_app_update(auto=False))
        self.btn_download_update = QPushButton("下载更新")
        self.btn_download_update.clicked.connect(self.c.download_app_update)
        self.btn_apply_update = QPushButton("立即重启更新")
        self.btn_apply_update.setProperty("kind", "primary")
        self.btn_apply_update.clicked.connect(self.c.apply_app_update)
        self.btn_update_log = QPushButton("复制更新日志")
        self.btn_update_log.clicked.connect(self._copy_update_log)
        for b in (self.btn_check_update, self.btn_download_update, self.btn_apply_update, self.btn_update_log):
            upd_btns.addWidget(b)
        upd_btns.addStretch(1)
        self.btn_download_update.hide()
        self.btn_apply_update.hide()
        self._row(form4, "", upd_btns)
        self.chk_auto_app = self._toggle("启动后检查新版本并在后台下载", s.auto_update_app,
                                         lambda v: self._set("auto_update_app", v))
        self._row(form4, "", self.chk_auto_app)

        about = self._form(lay, "关于")
        self.about_label = label(
            "作者 Luffy180910，代码以 MIT 协议开源。<br>"
            "统计数据来自 github.com/czgreat/aramhex-data（CC BY-NC 4.0，不可商用）；"
            "标题字体是霞鹜文楷的子集（SIL OFL 1.1）；英雄、海克斯和装备图标归 Riot Games 所有。<br>"
            "只读取屏幕画面和客户端本地接口，不读写游戏内存、不注入、不自动操作；第三方工具存在账号风险，请自行判断。"
            "本项目与腾讯、Riot Games 无关。",
            "faint", wrap=True,
        )
        self.about_label.setTextFormat(Qt.RichText)
        about.addRow(self.about_label)
        lay.addStretch(1)
        return w

    def _set(self, key: str, value) -> None:
        setattr(self.s, key, value)
        self.s.save()

    def _set_hud(self, key: str, value) -> None:
        self._set(key, value)
        if self.hud is not None:
            self.hud.refresh()

    def _set_profile(self, key: str, value: str) -> None:
        value = value.strip()
        if getattr(self.s, key) == value:
            return
        self._set(key, value)
        self.apply_profile()

    def _set_accent(self, color: str) -> None:
        for b in self.swatches:
            b.setChecked(b.color == color)
        self._set("accent", color)
        self.apply_theme()

    def _on_update(self, state: dict) -> None:
        st = state.get("state")
        self.update_text.setText(state.get("text", ""))
        pct = state.get("percent")
        brief = {"checking": "，正在检查", "none": "，已是最新", "available": "，有新版本", "error": "，更新没成功",
                 "downloading": "，下载更新" + (f" {pct}%" if pct is not None else "")}.get(st, "")
        self.version_btn.setText(f"v{app_version()}{brief}")
        self.version_btn.setToolTip((state.get("text") or "") + ("" if st in ("checking", "downloading", "ready") else "\n点一下检查新版本"))
        self.version_btn.setProperty("alert", "true" if st == "error" else "false")
        self.version_btn.style().unpolish(self.version_btn)
        self.version_btn.style().polish(self.version_btn)
        upd0 = state.get("update")
        self.btn_download_update.setVisible(st == "available" or (st == "error" and upd0 is not None))
        self.btn_download_update.setText("重试下载" if st == "error" else "下载更新")
        self.btn_apply_update.setVisible(st == "ready")
        self.btn_check_update.setEnabled(st not in ("checking", "downloading"))
        upd = state.get("update")
        if st == "ready" and upd is not None:
            self.btn_update_side.setText(f"重启更新到 v{upd.version}")
            self.btn_update_side.show()
        else:
            self.btn_update_side.hide()

    def _on_ocr_detail(self, error: str) -> None:
        self.ocr_detail.setText(("OCR 没能启动：\n" + error) if error else "")
        self.ocr_detail.setVisible(bool(error))
        if getattr(self, "_form_ocr", None) is not None:
            self._form_ocr.setRowVisible(self.ocr_detail, bool(error))

    def _copy_update_log(self) -> None:
        from hexaram.updater import update_diagnostics

        QApplication.clipboard().setText(update_diagnostics(self.c.update_state))
        self.btn_update_log.setText("已复制")

    def _open_debug_dir(self) -> None:
        d = self.c.debug_dir()
        d.mkdir(parents=True, exist_ok=True)
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(d)))

    def _copy_ocr_diagnostics(self) -> None:
        import json

        from hexaram.vision.ocr import ocr_diagnostics

        info = {"version": app_version(), "ocr_backend": self.s.ocr_backend, "error": self.c.ocr_error, **ocr_diagnostics()}
        QApplication.clipboard().setText(json.dumps(info, ensure_ascii=False, indent=1))
        self.btn_ocr_diag.setText("已复制，可以发给作者")

    def _copy_fan_group(self) -> None:
        QApplication.clipboard().setText(self.s.fan_group)
        self.btn_copy_group.setText("已复制")

    def _pick_avatar(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self, "选择头像图片", "", "图片 (*.png *.jpg *.jpeg *.bmp *.webp)")
        if path:
            self._set_profile("avatar_path", path)

    def _on_ocr_changed(self, _index: int) -> None:
        self._set("ocr_backend", self.ocr_combo.currentData())
        self.c.init_ocr()

    def _on_overlay_toggled(self, value: bool) -> None:
        self._set("overlay_enabled", value)
        if not value and self.overlay:
            self.overlay.clear()

    def _import_local(self) -> None:
        path = QFileDialog.getExistingDirectory(self, "选择 aramhex-data 仓库根目录（包含 latest.json）")
        if path:
            self.c.import_local_data(path)

    # ================================================================== 状态
    def _on_status(self, key: str, message: str) -> None:
        if key == "data":
            if "失败" in message:
                state = "error" if self.c.dataset is None else "warn"
            else:
                state = "warn" if ("下载" in message or "正在" in message) else "ok"
            # 侧栏很窄：常规、全体是默认情况，不写；完整内容在悬停提示里
            self.st_data.set_status(message.replace(" 常规", "").replace("，全体", ""), state, message)
        elif key == "lcu":
            state = "ok" if "已连接" in message else ("warn" if ("管理员" in message or "断开" in message) else "off")
            self.st_lcu.set_status(message, state)
        elif key == "ocr":
            if message.startswith("OCR："):
                state = "ok"
            elif "正在" in message:
                state = "warn"
            else:
                state = "off" if "关闭" in message else "error"
            self.st_ocr.set_status(message.replace("OCR：", ""), state)
        elif key == "scan":
            self.scan_status.setText(message)
            self.scan_status.setVisible(bool(message))

    def _on_dataset(self, ds: Dataset) -> None:
        current = self.c.champion_id
        self.champ_combo.blockSignals(True)
        self.champ_combo.clear()
        for champ in sorted(ds.champions.values(), key=lambda c: c.name):
            self.champ_combo.addItem(f"{champ.name}  {champ.title}" if champ.title else champ.name, champ.id)
        self.champ_combo.setCurrentIndex(self.champ_combo.findData(current) if current else -1)
        self.champ_combo.blockSignals(False)
        self.wall.set_champions([WallChampion(c.id, c.name, c.title, c.win_rate, c.games)
                                 for c in ds.champions.values() if c.games])
        if self.cs_box.isHidden():
            self._show_wall_title()
        self._champion_changed()
        self._refresh_owned()

    def _on_client(self, snap: ClientSnapshot) -> None:
        if self.c.champion_id is not None and self.champ_combo.currentData() != self.c.champion_id:
            idx = self.champ_combo.findData(self.c.champion_id)
            if idx >= 0:
                self.champ_combo.setCurrentIndex(idx)
                self._champion_changed()

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        self._align_header()

    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        QTimer.singleShot(0, lambda: style_titlebar(self, self.theme))  # 窗口句柄创建后才能改标题栏颜色

    def closeEvent(self, event) -> None:  # noqa: N802
        if self.overlay:
            self.overlay.close()
        super().closeEvent(event)


def _open_folder(path: str) -> None:
    os.makedirs(path, exist_ok=True)
    if sys.platform == "win32":
        os.startfile(path)  # type: ignore[attr-defined]
    elif sys.platform == "darwin":
        subprocess.Popen(["open", path])
    else:
        subprocess.Popen(["xdg-open", path])
