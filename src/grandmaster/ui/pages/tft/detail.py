"""一套阵容的详情：固定成员、谁带什么、可以换谁。"""

from __future__ import annotations

from PySide6.QtCore import Signal
from PySide6.QtWidgets import QHBoxLayout, QVBoxLayout, QWidget

from grandmaster.data.tft import Catalog
from grandmaster.data.tft.stats import CompUnit
from grandmaster.engine.tft.comps import CompRating
from grandmaster.ui.context import UiContext
from grandmaster.ui.widgets.basic import COLUMN_GAP, label, rule
from grandmaster.ui.widgets.tft.comps import FlexRow, HolderRow, MemberStrip, UnitRow
from grandmaster.ui.widgets.tft.fade import Fader
from grandmaster.ui.widgets.tft.units import UnitCell
from grandmaster.ui.wording import games_text

LATE = "5 费要活到后期才上得了，名次好看不代表更强。"


class CompDetail(QWidget):
    unitClicked = Signal(str)

    def __init__(self, ctx: UiContext, catalog: Catalog, rating: CompRating) -> None:
        super().__init__()
        comp = rating.comp
        kit = (ctx.theme, ctx.icons, catalog)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 4, 0, 28)
        lay.setSpacing(8)
        known = [u for u in comp.units if u.unit in catalog.units]
        core = sorted((u for u in known if u in comp.core), key=lambda u: (catalog.units[u.unit].cost, -u.share))
        lay.addWidget(label(f"固定成员（{games_text(comp.place.n)}，结束时平均 {comp.level:.1f} 级）", "faint"))
        self.members = MemberStrip(*kit, [UnitCell(catalog.units[u.unit], 3 if u.star >= 2.5 else 0) for u in core])
        self.members.unitClicked.connect(self.unitClicked)
        lay.addWidget(self.members)
        lay.addSpacing(10)

        holders = [HolderRow(*kit, UnitCell(catalog.units[u], items=items)) for u, items in comp.items.items()
                   if items and u in catalog.units]
        flex = sorted((u for u in known if u in comp.flex), key=lambda u: -u.share)
        cols = QHBoxLayout()
        cols.setSpacing(COLUMN_GAP)
        cols.addLayout(self._column("谁带什么", holders, "没有固定的带法。"), 3)
        swaps = self._column("可以换的弈子", [self._flex(kit, catalog, u) for u in flex], "成员很固定，没有常换的。", "平均名次")
        if any(catalog.units[u.unit].cost >= 5 for u in flex):
            swaps.insertWidget(swaps.count() - 1, label(LATE, "faint", wrap=True))
        cols.addLayout(swaps, 2)
        lay.addLayout(cols)
        Fader(self).set_rows(self.findChildren(UnitRow))

    @staticmethod
    def _flex(kit: tuple, catalog: Catalog, u: CompUnit) -> FlexRow:
        return FlexRow(*kit, UnitCell(catalog.units[u.unit]), f"{u.share:.0%} 的对局上了", f"{u.avg:.2f}")

    def _column(self, title: str, rows: list[QWidget], empty: str, caption: str = "") -> QVBoxLayout:
        col = QVBoxLayout()
        col.setSpacing(0)
        head = QHBoxLayout()
        head.addWidget(label(title, "faint"), 1)
        if rows and caption:
            head.addWidget(label(caption, "faint"))
        col.addLayout(head)
        col.addSpacing(6)
        col.addWidget(rule())
        col.addSpacing(4)
        for row in rows:
            row.clicked.connect(self.unitClicked)
            col.addWidget(row)
        if not rows:
            col.addSpacing(8)
            col.addWidget(label(empty, "muted", wrap=True))
        col.addStretch(1)
        return col
