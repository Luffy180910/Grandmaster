"""云顶的对局页：自己最近打得怎么样，每局选了什么海克斯，金币、等级、血量怎么走。

海克斯和每个回合的数字是局中读屏记下来的，战绩里没有。只在打完以后看，局中不提示。
在「数据」页点一局时，这里只看那一局。
"""

from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QGridLayout, QHBoxLayout

from grandmaster.data.tft import Catalog
from grandmaster.data.tft.journal import SOLO
from grandmaster.engine.tft.review import AugmentRecord, Review, augment_records, record, reviews
from grandmaster.engine.tft.table import build
from grandmaster.ui.context import UiContext
from grandmaster.ui.pages.tft.common import TftPage
from grandmaster.ui.widgets.basic import Toggle, button, clear_layout, label, link_button
from grandmaster.ui.widgets.blank import Blank
from grandmaster.ui.widgets.tft.games import AugmentScore, GameCard
from grandmaster.ui.widgets.tft.table import GroupLabel
from grandmaster.ui.widgets.tft.wording import game_text

PAGE = 20
MAX_AUGMENTS = 12
WHAT = ("打开右上角的开关以后，局中会读选海克斯界面上的三个名字，和你自己每个回合的金币、等级、血量，"
        "再从云顶客户端读你自己的战绩，打完在这里看。")
BLANK = "打开右上角开关后，局中自动记录选过的海克斯与每回合数据。"
NOTE = ("海克斯的好坏要自己打很多局才看得出来：20 局的平均名次，误差还有 1 名左右。"
        "选了哪张是按卡消失前鼠标的位置猜的，猜错了点一下对的那张。"
        "点开一局看每个回合的金币、等级、血量，鼠标移上去看数字。选秀时画面上没有金币和等级，切出游戏的时候记不到，都会空着。")


class TftGamesPage(TftPage):
    backToTable = Signal()

    def __init__(self, ctx: UiContext) -> None:
        super().__init__(ctx, "对局")
        self.shown = PAGE
        self.only = ""  # 只看哪一局；空的是全部
        self.opened: dict[str, bool] = {}  # 自己点开、收起过哪几局；没点过的只展开最新一局
        self.cards: list[GameCard] = []
        self.scores: list[AugmentScore] = []
        self.toggle = Toggle(self.theme, "记录我的云顶对局")
        self.toggle.setChecked(self.c.settings.tft_record)
        self.toggle.toggled.connect(self.c.journal.set_enabled)
        self.btn_back = link_button("← 回到数据", self._go_back)
        self.body.addWidget(self.btn_back, 0, Qt.AlignLeft)
        self.add_head(self.verdict, self.toggle)
        self.state = label("", "faint")
        self.btn_reload = link_button("重新读战绩", lambda: self.c.journal.read_history(everything=True))
        self.btn_reload.setToolTip("从客户端往前翻，把这个赛季没记到的对局补上。\n海克斯和每个回合的数字只有局中读得到，补不了。")
        self.btn_clear = link_button("清空记录", self._clear)
        bar = QHBoxLayout()
        bar.setSpacing(18)
        bar.addWidget(self.state)
        bar.addStretch(1)
        bar.addWidget(self.btn_reload)
        bar.addWidget(self.btn_clear)
        self.body.addLayout(bar)
        self.body.addLayout(self.groups)
        self.blank = Blank(self.theme, BLANK)
        self.body.addWidget(self.blank)
        self.btn_more = button(f"再看 {PAGE} 局", self._more)
        more = QHBoxLayout()
        more.addWidget(self.btn_more)
        more.addStretch(1)
        self.body.addLayout(more)
        self.note = self.add_note(NOTE)
        self.body.addStretch(1)
        self.c.journal.changed.connect(self.refresh)
        self.c.clientChanged.connect(self.show_client)
        self.refresh()

    def refresh(self) -> None:
        journal, catalog = self.c.journal, self.c.tft.catalog
        clear_layout(self.groups)
        self.cards, self.scores = [], []
        games = journal.journal.games
        self.toggle.blockSignals(True)
        self.toggle.setChecked(self.c.settings.tft_record)
        self.toggle.blockSignals(False)
        if self.only not in {g.id for g in games}:
            self.only = ""
        self.btn_back.setVisible(bool(self.only))
        for w in (self.toggle, self.state):
            w.setVisible(not self.only)
        self.show_client()
        self._confirm_clear(False)
        self.btn_clear.setVisible(bool(games) and not self.only)
        self.btn_more.setVisible(len(games) > self.shown and not self.only)
        self.note.setVisible(bool(games))
        self.blank.setVisible(not games)
        if not games:
            self.verdict.set_placeholder("还没有对局记录" if self.c.settings.tft_record else "可以记录自己的云顶对局", WHAT)
            return
        if not self.has_catalog():
            return
        rows = reviews(games, journal.journal.offers, self.c.tft.ratings, catalog, journal.journal.tracks, journal.details.games)
        if self.only:
            self._show_one(next(r for r in rows if r.game.id == self.only), catalog)
            return
        solo = [r for r in rows if r.game.queue in SOLO]
        self._show_record(solo)
        found = [r for r in augment_records(solo, catalog.set_no) if r.augment in catalog.augments]
        if found:
            self._show_augments(found)
        self._add_cards(GroupLabel(self.theme, [f"{len(rows)} 局"], title="每一局"), rows[:self.shown], catalog)

    def _add_cards(self, tag: GroupLabel, rows: list[Review], catalog: Catalog) -> None:
        self.cards = [GameCard(self.theme, self.icons, catalog, r, self.opened.get(r.game.id, i == 0)) for i, r in enumerate(rows)]
        for card in self.cards:
            card.picked.connect(self.c.journal.pick)
            card.toggled.connect(self._remember)
        self.add_group(tag, self.ruled(list(self.cards)))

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
        grid.setHorizontalSpacing(36)
        grid.setVerticalSpacing(16)
        shown = sorted(found, key=lambda r: (not r.enough, -r.gain if r.enough else -r.games, r.avg))[:MAX_AUGMENTS]
        for col in (0, 1):
            grid.setColumnStretch(col, 1)
        catalog = self.c.tft.catalog
        self.scores = [AugmentScore(self.theme, self.icons, catalog, r) for r in shown]
        for i, w in enumerate(self.scores):
            grid.addWidget(w, i // 2, i % 2)
        self.add_group(GroupLabel(self.theme, [f"{len(found)} 个"], title="选过的"), grid, spare=18)

    def show_client(self) -> None:
        """云顶客户端开了或关了：只改状态那一行，不用重排整页。"""
        self.state.setText(self.c.journal.status)
        self.btn_reload.setVisible(self.c.settings.tft_record and self.c.game.snapshot.tft_open and not self.only)

    # ------------------------------------------------------------------ 只看一局
    def show_only(self, game_id: str) -> None:
        """从「数据」页点过来的。只列这一局：很早的对局要连着前面几百局一起列出来的话，会卡一下。"""
        self.only = game_id
        self.opened[game_id] = True
        self.refresh()
        self.scroll_to(lambda: 0)

    def show_all(self) -> None:
        if self.only:
            self.only = ""
            self.refresh()

    def _go_back(self) -> None:
        self.show_all()
        self.backToTable.emit()

    def _show_one(self, review: Review, catalog: Catalog) -> None:
        row = build([review], self.c.journal.details.games, catalog)[0]
        name = row.comp or row.leads
        self.verdict.set_text(f"第 {row.game.place} 名" + (f"，{name}" if name else ""), game_text(row))
        self._add_cards(GroupLabel(self.theme, [], title="这一局"), [review], catalog)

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
