"""云顶的装备页：每一类装备从强到弱。"""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QHBoxLayout, QVBoxLayout

from hexaram.engine.tft import ItemStrength, rank_items
from hexaram.ui.context import UiContext
from hexaram.ui.pages.base import Page
from hexaram.ui.pages.tft_comps import CREDIT, NO_STATS
from hexaram.ui.widgets.basic import Segmented, Verdict, clear_layout, label
from hexaram.ui.widgets.tft import StrengthRow

GROUPS = {"crafted": "成装", "artifact": "神器", "radiant": "光明装备", "emblem": "纹章和冠冕"}
NOTE = ("“+0.20 名”是说，同一个弈子带它，比带别的同类装备平均高 0.20 名，所以肉装和输出装可以放在一起比。"
        "头像是最常带它的弈子。石像鬼石板甲这种几乎每局都有人做的，排在后面不等于不能做。")


class TftItemsPage(Page):
    def __init__(self, ctx: UiContext) -> None:
        super().__init__(ctx, "装备")
        self.ranks: dict[str, list[ItemStrength]] = {}
        self.rows: list[StrengthRow] = []
        lay = self.body
        head = QHBoxLayout()
        head.setSpacing(24)
        self.verdict = Verdict(self.theme, "正在读取云顶数据")
        self.tabs = Segmented(list(GROUPS.items()), "crafted")
        self.tabs.changed.connect(self.show_group)
        self.tabs.hide()
        head.addWidget(self.verdict, 1)
        head.addWidget(self.tabs, 0, Qt.AlignTop)
        lay.addLayout(head)
        self.note = label(NOTE, "faint", wrap=True)
        self.note.hide()
        lay.addWidget(self.note)
        self.list_box = QVBoxLayout()
        self.list_box.setSpacing(0)
        lay.addLayout(self.list_box)
        lay.addSpacing(6)
        lay.addWidget(label(CREDIT, "faint", wrap=True))
        lay.addStretch(1)

    def refresh(self) -> None:
        catalog, stats = self.c.tft.catalog, self.c.tft.stats
        if catalog is None:
            return
        self.ranks = rank_items(stats, catalog) if stats else {}
        self.tabs.setVisible(bool(self.ranks))
        self.note.setVisible(bool(self.ranks))
        self.show_group(self.tabs.current)

    def show_group(self, group: str) -> None:
        self.tabs.set_current(group)
        clear_layout(self.list_box)
        self.rows = []
        catalog, ranks = self.c.tft.catalog, self.ranks.get(group, [])
        if catalog is None or not ranks:
            self.verdict.set_placeholder("这一类的对局太少，排不出来" if self.ranks else NO_STATS)
            return
        best = ranks[0]
        self.verdict.set_text(f"{GROUPS[group]}里{catalog.items[best.item].name}最强",
                              f"{self.c.tft.stats.rank_label}，共 {len(ranks)} 件。同一个弈子带它，比带别的{GROUPS[group]}平均高 {best.gain:.2f} 名")
        gains = [r.gain for r in ranks]
        for i, r in enumerate(ranks, 1):
            row = StrengthRow(self.theme, self.icons, catalog, i, r, gains)
            self.list_box.addWidget(row)
            self.rows.append(row)
