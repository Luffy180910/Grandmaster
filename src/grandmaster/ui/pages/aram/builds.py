"""出装页：推荐六件、前三件的几种出法、鞋和后续装备。"""

from __future__ import annotations

from PySide6.QtWidgets import QHBoxLayout, QVBoxLayout, QWidget

from grandmaster.engine.aram.items import BuildAdvice
from grandmaster.ui.context import UiContext
from grandmaster.ui.pages.base import Page
from grandmaster.ui.widgets.aram.builds import BuildStrip, ItemRow, RouteRow, StarterRow
from grandmaster.ui.widgets.basic import COLUMN_GAP, clear_layout, label, rule
from grandmaster.ui.widgets.blank import Blank
from grandmaster.ui.wording import games_text

EMPTY = "选好英雄后，这里是他的六件装备。"


def _section(col: QVBoxLayout, title: str, first: bool = False):
    """一个小标题、一条细线，加一列内容。"""
    lb = QWidget()
    head = QVBoxLayout(lb)
    head.setContentsMargins(0, 0 if first else 28, 0, 0)
    head.setSpacing(8)
    head.addWidget(label(title, "section"))
    head.addWidget(rule())
    col.addWidget(lb)
    box = QVBoxLayout()
    box.setSpacing(0)
    col.addLayout(box)
    return lb, box


class BuildsPage(Page):
    def __init__(self, ctx: UiContext) -> None:
        super().__init__(ctx, "出装", top=24)
        lay = self.body
        self.route_count = 0
        self.blank = Blank(self.theme, EMPTY, lines="下")  # 上面就是页头的线
        lay.addWidget(self.blank)
        self.strip = BuildStrip(self.theme, self.icons, size=64, captions=True)
        lay.addWidget(self.strip)
        self.hints_label = label("", "strong", wrap=True)
        lay.addWidget(self.hints_label)
        self.skill_label = label("", "lead", wrap=True)
        lay.addWidget(self.skill_label)
        self.enemy_label = label("", "lead", wrap=True)
        lay.addWidget(self.enemy_label)
        lay.addSpacing(16)

        cols = QHBoxLayout()
        cols.setSpacing(COLUMN_GAP)
        left, right = QVBoxLayout(), QVBoxLayout()
        for col in (left, right):
            col.setSpacing(0)
        self.routes_title, self.routes_box = _section(left, "前三件的几种出法", first=True)
        self.starters_title, self.starters_box = _section(left, "开局出门装")
        self.next_title, self.next_box = _section(right, "第四到六件可以补", first=True)
        self.boots_title, self.boots_box = _section(left, "鞋")
        self.destiny_title, self.destiny_box = _section(left, "拿到「命运之武器」时先做哪件")
        left.addStretch(1)
        right.addStretch(1)
        cols.addLayout(left, 11)
        cols.addLayout(right, 9)
        lay.addLayout(cols)
        lay.addStretch(1)
        self.note = self.add_note("前三件优先参考前 5% 玩家的顺序。其他装备的胜率是和本英雄常做的装备相比，只列至少 3% 的对局做过的。"
                                  "进游戏后会按对面英雄常出的装备判断法术多还是物理多，把对应的防装提前。")
        for w in (self.strip, self.routes_title, self.starters_title, self.next_title, self.boots_title,
                  self.destiny_title, self.skill_label, self.enemy_label, self.hints_label, self.note):
            w.hide()
        self.c.coach.buildChanged.connect(self.show_advice)

    def show_advice(self, advice: BuildAdvice | None) -> None:
        for box in (self.routes_box, self.starters_box, self.destiny_box, self.next_box, self.boots_box):
            clear_layout(box)
        self.route_count = len(advice.routes) if advice is not None else 0
        has = self.route_count > 0
        self.strip.setVisible(has)
        self.routes_title.setVisible(has)
        self.blank.setVisible(not has)
        self.note.setVisible(has)
        self.starters_title.setVisible(advice is not None and bool(advice.starters))
        self.next_title.setVisible(advice is not None and bool(advice.next_items))
        self.boots_title.setVisible(advice is not None and bool(advice.boots))
        self.destiny_title.setVisible(advice is not None and bool(advice.destiny))
        if advice is None:
            self.blank.text.setText(EMPTY)
            self.hints_label.hide()
            self.skill_label.hide()
            self.enemy_label.hide()
            return
        if has:
            self.strip.set_items(advice.full_build, core=len(advice.routes[advice.route_index].items))
        else:
            self.blank.text.setText("这个英雄暂时没有出装数据。")
        self._show_enemy(advice)
        for i, route in enumerate(advice.routes):
            if i:
                self.routes_box.addWidget(rule())
            self.routes_box.addWidget(RouteRow(self.theme, self.icons, route, best=i == advice.route_index))
        for i, starter in enumerate(advice.starters):
            if i:
                self.starters_box.addWidget(rule())
            self.starters_box.addWidget(StarterRow(self.theme, self.icons, starter, best=i == 0))
        for box, options in ((self.next_box, advice.next_items), (self.boots_box, advice.boots)):
            for o in options:
                box.addWidget(ItemRow(self.theme, self.icons, o))
        for d in advice.destiny:
            wr = "" if d.win_rate is None else f"胜率 {d.win_rate:.1%}，"
            delta = "" if d.delta_pp is None else f"比本英雄平均 {d.delta_pp:+.1f}%，"
            self.destiny_box.addWidget(label(f"{d.name}：{wr}{delta}{games_text(d.games)}", "muted"))
        hints = list(advice.hints)
        if not hints and len({r.archetype for r in advice.routes if r.archetype}) >= 2:
            hints.append("多流派英雄：在海克斯页点「我选了这张」自动切换流派")
        self.hints_label.setText("\n".join(hints))
        self.hints_label.setVisible(bool(hints))
        self.skill_label.setText(advice.skills.text if advice.skills is not None else "")
        self.skill_label.setVisible(advice.skills is not None)

    def _show_enemy(self, advice: BuildAdvice) -> None:
        if advice.enemy is not None:
            adjusted = any(o.reason.startswith("优先补") for o in advice.next_items + advice.boots)
            self.enemy_label.setText(advice.enemy.label + (" → 已置顶针对装" if adjusted else ""))
        self.enemy_label.setVisible(advice.enemy is not None)
