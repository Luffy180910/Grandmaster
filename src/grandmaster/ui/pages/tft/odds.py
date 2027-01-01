"""云顶之弈 D 牌概率与数学期望页：实时计算命中分布、等级升级盈亏、同行博弈、摇摆双核与滤牌账本。"""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QHBoxLayout, QVBoxLayout, QWidget

from grandmaster.engine.tft.roll_odds import (
    COSTS,
    DEFAULT_POOL_KINDS,
    LEVELS,
    POOL_COPIES,
    RollAnalysis,
    RollQuery,
    analyze_roll,
    catalog_pool_kinds,
)
from grandmaster.ui.context import UiContext
from grandmaster.ui.pages.tft.common import TftPage
from grandmaster.ui.widgets.basic import Segmented, button, clear_layout, combo_box, label, link_button
from grandmaster.ui.widgets.tft.roll_chart import RollCurveChart
from grandmaster.ui.widgets.tft.table import GroupLabel

TARGETS = (("1", "一星"), ("3", "两星"), ("9", "三星"))
DILUTE_STEPS = (0, 10, 20, 30, 40, 50, 60, 80, 100)
BUDGET_STEPS = (10, 20, 30, 40, 50, 60, 70, 80, 100, 120, 150, 200)
NOTE = "按二项选费、超几何无放回抽卡与吸收马尔可夫链精确计算；1～5 费单卡上限默认 30/25/18/10/9 张，可切换标准卡池或当前赛季实际卡池。"


class TftRollPage(TftPage):
    def __init__(self, ctx: UiContext) -> None:
        super().__init__(ctx, "D 牌概率")
        self._cost = 4
        self._level = 8
        self._target = 3
        self._pool_mode = "standard"  # standard / season
        self.analysis: RollAnalysis | None = None

        self.add_head(self.verdict)
        lay = self.body
        lay.addSpacing(8)
        lay.addLayout(self._row_primary())
        lay.addSpacing(6)
        lay.addLayout(self._row_pool())
        lay.addSpacing(4)
        lay.addLayout(self._row_presets())
        lay.addSpacing(10)
        self.chart = RollCurveChart(self.theme)
        lay.addLayout(self.groups)
        lay.addSpacing(8)
        self.add_note(NOTE)
        lay.addStretch(1)
        self.recalculate()

    # ------------------------------------------------------------------ 控件栏
    def _row_primary(self) -> QHBoxLayout:
        row = QHBoxLayout()
        row.setSpacing(10)
        self.cost_tabs = Segmented([(str(c), f"{c}费") for c in COSTS], str(self._cost))
        self.cost_tabs.changed.connect(self._set_cost)
        self.target_tabs = Segmented(TARGETS, str(self._target))
        self.target_tabs.changed.connect(self._set_target)
        self.level_tabs = Segmented([(str(lv), f"{lv}级") for lv in LEVELS], str(self._level))
        self.level_tabs.changed.connect(self._set_level)
        row.addWidget(label("费用", "kicker"))
        row.addWidget(self.cost_tabs)
        row.addSpacing(6)
        row.addWidget(label("目标", "kicker"))
        row.addWidget(self.target_tabs)
        row.addSpacing(6)
        row.addWidget(label("人口", "kicker"))
        row.addWidget(self.level_tabs)
        row.addStretch(1)
        return row

    def _row_pool(self) -> QHBoxLayout:
        row = QHBoxLayout()
        row.setSpacing(8)
        self.owned_box = combo_box()
        for n in range(9):
            self.owned_box.addItem(f"已有 {n} 张", n)
        self.contested_box = combo_box()
        for n in range(10):
            self.contested_box.addItem(f"同行 {n} 张", n)
        self.diluted_box = combo_box()
        for n in DILUTE_STEPS:
            self.diluted_box.addItem(f"其他已抽 {n}", n)
        self.diluted_box.setCurrentIndex(DILUTE_STEPS.index(30))
        self.budget_box = combo_box()
        for g in BUDGET_STEPS:
            self.budget_box.addItem(f"预算 {g}g", g)
        self.budget_box.setCurrentIndex(BUDGET_STEPS.index(50))
        self.pool_tabs = Segmented([("standard", "标准池"), ("season", "本赛季池")], self._pool_mode)
        self.pool_tabs.changed.connect(self._set_pool_mode)

        for box in (self.owned_box, self.contested_box, self.diluted_box, self.budget_box):
            box.currentIndexChanged.connect(lambda _i: self.recalculate())
            row.addWidget(box)
        row.addWidget(self.pool_tabs)
        row.addStretch(1)
        return row

    def _row_presets(self) -> QHBoxLayout:
        row = QHBoxLayout()
        row.setSpacing(10)
        row.addWidget(label("快捷场景", "kicker"))
        row.addWidget(button("同步当前对局", self.sync_live_round))
        row.addWidget(link_button("4-2 抢四费", lambda: self.apply_preset(4, 8, 3, 0, 0, 30, 50)))
        row.addWidget(link_button("7 级赌三费", lambda: self.apply_preset(3, 7, 9, 0, 0, 40, 120)))
        row.addWidget(link_button("上 9 找五费", lambda: self.apply_preset(5, 9, 3, 0, 0, 10, 80)))
        row.addStretch(1)
        return row

    # ------------------------------------------------------------------ 交互
    def refresh(self) -> None:
        self.recalculate()

    def _set_cost(self, raw: str) -> None:
        self._cost = int(raw)
        self.recalculate()

    def _set_target(self, raw: str) -> None:
        self._target = int(raw)
        self.recalculate()

    def _set_level(self, raw: str) -> None:
        self._level = int(raw)
        self.recalculate()

    def _set_pool_mode(self, mode: str) -> None:
        self._pool_mode = mode
        self.recalculate()

    def apply_preset(self, cost: int, level: int, target: int, owned: int, contested: int, diluted: int, budget: int) -> None:
        self._cost, self._level, self._target = cost, level, target
        self.cost_tabs.set_current(str(cost))
        self.level_tabs.set_current(str(level))
        self.target_tabs.set_current(str(target))
        for box, val in ((self.owned_box, owned), (self.contested_box, contested), (self.diluted_box, diluted), (self.budget_box, budget)):
            box.blockSignals(True)
            idx = box.findData(val)
            if idx >= 0:
                box.setCurrentIndex(idx)
            box.blockSignals(False)
        self.recalculate()

    def sync_live_round(self) -> None:
        """同步当前对局的实时等级、金币，以及读屏观测到的备战席/商店/侦查卡池消耗。"""
        rounds = getattr(self.c.journal, "rounds", None)
        latest = getattr(rounds, "last", None) if rounds is not None else None
        lv = getattr(latest, "level", None)
        gold = getattr(latest, "gold", None)
        changed = False
        if isinstance(lv, int) and lv in LEVELS:
            self._level = lv
            self.level_tabs.set_current(str(lv))
            changed = True
        if isinstance(gold, int) and gold >= 10:
            nearest = min(BUDGET_STEPS, key=lambda g: abs(g - gold))
            idx = self.budget_box.findData(nearest)
            if idx >= 0:
                self.budget_box.blockSignals(True)
                self.budget_box.setCurrentIndex(idx)
                self.budget_box.blockSignals(False)
                changed = True
        pool = getattr(self.c.tft_sim, "pool", None)
        cat = self.c.tft.catalog
        if pool is not None and cat is not None and pool.has_data():
            summary = pool.summarize_cost(cat, self._cost)
            for box, val in (
                (self.owned_box, min(8, summary.own_top_copies)),
                (self.contested_box, min(9, summary.contested_copies)),
                (self.diluted_box, min(DILUTE_STEPS, key=lambda s: abs(s - summary.other_same_cost))),
            ):
                idx = box.findData(val)
                if idx >= 0:
                    box.blockSignals(True)
                    box.setCurrentIndex(idx)
                    box.blockSignals(False)
                    changed = True
        if changed:
            self.recalculate()

    def current_query(self) -> RollQuery:
        kinds_map = catalog_pool_kinds(self.c.tft.catalog) if self._pool_mode == "season" else DEFAULT_POOL_KINDS
        return RollQuery(
            cost=self._cost,
            level=self._level,
            target=self._target,
            owned=int(self.owned_box.currentData()),
            contested=int(self.contested_box.currentData()),
            diluted=int(self.diluted_box.currentData()),
            budget=int(self.budget_box.currentData()),
            pool_kinds=kinds_map[self._cost],
        )

    def recalculate(self) -> None:
        a = self.analysis = analyze_roll(self.current_query())
        self.verdict.set_text(a.headline, a.advice)
        self.chart.set_analysis(a)
        self._rebuild(a)

    # ------------------------------------------------------------------ 渲染四块内容
    def _rebuild(self, a: RollAnalysis) -> None:
        # 复用同一个 chart 控件，先将其从旧布局解绑，避免被 clear_layout 删掉
        self.chart.setParent(None)
        clear_layout(self.groups)

        pool_desc = f"{a.query.pool_kinds} 种×{POOL_COPIES[a.query.cost]} 张"
        self.add_group(
            GroupLabel(self.theme, [f"还缺 {a.need} 张", f"目标剩 {a.remaining_target}", f"池剩 {a.remaining_total}", pool_desc], title="命中曲线"),
            self._curve_box(a),
            spare=10,
        )
        self.add_group(
            GroupLabel(self.theme, [f"当前 {a.query.level} 级", f"单槽 {a.odds:.0%}"], title="等级对比"),
            self._level_box(a),
            spare=10,
        )
        self.add_group(
            GroupLabel(self.theme, [f"其他已抽 {a.query.diluted}", f"同行 {a.query.contested} 张"], title="同行博弈"),
            self._contest_box(a),
            spare=10,
        )
        self.add_group(
            GroupLabel(self.theme, ["双核 · 滤牌", "卡池尾项"], title="进阶账本"),
            self._strategy_box(a),
            spare=10,
        )

    def _curve_box(self, a: RollAnalysis) -> QVBoxLayout:
        col = QVBoxLayout()
        col.setSpacing(8)
        col.addWidget(self.chart)
        stats = QHBoxLayout()
        stats.setSpacing(18)
        exact = f"{a.exact_roll_gold:.1f}g" if a.exact_roll_gold is not None else "—"
        tot = f"{a.total_gold:.1f}g" if a.total_gold is not None else "—"
        p50 = f"{a.p50_gold}g" if a.p50_gold is not None else "—"
        p80 = f"{a.p80_gold}g" if a.p80_gold is not None else "—"
        p90 = f"{a.p90_gold}g" if a.p90_gold is not None else "—"
        for k, v in (("纯 D 牌期望", exact), ("含买牌总费", tot), ("50% 命中", p50), ("80% 稳妥", p80), ("90% 保底", p90)):
            stats.addWidget(label(f"{k} {v}", "data"))
        stats.addStretch(1)
        col.addLayout(stats)
        if a.marginal_gold:
            steps = "  ·  ".join(f"第 {idx} 张 {g:.1f}g" for idx, g in a.marginal_gold)
            col.addWidget(label(f"逐张边际 D 牌费：{steps}", "faint", wrap=True))
        return col

    def _level_box(self, a: RollAnalysis) -> QVBoxLayout:
        col = QVBoxLayout()
        col.setSpacing(4)
        rows = [self._table_row(["人口", "刷出率", "纯 D 牌费", "升级经验费", "升级+D 总费", "对比"], header=True)]
        cur_gold = a.exact_roll_gold
        for r in a.level_rows:
            tag = "当前" if r.is_current else ("黄金人口" if r.is_golden else "")
            roll_s = f"{r.roll_gold:.1f}g" if r.roll_gold is not None else "无法凑齐"
            up_s = f"+{r.upgrade_gold}g" if r.upgrade_gold > 0 else "—"
            tot_s = f"{r.total_gold:.1f}g" if r.total_gold is not None else "—"
            diff_s = tag
            if not r.is_current and cur_gold is not None and r.total_gold is not None:
                delta = r.total_gold - cur_gold
                diff_s = (f"{tag} · " if tag else "") + (f"省 {-delta:.1f}g" if delta < -0.5 else f"多花 {delta:.1f}g")
            rows.append(self._table_row([f"{r.level} 级", f"{r.odds:.0%}", roll_s, up_s, tot_s, diff_s], strong=r.is_current))
        col.addLayout(self.ruled(rows))
        return col

    def _contest_box(self, a: RollAnalysis) -> QVBoxLayout:
        col = QVBoxLayout()
        col.setSpacing(4)
        rows = [self._table_row(["同行已拿", "目标剩余", "纯 D 牌费", "80% 稳妥", "相对独家", "可行性"], header=True)]
        for r in a.contest_rows:
            roll_s = f"{r.roll_gold:.1f}g" if r.roll_gold is not None else "无法凑齐"
            p80_s = f"{r.p80_gold}g" if r.p80_gold is not None else "—"
            pct_s = "基准" if r.contested == 0 else (f"+{r.delta_pct:.0%}" if r.delta_pct is not None else "—")
            mark = f"{r.contested} 张（当前）" if r.is_current else f"{r.contested} 张"
            rows.append(self._table_row([mark, f"{r.remaining_target} 张", roll_s, p80_s, pct_s, r.verdict], strong=r.is_current))
        col.addLayout(self.ruled(rows))
        return col

    def _strategy_box(self, a: RollAnalysis) -> QVBoxLayout:
        col = QVBoxLayout()
        col.setSpacing(4)
        rows: list[QWidget] = []
        # 1) 摇摆双核
        if a.flex2_roll_gold is not None and a.exact_roll_gold is not None:
            save_pct = max(0.0, 1.0 - a.flex2_roll_gold / max(1e-6, a.exact_roll_gold))
            p90_s = f"，90% 保底从 {a.p90_gold}g 降至 {a.flex2_p90_gold}g" if (a.p90_gold and a.flex2_p90_gold) else ""
            flex_text = f"同时兼容 2 张同费主 C（先成任一）：期望降至 {a.flex2_roll_gold:.1f}g（省 {save_pct:.0%}）{p90_s}"
        else:
            flex_text = "当前条件不足以构成摇摆双核"
        rows.append(self._note_row("摇摆双核", flex_text))

        # 2) 备战席滤牌
        bf = a.query.bench_filter
        gain_s = f"+{a.filter_prob_gain:.2%}"
        advice = "慢 D 阶段严禁为此破利息；All-in 大 D 回合无利息损失，可顺手抓同费白嫖命中率" if a.query.cost >= 3 else "1～2 费卡池分母过大，收益偏低，优先省下操作时间避免刷过目标卡"
        rows.append(self._note_row(f"买 {bf} 张滤牌", f"单槽命中率提升 {gain_s}，全周期省 {a.filter_gold_saved:.1f}g；{advice}"))

        # 3) 三星尾项与卡池回流
        if a.query.target == 9 and a.marginal_gold:
            last_g = a.marginal_gold[-1][1]
            tail = f"最后 1 张（第 9 张）单张期望高达 {last_g:.1f}g；若场上对手持有多张，优先留妮蔻或等对方出局卡池回流再抄底"
        elif a.query.cost >= 4 and a.remaining_target <= 5:
            tail = f"目标卡池仅剩 {a.remaining_target} 张，已进入调和尾项陡升区，等同行出局回流可让单次命中率翻倍"
        else:
            closed = f"（调和闭式参考 {a.closed_roll_gold:.1f}g）" if a.closed_roll_gold is not None else ""
            tail = f"当前剩余目标 {a.remaining_target} 张、非目标 {a.remaining_other} 张{closed}；每多抽走 10 张非目标卡，成本呈线性下降"
        rows.append(self._note_row("卡池与尾项", tail))
        col.addLayout(self.ruled(rows))
        return col

    @staticmethod
    def _table_row(cells: list[str], *, header: bool = False, strong: bool = False) -> QWidget:
        w = QWidget()
        lay = QHBoxLayout(w)
        lay.setContentsMargins(0, 3, 0, 3)
        lay.setSpacing(10)
        weights = (2, 1, 2, 2, 2, 3)
        role = "faint" if header else ("strong" if strong else "muted")
        for i, (text, stretch) in enumerate(zip(cells, weights)):
            align = Qt.AlignLeft if i in (0, 5) else Qt.AlignRight
            r = "faint" if header else ("strong" if strong else ("data" if i in (1, 2, 3, 4) else "muted"))
            lay.addWidget(label(text, r if not header else role), stretch, align)
        return w

    @staticmethod
    def _note_row(title: str, text: str) -> QWidget:
        w = QWidget()
        lay = QHBoxLayout(w)
        lay.setContentsMargins(0, 4, 0, 4)
        lay.setSpacing(14)
        head = label(title, "strong")
        head.setFixedWidth(92)
        lay.addWidget(head, 0, Qt.AlignTop)
        lay.addWidget(label(text, "muted", wrap=True), 1)
        return w
