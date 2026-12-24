"""侧栏：头像和昵称、模式切换、云顶看哪个段位、这个模式的页面；下面是运行状态、设置、版本和更新。"""

from __future__ import annotations

from PySide6.QtCore import Qt, QUrl, Signal
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import QComboBox, QHBoxLayout, QPushButton, QVBoxLayout, QWidget

from hexaram.data.tft.stats import RANKS
from hexaram.ui.context import UiContext
from hexaram.ui.modes import ARAM, MODE_NAMES, MODE_PAGES, SETTINGS, TFT
from hexaram.ui.widgets.basic import Segmented, label, link_button
from hexaram.ui.widgets.icons import HexAvatar
from hexaram.ui.widgets.rail import ModeButton, NavButton, StatusRow
from hexaram.version import version_text


class Sidebar(QWidget):
    pageClicked = Signal(int)
    modeClicked = Signal()  # 深浅切换
    gameModeClicked = Signal(str)  # 大乱斗 / 云顶

    def __init__(self, ctx: UiContext, page_names: list[str]) -> None:
        """page_names：每页的名字，下标是页面编号。"""
        super().__init__()
        self.c = ctx.controller
        self.s = ctx.settings
        t = ctx.theme
        self.setObjectName("rail")
        self.setAttribute(Qt.WA_StyledBackground, True)
        self.setFixedWidth(208)
        lay = QVBoxLayout(self)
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
        lay.addSpacing(20)

        self.game_mode = Segmented(list(MODE_NAMES.items()), ARAM, track=True)
        self.game_mode.changed.connect(self.gameModeClicked)
        switch = QHBoxLayout()
        switch.setContentsMargins(14, 0, 14, 0)
        switch.addWidget(self.game_mode)
        lay.addLayout(switch)

        self.rank_box = QComboBox()  # 云顶统计看哪个段位，阵容、弈子、装备三页一起变
        self.rank_box.setAccessibleName("云顶统计的段位")
        self.rank_box.setToolTip("阵容、弈子、装备用哪个段位的对局来算")
        self.rank_box.activated.connect(lambda _index: self.c.tft.set_rank(self.rank_box.currentData()))
        self.rank_wrap = QWidget()
        ranks = QHBoxLayout(self.rank_wrap)
        ranks.setContentsMargins(14, 10, 14, 0)
        ranks.addWidget(self.rank_box)
        self.rank_wrap.hide()
        lay.addWidget(self.rank_wrap)
        lay.addSpacing(14)

        self.nav_buttons: list[NavButton] = []
        for i, name in enumerate(page_names):
            btn = NavButton(t, name)
            btn.clicked.connect(lambda _=False, k=i: self.pageClicked.emit(k))
            self.nav_buttons.append(btn)
        nav = QVBoxLayout()
        nav.setSpacing(2)
        for pages in MODE_PAGES.values():
            for i in pages:
                nav.addWidget(self.nav_buttons[i])
        lay.addLayout(nav)
        lay.addStretch(1)

        self.st_data = StatusRow(t, "数据")
        self.st_tft = StatusRow(t, "云顶数据")
        self.st_lcu = StatusRow(t, "客户端")
        self.st_ocr = StatusRow(t, "截屏识别")
        for row in (self.st_data, self.st_tft, self.st_lcu, self.st_ocr):
            lay.addWidget(row)
        lay.addSpacing(10)
        lay.addWidget(self.nav_buttons[SETTINGS])  # 设置不属于哪个模式，和页面分开放
        lay.addSpacing(4)

        self.home_btn = link_button()
        self.home_btn.clicked.connect(lambda: QDesktopServices.openUrl(QUrl(self.s.homepage)))
        home = QHBoxLayout()
        home.setContentsMargins(24, 0, 12, 0)
        home.addWidget(self.home_btn)
        home.addStretch(1)
        lay.addLayout(home)

        self.version_btn = QPushButton(version_text())  # 旁边写更新状态，点一下就检查
        self.version_btn.setProperty("kind", "version")
        self.version_btn.setCursor(Qt.PointingHandCursor)
        self.version_btn.setToolTip("点一下检查新版本")
        self.version_btn.clicked.connect(lambda: self.c.updates.check(auto=True))
        self.btn_mode = ModeButton(t)
        self.btn_mode.clicked.connect(lambda: self.modeClicked.emit())
        foot = QHBoxLayout()
        foot.setContentsMargins(24, 0, 12, 0)
        foot.addWidget(self.version_btn)
        foot.addStretch(1)
        foot.addWidget(self.btn_mode)
        lay.addLayout(foot)

        self.btn_update = QPushButton()  # 更新下载好了才出现
        self.btn_update.setProperty("kind", "primary")
        self.btn_update.setCursor(Qt.PointingHandCursor)
        self.btn_update.clicked.connect(lambda: self.c.updates.apply())
        self.btn_update.hide()
        wrap = QHBoxLayout()
        wrap.setContentsMargins(14, 8, 12, 0)
        wrap.addWidget(self.btn_update)
        lay.addLayout(wrap)

    def set_game_mode(self, mode: str) -> None:
        """只显示这个模式的页面和状态。"""
        self.game_mode.set_current(mode)
        for i, b in enumerate(self.nav_buttons):
            b.setVisible(i == SETTINGS or i in MODE_PAGES[mode])
        self.st_tft.setVisible(mode == TFT)
        for row in (self.st_data, self.st_ocr):
            row.setVisible(mode == ARAM)
        self._show_rank_box()

    def show_ranks(self) -> None:
        """云顶数据读好了：列出有数据的段位。"""
        tft = self.c.tft
        self.rank_box.clear()
        for rank in tft.by_rank:
            self.rank_box.addItem(RANKS[rank], rank)
        self.rank_box.setCurrentIndex(self.rank_box.findData(tft.rank))
        self._show_rank_box()

    def _show_rank_box(self) -> None:
        self.rank_wrap.setVisible(self.game_mode.current == TFT and self.rank_box.count() > 0)

    def set_page(self, index: int) -> None:
        for i, b in enumerate(self.nav_buttons):
            b.setChecked(i == index)

    def show_profile(self, nickname: str, avatar: str) -> None:
        self.avatar.set_profile(nickname, avatar)
        self.nick_label.setText(nickname)
        self.motto_label.setText(self.s.motto)
        self.motto_label.setVisible(bool(self.s.motto.strip()))
        url = self.s.homepage.strip()
        self.home_btn.setText(url.replace("https://", "").replace("http://", "").rstrip("/"))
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

    def show_update(self, state: dict) -> None:
        st, pct, update = state.get("state"), state.get("percent"), state.get("update")
        found = "，可以装回正式版" if getattr(update, "is_downgrade", False) else "，有新版本"
        brief = {"checking": "，正在检查", "none": "，已是最新", "available": found, "error": "，更新没成功",
                 "downloading": "，下载更新" + (f" {pct}%" if pct is not None else "")}.get(st, "")
        btn = self.version_btn
        btn.setText(version_text() + brief)
        btn.setToolTip((state.get("text") or "") + ("" if st in ("checking", "downloading", "ready") else "\n点一下检查新版本"))
        btn.setProperty("alert", "true" if st == "error" else "false")
        btn.style().unpolish(btn)
        btn.style().polish(btn)
        ready = st == "ready" and update is not None
        if ready:
            self.btn_update.setText(f"重启更新到 v{update.version}")
        self.btn_update.setVisible(ready)
