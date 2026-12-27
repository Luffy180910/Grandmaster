"""战绩页：自己在海斗里打过的英雄、拿过的海克斯，各打了几局、赢了多少。"""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QHBoxLayout, QWidget

from grandmaster.data.icon_urls import champion_icon_url
from grandmaster.engine.aram.my_record import ENOUGH, by_augment, by_champion, total
from grandmaster.ui.context import UiContext
from grandmaster.ui.pages.base import Page
from grandmaster.ui.widgets.aram.record import RecordColumn, RecordLine
from grandmaster.ui.widgets.basic import COLUMN_GAP, Verdict, label, link_button
from grandmaster.ui.widgets.blank import Blank

EMPTY = "还没有海斗对局记录"
WHAT = "打开英雄联盟客户端并登录，会自动读你最近的海斗对局，以后每打完一局记一次，打得越多越看得出来。"
BLANK = "打开客户端登录后会自动记录最近的海斗对局。"
NOTE = (f"灰色的胜率是不到 {ENOUGH} 局的，高低多半是运气。「大家」是用同样的英雄（海克斯那一列是用同样的英雄拿它）"
        "所有人的胜率，和「英雄」「海克斯」两页是同一份统计。海克斯按打完时拿着的算。这台电脑上登录过的号记在一起。")


class RecordPage(Page):
    def __init__(self, ctx: UiContext) -> None:
        super().__init__(ctx, "战绩")
        self.verdict = Verdict(self.theme, EMPTY)
        self.add_head(self.verdict)
        self.state = label("", "faint")
        self.btn_reload = link_button("重新读战绩", lambda: self.c.record.read(everything=True))
        self.btn_reload.setToolTip("把客户端里能看到的对局再读一遍，补上没记到的")
        self.btn_clear = link_button("清空记录", self._clear)
        bar = QHBoxLayout()
        bar.setSpacing(18)
        bar.addWidget(self.state)
        bar.addStretch(1)
        bar.addWidget(self.btn_reload)
        bar.addWidget(self.btn_clear)
        self.body.addLayout(bar)
        self.columns = QWidget()
        row = QHBoxLayout(self.columns)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(COLUMN_GAP)
        self.heroes, self.augments = (RecordColumn(self.theme, self.icons, title) for title in ("英雄", "海克斯"))
        for column in (self.heroes, self.augments):
            row.addWidget(column, 1, Qt.AlignTop)
        self.body.addWidget(self.columns)
        self.blank = Blank(self.theme, BLANK)
        self.body.addWidget(self.blank)
        self.note = self.add_note(NOTE)
        self.body.addStretch(1)
        self.c.record.changed.connect(self.refresh)
        self.c.datasetChanged.connect(self.refresh)
        self.c.clientChanged.connect(self.show_client)
        self.refresh()

    def refresh(self) -> None:
        """对局、统计数据变了。"""
        games, ds, model = self.c.record.games, self.c.dataset, self.c.data.model
        self.show_client()
        self._confirm_clear(False)
        for w in (self.btn_clear, self.columns, self.note):
            w.setVisible(bool(games))
        self.blank.setVisible(not games)
        mine = total(games, model)
        if mine is None:
            self.verdict.set_placeholder(EMPTY, WHAT)
            return
        usual = "" if mine.usual is None else f"用同样的英雄，大家的胜率是 {mine.usual:.1%}。"
        self.verdict.set_text(f"{mine.games} 局，胜率 {mine.rate:.0%}",
                              f"{mine.wins} 胜 {mine.games - mine.wins} 负。{usual}"
                              f"{mine.games} 局光靠运气就能上下差 {mine.swing:.0%}。")
        if ds is None:
            return
        self.heroes.set_lines([RecordLine(t, ds.champion_name(t.id), champion_icon_url(t.id))
                               for t in by_champion(games, model)])
        self.augments.set_lines([RecordLine(t, a.name, self.icons.augment_url(a.id), a.rarity, a.text)
                                 for t in by_augment(games, model) if (a := ds.augments.get(t.id)) is not None])

    def show_client(self) -> None:
        """客户端连上或断开了：只改状态那一行。"""
        self.state.setText(self.c.record.status)
        self.btn_reload.setVisible(self.c.game.snapshot.lcu_connected)

    # ------------------------------------------------------------------ 按钮
    def _confirm_clear(self, asking: bool) -> None:
        self._asking = asking
        self.btn_clear.setText("再点一次，清空全部记录" if asking else "清空记录")

    def _clear(self) -> None:
        """清空以后，客户端里翻不到的那些就找不回来了，所以要点两次。"""
        if self._asking:
            self.c.record.clear()
        else:
            self._confirm_clear(True)
