"""英雄页：全部英雄的蜂窝墙；选人阶段上方多出当前英雄和替补席的对比。"""

from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QHBoxLayout, QLineEdit, QVBoxLayout, QWidget

from hexaram.data import Dataset
from hexaram.engine import ChampSelectAdvice
from hexaram.ui.context import UiContext
from hexaram.ui.pages.base import Page
from hexaram.ui.widgets.basic import Verdict, label, rule
from hexaram.ui.widgets.aram.champions import ChampionBars
from hexaram.ui.widgets.wall import HexWall, WallChampion
from hexaram.ui.wording import games_text, reroll_text


class HeroesPage(Page):
    picked = Signal(int)  # 点了一个英雄

    def __init__(self, ctx: UiContext) -> None:
        super().__init__(ctx, "英雄", max_width=1480)  # 蜂窝墙在大窗口里可以铺得更宽
        lay = self.body
        head = QHBoxLayout()
        head.setSpacing(24)
        self.verdict = Verdict(self.theme, "正在读取数据")
        self.search = QLineEdit()
        self.search.setPlaceholderText("搜索英雄，按回车打开")
        self.search.setClearButtonEnabled(True)
        self.search.setFixedWidth(220)
        head.addWidget(self.verdict, 1)
        head.addWidget(self.search, 0, Qt.AlignTop)
        lay.addLayout(head)
        lay.addSpacing(8)

        self.select_box = QWidget()  # 选人阶段才出现：当前英雄、替补席、队友
        box = QVBoxLayout(self.select_box)
        box.setContentsMargins(0, 0, 0, 10)
        box.setSpacing(12)
        self.bars = ChampionBars(self.theme, self.icons)
        self.reroll = label("", "muted", wrap=True)
        self.reroll.setTextFormat(Qt.RichText)
        box.addWidget(self.bars)
        box.addWidget(self.reroll)
        box.addWidget(rule())
        self.select_box.hide()
        lay.addWidget(self.select_box)

        self.wall = HexWall(self.theme, self.icons)
        self.wall.clicked.connect(self.picked)
        self.search.textChanged.connect(self.wall.set_query)
        self.search.returnPressed.connect(self.open_first_match)
        lay.addWidget(self.wall)
        lay.addSpacing(6)
        lay.addWidget(label("胜率已经按局数修正过，冷门英雄不会因为样本少而排得很高。", "faint", wrap=True))
        lay.addStretch(1)

    def set_dataset(self, ds: Dataset) -> None:
        self.wall.set_champions([WallChampion(c.id, c.name, c.title, c.win_rate, c.games)
                                 for c in ds.champions.values() if c.games])
        if self.select_box.isHidden():
            self._show_wall_title()

    def open_first_match(self) -> None:
        champ = self.wall.first_match()
        if champ is not None:
            self.picked.emit(champ.id)

    def show_advice(self, advice: ChampSelectAdvice | None) -> None:
        """选人建议；None 表示不在选人阶段。"""
        self.select_box.setVisible(advice is not None)
        if advice is None:
            self._show_wall_title()
            return
        cur = advice.current
        self.bars.set_options(([cur] if cur else []) + list(advice.bench) + list(advice.teammates))
        self.verdict.set_text(
            advice.summary, f"当前英雄「{cur.name}」胜率 {cur.win_rate:.1%}，{games_text(cur.games)}" if cur else "")
        can_reroll = advice.reroll_gain_pp is not None
        self.reroll.setText(reroll_text(advice, bold=True) if can_reroll else "")
        self.reroll.setVisible(can_reroll)

    def _show_wall_title(self) -> None:
        n = len(self.wall.champions)
        if n:
            self.verdict.set_text(f"{n} 个英雄，按胜率排好了",
                                  "点一个头像看他的海克斯和出装。进入选人后，这里先对比你的英雄和替补席。")
