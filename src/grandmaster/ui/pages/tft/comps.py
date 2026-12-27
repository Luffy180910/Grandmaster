"""云顶的阵容页：外服高分段各套阵容的名次。按档位分组，点一套展开。"""

from __future__ import annotations

from itertools import groupby

from PySide6.QtCore import QPoint, Signal
from PySide6.QtWidgets import QHBoxLayout, QVBoxLayout, QWidget

from grandmaster.data.tft import Catalog
from grandmaster.engine.tft.comps import MIN_COMP_GAMES, CompRating
from grandmaster.ui.context import UiContext
from grandmaster.ui.pages.tft.common import CREDIT, RANKED, TftPage
from grandmaster.ui.pages.tft.detail import CompDetail
from grandmaster.ui.widgets.basic import Segmented, clear_layout, link_button, search_box
from grandmaster.ui.widgets.tft.comps import COMP_COLUMNS, CompInfo, CompRow, comp_info
from grandmaster.ui.widgets.tft.fade import Fader
from grandmaster.ui.widgets.tft.table import CHEVRON, ColumnNames, Columns, GroupLabel
from grandmaster.ui.widgets.tft.wording import tier_range
from grandmaster.ui.wording import search_key

STYLES = [("all", "全部"), ("reroll", "赌三星"), ("level", "运营")]
LOW_TIERS = ("C", "D")  # 平均名次在后半的，默认收起来
NOTE = ("平均名次越低越好。{rank}的玩家平均第 {average:.2f} 名，档位是和它比出来的，所以不同段位的名次不能直接比。"
        "同一套阵容里没凑成的对局也算在内。{few}" + RANKED)


def matches(info: CompInfo, query: str) -> bool:
    """搜弈子、羁绊都可以；可换的弈子不算，不然常见的几个会搜出一大片。"""
    key = search_key(query)
    return any(key in search_key(text) for text in (info.title, info.sub, info.tag, *(c.unit.name for c in info.cells if not c.faded)))


class CompEntry(QWidget):
    """列表里的一套：一行，点开下面是详情。"""

    unitClicked = Signal(str)

    def __init__(self, ctx: UiContext, catalog: Catalog, rating: CompRating, info: CompInfo, best: bool = False) -> None:
        super().__init__()
        self.ctx, self.catalog, self.rating, self.info = ctx, catalog, rating, info
        self.row = CompRow(ctx.theme, ctx.icons, catalog, info, best=best)
        self.row.clicked.connect(self.toggle)
        self.detail: CompDetail | None = None  # 点开时才造，几十套一起造会卡
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)
        lay.addWidget(self.row)

    def toggle(self) -> None:
        self.set_opened(not self.row.opened)

    def set_opened(self, on: bool) -> None:
        if on and self.detail is None:
            self.detail = CompDetail(self.ctx, self.catalog, self.rating)
            self.detail.unitClicked.connect(self.unitClicked)
            self.layout().addWidget(self.detail)
        if self.detail is not None:
            self.detail.setVisible(on)
        self.row.set_opened(on)


class TftCompsPage(TftPage):
    unitPicked = Signal(str)  # 在详情里点了一个弈子

    def __init__(self, ctx: UiContext) -> None:
        super().__init__(ctx, "阵容")
        self.low_shown = False
        self.entries: list[CompEntry] = []
        self.fader = Fader(self)
        lay = self.body
        self.search = search_box("搜索弈子或羁绊")
        self.search.textChanged.connect(lambda _text: self._fill())
        self.add_head(self.verdict, self.search)
        self.styles = Segmented(STYLES, "all")
        self.styles.changed.connect(lambda _key: self._fill())
        self.names = ColumnNames(self.theme, Columns(COMP_COLUMNS, tail=CHEVRON), self.styles, indent=GroupLabel.W)
        self.names.hide()
        lay.addSpacing(10)
        lay.addWidget(self.names)
        lay.addLayout(self.groups)

        self.more = link_button("", self._toggle_low)
        self.more.hide()
        more = QHBoxLayout()  # 和阵容名左边对齐
        more.setContentsMargins(GroupLabel.W, 0, 0, 0)
        more.addWidget(self.more)
        more.addStretch(1)
        lay.addLayout(more)
        lay.addSpacing(6)
        self.note = self.add_note(NOTE)
        self.note.hide()
        self.add_note(CREDIT)
        lay.addStretch(1)

    # ------------------------------------------------------------------ 列表
    def refresh(self) -> None:
        """资料或统计数据变了，或者没下载下来。"""
        ready = self.has_stats()
        for w in (self.names, self.note):
            w.setVisible(ready)
        if ready:
            tft = self.c.tft
            few = len(tft.stats.comps) - len(tft.ratings)
            self.note.setText(NOTE.format(rank=tft.stats.rank_label, average=tft.average,
                                          few=f"另有 {few} 套不到 {MIN_COMP_GAMES} 局，没有列出来。" if few else ""))
        self._fill()

    def _fill(self) -> None:
        """按现在的筛选重新排一遍。"""
        opened = {e.info.key for e in self.entries if e.row.opened}
        self.fader.set_rows([])
        clear_layout(self.groups)
        self.entries = []
        self.more.hide()
        catalog = self.c.tft.catalog
        if catalog is None or self.c.tft.stats is None:
            return
        query, style = self.search.text().strip(), self.styles.current
        found = [(r, info) for r in self.c.tft.ratings if style == "all" or r.comp.reroll == (style == "reroll")
                 if matches(info := comp_info(catalog, r), query)]
        low = [r for r, _ in found if r.tier in LOW_TIERS]
        foldable = bool(low) and len(low) < len(found) and not query  # 搜索时全部列出来
        for r, info in found:
            if foldable and not self.low_shown and r.tier in LOW_TIERS:
                continue
            entry = CompEntry(self.ctx, catalog, r, info, best=r is found[0][0])
            entry.unitClicked.connect(self.unitPicked)
            if info.key in opened:  # 后台更新数据时，正在看的那套不收起来
                entry.set_opened(True)
            self.entries.append(entry)
        for tier, group in groupby(self.entries, key=lambda e: e.rating.tier):
            rows = list(group)
            self.add_group(GroupLabel(self.theme, [tier_range(tier, self.c.tft.average), f"{len(rows)} 套"], tier=tier), self.ruled(rows))
        self.fader.set_rows([e.row for e in self.entries])
        self.more.setVisible(foldable)
        self.more.setText("收起 C、D 档的阵容" if self.low_shown else f"再显示 {len(low)} 套 C、D 档的阵容")
        self.names.show_names(bool(found))
        self._show_verdict(found[0][0] if found else None, query, dict(STYLES)[style] if style != "all" else "")

    def _show_verdict(self, best: CompRating | None, query: str, style: str) -> None:
        if best is not None:
            scope = f"带「{query}」的{style}阵容里" if query else f"{style}阵容里" if style else "全部阵容里"
            self.verdict.set_text(f"{best.name}：平均第 {best.avg:.2f} 名", f"{scope}平均名次最好。{self.stats_text()}")
        elif query:
            self.verdict.set_placeholder(f"没有找到带「{query}」的阵容", "可以搜弈子名、羁绊名，或者换一个分类再找。")
        else:
            self.verdict.set_placeholder("这一类暂时没有阵容", "新版本刚出时对局还少，过几天再看。")

    def _toggle_low(self) -> None:
        self.low_shown = not self.low_shown
        self._fill()

    # ------------------------------------------------------------------ 从弈子页跳过来
    def search_unit(self, name: str) -> None:
        """用到他的全部阵容。"""
        self.styles.set_current("all")
        self.search.setText(name)
        self._fill()

    def open_comp(self, key: str) -> None:
        """找到这一套，展开并滚到它。"""
        self.styles.set_current("all")
        self.low_shown = self.low_shown or any(r.comp.key == key and r.tier in LOW_TIERS for r in self.c.tft.ratings)
        self.search.setText("")
        self._fill()
        entry = next((e for e in self.entries if e.info.key == key), None)
        if entry is None:
            return
        entry.set_opened(True)
        self.scroll_to(lambda: entry.mapTo(self, QPoint(0, 0)).y() - 24 if entry in self.entries else 0)
