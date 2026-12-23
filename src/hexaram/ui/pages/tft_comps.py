"""云顶的阵容页：外服高分段各套阵容的名次，点开看谁带什么装备、哪些弈子可以换。"""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QHBoxLayout, QVBoxLayout, QWidget

from hexaram.data.tft import Catalog
from hexaram.data.tft.stats import SOURCE_LABEL
from hexaram.engine.tft import MIN_COMP_GAMES, CompRating, average_place, rate_comps
from hexaram.ui.context import UiContext
from hexaram.ui.pages.base import Page
from hexaram.ui.widgets.basic import Verdict, clear_layout, label, rule
from hexaram.ui.widgets.tft import CompRow, UnitCell
from hexaram.ui.wording import games_text

NOTE = ("平均名次越低越好。{rank}的玩家平均第 {base:.2f} 名，档位是和它比出来的，所以不同段位的名次不能直接对比。"
        "同一套阵容里没凑成的对局也算在内。{few}数据来自韩服、欧服、美服的排位，国服环境可能不一样。")
NO_STATS = "统计数据没有下载下来。检查一下网络，或者在设置里点「更新云顶数据」"
CREDIT = (f"统计：{SOURCE_LABEL}。弈子、装备和海克斯资料：国服官网 lol.qq.com/tft。"
          "海斗助手没有得到 Riot Games 的认可，也不代表它的观点。")


class TftCompsPage(Page):
    def __init__(self, ctx: UiContext) -> None:
        super().__init__(ctx, "阵容")
        self.ratings: list[CompRating] = []
        self.rows: list[CompRow] = []
        lay = self.body
        self.verdict = Verdict(self.theme, "正在读取云顶数据")
        lay.addWidget(self.verdict)
        self.note = label("", "faint", wrap=True)
        self.note.hide()
        lay.addWidget(self.note)
        self.list_box = QVBoxLayout()
        self.list_box.setSpacing(0)
        lay.addLayout(self.list_box)
        lay.addSpacing(6)
        lay.addWidget(label(CREDIT, "faint", wrap=True))
        lay.addStretch(1)

    def refresh(self) -> None:
        """资料或统计数据变了。"""
        catalog, stats = self.c.tft.catalog, self.c.tft.stats
        if catalog is None:
            return
        clear_layout(self.list_box)
        self.rows = []
        self.ratings = rate_comps(stats, catalog) if stats else []
        self.note.setVisible(bool(self.ratings))
        if not self.ratings:
            self.verdict.set_placeholder(NO_STATS)
            return
        few = len(stats.comps) - len(self.ratings)
        self.note.setText(NOTE.format(rank=stats.rank_label, base=average_place(stats),
                                      few=f"另有 {few} 套不到 {MIN_COMP_GAMES} 局，没有列出来。" if few else ""))
        best = self.ratings[0]
        self.verdict.set_text(f"{best.name}：平均第 {best.avg:.2f} 名",
                              f"{stats.rank_label}平均名次最好的阵容。{stats.patch} 版本，{games_text(stats.games)}，更新于 {stats.updated[:10]}")
        for r in self.ratings:
            p = r.comp.place
            self._add(CompRow(self.theme, self.icons, catalog, r.tier, r.name, "赌三星" if r.comp.reroll else "",
                              self._cells(catalog, r), [(f"{r.avg:.2f}", "平均名次"), (f"{p.top4:.0%}", "前四率"),
                                                        (f"{p.win:.0%}", "第一率"), (f"{r.comp.share:.1%}", "选用率")]), catalog, r)

    @staticmethod
    def _cells(catalog: Catalog, r: CompRating) -> list[UnitCell]:
        units = [u for u in (*r.comp.core, *r.comp.flex) if u.unit in catalog.units]
        core = {u.unit for u in r.comp.core}
        units.sort(key=lambda u: (u.unit not in core, u.unit not in r.comp.carries, -catalog.units[u.unit].cost, -u.share))
        return [UnitCell(catalog.units[u.unit], 3 if u.star >= 2.5 else 0, r.comp.items.get(u.unit, ()), u.unit not in core)
                for u in units]

    # ------------------------------------------------------------------ 展开
    def _add(self, row: CompRow, catalog: Catalog, rating: CompRating) -> None:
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
                detail.append(self._detail(catalog, rating))
                holder.addWidget(detail[0])
                detail[0].hide()
            row.set_opened(detail[0].isHidden())
            detail[0].setVisible(row.opened)

        row.clicked.connect(toggle)

    @staticmethod
    def _detail(catalog: Catalog, rating: CompRating) -> QWidget:
        comp = rating.comp
        name = lambda uid: catalog.units[uid].name  # noqa: E731
        box = QWidget()
        lay = QHBoxLayout(box)
        lay.setContentsMargins(52, 4, 0, 22)
        lay.setSpacing(40)

        def column(title: str, lines: list[str]) -> None:
            col = QVBoxLayout()
            col.setSpacing(6)
            col.addWidget(label(title, "section"))
            for text in lines:
                col.addWidget(label(text, wrap=True))
            col.addStretch(1)
            lay.addLayout(col, 1)

        wearing = [f"{name(u)}：" + "、".join(catalog.items[i].name for i in items if i in catalog.items)
                   for u, items in comp.items.items() if u in catalog.units and items]
        column("最常见的带法", wearing or ["没有固定的带法"])
        stars = [name(u.unit) for u in comp.core if u.star >= 2.5 and u.unit in catalog.units]
        flex = sorted((u for u in comp.flex if u.unit in catalog.units), key=lambda u: u.avg)
        column("可以换的弈子", [f"{name(u.unit)}：{u.share:.0%} 的对局上了，平均第 {u.avg:.2f} 名" for u in flex] or ["成员很固定"])
        column("节奏", [f"结束时平均 {comp.level:.1f} 级", *([f"三星：{'、'.join(stars)}"] if stars else [])])
        return box


__all__ = ["CREDIT", "NO_STATS", "TftCompsPage"]
