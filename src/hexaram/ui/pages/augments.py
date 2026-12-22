"""海克斯页：三选一的比较、本英雄的海克斯排行、本局已拿和出现过的三选一。"""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QHBoxLayout, QLineEdit, QPushButton, QVBoxLayout, QWidget

from hexaram.services.models import SelectionView
from hexaram.ui.context import UiContext
from hexaram.ui.pages.base import Page
from hexaram.ui.widgets.augments import AugmentCardView, Chip, EmptyHint, RankList
from hexaram.ui.widgets.basic import Segmented, Verdict, clear_layout, label

RARITIES = [("prismatic", "棱彩"), ("gold", "黄金"), ("silver", "白银")]
RANK_TOP = 12  # 排行默认只列前几名，其余点「显示全部」


class AugmentsPage(Page):
    def __init__(self, ctx: UiContext) -> None:
        super().__init__(ctx, "海克斯", top=10)
        lay = self.body
        self.verdict = Verdict(self.theme, "等待三选一")
        lay.addWidget(self.verdict)

        cards = QHBoxLayout()
        cards.setSpacing(14)
        self.cards = [AugmentCardView(self.theme, self.icons) for _ in range(3)]
        for v in self.cards:
            v.ownedClicked.connect(self._mark_owned)
            v.hide()
            cards.addWidget(v)
        self.cards_empty = EmptyHint(self.theme, "游戏里出现三选一时，三张卡的比较会显示在这里，也会直接叠加在游戏画面上"
                                                 "（游戏要用无边框或窗口模式）。")
        cards.addWidget(self.cards_empty)
        lay.addLayout(cards)

        self.sim_input = QLineEdit()
        self.sim_input.setPlaceholderText("也可以自己比：输入 2 到 3 个海克斯名，用空格分开，按回车")
        self.sim_input.returnPressed.connect(self.simulate)
        lay.addWidget(self.sim_input)
        self.scan_status = label("", "faint")
        self.scan_status.hide()
        lay.addWidget(self.scan_status)
        lay.addSpacing(14)

        lower = QHBoxLayout()
        lower.setSpacing(32)
        lower.addLayout(self._build_ranking(), 1)
        lower.addWidget(self._build_game_box(), 0, Qt.AlignTop)
        lay.addLayout(lower)
        lay.addStretch(1)

    def _build_ranking(self) -> QVBoxLayout:
        col = QVBoxLayout()
        col.setSpacing(6)
        head = QHBoxLayout()
        self.rarity_seg = Segmented(RARITIES, "prismatic")
        self.rarity_seg.changed.connect(self._on_rarity)
        head.addWidget(label("海克斯排行", "section"))
        head.addStretch(1)
        head.addWidget(self.rarity_seg)
        col.addLayout(head)
        self.rank_empty = label("选好英雄后，这里列出适合他的海克斯。", "muted")
        self.rank_list = RankList(self.theme, self.icons)
        self.rank_list.hide()
        self.btn_rank_all = QPushButton()
        self.btn_rank_all.setProperty("kind", "link")
        self.btn_rank_all.setCursor(Qt.PointingHandCursor)
        self.btn_rank_all.clicked.connect(self._toggle_rank_all)
        self.btn_rank_all.hide()
        self._rank_expanded = False
        col.addWidget(self.rank_empty)
        col.addWidget(self.rank_list)
        col.addWidget(self.btn_rank_all, 0, Qt.AlignLeft)
        col.addStretch(1)
        return col

    def _build_game_box(self) -> QWidget:
        """本局记录：有内容时才占一栏。"""
        self.game_box = QWidget()
        self.game_box.setFixedWidth(210)
        col = QVBoxLayout(self.game_box)
        col.setContentsMargins(0, 4, 0, 0)
        col.setSpacing(8)
        col.addWidget(label("本局已拿", "section"))
        self.owned_box = QVBoxLayout()
        self.owned_box.setSpacing(6)
        self.owned_empty = label("在卡片上点「我选了这张」，出装建议会跟着调整。", "faint", wrap=True)
        self.owned_box.addWidget(self.owned_empty)
        col.addLayout(self.owned_box)
        col.addSpacing(12)
        col.addWidget(label("本局出现过的三选一", "section"))
        self.history_box = QVBoxLayout()
        self.history_box.setSpacing(10)
        col.addLayout(self.history_box)
        col.addStretch(1)
        self.game_box.hide()
        return self.game_box

    # ------------------------------------------------------------------ 三选一
    def show_selection(self, view: SelectionView, gaps: list) -> None:
        """gaps：每张卡的分段对比（:class:`~hexaram.engine.BandGap` 或 None）。"""
        advice = view.advice
        head, _, rest = advice.summary.partition("；")
        self.verdict.set_text(head, (rest.replace("；", "。") + "。") if rest else "")
        self.cards_empty.hide()
        for i, v in enumerate(self.cards):
            if i < len(advice.cards):
                v.set_card(advice.cards[i], gaps[i])
                v.show()
            else:
                v.hide()

    def visible_cards(self) -> list[AugmentCardView]:
        return [v for v in self.cards if not v.isHidden()]

    def simulate(self) -> None:
        problem = self.c.simulate(self.sim_input.text())
        if problem:
            self.verdict.set_placeholder(problem)

    def show_scan_status(self, message: str) -> None:
        self.scan_status.setText(message)
        self.scan_status.setVisible(bool(message))

    # ------------------------------------------------------------------ 排行
    def _on_rarity(self, _key: str) -> None:
        self._rank_expanded = False
        self.refresh_ranking()

    def _toggle_rank_all(self) -> None:
        self._rank_expanded = not self._rank_expanded
        self.refresh_ranking()

    def refresh_ranking(self) -> None:
        data, cid = self.c.data, self.c.champion_id
        ready = data.model is not None and cid is not None
        rows = [(s, data.band_gap(cid, s.augment.id))
                for s in data.model.ranking(cid, self.rarity_seg.current)] if ready else []
        extra = len(rows) - RANK_TOP
        self.rank_list.set_rows(rows if self._rank_expanded or extra <= 2 else rows[:RANK_TOP], len(rows))
        self.rank_empty.setVisible(not rows)
        self.rank_empty.setText("这个稀有度暂时没有足够的数据。" if ready else "选好英雄后，这里列出适合他的海克斯。")
        self.btn_rank_all.setVisible(extra > 2)
        self.btn_rank_all.setText(f"只看前 {RANK_TOP} 个" if self._rank_expanded else f"显示全部 {len(rows)} 个")

    # ------------------------------------------------------------------ 本局记录
    def _mark_owned(self, augment_id: int) -> None:
        self.c.mark_owned(augment_id)
        self.refresh_owned()

    def _unmark_owned(self, augment_id: int) -> None:
        self.c.unmark_owned(augment_id)
        self.refresh_owned()

    def refresh_owned(self) -> None:
        clear_layout(self.owned_box, keep=1)
        ds, owned = self.c.dataset, self.c.owned_augments
        self.owned_empty.setVisible(not owned)
        for aid in owned:
            aug = ds.augments.get(aid) if ds else None
            chip = Chip(self.theme, self.icons, aid, aug.name if aug else str(aid), aug.rarity if aug else "silver")
            chip.removed.connect(self._unmark_owned)
            self.owned_box.addWidget(chip)
        self.game_box.setVisible(bool(owned) or self.history_box.count() > 0)

    def show_history(self, history: list[SelectionView]) -> None:
        clear_layout(self.history_box)
        for i, view in enumerate(history, 1):
            cards, best_i = view.advice.cards, view.advice.best_index
            best = cards[best_i].score
            text = f"第 {i} 次推荐 {best.augment.name}（{best.tier}）"
            others = "、".join(c.score.augment.name for k, c in enumerate(cards) if k != best_i)
            self.history_box.addWidget(label(text + (f"\n另外出现：{others}" if others else ""), "muted", wrap=True))
        self.refresh_owned()
