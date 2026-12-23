"""出装页：推荐六件、前三件的几种出法、鞋和后续装备。"""

from __future__ import annotations

from PySide6.QtWidgets import QHBoxLayout, QVBoxLayout

from hexaram.engine.items import BuildAdvice
from hexaram.ui.context import UiContext
from hexaram.ui.pages.base import Page
from hexaram.ui.widgets.basic import Verdict, clear_layout, label, rule
from hexaram.ui.widgets.aram.builds import BuildStrip, ItemRow, RouteRow
from hexaram.ui.wording import games_text

EMPTY = "选好英雄后，这里是他的六件装备。"


def _section(col: QVBoxLayout, title: str, first: bool = False):
    """一个小标题加一列内容。"""
    lb = label(title, "section")
    lb.setContentsMargins(0, 0 if first else 22, 0, 6)
    col.addWidget(lb)
    box = QVBoxLayout()
    box.setSpacing(0)
    col.addLayout(box)
    return lb, box


class BuildsPage(Page):
    def __init__(self, ctx: UiContext) -> None:
        super().__init__(ctx, "出装", top=10)
        lay = self.body
        self.route_count = 0
        self._enemy_adjusted = False  # 已经按对面阵容把防装提前
        self.verdict = Verdict(self.theme, EMPTY)
        lay.addWidget(self.verdict)
        self.strip = BuildStrip(self.theme, self.icons, size=64, captions=True)
        lay.addWidget(self.strip)
        self.enemy_label = label("", "muted", wrap=True)
        lay.addWidget(self.enemy_label)
        lay.addSpacing(14)

        cols = QHBoxLayout()
        cols.setSpacing(48)
        left, right = QVBoxLayout(), QVBoxLayout()
        for col in (left, right):
            col.setSpacing(0)
        self.routes_title, self.routes_box = _section(left, "前三件的几种出法", first=True)
        self.next_title, self.next_box = _section(right, "第四到六件可以补", first=True)
        self.boots_title, self.boots_box = _section(left, "鞋")
        self.destiny_title, self.destiny_box = _section(left, "拿到「命运之武器」时先做哪件")
        self.hints_label = label("", "muted", wrap=True)
        self.hints_label.setContentsMargins(0, 18, 0, 0)
        left.addWidget(self.hints_label)
        left.addStretch(1)
        right.addStretch(1)
        cols.addLayout(left, 11)
        cols.addLayout(right, 9)
        lay.addLayout(cols)
        lay.addStretch(1)
        self.note = label("前三件优先参考前 5% 玩家的顺序。其他装备的胜率是和本英雄常做的装备相比，只列至少 3% 的对局做过的。"
                          "进游戏后会按对面英雄常出的装备判断法术多还是物理多，把对应的防装提前。", "faint", wrap=True)
        lay.addWidget(self.note)
        for w in (self.strip, self.routes_title, self.next_title, self.boots_title, self.destiny_title,
                  self.enemy_label, self.hints_label, self.note):
            w.hide()

    def recolor(self) -> None:
        name = "brass" if self._enemy_adjusted else "fog"
        self.enemy_label.setStyleSheet(f"color: {self.theme.color(name).name()};")

    def show_advice(self, advice: BuildAdvice | None) -> None:
        for box in (self.routes_box, self.destiny_box, self.next_box, self.boots_box):
            clear_layout(box)
        self.route_count = len(advice.routes) if advice is not None else 0
        has = self.route_count > 0
        self.strip.setVisible(has)
        self.routes_title.setVisible(has)
        self.verdict.setVisible(not has)
        self.note.setVisible(has)
        self.next_title.setVisible(advice is not None and bool(advice.next_items))
        self.boots_title.setVisible(advice is not None and bool(advice.boots))
        self.destiny_title.setVisible(advice is not None and bool(advice.destiny))
        if advice is None:
            self.verdict.set_placeholder(EMPTY)
            self.hints_label.hide()
            self.enemy_label.hide()
            return
        if has:
            self.strip.set_items(advice.full_build, core=len(advice.routes[advice.route_index].items))
        else:
            self.verdict.set_placeholder("这个英雄暂时没有出装数据。")
        self._show_enemy(advice)
        for i, route in enumerate(advice.routes):
            if i:
                self.routes_box.addWidget(rule())
            self.routes_box.addWidget(RouteRow(self.theme, self.icons, route, best=i == advice.route_index))
        for box, options in ((self.next_box, advice.next_items), (self.boots_box, advice.boots)):
            for o in options:
                box.addWidget(ItemRow(self.theme, self.icons, o))
        for d in advice.destiny:
            wr = "" if d.win_rate is None else f"胜率 {d.win_rate:.1%}，"
            delta = "" if d.delta_pp is None else f"比本英雄平均 {d.delta_pp:+.1f}%，"
            self.destiny_box.addWidget(label(f"{d.name}：{wr}{delta}{games_text(d.games)}", "muted"))
        self.hints_label.setText("\n".join(advice.hints))
        self.hints_label.setVisible(bool(advice.hints))

    def _show_enemy(self, advice: BuildAdvice) -> None:
        self._enemy_adjusted = advice.enemy is not None and any(o.reason for o in advice.next_items + advice.boots)
        if advice.enemy is not None:
            self.enemy_label.setText(advice.enemy.label + ("，已把对应的防装提前" if self._enemy_adjusted else ""))
            self.recolor()
        self.enemy_label.setVisible(advice.enemy is not None)
