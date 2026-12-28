"""侧栏：头像、昵称和签名，模式切换，云顶看哪个段位，这个模式的页面；下面是运行状态、设置、版本和更新。"""

from __future__ import annotations

from PySide6.QtCore import Qt, QUrl, Signal
from PySide6.QtGui import QDesktopServices, QFontMetrics
from PySide6.QtWidgets import QHBoxLayout, QVBoxLayout, QWidget

from grandmaster.config import ARAM, MODE_NAMES, TFT
from grandmaster.ui.context import UiContext
from grandmaster.ui.pages.base import Page
from grandmaster.ui.widgets.basic import Segmented, button, combo_box, label, restyle, rule
from grandmaster.ui.widgets.icons import Avatar
from grandmaster.ui.widgets.rail import RAIL_PAD, NavButton, StatusRow
from grandmaster.version import version_text

SETTINGS_KEY = "0"  # 设置不属于哪个模式，两边都是这个键
WIDTH = 208
NICK_SIZES = (24, 20, 17)  # 昵称长就用小一号的字，最小的还放不下才换行：窗口最矮时下面没有多余的地方


def _padded(*items: QWidget, top: int = 0, bottom: int = 0, stretch: bool = False) -> QHBoxLayout:
    """一行，两边留出侧栏的边距。stretch：最后一个靠右。"""
    row = QHBoxLayout()
    row.setContentsMargins(RAIL_PAD, top, RAIL_PAD, bottom)
    for i, w in enumerate(items):
        if stretch and i == len(items) - 1:
            row.addStretch(1)
        row.addWidget(w)
    return row


class Sidebar(QWidget):
    pageClicked = Signal(object)  # Page
    modeClicked = Signal()  # 深浅切换
    gameModeClicked = Signal(str)  # 大乱斗 / 云顶

    def __init__(self, ctx: UiContext, pages: dict[str, tuple[Page, ...]], settings: Page) -> None:
        """pages：每个模式有哪些页，按先后；设置不属于哪个模式。"""
        super().__init__()
        self.pages, self.settings = pages, settings
        self.c = ctx.controller
        self.s = ctx.settings
        self.theme = t = ctx.theme
        self.setObjectName("rail")
        self.setAttribute(Qt.WA_StyledBackground, True)
        self.setFixedWidth(WIDTH)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 26, 0, 16)
        lay.setSpacing(0)

        self.avatar = Avatar(t, 48)
        self.nick_label = label("", "wordmark", wrap=True)
        self.motto_label = label("", "faint", wrap=True)
        lay.addLayout(_padded(self.avatar, stretch=False, bottom=12))
        lay.itemAt(0).layout().addStretch(1)
        lay.addLayout(_padded(self.nick_label))
        lay.addLayout(_padded(self.motto_label, top=2))
        lay.addSpacing(22)

        self.game_mode = Segmented(list(MODE_NAMES.items()), ARAM, large=True)
        self.game_mode.changed.connect(self.gameModeClicked)
        modes = _padded(self.game_mode)
        modes.addStretch(1)
        lay.addLayout(modes)

        self.rank_box = combo_box()  # 云顶统计看哪个段位，阵容、弈子、装备三页一起变
        self.rank_box.setAccessibleName("云顶统计的段位")
        self.rank_box.setToolTip("阵容、弈子、装备用哪个段位的对局来算")
        self.rank_box.activated.connect(lambda _index: self.c.tft.set_rank(self.rank_box.currentData()))
        self.rank_wrap = QWidget()
        ranks = QHBoxLayout(self.rank_wrap)
        ranks.setContentsMargins(RAIL_PAD, 10, RAIL_PAD, 0)
        ranks.addWidget(self.rank_box)
        self.rank_wrap.hide()
        lay.addWidget(self.rank_wrap)
        lay.addSpacing(10)

        self.buttons: dict[Page, NavButton] = {}
        for group in pages.values():
            for key, page in enumerate(group, 1):
                lay.addWidget(self._nav_button(page, str(key)))
        lay.addStretch(1)

        self.st_data = StatusRow(t, "数据")
        self.st_tft = StatusRow(t, "云顶数据")
        self.st_lcu = StatusRow(t, "客户端")
        self.st_ocr = StatusRow(t, "截屏识别")
        self.st_reports = StatusRow(t, "出错记录")  # 有才出现，不然存了也不知道
        for row in (self.st_data, self.st_tft, self.st_lcu, self.st_ocr, self.st_reports):
            lay.addWidget(row)
        lay.addSpacing(10)
        lay.addWidget(rule())
        lay.addSpacing(8)
        lay.addWidget(self._nav_button(settings, SETTINGS_KEY))  # 设置不属于哪个模式，和页面分开放

        self.home_btn = button("", lambda: QDesktopServices.openUrl(QUrl(self.s.homepage)), "version")
        home = _padded(self.home_btn, top=4)
        home.addStretch(1)
        lay.addLayout(home)

        self.version_btn = button(version_text(), lambda: self.c.updates.check(auto=True), "version")  # 旁边写更新状态
        self.version_btn.setToolTip("点一下检查新版本")
        self.btn_mode = button("", self.modeClicked.emit, "version")
        self.btn_mode.setAccessibleName("切换深色或浅色")
        lay.addLayout(_padded(self.version_btn, self.btn_mode, stretch=True))

        self.btn_update = button("", self.c.updates.apply, "primary")  # 更新下载好了才出现
        self.btn_update.hide()
        lay.addLayout(_padded(self.btn_update, top=8))
        self.c.statusChanged.connect(self.show_status)
        self.c.updates.changed.connect(self.show_update)
        self.c.tft.changed.connect(self.show_ranks)
        self.c.feedback.changed.connect(self.show_reports)
        self.show_reports()
        self.recolor()

    def _nav_button(self, page: Page, key: str) -> NavButton:
        """key：按哪个键打开这一页。"""
        btn = self.buttons[page] = NavButton(self.theme, page.name)
        btn.set_key(key)
        btn.clicked.connect(lambda: self.pageClicked.emit(page))
        return btn

    def recolor(self) -> None:
        """写的是按一下会换成什么。"""
        self.btn_mode.setText("浅色" if self.theme.mode == "dark" else "深色")

    def set_game_mode(self, mode: str) -> None:
        """只显示这个模式的页面和状态。"""
        self.game_mode.set_current(mode)
        for page, b in self.buttons.items():
            b.setVisible(page is self.settings or page in self.pages[mode])
        self.st_tft.setVisible(mode == TFT)
        for row in (self.st_data, self.st_ocr):
            row.setVisible(mode == ARAM)
        self._show_rank_box()

    def show_ranks(self) -> None:
        """云顶数据读好了：列出有数据的段位。"""
        tft = self.c.tft
        self.rank_box.clear()
        for rank, name in tft.ranks().items():
            self.rank_box.addItem(name, rank)
        self.rank_box.setCurrentIndex(self.rank_box.findData(tft.rank))
        self._show_rank_box()

    def _show_rank_box(self) -> None:
        self.rank_wrap.setVisible(self.game_mode.current == TFT and self.rank_box.count() > 0)

    def set_page(self, page: Page) -> None:
        for p, b in self.buttons.items():
            b.setChecked(p is page)

    def show_profile(self, nickname: str, avatar: str) -> None:
        self.avatar.set_profile(nickname, avatar)
        self.nick_label.setText(nickname)
        fits = (px for px in NICK_SIZES
                if QFontMetrics(self.theme.font("wordmark", px)).horizontalAdvance(nickname) <= WIDTH - 2 * RAIL_PAD)
        self.nick_label.setStyleSheet(f"font-size: {next(fits, NICK_SIZES[-1])}px;")
        self.motto_label.setText(self.s.motto)
        self.motto_label.setVisible(bool(self.s.motto.strip()))
        url = self.s.homepage.strip()
        host = QUrl(url).host() if "://" in url else ""
        self.home_btn.setText(host or url.replace("https://", "").replace("http://", "").rstrip("/"))
        self.home_btn.setToolTip(url)
        self.home_btn.setVisible(bool(url))

    def show_status(self, key: str, message: str) -> None:
        if key == "data":
            if "失败" in message:
                state = "error" if self.c.dataset is None else "warn"
            else:
                state = "warn" if ("下载" in message or "正在" in message) else "ok"
            # 侧栏很窄：常规、全体是默认情况，不写；完整内容在悬停提示里
            self.st_data.set_status(message.replace(" 常规", "").replace("，全体", ""), state, message)
        elif key == "tft":
            self.st_tft.set_status(message, "error" if "失败" in message else "warn" if "正在" in message else "ok")
        elif key == "lcu":
            state = "ok" if ("已连接" in message or "已打开" in message) else ("warn" if ("管理员" in message or "断开" in message) else "off")
            self.st_lcu.set_status(message, state)
        elif key == "ocr":
            if message.startswith("OCR："):
                state = "ok"
            elif "正在" in message:
                state = "warn"
            else:
                state = "off" if "关闭" in message else "error"
            self.st_ocr.set_status(message.replace("OCR：", ""), state)

    def show_reports(self) -> None:
        count = len(self.c.feedback.reports.items)
        self.st_reports.setVisible(count > 0)
        self.st_reports.set_status(f"出错记录 {count} 份", "warn", f"{count} 份，在「设置 → 出错记录」里打包")

    def show_update(self, state: dict) -> None:
        st, pct, update = state.get("state"), state.get("percent"), state.get("update")
        found = "，可以装回正式版" if getattr(update, "is_downgrade", False) else "，有新版本"
        brief = {"checking": "，正在检查", "none": "，已是最新", "available": found, "error": "，更新没成功",
                 "downloading": "，下载更新" + (f" {pct}%" if pct is not None else "")}.get(st, "")
        btn = self.version_btn
        btn.setText(version_text() + brief)
        btn.setToolTip((state.get("text") or "") + ("" if st in ("checking", "downloading", "ready") else "\n点一下检查新版本"))
        restyle(btn, "alert", "true" if st == "error" else "false")
        ready = st == "ready" and update is not None
        if ready:
            self.btn_update.setText(f"重启更新 {version_text(update.version)}")
        self.btn_update.setVisible(ready)
