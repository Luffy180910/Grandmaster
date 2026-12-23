"""云顶的海克斯页：棱彩、黄金、白银各一份，按主要给什么分组。搜索时三种一起找。

这里没有强度：Riot 的对局数据不含海克斯，能统计的只有自己收集对局的网站，所以给一个链接去它们那里看。
"""

from __future__ import annotations

from PySide6.QtCore import QCollator, QLocale, Qt, QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import QGridLayout, QHBoxLayout

from hexaram.data.tft import AUGMENT_TIERS, Augment
from hexaram.engine.tft_augments import GROUPS, augment_group
from hexaram.ui.context import UiContext
from hexaram.ui.pages.tft.common import CREDIT, TftPage
from hexaram.ui.widgets.basic import Segmented, clear_layout, link_button, search_box
from hexaram.ui.widgets.tft.augments import RARITY, AugmentCell
from hexaram.ui.widgets.tft.table import PAD, GroupLabel
from hexaram.ui.wording import search_key

STRENGTH_URL = "https://metabot.gg/en/TFT/{set_no}/augments"
MAX_FOUND = 60
TIERS = sorted(AUGMENT_TIERS, reverse=True)  # 和大乱斗的海克斯页一个顺序：棱彩、黄金、白银
NOTE = "分组看的是效果里先提到的奖励，个别会分得不准，找不到时直接搜索。"


class TftAugmentsPage(TftPage):
    def __init__(self, ctx: UiContext) -> None:
        super().__init__(ctx, "海克斯")
        self.tier = TIERS[0]
        self.cells: list[AugmentCell] = []
        self._order = QCollator(QLocale(QLocale.Chinese))  # 按拼音排
        lay = self.body
        self.search = search_box("搜索名字或效果")
        self.search.textChanged.connect(lambda _text: self._fill())
        self.add_head(self.verdict, self.search)
        self.tabs = Segmented([(str(t), AUGMENT_TIERS[t]) for t in TIERS], str(self.tier))
        self.tabs.changed.connect(self.show_tier)
        self.btn_strength = link_button("去英文网站 MetaBot.gg 看强度排行")
        self.btn_strength.clicked.connect(lambda: QDesktopServices.openUrl(QUrl(self.strength_url())))
        bar = QHBoxLayout()
        bar.addWidget(self.tabs)
        bar.addStretch(1)
        bar.addWidget(self.btn_strength)
        lay.addSpacing(6)
        lay.addLayout(bar)
        lay.addSpacing(4)
        lay.addLayout(self.groups)
        self.groups.setSpacing(26)
        lay.addSpacing(6)
        self.add_note(NOTE)
        self.add_note(CREDIT)
        lay.addStretch(1)

    def strength_url(self) -> str:
        catalog = self.c.tft.catalog
        return STRENGTH_URL.format(set_no=catalog.set_no if catalog else 19)

    def refresh(self) -> None:
        if self.has_catalog():
            self._fill()

    def show_tier(self, tier: str) -> None:
        """点了一种就是要看整类，把搜索清掉。"""
        self.tier = int(tier)
        self.search.blockSignals(True)
        self.search.clear()
        self.search.blockSignals(False)
        self._fill()

    def _fill(self) -> None:
        catalog, query = self.c.tft.catalog, self.search.text().strip()
        if catalog is None:
            return
        clear_layout(self.groups)
        self.cells = []
        self.tabs.set_current("" if query else str(self.tier))
        everything = sorted(catalog.augments.values(), key=lambda a: self._order.sortKey(a.name))
        if query:
            self._show_found(everything, query)
            return
        rows = [a for a in everything if a.tier == self.tier]
        groups = {a.id: augment_group(a, catalog) for a in rows}
        for key, name in GROUPS.items():
            found = [a for a in rows if groups[a.id] == key]
            if found:
                self._add(GroupLabel(self.theme, [f"{len(found)} 个"], title=name), found)
        self.verdict.set_text(f"{len(rows)} 个{AUGMENT_TIERS[self.tier]}海克斯",
                              "这里只有效果，没有强度：Riot 的对局数据里没有海克斯。")

    def _show_found(self, everything: list[Augment], query: str) -> None:
        """三种一起找，名字对上的排在效果对上的前面。"""
        key = search_key(query)
        named = [a for a in everything if key in search_key(f"{a.name} {a.aka}")]
        found = named + [a for a in everything if a not in named and key in search_key(a.text)]
        if not found or not key:
            self.verdict.set_placeholder(f"没有找到「{query}」", "可以搜名字，也可以搜效果，比如「金币」「纹章」。")
            return
        shown = found[:MAX_FOUND]
        for tier in TIERS:
            rows = [a for a in shown if a.tier == tier]
            if rows:
                tag = GroupLabel(self.theme, [f"{len(rows)} 个"], title=AUGMENT_TIERS[tier], color=f"rarity:{RARITY[tier]}")
                self._add(tag, rows)
        self.verdict.set_text(f"找到 {len(found)} 个海克斯", f"先列 {MAX_FOUND} 个，再多写几个字可以缩小范围。" if len(found) > MAX_FOUND else "")

    def _add(self, tag: GroupLabel, rows: list[Augment]) -> None:
        """一行放两个，从左到右、从上到下看。"""
        grid = QGridLayout()
        grid.setContentsMargins(PAD, 0, 0, 0)
        grid.setHorizontalSpacing(28)
        grid.setVerticalSpacing(14)
        for col in (0, 1):
            grid.setColumnStretch(col, 1)
        same: dict[str, list[Augment]] = {}  # 「金字塔骗局」等级 3 到 8 效果一样，写成一格
        for a in rows:
            same.setdefault(a.text, []).append(a)
        cells = [AugmentCell(self.theme, self.icons, group) for group in same.values()]
        for i, cell in enumerate(cells):
            grid.addWidget(cell, i // 2, i % 2, Qt.AlignTop)
        self.cells += cells
        self.add_group(tag, grid)
