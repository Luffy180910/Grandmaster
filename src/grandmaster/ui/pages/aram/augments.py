"""海克斯页。上面是这一次的几张卡（三选一，有时四选一），下面是本英雄的海克斯排行，右边是本局拿过和出现过的。"""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QHBoxLayout, QVBoxLayout, QWidget

from grandmaster.services.aram.coach import SelectionView
from grandmaster.ui.context import UiContext
from grandmaster.ui.pages.base import Page
from grandmaster.ui.widgets.aram.augments import AugmentCardView, CardGrid, OwnedRow, RankList
from grandmaster.ui.widgets.aram.wording import mixed_text, round_text
from grandmaster.ui.widgets.basic import COLUMN_GAP, Segmented, Verdict, clear_layout, label, link_button, rule, search_box
from grandmaster.ui.widgets.blank import Blank

RARITIES = [("prismatic", "棱彩"), ("gold", "黄金"), ("silver", "白银")]
MAX_CARDS = 4  # 有的城邦会给四张
RANK_TOP = 12  # 排行默认只列前几名，其余点「显示全部」
NO_CHAMPION = "选好英雄后，这里列出适合他的海克斯。"


class AugmentsPage(Page):
    def __init__(self, ctx: UiContext) -> None:
        super().__init__(ctx, "海克斯", top=24)
        lay = self.body
        self.coach = self.c.coach
        self._shown: SelectionView | None = None  # 最后一次比较
        self.verdict = Verdict(self.theme, "")
        self.sim_input = search_box("自己比：输入 2 到 4 个名字")
        self.sim_input.setToolTip("海克斯的名字，用空格分开，按回车")
        self.sim_input.returnPressed.connect(self.simulate)
        self.add_head(self.verdict, self.sim_input)
        self.verdict.set_placeholder("等待选海克斯", "可以选的时候，比较会显示在这里和游戏画面上（游戏要用无边框或窗口模式）。")

        self.card_box = CardGrid(self.theme)  # 三张排一行，四张排成两行
        self._card_grid = self.card_box.grid
        self.card_box.hide()
        self.cards = [AugmentCardView(self.theme, self.icons) for _ in range(MAX_CARDS)]
        for i, v in enumerate(self.cards):
            v.ownedClicked.connect(self._mark_owned)
            v.hide()
            self._card_grid.addWidget(v, 0, i)
        lay.addWidget(self.card_box)
        self.scan_status = label("", "faint")
        self.scan_status.hide()
        lay.addWidget(self.scan_status)
        lay.addSpacing(12)

        lower = QHBoxLayout()
        lower.setSpacing(COLUMN_GAP)
        lower.addLayout(self._build_ranking(), 1)
        lower.addWidget(self._build_game_box(), 0, Qt.AlignTop)
        lay.addLayout(lower)
        lay.addStretch(1)
        self.coach.selectionChanged.connect(self.show_selection)
        self.coach.selectionWaiting.connect(self.show_waiting)
        self.coach.historyChanged.connect(self.show_history)
        self.coach.championChanged.connect(self.refresh_ranking)
        self.c.data.bandGapsChanged.connect(self.refresh_ranking)  # 分段对比在后台算，数据出来以后稍晚才好
        self.c.datasetChanged.connect(self._on_dataset)
        self.c.statusChanged.connect(self._on_status)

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
        self.rank_empty = Blank(self.theme, NO_CHAMPION)
        self.rank_list = RankList(self.theme, self.icons)
        self.rank_list.hide()
        self.btn_rank_all = link_button("", self._toggle_rank_all)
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
        col.setContentsMargins(0, 0, 0, 0)
        col.setSpacing(8)
        col.addWidget(label("本局已拿", "section"))
        col.addWidget(rule())
        self.owned_box = QVBoxLayout()
        self.owned_box.setSpacing(0)
        self.owned_empty = label("选完点「我选了这张」，自动联动下轮协同与出装流派。", "faint", wrap=True)
        self.owned_box.addWidget(self.owned_empty)
        col.addLayout(self.owned_box)
        col.addSpacing(14)
        col.addWidget(label("本局出现过的", "section"))
        col.addWidget(rule())
        self.history_box = QVBoxLayout()
        self.history_box.setSpacing(10)
        col.addLayout(self.history_box)
        col.addStretch(1)
        self.game_box.hide()
        return self.game_box

    def _on_dataset(self) -> None:
        self.refresh_ranking()
        self.refresh_owned()

    def _on_status(self, key: str, message: str) -> None:
        if key == "scan":
            self.scan_status.setText(message)
            self.scan_status.setVisible(bool(message))

    # ------------------------------------------------------------------ 选海克斯
    def show_selection(self, view: SelectionView | None) -> None:
        """这一次的几张卡。None：已经选完（或界面关掉了），留着最后一次的比较，方便回头看。"""
        view = self._shown = view or self._shown
        if view is None:
            return
        advice = view.advice
        head, _, rest = advice.summary.partition("；")
        notes = [f"还有 {view.missing} 张没认出来，下面只比较认出来的"] if view.missing else []
        notes += rest.split("；") if rest else []
        notes += [t for t in (mixed_text(advice), round_text(advice)) if t]
        self.verdict.set_text(head, "。".join(notes) + "。" if notes else "")
        columns = 2 if len(advice.cards) == 4 else len(advice.cards)
        for i in range(MAX_CARDS):  # 用到的列平分宽度，正在换的卡收起来时别的卡不挪位置
            self._card_grid.setColumnStretch(i, 1 if i < columns else 0)
        for i, v in enumerate(self.cards):
            self._card_grid.addWidget(v, i // columns, i % columns)
            if i < len(advice.cards):
                v.set_card(advice.cards[i], view.gaps[i])
            v.setVisible(i < len(advice.cards))
        self._cards_changed()

    def _cards_changed(self) -> None:
        """有卡摆着的时候强调色归推荐的那张，排行里就不用了：一屏只有一处。"""
        shown = bool(self.visible_cards())
        self.card_box.setVisible(shown)
        self.card_box.update()
        self.rank_list.set_spotlight(not shown)

    def show_waiting(self, valid: tuple[int, ...]) -> None:
        """有卡正在换（或被挡住）：先收起变了的卡和推荐。"""
        self.verdict.set_placeholder("有卡正在换，读到新的以后重新比较")
        for v in self.visible_cards():
            v.setVisible(v.augment_id in valid)
        self._cards_changed()

    def visible_cards(self) -> list[AugmentCardView]:
        return [v for v in self.cards if not v.isHidden()]

    def simulate(self) -> None:
        problem = self.coach.simulate(self.sim_input.text())
        if problem:
            self.verdict.set_placeholder(problem)

    # ------------------------------------------------------------------ 排行
    def _on_rarity(self, _key: str) -> None:
        self._rank_expanded = False
        self.refresh_ranking()

    def _toggle_rank_all(self) -> None:
        self._rank_expanded = not self._rank_expanded
        self.refresh_ranking()

    def refresh_ranking(self) -> None:
        data, cid = self.c.data, self.coach.champion_id
        ready = data.model is not None and cid is not None
        rows = [(s, data.band_gap(cid, s.augment.id))
                for s in data.model.ranking(cid, self.rarity_seg.current)] if ready else []
        extra = len(rows) - RANK_TOP
        self.rank_list.set_rows(rows if self._rank_expanded or extra <= 2 else rows[:RANK_TOP], len(rows))
        self.rank_empty.setVisible(not rows)
        self.rank_empty.text.setText("这个稀有度暂时没有足够的数据。" if ready else NO_CHAMPION)
        self.btn_rank_all.setVisible(extra > 2)
        self.btn_rank_all.setText(f"只看前 {RANK_TOP} 个" if self._rank_expanded else f"显示全部 {len(rows)} 个")

    # ------------------------------------------------------------------ 本局记录
    def _mark_owned(self, augment_id: int) -> None:
        self.coach.mark_owned(augment_id)
        self.refresh_owned()

    def _unmark_owned(self, augment_id: int) -> None:
        self.coach.unmark_owned(augment_id)
        self.refresh_owned()

    def refresh_owned(self) -> None:
        clear_layout(self.owned_box, keep=1)
        ds, owned = self.c.dataset, self.coach.owned_augments
        self.owned_empty.setVisible(not owned)
        for aid in owned:
            aug = ds.augments.get(aid) if ds else None
            row = OwnedRow(self.theme, self.icons, aid, aug.name if aug else str(aid), aug.rarity_label if aug else "", aug.text if aug else "")
            row.removed.connect(self._unmark_owned)
            self.owned_box.addWidget(row)
        self.game_box.setVisible(bool(owned) or self.history_box.count() > 0)

    def show_history(self, history: list[SelectionView]) -> None:
        clear_layout(self.history_box)
        for i, view in enumerate(history, 1):
            cards, best_i = view.advice.cards, view.advice.best_index
            best = cards[best_i].score
            text = f"第 {i} 次推荐 {best.augment.name}（{best.tier}）"
            others = "、".join(c.score.augment.name for k, c in enumerate(cards) if k != best_i)
            line = label(text + (f"\n另外出现：{others}" if others else ""), "faint", wrap=True)
            line.break_after = "、"
            self.history_box.addWidget(line)
        self.refresh_owned()
