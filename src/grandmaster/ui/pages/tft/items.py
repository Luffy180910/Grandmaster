"""云顶的装备页：每一类装备从强到弱，按档位分组。搜索时四类一起找。"""

from __future__ import annotations

from itertools import groupby

from PySide6.QtCore import Signal

from grandmaster.data.tft import Catalog
from grandmaster.engine.tft.comps import ItemStrength, rank_items
from grandmaster.ui.context import UiContext
from grandmaster.ui.pages.tft.common import CREDIT, RANKED, TftPage
from grandmaster.ui.widgets.basic import Segmented, clear_layout, search_box
from grandmaster.ui.widgets.tft.items import ITEM_COLUMNS, StrengthRow
from grandmaster.ui.widgets.tft.table import ColumnNames, GroupLabel
from grandmaster.ui.widgets.tft.wording import gain_range
from grandmaster.ui.wording import search_key

KINDS = {"crafted": "成装", "artifact": "神器", "radiant": "光明装备", "emblem": "纹章和冠冕"}
NOTE = ("“+0.20 名”是说，同一个弈子带它，比带别的同类装备平均高 0.20 名，所以肉装和输出装可以放在一起比。"
        "石像鬼石板甲这种几乎每局都有人做的，排在后面不等于不能做。" + RANKED)


class TftItemsPage(TftPage):
    unitPicked = Signal(str)  # 点了一个常带它的弈子

    def __init__(self, ctx: UiContext) -> None:
        super().__init__(ctx, "装备")
        self.kind = "crafted"
        self.ranks: dict[str, list[ItemStrength]] = {}
        self.rows: list[StrengthRow] = []
        lay = self.body
        self.search = search_box("搜索装备或散件")
        self.search.textChanged.connect(lambda _text: self._fill())
        self.add_head(self.verdict, self.search)
        self.tabs = Segmented(list(KINDS.items()), self.kind)
        self.tabs.changed.connect(self.show_kind)
        self.names = ColumnNames(self.theme, ITEM_COLUMNS, self.tabs, indent=GroupLabel.W)
        self.names.hide()
        lay.addSpacing(10)
        lay.addWidget(self.names)
        lay.addLayout(self.groups)
        lay.addSpacing(6)
        self.note = self.add_note(NOTE)
        self.note.hide()
        self.add_note(CREDIT)
        lay.addStretch(1)

    def refresh(self) -> None:
        ready, tft = self.has_stats(), self.c.tft
        self.ranks = rank_items(tft.stats, tft.catalog) if ready else {}
        for w in (self.names, self.note):
            w.setVisible(ready)
        self._fill()

    def show_kind(self, kind: str) -> None:
        """点了一类就是要看整类，把搜索清掉。"""
        self.kind = kind
        self.search.blockSignals(True)
        self.search.clear()
        self.search.blockSignals(False)
        self._fill()

    def _fill(self) -> None:
        clear_layout(self.groups)
        self.rows = []
        catalog, query = self.c.tft.catalog, self.search.text().strip()
        if catalog is None or self.c.tft.stats is None:
            return
        self.tabs.set_current("" if query else self.kind)
        self._show_found(catalog, query) if query else self._show_ranking(catalog)
        self.names.show_names(bool(self.rows))

    def _show_ranking(self, catalog: Catalog) -> None:
        name, ranks = KINDS[self.kind], self.ranks.get(self.kind, [])
        if not ranks:
            self.verdict.set_placeholder(f"{name}的对局太少，还排不出来", "新版本刚出时对局还少，过几天再看。")
            return
        for tier, group in groupby(ranks, key=lambda r: r.tier):
            rows = list(group)
            self._add(catalog, GroupLabel(self.theme, [gain_range(tier), f"{len(rows)} 件"], tier=tier), rows, self.kind)
        best = ranks[0]
        self.verdict.set_text(f"{name}里{catalog.items[best.item].name}最强",
                              f"同一个弈子带它，比带别的{name}平均高 {best.gain:.2f} 名。{self.stats_text()}")

    def _show_found(self, catalog: Catalog, query: str) -> None:
        """名字对得上的，和用这个散件合成的。各类之间不能比强弱，所以分开列。"""
        key, total = search_key(query), 0
        for kind, name in KINDS.items():
            found = [r for r in self.ranks.get(kind, []) if key in search_key(self._names(catalog, r.item))]
            if found:
                self._add(catalog, GroupLabel(self.theme, [f"{len(found)} 件"], title=name), found, kind, show_badge=True)
                total += len(found)
        if total:
            self.verdict.set_text(f"找到 {total} 件装备", "名字里有它的，和用它合成的。档位和名次还是和同一类装备比。")
        else:
            self.verdict.set_placeholder(f"没有找到「{query}」", "可以搜装备名，或者散件名，比如「反曲之弓」。")

    @staticmethod
    def _names(catalog: Catalog, item: str) -> str:
        it = catalog.items[item]
        return " ".join([it.name, *(catalog.items[r].name for r in it.recipe if r in catalog.items)])

    def _add(self, catalog: Catalog, tag: GroupLabel, ranks: list[ItemStrength], kind: str, show_badge: bool = False) -> None:
        gains = [r.gain for r in self.ranks[kind]]
        rows = [StrengthRow(self.theme, self.icons, catalog, r, gains, show_badge, best=not show_badge and r is self.ranks[kind][0])
                for r in ranks]
        for row in rows:
            row.unitClicked.connect(self.unitPicked)
        self.rows += rows
        self.add_group(tag, self.ruled(rows))
