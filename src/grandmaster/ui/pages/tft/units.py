"""云顶的弈子页：按费用排的头像墙，点一个看他的装备、哪些阵容用他、星级和技能。"""

from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QHBoxLayout, QVBoxLayout, QWidget

from grandmaster.data.tft import Catalog, Unit
from grandmaster.data.tft.stats import UnitRecord
from grandmaster.engine.tft.comps import ItemRating, rate_builds, rate_items
from grandmaster.ui.context import UiContext
from grandmaster.ui.pages.base import Page
from grandmaster.ui.pages.tft.common import CREDIT, RANKED, TftPage
from grandmaster.ui.widgets.basic import (
    COLUMN_GAP,
    TEXT_WIDTH,
    Figures,
    Verdict,
    clear_layout,
    label,
    link_button,
    rule,
    search_box,
)
from grandmaster.ui.widgets.gear import Gear, GearRow, GearSetRow
from grandmaster.ui.widgets.icons import Portrait
from grandmaster.ui.widgets.tft.comps import COMP_COLUMNS, CompRow, comp_info
from grandmaster.ui.widgets.tft.fade import Fader
from grandmaster.ui.widgets.tft.table import ColumnNames, Columns
from grandmaster.ui.widgets.tft.units import UnitWall, WallUnit
from grandmaster.ui.widgets.tft.wording import gain_text
from grandmaster.ui.wording import games_text

ARTIFACT, RADIANT = 6, 3
STARS = {1: "一星", 2: "二星", 3: "三星"}
MIN_STAR_GAMES = 100
TOP_COMPS = 4  # 详情里只列几套，其余去阵容页看
NOTE = ("“+0.20 名”是说，和这个弈子常带的同类装备相比，平均名次高 0.20 名。只列常做的："
        "少见的装备往往是后期顺手挂上去的，名次好看不代表它强。" + RANKED)


class TftUnitsPage(TftPage):
    compPicked = Signal(str)  # 点了一套用到这个弈子的阵容
    compsSearched = Signal(str)  # 去阵容页看用到他的全部阵容
    backTo = Signal(object)  # 回到点过来的那一页（Page）

    def __init__(self, ctx: UiContext) -> None:
        super().__init__(ctx, "弈子", max_width=1280)
        self.current: str | None = None
        self._origin: Page | None = None  # 从哪一页点过来的
        self._wall_scroll = 0
        lay = self.body
        self.wall_box = QWidget()
        box = QVBoxLayout(self.wall_box)
        box.setContentsMargins(0, 0, 0, 0)
        box.setSpacing(18)
        head = QHBoxLayout()
        head.setSpacing(24)
        self.search = search_box("搜索弈子或羁绊，按回车打开")
        head.addWidget(self.verdict, 1)
        head.addWidget(self.search, 0, Qt.AlignTop)
        box.addLayout(head)
        box.addWidget(self.retry, 0, Qt.AlignLeft)
        self.wall = UnitWall(self.theme, self.icons)
        self.wall.setAccessibleName("全部弈子，按费用分组")
        self.wall.clicked.connect(self.open_unit)
        self.search.textChanged.connect(self.wall.set_query)
        self.search.returnPressed.connect(self._open_first)
        box.addWidget(self.wall)
        lay.addWidget(self.wall_box)

        self.detail_box = QWidget()
        self.detail_box.setMaximumWidth(1000)
        self.detail_box.hide()
        self.detail = QVBoxLayout(self.detail_box)
        self.detail.setContentsMargins(0, 0, 0, 0)
        self.detail.setSpacing(16)
        lay.addWidget(self.detail_box)
        self.add_note(CREDIT)
        lay.addStretch(1)

    # ------------------------------------------------------------------ 弈子墙
    def refresh(self) -> None:
        if not self.has_catalog():
            return
        catalog, stats = self.c.tft.catalog, self.c.tft.stats
        records = stats.units if stats else {}
        rows = []
        for u in catalog.units.values():
            r = records.get(u.id)
            traits = "、".join(catalog.traits[t].name for t in u.traits if t in catalog.traits)
            detail = f"平均第 {r.place.avg:.2f} 名，{games_text(r.place.n)}" if r else ""
            rows.append((r.place.avg if r else 9.0, WallUnit(u.id, u.name, traits, u.cost, r.place.n if r else 0, u.icon, detail)))
        # 墙按费用分组，同一费用里保持这里给的顺序：名次好的在前面
        self.wall.set_champions([cell for _, cell in sorted(rows, key=lambda x: (x[0], x[1].name))])
        self.verdict.set_text(f"{len(rows)} 个弈子" + ("，同费用里名次好的在前面" if stats else ""),
                              "点一个头像，看它带什么装备、哪些阵容会用它。")
        if self.current:
            self.open_unit(self.current, self._origin)

    def _open_first(self) -> None:
        unit = self.wall.first_match()
        if unit is not None:
            self.open_unit(unit.id)

    def show_wall(self) -> None:
        self.current = None
        self.detail_box.hide()
        self.wall_box.show()
        self.scroll_to(lambda: self._wall_scroll)

    def _go_back(self) -> None:
        origin = self._origin
        self.show_wall()
        if origin is not None:
            self.backTo.emit(origin)

    # ------------------------------------------------------------------ 详情
    def open_unit(self, unit_id: str, origin: Page | None = None) -> None:
        """origin：从哪一页点过来的，返回时回那边。"""
        catalog, stats = self.c.tft.catalog, self.c.tft.stats
        unit = catalog.units.get(unit_id) if catalog else None
        if unit is None:
            self.show_wall()
            return
        area = self.scroll_area()
        if self.current is None and area is not None:
            self._wall_scroll = area.verticalScrollBar().value()
        if unit_id != self.current:  # 后台更新数据时会重画正在看的弈子，那时不要把页面拉回顶上
            self.scroll_to(lambda: 0)
        self.current, self._origin = unit_id, origin
        clear_layout(self.detail)
        back = f"← 回到{origin.name}" if origin is not None else "← 全部弈子"
        self.detail.addWidget(link_button(back, self._go_back), 0, Qt.AlignLeft)
        record = stats.units.get(unit_id) if stats else None
        self.detail.addWidget(self._header(catalog, unit, record))
        if record is None:
            self.detail.addWidget(label("没有它的统计数据，没法比较装备。", "muted", wrap=True))
        else:
            self._gear(catalog, record)
            self._comps(catalog, unit)
            self._special(catalog, record)
            self.detail.addWidget(label(NOTE, "faint", wrap=True))
        self.wall_box.hide()
        self.detail_box.show()

    def _header(self, catalog: Catalog, u: Unit, record: UnitRecord | None) -> QWidget:
        box = QWidget()
        lay = QVBoxLayout(box)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(14)
        top = QHBoxLayout()
        top.setSpacing(18)
        icon = Portrait(self.theme, self.icons, 72)
        icon.set_icon(u.icon, u.name)
        top.addWidget(icon)
        title = Verdict(self.theme, "")
        traits = "、".join(catalog.traits[t].name for t in u.traits if t in catalog.traits)
        title.set_text(u.name, f"{u.cost} 费，{u.role}，{traits}" + (f"。{games_text(record.place.n)}上过" if record else ""))
        top.addWidget(title, 1, Qt.AlignVCenter)
        if record is not None:
            p = record.place
            main = [(f"{p.avg:.2f}", "平均名次"), (f"{p.top4:.0%}", "前四率"), (f"{p.win:.0%}", "第一率")]
            stars = [(f"{s.avg:.2f}", STARS[k]) for k, s in sorted(record.stars.items()) if k in STARS and s.n >= MIN_STAR_GAMES]
            top.addWidget(Figures(self.theme, main + stars))
        lay.addLayout(top)
        skill = label(f"{u.skill}：{u.skill_text}", "muted", wrap=True)
        skill.setMaximumWidth(TEXT_WIDTH)
        lay.addWidget(skill)
        return box

    def _pair(self, left: tuple[str, list[QWidget]], right: tuple[str, list[QWidget]]) -> None:
        """左右两栏，各有标题。只有一边有内容时占左边。"""
        sides = [s for s in (left, right) if s[1]]
        if not sides:
            return
        box = QWidget()
        cols = QHBoxLayout(box)
        cols.setContentsMargins(0, 10, 0, 0)
        cols.setSpacing(COLUMN_GAP)
        for title, rows in sides:
            col = QVBoxLayout()
            col.setSpacing(0)
            col.addWidget(label(title, "section"))
            col.addSpacing(8)
            col.addWidget(rule())
            for w in rows:
                col.addWidget(w)
            col.addStretch(1)
            cols.addLayout(col, 1)
        if len(sides) == 1:
            cols.addWidget(QWidget(), 1)  # 占住右边一栏，左边才和上面的对齐
        self.detail.addWidget(box)

    def _gear(self, catalog: Catalog, record: UnitRecord) -> None:
        items, builds = rate_items(record, catalog)[:8], rate_builds(record, catalog)[:6]
        self._pair(("带什么装备", [self._item(catalog, r) for r in items]), ("三件怎么搭", self._builds(catalog, builds)))
        if not items and not builds:
            self.detail.addWidget(label("带装备的对局太少，没有可以比较的装备。", "muted", wrap=True))

    def _special(self, catalog: Catalog, record: UnitRecord) -> None:
        self._pair(("神器", [self._item(catalog, r) for r in rate_items(record, catalog, (ARTIFACT,))[:4]]),
                   ("光明装备", [self._item(catalog, r) for r in rate_items(record, catalog, (RADIANT,))[:4]]))

    def _tip(self, catalog: Catalog, r: ItemRating) -> str:
        names = " + ".join(catalog.items[i].name for i in r.items)
        return f"{names}\n平均第 {r.place.avg:.2f} 名，前四率 {r.place.top4:.0%}，{games_text(r.place.n)}"

    def _item(self, catalog: Catalog, r: ItemRating) -> GearRow:
        it = catalog.items[r.items[0]]
        row = GearRow(self.theme, self.icons, Gear(it.name, it.icon), f"{r.share:.0%} 带", gain_text(r.gain), r.gain, value_w=78)
        row.setToolTip(self._tip(catalog, r))
        return row

    def _builds(self, catalog: Catalog, rows: list[ItemRating]) -> list[QWidget]:
        out: list[QWidget] = []
        for i, r in enumerate(rows):
            if i:
                out.append(rule())
            gears = [Gear(catalog.items[k].name, catalog.items[k].icon) for k in r.items]
            row = GearSetRow(self.theme, self.icons, gears, gain_text(r.gain), f"{r.share:.0%} 这样带", i == 0, r.gain, 96)
            row.setToolTip(self._tip(catalog, r))
            out.append(row)
        return out

    def _comps(self, catalog: Catalog, u: Unit) -> None:
        """哪些阵容用到它：当主 C 的在前面，点一下去阵容页看详情。"""
        users = [r for r in self.c.tft.ratings if any(x.unit == u.id for x in r.comp.core)]
        if not users:
            return
        users.sort(key=lambda r: (u.id not in r.comp.carries, r.avg))
        box = QWidget()
        lay = QVBoxLayout(box)
        lay.setContentsMargins(0, 10, 0, 0)
        lay.setSpacing(0)
        lay.addWidget(ColumnNames(self.theme, Columns(COMP_COLUMNS), label("哪些阵容用它", "section")))
        rows = []
        for r in users[:TOP_COMPS]:
            lay.addWidget(rule())
            row = CompRow(self.theme, self.icons, catalog, comp_info(catalog, r), show_badge=True)
            row.clicked.connect(lambda key=r.comp.key: self.compPicked.emit(key))
            lay.addWidget(row)
            rows.append(row)
        Fader(box).set_rows(rows)
        if len(users) > TOP_COMPS:
            more = link_button(f"在阵容页看全部 {len(users)} 套", lambda: self.compsSearched.emit(u.name))
            lay.addSpacing(4)
            lay.addWidget(more, 0, Qt.AlignLeft)
        self.detail.addWidget(box)
