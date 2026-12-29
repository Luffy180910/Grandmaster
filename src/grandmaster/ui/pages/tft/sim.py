"""云顶小局对局胜负预测页：快速编排双方盘面，离线读屏联合 3D 视觉检索，低置信标黄可一键纠正并入库。"""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QFileDialog, QHBoxLayout, QLabel, QVBoxLayout, QWidget

from grandmaster.data.tft.model import Catalog
from grandmaster.engine.tft.battle_sim import (
    RUN_COUNTS,
    STAGES,
    BattlePrediction,
    SimBoard,
    SimUnit,
    UnitPrediction,
    board_from_units,
)
from grandmaster.engine.tft.board_infer import InferredMatch, SlotMeta
from grandmaster.ui.context import UiContext
from grandmaster.ui.pages.tft.common import TftPage
from grandmaster.ui.theme.palette import BRANDS
from grandmaster.ui.widgets.basic import Segmented, button, clear_layout, combo_box, label, link_button, rule
from grandmaster.ui.widgets.tft.table import GroupLabel

ROW_LABELS = {0: "前排", 1: "次前", 2: "次后", 3: "后排"}
NOTE = "基于 tft-sim 30Hz 确定性六角格引擎蒙特卡洛批量模拟；未单独建模的技能与装备按基础属性和通用模板估算。"
AMBER = BRANDS["黄铜"]


class _WarnTag(QLabel):
    """低置信槽位的直角琥珀色提醒标（随深浅外观自动换色）。"""

    def __init__(self, theme) -> None:
        super().__init__("待确认")
        self._theme = theme
        self.recolor()

    def recolor(self) -> None:
        fg = AMBER.dark if self._theme.mode == "dark" else AMBER.light
        self.setStyleSheet(f"color: {fg}; border: 1px solid {fg}; padding: 0 5px;")


class TftSimPage(TftPage):
    def __init__(self, ctx: UiContext) -> None:
        super().__init__(ctx, "对局预测")
        self.team_a: list[SimUnit] = []
        self.team_b: list[SimUnit] = []
        self.meta_a: list[SlotMeta | None] = []
        self.meta_b: list[SlotMeta | None] = []
        self.stage = "4-2"
        self.runs = 1000
        self._seeded = False
        self._scan_note = ""

        self.c.tft_sim.predicted.connect(self._on_predicted)
        self.c.tft_sim.boardScanned.connect(self._on_scanned)
        self.c.tft_sim.galleryChanged.connect(self._update_vision_label)
        self.c.tft_sim.failed.connect(self._on_failed)

        self.add_head(self.verdict)
        lay = self.body
        lay.addSpacing(8)
        lay.addLayout(self._toolbar())
        lay.addSpacing(6)
        lay.addLayout(self._scan_bar())
        lay.addSpacing(8)
        lay.addLayout(self.groups)
        lay.addSpacing(8)
        self.add_note(NOTE)
        lay.addStretch(1)

    def _toolbar(self) -> QHBoxLayout:
        row = QHBoxLayout()
        row.setSpacing(10)
        self.stage_tabs = Segmented([(s, s) for s in STAGES], self.stage)
        self.stage_tabs.changed.connect(self._set_stage)
        self.runs_tabs = Segmented([(str(n), f"{n} 局") for n in RUN_COUNTS], str(self.runs))
        self.runs_tabs.changed.connect(self._set_runs)
        row.addWidget(label("阶段", "kicker"))
        row.addWidget(self.stage_tabs)
        row.addSpacing(8)
        row.addWidget(label("模拟", "kicker"))
        row.addWidget(self.runs_tabs)
        row.addStretch(1)
        row.addWidget(button("载入热门对阵", self.load_featured))
        row.addWidget(button("镜像到敌方", self.mirror_to_b))
        row.addWidget(link_button("互换", self.swap_teams))
        row.addWidget(link_button("清空", self.clear_boards))
        return row

    def _scan_bar(self) -> QHBoxLayout:
        row = QHBoxLayout()
        row.setSpacing(8)
        row.addWidget(label("离线读屏", "kicker"))
        row.addWidget(button("识别当前画面", lambda: self.c.tft_sim.scan_screen("auto"), "primary"))
        row.addWidget(button("识别为敌方", lambda: self.c.tft_sim.scan_screen("enemy")))
        row.addWidget(link_button("从截图识别", self.pick_screenshot))
        row.addStretch(1)
        self.vision_label = label("", "faint")
        row.addWidget(self.vision_label)
        return row

    def _update_vision_label(self) -> None:
        ready, units, samples = self.c.tft_sim.vision_status()
        if not ready:
            self.vision_label.setText("")
        elif units:
            self.vision_label.setText(f"视觉库：已记 {units} 个弈子（{samples} 张）")
        else:
            self.vision_label.setText("视觉库：待学习（点选待确认即可记住）")

    def pick_screenshot(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self, "选择云顶对局截图", "", "图片 (*.png *.jpg *.jpeg *.bmp)")
        if path:
            self.c.tft_sim.scan_screen("auto", image_path=Path(path))

    def refresh(self) -> None:
        if not self.has_catalog():
            clear_layout(self.groups)
            return
        self._update_vision_label()
        if not self.c.tft_sim.is_available():
            clear_layout(self.groups)
            self.verdict.set_placeholder("未安装模拟内核", "请先在 tft-sim 仓库执行 maturin develop --release。")
            return
        if not self._seeded and not self.team_a and not self.team_b:
            self._seeded = True
            self._fill_initial_boards()
        self._rebuild()
        self.run_prediction()

    def _fill_initial_boards(self) -> None:
        catalog = self.c.tft.catalog
        if catalog is None:
            return
        ratings = self.c.tft.ratings
        if len(ratings) >= 2:
            self.team_a = list(board_from_units(catalog, [cu.unit for cu in ratings[0].comp.core[:5]]).units)
            self.team_b = list(board_from_units(catalog, [cu.unit for cu in ratings[1].comp.core[:5]]).units)
        else:
            sample = [u.id for u in sorted(catalog.units.values(), key=lambda x: (-x.cost, x.id))[:4]]
            self.team_a = list(board_from_units(catalog, sample).units)
            self.team_b = list(board_from_units(catalog, sample).units)
        self.meta_a = [None] * len(self.team_a)
        self.meta_b = [None] * len(self.team_b)

    def _pair(self, side: str) -> tuple[list[SimUnit], list[SlotMeta | None]]:
        return (self.team_a, self.meta_a) if side == "a" else (self.team_b, self.meta_b)

    # ------------------------------------------------------------------ 快捷操作
    def load_featured(self) -> None:
        self._fill_initial_boards()
        self._rebuild()
        self.run_prediction()

    def mirror_to_b(self) -> None:
        self.team_b = list(self.team_a)
        self.meta_b = [None] * len(self.team_b)
        self._rebuild()
        self.run_prediction()

    def swap_teams(self) -> None:
        self.team_a, self.team_b = self.team_b, self.team_a
        self.meta_a, self.meta_b = self.meta_b, self.meta_a
        self._rebuild()
        self.run_prediction()

    def clear_boards(self) -> None:
        self.team_a.clear()
        self.team_b.clear()
        self.meta_a.clear()
        self.meta_b.clear()
        self.c.tft_sim.latest = None
        self._rebuild()
        self.verdict.set_placeholder("请添加双方弈子", "点「载入热门对阵」或在下方分别添加己方与敌方弈子。")

    def _set_stage(self, stage: str) -> None:
        self.stage = stage
        self.run_prediction()

    def _set_runs(self, raw: str) -> None:
        self.runs = int(raw)
        self.run_prediction()

    # ------------------------------------------------------------------ 盘面编辑与纠错入库
    def _add_unit(self, side: str, unit_id: str, star: int, row_idx: int, item_id: str) -> None:
        roster, metas = self._pair(side)
        used = {(u.row, u.col) for u in roster}
        col = next((c for c in (3, 2, 4, 1, 5, 0, 6) if (row_idx, c) not in used), None)
        if col is None:
            return
        roster.append(SimUnit(unit_id, star=star, row=row_idx, col=col, items=(item_id,) if item_id else ()))
        metas.append(None)
        self._rebuild()
        self.run_prediction()

    def _confirm_slot(self, side: str, idx: int, unit_id: str) -> None:
        """点选 Top-3 候选或手动改对弈子：替换槽位、去掉黄标，并把该格 3D 特征记入本地视觉库。"""
        roster, metas = self._pair(side)
        if not (0 <= idx < len(roster)):
            return
        u = roster[idx]
        roster[idx] = SimUnit(unit_id, star=u.star, row=u.row, col=u.col, items=u.items)
        if idx < len(metas):
            metas[idx] = SlotMeta(confident=True, source="manual", score=1.0)
        self.c.tft_sim.confirm_unit(side, u.row, u.col, unit_id)
        self._update_vision_label()
        self._rebuild()
        self.run_prediction()

    def _cycle_star(self, side: str, idx: int) -> None:
        roster, _ = self._pair(side)
        u = roster[idx]
        roster[idx] = SimUnit(u.unit_id, star=(u.star % 3) + 1, row=u.row, col=u.col, items=u.items)
        self._rebuild()
        self.run_prediction()

    def _toggle_row(self, side: str, idx: int) -> None:
        roster, _ = self._pair(side)
        u = roster[idx]
        target_row = 3 if u.row == 0 else 0
        used = {(x.row, x.col) for i, x in enumerate(roster) if i != idx}
        col = next((c for c in (u.col, 3, 2, 4, 1, 5, 0, 6) if (target_row, c) not in used), u.col)
        roster[idx] = SimUnit(u.unit_id, star=u.star, row=target_row, col=col, items=u.items)
        self._rebuild()
        self.run_prediction()

    def _remove_unit(self, side: str, idx: int) -> None:
        roster, metas = self._pair(side)
        if 0 <= idx < len(roster):
            roster.pop(idx)
            if idx < len(metas):
                metas.pop(idx)
        self._rebuild()
        self.run_prediction()

    def run_prediction(self) -> None:
        if not self.team_a or not self.team_b:
            self.verdict.set_placeholder("双方至少各上阵 1 个弈子", "添加后将自动计算实时胜率。")
            return
        self.c.tft_sim.predict(SimBoard(tuple(self.team_a)), SimBoard(tuple(self.team_b)), stage=self.stage, runs=self.runs)

    # ------------------------------------------------------------------ 界面渲染
    def _rebuild(self, pred: BattlePrediction | None = None) -> None:
        clear_layout(self.groups)
        catalog = self.c.tft.catalog
        if catalog is None:
            return
        shown_pred = pred if pred is not None else (self.c.tft_sim.latest if (self.team_a and self.team_b) else None)
        self.add_group(GroupLabel(self.theme, [f"{len(self.team_a)} 人"], title="己方"), self._team_box("a", catalog), spare=10)
        self.add_group(GroupLabel(self.theme, [f"{len(self.team_b)} 人"], title="敌方"), self._team_box("b", catalog), spare=10)
        if shown_pred is not None:
            self.add_group(GroupLabel(self.theme, [f"{shown_pred.runs} 局"], title="表现"), self._stats_box(shown_pred), spare=10)

    def _team_box(self, side: str, catalog: Catalog) -> QVBoxLayout:
        roster, metas = self._pair(side)
        col = QVBoxLayout()
        col.setSpacing(6)
        col.addLayout(self._adder_bar(side, catalog))
        if not roster:
            col.addWidget(label("尚未添加弈子", "muted"))
            return col
        rows = [self._unit_row(side, i, u, metas[i] if i < len(metas) else None, catalog) for i, u in enumerate(roster)]
        col.addLayout(self.ruled(rows))
        return col

    def _adder_bar(self, side: str, catalog: Catalog) -> QHBoxLayout:
        bar = QHBoxLayout()
        bar.setSpacing(6)
        unit_box = combo_box()
        for u in sorted(catalog.units.values(), key=lambda x: (x.cost, x.name)):
            unit_box.addItem(f"{u.cost}费 {u.name}", u.id)
        star_box = combo_box()
        for st in (1, 2, 3):
            star_box.addItem(f"{st}星", st)
        star_box.setCurrentIndex(1)
        row_box = combo_box()
        for r, name in ((0, "前排"), (1, "次前"), (3, "后排")):
            row_box.addItem(name, r)
        item_box = combo_box()
        item_box.addItem("无装备", "")
        for it in sorted((i for i in catalog.items.values() if i.kind == 2), key=lambda x: x.name):
            item_box.addItem(it.name, it.id)

        def add_now() -> None:
            self._add_unit(side, str(unit_box.currentData()), int(star_box.currentData()), int(row_box.currentData()), str(item_box.currentData()))

        bar.addWidget(unit_box, 2)
        bar.addWidget(star_box)
        bar.addWidget(row_box)
        bar.addWidget(item_box, 2)
        bar.addWidget(button("添加", add_now))
        return bar

    def _unit_row(self, side: str, idx: int, u: SimUnit, meta: SlotMeta | None, catalog: Catalog) -> QWidget:
        w = QWidget()
        outer = QVBoxLayout(w)
        outer.setContentsMargins(0, 4, 0, 4)
        outer.setSpacing(4)

        top = QHBoxLayout()
        top.setSpacing(10)
        found = catalog.unit(u.unit_id)
        name = found.name if found else u.unit_id
        gear = " / ".join(it.name if (it := catalog.item(iid)) else iid for iid in u.items) or "无装备"
        if meta is not None and not meta.confident:
            top.addWidget(_WarnTag(self.theme))
        top.addWidget(label(f"{name} {u.star}星", "body"))
        top.addWidget(label(f"{ROW_LABELS.get(u.row, f'第{u.row + 1}排')} · 第{u.col + 1}列", "mono"))
        top.addWidget(label(gear, "muted"), 1)
        top.addWidget(link_button("升星", lambda s=side, i=idx: self._cycle_star(s, i)))
        top.addWidget(link_button("换排", lambda s=side, i=idx: self._toggle_row(s, i)))
        top.addWidget(link_button("移除", lambda s=side, i=idx: self._remove_unit(s, i)))
        outer.addLayout(top)

        if meta is not None and not meta.confident:
            fix = QHBoxLayout()
            fix.setSpacing(8)
            fix.addWidget(label("快捷修正", "faint"))
            for cid, _sc in meta.candidates[:3]:
                cu = catalog.unit(cid)
                cname = cu.name if cu else cid
                fix.addWidget(button(cname, lambda s=side, i=idx, uid=cid: self._confirm_slot(s, i, uid)))
            picker = combo_box()
            for cu in sorted(catalog.units.values(), key=lambda x: (x.cost, x.name)):
                picker.addItem(f"{cu.cost}费 {cu.name}", cu.id)
            cur = picker.findData(u.unit_id)
            if cur >= 0:
                picker.setCurrentIndex(cur)
            fix.addWidget(picker)
            fix.addWidget(link_button("确认", lambda s=side, i=idx, p=picker: self._confirm_slot(s, i, str(p.currentData()))))
            fix.addStretch(1)
            outer.addLayout(fix)
        return w

    def _stats_box(self, pred: BattlePrediction) -> QVBoxLayout:
        col = QVBoxLayout()
        col.setSpacing(4)
        col.addWidget(label(f"己方（平均存活 {pred.team_a_survivors:.2f} 人，预计对敌扣血 {pred.expected_damage_to_b:.1f}）", "kicker"))
        for u in sorted(pred.team_a_units, key=lambda x: -x.damage_dealt):
            col.addWidget(self._pred_row(u))
        col.addWidget(rule())
        col.addWidget(label(f"敌方（平均存活 {pred.team_b_survivors:.2f} 人，预计对己扣血 {pred.expected_damage_to_a:.1f}）", "kicker"))
        for u in sorted(pred.team_b_units, key=lambda x: -x.damage_dealt):
            col.addWidget(self._pred_row(u))
        return col

    @staticmethod
    def _pred_row(u: UnitPrediction) -> QWidget:
        w = QWidget()
        lay = QHBoxLayout(w)
        lay.setContentsMargins(0, 2, 0, 2)
        lay.setSpacing(12)
        lay.addWidget(label(f"{u.name} {u.star}星", "body"), 2)
        lay.addWidget(label(f"存活 {u.survival_rate:.0%}", "mono"), 1, Qt.AlignRight)
        lay.addWidget(label(f"伤害 {u.damage_dealt:,.0f}", "mono"), 1, Qt.AlignRight)
        lay.addWidget(label(f"承伤 {u.damage_taken:,.0f}", "mono"), 1, Qt.AlignRight)
        lay.addWidget(label(f"施法 {u.casts:.1f}次", "mono"), 1, Qt.AlignRight)
        return w

    # ------------------------------------------------------------------ 预测结果
    def _on_scanned(self, inferred: InferredMatch, target: str, note: str) -> None:
        self._scan_note = note
        if inferred.stage in STAGES:
            self.stage = inferred.stage
            self.stage_tabs.set_current(self.stage)
        if target == "enemy":
            units = inferred.team_a.units or inferred.team_b.units
            metas = inferred.meta_a if inferred.team_a.units else inferred.meta_b
            self.team_b = list(units)
            self.meta_b = list(metas)
        else:
            if inferred.team_a.units:
                self.team_a = list(inferred.team_a.units)
                self.meta_a = list(inferred.meta_a)
            if inferred.team_b.units:
                self.team_b = list(inferred.team_b.units)
                self.meta_b = list(inferred.meta_b)
        self._update_vision_label()
        self._rebuild()
        if self.team_a and self.team_b:
            self.run_prediction()
        else:
            self.verdict.set_text(note, "切到对手棋盘点「识别为敌方」，或点「镜像到敌方」即可立刻算出胜率。")

    def _on_predicted(self, pred: BattlePrediction) -> None:
        title = f"己方胜率 {pred.win_rate:.1%}"
        prefix = f"{self._scan_note} · " if self._scan_note else ""
        sub = (f"{prefix}{pred.runs:,} 局模拟 · {pred.elapsed_ms:.0f} ms · "
               f"敌方 {pred.loss_rate:.1%} · 平均 {pred.avg_duration_s:.1f} 秒 · "
               f"预计对敌扣血 {pred.expected_damage_to_b:.1f} / 对己 {pred.expected_damage_to_a:.1f}")
        self.verdict.set_text(title, sub)
        self._rebuild(pred)

    def _on_failed(self, msg: str) -> None:
        self.verdict.set_placeholder("暂时无法预测", msg)
