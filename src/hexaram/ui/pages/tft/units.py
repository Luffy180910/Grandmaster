"""云顶的弈子页：按费用排的蜂窝墙，点一个看他的装备、星级和技能。"""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QHBoxLayout, QLineEdit, QPushButton, QVBoxLayout, QWidget

from hexaram.data.tft import Catalog, Unit
from hexaram.engine.tft import ItemRating, rate_builds, rate_items
from hexaram.ui.context import UiContext
from hexaram.ui.pages.base import Page
from hexaram.ui.widgets.basic import Verdict, clear_layout, label
from hexaram.ui.widgets.icons import HexIcon
from hexaram.ui.widgets.tft.items import RatingRow
from hexaram.ui.widgets.tft.units import UnitWall, WallUnit
from hexaram.ui.wording import games_text

ARTIFACT, RADIANT = 6, 3


class TftUnitsPage(Page):
    def __init__(self, ctx: UiContext) -> None:
        super().__init__(ctx, "弈子", max_width=1280)
        self.current: str | None = None
        lay = self.body
        self.wall_box = QWidget()
        box = QVBoxLayout(self.wall_box)
        box.setContentsMargins(0, 0, 0, 0)
        box.setSpacing(16)
        head = QHBoxLayout()
        head.setSpacing(24)
        self.verdict = Verdict(self.theme, "正在读取云顶数据")
        self.search = QLineEdit()
        self.search.setPlaceholderText("搜索弈子或羁绊")
        self.search.setClearButtonEnabled(True)
        self.search.setFixedWidth(220)
        head.addWidget(self.verdict, 1)
        head.addWidget(self.search, 0, Qt.AlignTop)
        box.addLayout(head)
        self.wall = UnitWall(self.theme, self.icons)
        self.wall.setAccessibleName("全部弈子，按费用分组")
        self.wall.clicked.connect(self.open_unit)
        self.search.textChanged.connect(self.wall.set_query)
        self.search.returnPressed.connect(self._open_first)
        box.addWidget(self.wall)
        lay.addWidget(self.wall_box)

        self.detail_box = QWidget()
        self.detail_box.hide()
        self.detail = QVBoxLayout(self.detail_box)
        self.detail.setContentsMargins(0, 0, 0, 0)
        self.detail.setSpacing(14)
        lay.addWidget(self.detail_box)
        lay.addStretch(1)

    def refresh(self) -> None:
        catalog, stats = self.c.tft.catalog, self.c.tft.stats
        if catalog is None:
            return
        cells = []
        for u in sorted(catalog.units.values(), key=lambda u: (u.cost, u.name)):
            record = stats.units.get(u.id) if stats else None
            traits = "、".join(catalog.traits[t].name for t in u.traits if t in catalog.traits)
            detail = f"平均第 {record.place.avg:.2f} 名，{games_text(record.place.n)}" if record else ""
            cells.append(WallUnit(u.id, u.name, traits, u.cost, record.place.n if record else 0, u.icon, detail))
        # 墙自己会按 win_rate 从高到低排；同一费用里保持原来的顺序，不同费用由 groups() 分开
        self.wall.set_champions(cells)
        self.verdict.set_text(f"{len(cells)} 个弈子", "点一个头像，看它适合带什么装备")
        if self.current:
            self.open_unit(self.current)

    def _open_first(self) -> None:
        unit = self.wall.first_match()
        if unit is not None:
            self.open_unit(unit.id)

    def show_wall(self) -> None:
        self.current = None
        self.detail_box.hide()
        self.wall_box.show()

    def open_unit(self, unit_id: str) -> None:
        catalog, stats = self.c.tft.catalog, self.c.tft.stats
        unit = catalog.units.get(unit_id) if catalog else None
        if unit is None:
            self.show_wall()
            return
        self.current = unit_id
        clear_layout(self.detail)
        back = QPushButton("← 全部弈子")
        back.setProperty("kind", "link")
        back.setCursor(Qt.PointingHandCursor)
        back.clicked.connect(self.show_wall)
        self.detail.addWidget(back, 0, Qt.AlignLeft)
        self.detail.addWidget(self._header(catalog, unit))
        body = QWidget()
        cols = QHBoxLayout(body)
        cols.setContentsMargins(0, 8, 0, 0)
        cols.setSpacing(44)
        left, right = QVBoxLayout(), QVBoxLayout()
        for col in (left, right):
            col.setSpacing(0)
        record = stats.units.get(unit_id) if stats else None
        if record is not None:
            self._ratings(left, catalog, "成装", rate_items(record, catalog)[:10])
            self._ratings(right, catalog, "三件套", rate_builds(record, catalog)[:6])
            self._ratings(right, catalog, "神器", rate_items(record, catalog, (ARTIFACT,))[:4])
            self._ratings(right, catalog, "光明装备", rate_items(record, catalog, (RADIANT,))[:4])
        if not left.count():
            left.addWidget(label("带装备的对局太少，没有可以比较的装备。", "muted", wrap=True))
        left.addStretch(1)
        right.addStretch(1)
        cols.addLayout(left, 1)
        cols.addLayout(right, 1)
        self.detail.addWidget(body)
        self.detail.addWidget(label("“+0.20 名”是说，和这个弈子常带的同类装备相比，平均名次高 0.20 名。只列常做的："
                                    "少见的装备往往是后期顺手挂上去的，名次好看不代表它强。", "faint", wrap=True))
        self.wall_box.hide()
        self.detail_box.show()

    # ------------------------------------------------------------------ 详情的各部分
    def _header(self, catalog: Catalog, u: Unit) -> QWidget:
        box = QWidget()
        lay = QHBoxLayout(box)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(18)
        icon = HexIcon(self.theme, self.icons, 84)
        icon.set_icon(u.icon, u.name, f"cost:{u.cost}")
        lay.addWidget(icon, 0, Qt.AlignTop)
        text = QVBoxLayout()
        text.setSpacing(6)
        title = Verdict(self.theme, "")
        traits = "、".join(catalog.traits[t].name for t in u.traits if t in catalog.traits)
        title.set_text(u.name, f"{u.cost} 费，{u.role}，{traits}")
        text.addWidget(title)
        stats = self.c.tft.stats
        record = stats.units.get(u.id) if stats else None
        if record is not None:
            stars = "，".join(f"{s} 星平均第 {p.avg:.2f} 名" for s, p in sorted(record.stars.items()) if p.n >= 100)
            text.addWidget(label(f"{games_text(record.place.n)}上过，平均第 {record.place.avg:.2f} 名" + (f"（{stars}）" if stars else ""),
                                 wrap=True))
        text.addWidget(label(f"{u.skill}：{u.skill_text}", "muted", wrap=True))
        lay.addLayout(text, 1)
        return box

    def _ratings(self, col: QVBoxLayout, catalog: Catalog, title: str, rows: list[ItemRating]) -> None:
        if not rows:
            return
        head = label(title, "section")
        head.setContentsMargins(0, 22 if col.count() else 0, 0, 6)
        col.addWidget(head)
        gains = [r.gain for r in rows]
        for i, r in enumerate(rows):
            col.addWidget(RatingRow(self.theme, self.icons, catalog, r, gains, best=i == 0 and r.gain > 0.05))
