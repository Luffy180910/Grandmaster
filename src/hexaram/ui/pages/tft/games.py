"""云顶的对局页：自己最近打得怎么样，每局选了什么海克斯，金币、等级、血量怎么走。

海克斯和每个回合的数字是局中读屏记下来的，战绩里没有。只在打完以后看，局中不提示。
"""

from __future__ import annotations

from PySide6.QtWidgets import QGridLayout, QHBoxLayout, QPushButton

from hexaram.engine.tft_review import AugmentRecord, Review, augment_records, record, reviews
from hexaram.ui.context import UiContext
from hexaram.ui.pages.tft.common import TftPage
from hexaram.ui.widgets.basic import Toggle, clear_layout, label, link_button
from hexaram.ui.widgets.tft.games import AugmentScore, GameCard
from hexaram.ui.widgets.tft.table import PAD, GroupLabel

SOLO = (0, 1090, 1100)  # 匹配和排位才算平均名次；双人、狂暴模式的名次不是一回事
PAGE = 20
MAX_AUGMENTS = 12
WHAT = ("打开右上角的开关以后，局中会读选海克斯界面上的三个名字，和你自己每个回合的金币、等级、血量，"
        "再从云顶客户端读你自己的战绩，打完在这里看。"
        "记录只存在这台电脑上，不上传，别人的名字和阵容不会存；游戏里不会弹任何提示。")
NOTE = ("海克斯的好坏要自己打很多局才看得出来：20 局的平均名次，误差还有 1 名左右。"
        "选了哪张是按卡消失前鼠标的位置猜的，猜错了点一下对的那张。"
        "点开一局看每个回合的金币、等级、血量，鼠标移上去看数字。选秀时画面上没有金币和等级，切出游戏的时候记不到，都会空着。")
RISK = "会截取云顶窗口的画面。第三方工具存在账号风险，请自行判断；不想用随时可以关掉。"


class TftGamesPage(TftPage):
    def __init__(self, ctx: UiContext) -> None:
        super().__init__(ctx, "对局")
        self.shown = PAGE
        self.opened: dict[str, bool] = {}  # 自己点开、收起过哪几局；没点过的只展开最新一局
        self.cards: list[GameCard] = []
        self.scores: list[AugmentScore] = []
        self.toggle = Toggle(self.theme, "记录我的云顶对局")
        self.toggle.setChecked(self.c.settings.tft_record)
        self.toggle.toggled.connect(self.c.journal.set_enabled)
        self.add_head(self.verdict, self.toggle)
        self.state = label("", "faint")
        self.btn_reload = link_button("重新读战绩")
        self.btn_reload.clicked.connect(self.c.journal.read_history)
        self.btn_clear = QPushButton("清空记录")
        self.btn_clear.setProperty("kind", "link")
        self.btn_clear.clicked.connect(self._clear)
        bar = QHBoxLayout()
        bar.setSpacing(18)
        bar.addWidget(self.state)
        bar.addStretch(1)
        bar.addWidget(self.btn_reload)
        bar.addWidget(self.btn_clear)
        self.body.addLayout(bar)
        self.body.addLayout(self.groups)
        self.btn_more = QPushButton(f"再看 {PAGE} 局")
        self.btn_more.clicked.connect(self._more)
        more = QHBoxLayout()
        more.addWidget(self.btn_more)
        more.addStretch(1)
        self.body.addLayout(more)
        self.note = self.add_note(NOTE)
        self.add_note(RISK)
        self.body.addStretch(1)
        self.refresh()

    def refresh(self) -> None:
        journal, catalog = self.c.journal, self.c.tft.catalog
        clear_layout(self.groups)
        self.cards, self.scores = [], []
        games = journal.journal.games
        self.toggle.blockSignals(True)
        self.toggle.setChecked(self.c.settings.tft_record)
        self.toggle.blockSignals(False)
        self.state.setText(journal.status)
        self._confirm_clear(False)
        self.btn_reload.setVisible(self.c.settings.tft_record and self.c.game.snapshot.tft_open)
        self.btn_clear.setVisible(bool(games))
        self.btn_more.setVisible(len(games) > self.shown)
        self.note.setVisible(bool(games))
        if not games:
            self.verdict.set_placeholder("还没有对局记录" if self.c.settings.tft_record else "可以记录自己的云顶对局", WHAT)
            return
        if not self.has_catalog():
            return
        rows = reviews(games, journal.journal.offers, self.c.tft.ratings, catalog, journal.journal.tracks)
        solo = [r for r in rows if r.game.queue in SOLO]
        self._show_record(solo)
        found = [r for r in augment_records(solo, catalog.set_no) if r.augment in catalog.augments]
        if found:
            self._show_augments(found)
        self.cards = [GameCard(self.theme, self.icons, catalog, r, self.opened.get(r.game.id, i == 0))
                      for i, r in enumerate(rows[:self.shown])]
        for card in self.cards:
            card.picked.connect(journal.pick)
            card.toggled.connect(self._remember)
        self.add_group(GroupLabel(self.theme, [f"{len(rows)} 局"], title="每一局"), self.ruled(list(self.cards)))

    def _show_record(self, solo: list[Review]) -> None:
        mine = record([r.game for r in solo])
        if mine is None:
            self.verdict.set_text("最近没有匹配和排位的对局", "平均名次只算这两种。")
            return
        known = sum(any(o.picked for o in r.offers) for r in solo)
        self.verdict.set_text(f"{mine.games} 局平均第 {mine.avg:.2f} 名",
                              f"前四 {mine.top4:.0%}，第一 {mine.win:.0%}，平均名次的误差约 ±{mine.margin:.1f} 名。"
                              f"其中 {known} 局知道选了什么海克斯。")

    def _show_augments(self, found: list[AugmentRecord]) -> None:
        """选得多的在前：选过一两局的名次再好也说明不了什么。"""
        grid = QGridLayout()
        grid.setContentsMargins(PAD, 0, 0, 0)
        grid.setHorizontalSpacing(28)
        grid.setVerticalSpacing(12)
        shown = sorted(found, key=lambda r: (not r.enough, -r.gain if r.enough else -r.games, r.avg))[:MAX_AUGMENTS]
        for col in (0, 1):
            grid.setColumnStretch(col, 1)
        catalog = self.c.tft.catalog
        self.scores = [AugmentScore(self.theme, self.icons, catalog, r) for r in shown]
        for i, w in enumerate(self.scores):
            grid.addWidget(w, i // 2, i % 2)
        self.add_group(GroupLabel(self.theme, [f"{len(found)} 个"], title="选过的"), grid)

    def show_client(self) -> None:
        """云顶客户端开了或关了：只改状态那一行，不用重排整页。"""
        self.state.setText(self.c.journal.status)
        self.btn_reload.setVisible(self.c.settings.tft_record and self.c.game.snapshot.tft_open)

    def _remember(self, game_id: str, on: bool) -> None:
        self.opened[game_id] = on

    # ------------------------------------------------------------------ 按钮
    def _more(self) -> None:
        self.shown += PAGE
        self.refresh()

    def _confirm_clear(self, asking: bool) -> None:
        self._asking = asking
        self.btn_clear.setText("再点一次，清空全部记录" if asking else "清空记录")

    def _clear(self) -> None:
        """清空以后找不回来，所以要点两次。"""
        if self._asking:
            self.c.journal.clear()
        else:
            self._confirm_clear(True)
