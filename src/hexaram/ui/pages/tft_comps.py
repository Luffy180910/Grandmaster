"""云顶的阵容页：外服高分段的实际表现，和国服官方推荐阵容（带站位）。"""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QHBoxLayout, QVBoxLayout, QWidget

from hexaram.data.tft import Catalog, Lineup
from hexaram.data.tft.stats import SOURCE_LABELS
from hexaram.engine.tft import CompRating, lineup_results, rate_comps
from hexaram.ui.context import UiContext
from hexaram.ui.pages.base import Page
from hexaram.ui.widgets.basic import Segmented, Verdict, clear_layout, label, rule
from hexaram.ui.widgets.tft import Board, CompRow, UnitCell
from hexaram.ui.wording import games_text

STATS, OFFICIAL = "stats", "official"
NOTES = {
    STATS: "平均名次越低越好，全体玩家的平均是 4.5。同一套阵容里没凑成的对局也算在内。"
           "数据来自韩服、欧服、美服大师以上的排位，国服环境可能不一样。",
    OFFICIAL: "左边的评级是阵容作者自己评的，不是胜率。右边是外服高分段里最接近的那套阵容的实际名次。",
}


class TftCompsPage(Page):
    def __init__(self, ctx: UiContext) -> None:
        super().__init__(ctx, "阵容")
        self.view = STATS
        self.ratings: list[CompRating] = []
        self.rows: list[CompRow] = []
        lay = self.body
        head = QHBoxLayout()
        head.setSpacing(24)
        self.verdict = Verdict(self.theme, "正在读取云顶数据")
        self.tabs = Segmented([(STATS, "外服表现"), (OFFICIAL, "官方推荐")], STATS)
        self.tabs.changed.connect(self.show_view)
        head.addWidget(self.verdict, 1)
        head.addWidget(self.tabs, 0, Qt.AlignTop)
        lay.addLayout(head)
        self.note = label("", "faint", wrap=True)
        lay.addWidget(self.note)
        self.list_box = QVBoxLayout()
        self.list_box.setSpacing(0)
        lay.addLayout(self.list_box)
        lay.addSpacing(6)
        self.credit = label("", "faint", wrap=True)
        lay.addWidget(self.credit)
        lay.addStretch(1)

    def refresh(self) -> None:
        """资料或统计数据变了。"""
        tft = self.c.tft
        if tft.catalog is None:
            return
        self.ratings = rate_comps(tft.stats, tft.catalog) if tft.stats else []
        self.tabs.setVisible(bool(self.ratings))
        self.show_view(self.view if self.ratings else OFFICIAL)

    def show_view(self, view: str) -> None:
        self.view = view
        self.tabs.set_current(view)
        clear_layout(self.list_box)
        self.rows = []
        catalog, stats = self.c.tft.catalog, self.c.tft.stats
        if catalog is None:
            return
        self.note.setText(NOTES[view])
        if view == STATS:
            self._show_stats(catalog)
        else:
            self._show_official(catalog)
        credit = [f"阵容统计：{SOURCE_LABELS[stats.source]}"] if stats else []
        credit.append("弈子资料和推荐阵容：国服官网 lol.qq.com/tft，推荐阵容归各位作者")
        self.credit.setText("。".join(credit) + "。海斗助手没有得到 Riot Games 的认可，也不代表它的观点。")

    # ------------------------------------------------------------------ 两种列表
    def _show_stats(self, catalog: Catalog) -> None:
        best = self.ratings[0]
        stats = self.c.tft.stats
        self.verdict.set_text(f"{best.name}：平均第 {best.avg:.2f} 名",
                              f"外服高分段平均名次最好的阵容。{stats.patch} 版本，{games_text(stats.games)}，更新于 {stats.updated[:10]}")
        for r in self.ratings:
            p = r.comp.place
            row = CompRow(self.theme, self.icons, catalog, r.tier, r.name, "赌三星" if r.comp.reroll else "",
                          self._cells(catalog, r), [(f"{r.avg:.2f}", "平均名次"), (f"{p.top4:.0%}", "前四率"),
                                                    (f"{p.win:.0%}", "第一率"), (f"{r.comp.share:.1%}", "选用率")])
            self._add(row, catalog, r.lineup)

    @staticmethod
    def _cells(catalog: Catalog, r: CompRating) -> list[UnitCell]:
        units = [u for u in (*r.comp.core, *r.comp.flex) if u.unit in catalog.units]
        core = {u.unit for u in r.comp.core}
        units.sort(key=lambda u: (u.unit not in core, u.unit not in r.comp.carries, -catalog.units[u.unit].cost, -u.share))
        return [UnitCell(catalog.units[u.unit], 3 if u.star >= 2.5 else 0, r.comp.items.get(u.unit, ()), u.unit not in core)
                for u in units]

    def _show_official(self, catalog: Catalog) -> None:
        results = lineup_results(self.ratings, catalog, self.c.tft.stats) if self.ratings else {}
        self.verdict.set_text(f"{len(catalog.lineups)} 套官方推荐阵容", f"国服 S{catalog.set_no}，点开看站位和打法")
        for l in catalog.lineups:
            cells = [UnitCell(catalog.units[s.unit], 0, s.items) for s in
                     sorted(l.final, key=lambda s: (not s.carry, -len(s.items), -catalog.units[s.unit].cost))]
            r = results.get(l.id)
            numbers = [(f"{r.avg:.2f}", "外服名次"), (r.tier, "外服档位")] if r else [("—", "外服少见")]
            self._add(CompRow(self.theme, self.icons, catalog, l.grade or "?", l.name, l.author, cells, numbers), catalog, l)

    # ------------------------------------------------------------------ 展开
    def _add(self, row: CompRow, catalog: Catalog, lineup: Lineup | None) -> None:
        if self.rows:
            self.list_box.addWidget(rule())
        box = QWidget()  # 用控件而不是布局装：换列表时才能整个清掉
        holder = QVBoxLayout(box)
        holder.setContentsMargins(0, 0, 0, 0)
        holder.setSpacing(0)
        holder.addWidget(row)
        self.list_box.addWidget(box)
        self.rows.append(row)
        detail: list[QWidget] = []

        def toggle() -> None:
            if not detail:  # 点开时才造，几十套一起造会卡
                detail.append(self._detail(catalog, lineup))
                holder.addWidget(detail[0])
                detail[0].hide()
            row.set_opened(detail[0].isHidden())
            detail[0].setVisible(row.opened)

        row.clicked.connect(toggle)

    def _detail(self, catalog: Catalog, lineup: Lineup | None) -> QWidget:
        box = QWidget()
        lay = QHBoxLayout(box)
        lay.setContentsMargins(52, 4, 0, 22)
        lay.setSpacing(32)
        if lineup is None:
            lay.addWidget(label("官方推荐里没有相近的阵容，所以没有站位可以参考。", "muted", wrap=True))
            return box
        lay.addWidget(Board(self.theme, self.icons, catalog, lineup), 0, Qt.AlignTop)
        side = QVBoxLayout()
        side.setSpacing(8)
        side.addWidget(label(f"站位参考「{lineup.name.strip('【】')}」", "section", wrap=True))
        side.addWidget(label(f"作者：{lineup.author}，{lineup.updated[:10]}", "faint", wrap=True))
        facts = []
        if lineup.augments:
            facts.append("强化符文：" + "、".join(catalog.augments[a].name for a in lineup.augments))
        if lineup.component_order:
            facts.append("抢装顺序：" + " → ".join(catalog.items[i].name for i in lineup.component_order))
        if lineup.early:
            facts.append("前期：" + "、".join(dict.fromkeys(catalog.units[s.unit].name for s in lineup.early)))
        for text in facts:
            side.addWidget(label(text, wrap=True))
        for title, text in lineup.tips[:3]:
            side.addWidget(label(f"{title}：{text}", "muted", wrap=True))
        side.addStretch(1)
        lay.addLayout(side, 1)
        return box


__all__ = ["OFFICIAL", "STATS", "TftCompsPage"]
