"""结算时放在客户端旁边的赛后小结：两边各五个人的分数，谁 C、谁坑、为什么。离开结算画面就收起来。"""

from __future__ import annotations

from typing import Callable

from grandmaster.engine.aram.post_game import Review
from grandmaster.geometry import Rect
from grandmaster.ui.icons import IconCache
from grandmaster.ui.ingame.panel import GAP, HudPanel, clear_rect
from grandmaster.ui.ingame.passthrough import locate
from grandmaster.ui.theme import Theme
from grandmaster.ui.widgets.aram.post_game import GradeLine, GradeList
from grandmaster.ui.widgets.aram.wording import average_text, review_text, standing_text


class PostGamePanel(HudPanel):
    WIDTH = 312  # 和选人面板一样宽，1920 宽的屏幕上客户端旁边正好放得下

    def __init__(self, theme: Theme, icons: IconCache | None) -> None:
        super().__init__(theme)
        self.title.setText("赛后小结")
        self.verdict = self._label("row-title", "ink")
        self.standing = self._label("small", "ink-2")
        self.lay.addWidget(self.verdict)
        self.lay.addWidget(self.standing)
        self.sides = []
        for _ in range(2):
            head, grades = self._label("small", "fig-cap-ink", wrap=False), GradeList(theme, icons)
            head.setContentsMargins(0, 6, 0, 0)
            self.lay.addWidget(head)
            self.lay.addWidget(grades)
            self.sides.append((head, grades))
        self.note = self._label("micro", "fig-cap-ink")
        self.note.setText("6 分是平常水平。只看数据面板，当个参考")
        self.lay.addWidget(self.note)

    def set_review(self, review: Review, name: Callable[[int], str]) -> None:
        self.verdict.setText(review_text(review, name))
        self.standing.setText(standing_text(review))
        for (head, grades), ally in zip(self.sides, (True, False)):
            side = review.side(ally)
            head.setText(f"{'我方' if ally else '对面'}　{average_text(side)}")
            grades.set_lines([GradeLine(g, name(g.fighter.champion)) for g in side])
        self.adjustSize()

    def place(self, client: Rect, side: str) -> None:
        window, screen = locate(client)
        self.setGeometry(clear_rect(window, screen, self.fitted(), side, 0.08, GAP))
