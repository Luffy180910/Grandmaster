"""赛后小结页：刚打完的这一局，十个人各打了几分、谁 C、谁坑。只看这一局，下一局开始就清掉。"""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QHBoxLayout, QWidget

from grandmaster.services.aram.post_game import FAILED, READING, SKIPPED
from grandmaster.ui.context import UiContext
from grandmaster.ui.pages.base import Page
from grandmaster.ui.widgets.aram.post_game import GradeLine, GradeTable
from grandmaster.ui.widgets.aram.wording import average_text, review_text, standing_text
from grandmaster.ui.widgets.basic import COLUMN_GAP, Verdict
from grandmaster.ui.widgets.blank import Blank

WAITING = "打完一局海斗，这里写谁 C、谁坑"
WAITING_SUB = "看的是这一局结算时的数据，打完几秒就出来，客户端旁边也会显示（设置里可以关掉）。"
FORGET = "只写英雄，不留名字；下一局开始就清掉。"
PLACEHOLDERS = {
    READING: ("正在读这一局的数据", "一般几秒，慢的时候要一两分钟。"),
    SKIPPED: ("上一局没有评", "重开的、一开局就结束的、人头太少的，看不出谁好谁坏。"),
    FAILED: ("没读到上一局的数据", "停在结算画面上时会再试一次。"),
}
NOTE = ("6 分是平常水平。先看每个人最后出的装备，分清他主要是打伤害、承伤还是帮队友，再和别人这么出装、用这个英雄时比：伤害、"
        "承伤（被护甲魔抗减掉的也算）、死了几次、参与了几成击杀，还有治疗和控制。平时伤害就低、死得就多的英雄，和平时差不多就不扣分。"
        "分数够高才写 C 和尽力，够低才写坑和躺赢，所以有时候一个都没有。")
LIMITS = "只看得到数据面板上有的：开团、挡技能、骗技能这些看不出来，当个参考就好。平常水平是用 1069 局公开的韩服、拉美服海斗量的。"


class PostGamePage(Page):
    def __init__(self, ctx: UiContext) -> None:
        super().__init__(ctx, "赛后小结")
        self.verdict = Verdict(self.theme, WAITING)
        self.add_head(self.verdict)
        self.columns = QWidget()
        row = QHBoxLayout(self.columns)
        row.setContentsMargins(0, 8, 0, 0)
        row.setSpacing(COLUMN_GAP)
        self.ours, self.theirs = (GradeTable(self.theme, self.icons) for _ in range(2))
        for table in (self.ours, self.theirs):
            row.addWidget(table, 1, Qt.AlignTop)
        self.body.addWidget(self.columns)
        self.blank = Blank(self.theme, FORGET)
        self.body.addWidget(self.blank)
        self.note = self.add_note(NOTE)
        self.add_note(LIMITS)
        self.body.addStretch(1)
        self.c.post_game.changed.connect(self.refresh)
        self.c.datasetChanged.connect(self.refresh)
        self.refresh()

    def refresh(self) -> None:
        review, ds = self.c.post_game.review, self.c.dataset
        for w in (self.columns, self.note):
            w.setVisible(review is not None)
        self.blank.setVisible(review is None)
        if review is None or ds is None:
            state, problem = self.c.post_game.state, self.c.post_game.problem
            title, sub = PLACEHOLDERS.get(state, (WAITING, WAITING_SUB))
            self.verdict.set_placeholder(title, f"{problem}。{sub}" if state == FAILED and problem else sub)
            return
        self.verdict.set_text(review_text(review, ds.champion_name), standing_text(review))
        fighters = [g.fighter for g in review.grades]
        best = max(f.damage for f in fighters), max(f.taken + f.blocked for f in fighters)
        for table, ally in ((self.ours, True), (self.theirs, False)):
            side = review.side(ally)
            table.set_side("我方" if ally else "对面", average_text(side),
                           [GradeLine(g, ds.champion_name(g.fighter.champion)) for g in side], best)
