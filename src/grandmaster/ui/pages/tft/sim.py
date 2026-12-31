"""云顶小局对局胜负预测与战斗可视化页：8×7 纸墨棋盘点选布阵、30Hz 过程回放、三装备/符文编排与离线读屏。"""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path

from PySide6.QtWidgets import QFileDialog, QHBoxLayout, QVBoxLayout

from grandmaster.engine.tft.battle_sim import RUN_COUNTS, STAGES, BattlePrediction, BattleReplay, SimBoard, SimUnit, board_from_units
from grandmaster.engine.tft.board_infer import InferredMatch, SlotMeta
from grandmaster.engine.tft.pos_search import PositioningCandidate
from grandmaster.ui.context import UiContext
from grandmaster.ui.pages.tft.common import TftPage
from grandmaster.ui.widgets.basic import Segmented, button, clear_layout, label, link_button, rule
from grandmaster.ui.widgets.tft import sim_roster as roster_ui
from grandmaster.ui.widgets.tft.sim_controls import SimReplayPanel, build_unit_inspector, format_active_traits
from grandmaster.ui.widgets.tft.sim_pos_bar import SimPosBar
from grandmaster.ui.widgets.tft.table import GroupLabel

NOTE = "基于 tft-sim 0.2 确定性 30Hz 六角格引擎蒙特卡洛模拟（含定位回蓝、羁绊阶梯、重伤破抗、保命装与真实技能数值）。"


class TftSimPage(TftPage):
    def __init__(self, ctx: UiContext) -> None:
        super().__init__(ctx, "对局预测")
        self.team_a: list[SimUnit] = []
        self.team_b: list[SimUnit] = []
        self.augments_a: list[str] = []
        self.augments_b: list[str] = []
        self.meta_a: list[SlotMeta | None] = []
        self.meta_b: list[SlotMeta | None] = []
        self.selected: tuple[str, int] | None = None
        self.target_cell: tuple[str, int, int] | None = None
        self.stage, self.runs, self._seeded, self._scan_note = "4-2", 1000, False, ""

        sim = self.c.tft_sim
        sim.predicted.connect(self._on_predicted)
        sim.replayChanged.connect(self._on_replay_changed)
        sim.boardScanned.connect(self._on_scanned)
        sim.galleryChanged.connect(self._update_vision_label)
        sim.failed.connect(self._on_failed)
        sim.pos.busyChanged.connect(lambda b: self.pos_bar.set_busy(b))
        sim.pos.progress.connect(lambda bd, note: self.pos_bar.push_progress(bd, note))
        sim.pos.optimized.connect(lambda res: self.pos_bar.show_result(res))
        sim.pos.overlayVisibleChanged.connect(lambda v: self.pos_bar.set_overlay_visible(v))
        sim.pos.failed.connect(lambda msg: self.pos_bar.show_error(msg))

        self.pos_bar = SimPosBar(
            self.theme, on_optimize=self.optimize_positions,
            on_preview_board=self._preview_pos_board, on_pick_candidate=self._apply_pos_candidate,
            on_toggle_overlay=self._toggle_pos_overlay,
        )
        self.replay_panel = SimReplayPanel(
            self.theme, self.icons, self._on_board_cell_clicked, sim.request_replay,
            on_cell_dragged=self._on_board_cell_dragged, on_cell_right_clicked=self._on_board_right_clicked,
        )

        self.add_head(self.verdict)
        lay = self.body
        for item, gap in ((self._toolbar(), 6), (self._scan_bar(), 4), (self.pos_bar, 4), (rule(), 6),
                          (self.replay_panel, 0), (self.groups, 4)):
            if gap:
                lay.addSpacing(gap)
            (lay.addLayout if isinstance(item, (QHBoxLayout, QVBoxLayout)) else lay.addWidget)(item)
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
        for w in (label("阶段", "kicker"), self.stage_tabs):
            row.addWidget(w)
        row.addSpacing(8)
        for w in (label("模拟", "kicker"), self.runs_tabs):
            row.addWidget(w)
        row.addStretch(1)
        for w in (button("载入热门对阵", self.load_featured), button("镜像到敌方", self.mirror_to_b),
                  link_button("互换", self.swap_teams), link_button("清空", self.clear_boards)):
            row.addWidget(w)
        return row

    def _scan_bar(self) -> QHBoxLayout:
        row = QHBoxLayout()
        row.setSpacing(8)
        for w in (label("离线读屏", "kicker"), button("识别当前画面", lambda: self.c.tft_sim.scan_screen("auto"), "primary"),
                  button("识别为敌方", lambda: self.c.tft_sim.scan_screen("enemy")), link_button("从截图识别", self.pick_screenshot)):
            row.addWidget(w)
        row.addStretch(1)
        self.vision_label = label("", "faint")
        row.addWidget(self.vision_label)
        return row

    def _update_vision_label(self) -> None:
        ready, units, samples = self.c.tft_sim.vision_status()
        txt = "" if not ready else (f"视觉库：已记 {units} 个弈子（{samples} 张）" if units else "视觉库：待学习（点选待确认即可记住）")
        self.vision_label.setText(txt)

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
            self.replay_panel.hide()
            self.verdict.set_placeholder("未安装模拟内核", "请先在 tft-sim 仓库执行 maturin develop --release。")
            return
        self.replay_panel.show()
        if not self._seeded and not self.team_a and not self.team_b:
            self._seeded = True
            self._fill_initial_boards()
        self._sync_board_canvas()
        self._rebuild()
        self.run_prediction()

    def _fill_initial_boards(self) -> None:
        catalog = self.c.tft.catalog
        if catalog is None:
            return
        ratings = self.c.tft.ratings
        if len(ratings) >= 2:
            c0, c1 = ratings[0].comp, ratings[1].comp
            self.team_a = list(board_from_units(catalog, [cu.unit for cu in c0.core[:6]], items_by_unit=c0.items).units)
            self.team_b = list(board_from_units(catalog, [cu.unit for cu in c1.core[:6]], items_by_unit=c1.items).units)
        else:
            sample = [u.id for u in sorted(catalog.units.values(), key=lambda x: (-x.cost, x.id))[:4]]
            self.team_a = list(board_from_units(catalog, sample).units)
            self.team_b = list(board_from_units(catalog, sample).units)
        self.meta_a, self.meta_b = [None] * len(self.team_a), [None] * len(self.team_b)
        self.selected, self.target_cell = (("a", 0) if self.team_a else None), None

    def _pair(self, side: str) -> tuple[list[SimUnit], list[SlotMeta | None]]:
        return (self.team_a, self.meta_a) if side == "a" else (self.team_b, self.meta_b)

    def _sync_board_canvas(self) -> None:
        if self.selected is not None and not (0 <= self.selected[1] < len(self._pair(self.selected[0])[0])):
            self.selected = None
        self.replay_panel.set_boards(
            self.c.tft.catalog, self.team_a, self.team_b, self.meta_a, self.meta_b, self.selected, self.target_cell,
        )

    def _reset_pos(self) -> None:
        self.c.tft_sim.pos.cancel()
        self.c.tft_sim.pos.hide_overlay()
        self.pos_bar.clear_result()

    def _after_edit(self, *, reset_pos: bool = True, predict: bool = True) -> None:
        if reset_pos:
            self._reset_pos()
        self._sync_board_canvas()
        self._rebuild()
        if predict:
            self.run_prediction()

    def optimize_positions(self) -> None:
        if not self.team_a:
            self.pos_bar.show_error("请先添加至少 1 名己方弈子")
            return
        team_a = SimBoard(tuple(self.team_a), tuple(self.augments_a))
        team_b = SimBoard(tuple(self.team_b), tuple(self.augments_b)) if self.team_b else None
        self.c.tft_sim.pos.optimize(team_a, team_b, stage=self.stage)

    def _preview_pos_board(self, board: SimBoard) -> None:
        self.replay_panel.set_boards(
            self.c.tft.catalog, list(board.units), self.team_b, self.meta_a, self.meta_b, self.selected, None,
        )

    def _apply_pos_candidate(self, cand: PositioningCandidate) -> None:
        self.team_a = list(cand.board.units)
        self._after_edit(reset_pos=False, predict=bool(self.team_a and self.team_b))
        res = self.c.tft_sim.pos.latest
        if res is None:
            return
        if cand.is_baseline and res.improved:
            self.c.tft_sim.pos.hide_overlay()
        elif self.c.settings.tft_pos_overlay:
            self.c.tft_sim.pos.show_overlay(res, cand)

    def _toggle_pos_overlay(self, res, cand: PositioningCandidate) -> None:
        if self.c.tft_sim.pos.overlay_visible:
            self.c.tft_sim.pos.hide_overlay()
        else:
            self.c.tft_sim.pos.show_overlay(res, cand)

    # ------------------------------------------------------------------ 棋盘点选、拖拽与快捷操作
    def _on_board_cell_clicked(self, side: str, row: int, col: int) -> None:
        roster, _ = self._pair(side)
        hit_idx = next((i for i, u in enumerate(roster) if (u.row, u.col) == (row, col)), None)
        if hit_idx is not None:
            self.selected = None if self.selected == (side, hit_idx) else (side, hit_idx)
            self.target_cell = None
            self._after_edit(reset_pos=False, predict=False)
            return
        if self.selected is not None and self.selected[0] == side and 0 <= self.selected[1] < len(roster):
            sel_i = self.selected[1]
            roster[sel_i] = replace(roster[sel_i], row=row, col=col)
            self.target_cell = None
            self._after_edit()
            return
        self.selected, self.target_cell = None, (side, row, col)
        self._after_edit(reset_pos=False, predict=False)

    def _on_board_cell_dragged(self, ss: str, sr: int, sc: int, ds: str, dr: int, dc: int) -> None:
        if ss != ds:
            return
        moved = roster_ui.drag_move_or_swap(self._pair(ss)[0], sr, sc, dr, dc)
        if moved is not None:
            self.selected, self.target_cell = (ss, moved), None
            self._after_edit()

    def _on_board_right_clicked(self, side: str, row: int, col: int, global_pos: object) -> None:
        roster, _ = self._pair(side)
        hit = next((i for i, u in enumerate(roster) if (u.row, u.col) == (row, col)), None)
        if hit is None:
            self.selected, self.target_cell = None, (side, row, col)
            self._after_edit(reset_pos=False, predict=False)
            return
        self.selected, self.target_cell = (side, hit), None
        self._after_edit(reset_pos=False, predict=False)
        roster_ui.build_unit_context_menu(
            self, side, hit, roster[hit], on_star_set=self._set_unit_star, on_row=self._toggle_row,
            on_clear_items=lambda s, i: self._set_unit_items(s, i, ()),
            on_duplicate=self._duplicate_unit, on_remove=self._remove_unit,
        ).exec(global_pos)

    def load_featured(self) -> None:
        self._fill_initial_boards()
        self._after_edit()

    def mirror_to_b(self) -> None:
        self.team_b, self.augments_b = list(self.team_a), list(self.augments_a)
        self.meta_b = [None] * len(self.team_b)
        self._after_edit()

    def swap_teams(self) -> None:
        self.team_a, self.team_b = self.team_b, self.team_a
        self.augments_a, self.augments_b = self.augments_b, self.augments_a
        self.meta_a, self.meta_b = self.meta_b, self.meta_a
        self.selected = None
        self._after_edit()

    def clear_boards(self) -> None:
        for lst in (self.team_a, self.team_b, self.augments_a, self.augments_b, self.meta_a, self.meta_b):
            lst.clear()
        self.selected = self.target_cell = None
        self.c.tft_sim.latest = self.c.tft_sim.latest_replay = None
        self.replay_panel.set_replay(None, "representative")
        self._after_edit(predict=False)
        self.verdict.set_placeholder("请添加双方弈子", "点「载入热门对阵」或在下方分别添加己方与敌方弈子。")

    def _set_stage(self, stage: str) -> None:
        self.stage = stage
        self.run_prediction()

    def _set_runs(self, raw: str) -> None:
        self.runs = int(raw)
        self.run_prediction()

    # ------------------------------------------------------------------ 盘面编辑与纠错入库
    def _add_unit(self, side: str, unit_id: str, star: int, row_idx: int, item_id: str) -> None:
        pref = (self.target_cell[1], self.target_cell[2]) if (self.target_cell and self.target_cell[0] == side) else None
        idx = roster_ui.add_to_roster(*self._pair(side), unit_id, star, row_idx, item_id, preferred=pref)
        if idx is not None:
            self.selected, self.target_cell = (side, idx), None
            self._after_edit()

    def _place_at_cell(self, side: str, unit_id: str, star: int, row: int, col: int, item_id: str) -> None:
        roster, metas = self._pair(side)
        if any((u.row, u.col) == (row, col) for u in roster):
            return
        idx = roster_ui.add_to_roster(roster, metas, unit_id, star, row, item_id, preferred=(row, col))
        if idx is not None:
            self.selected, self.target_cell = (side, idx), None
            self._after_edit()

    def _set_unit_items(self, side: str, idx: int, items: tuple[str, ...]) -> None:
        roster, _ = self._pair(side)
        if 0 <= idx < len(roster) and roster[idx].items != items:
            roster[idx] = replace(roster[idx], items=items[:3])
            self._after_edit()

    def _set_augments(self, side: str, augs: list[str]) -> None:
        self._reset_pos()
        if side == "a":
            self.augments_a = augs[:3]
        else:
            self.augments_b = augs[:3]
        self.run_prediction()

    def _confirm_slot(self, side: str, idx: int, unit_id: str) -> None:
        roster, metas = self._pair(side)
        if not (0 <= idx < len(roster)):
            return
        u = roster[idx]
        roster[idx] = replace(u, unit_id=unit_id)
        if idx < len(metas):
            metas[idx] = SlotMeta(confident=True, source="manual", score=1.0)
        self.c.tft_sim.confirm_unit(side, u.row, u.col, unit_id)
        self._update_vision_label()
        self._after_edit()

    def _change_unit(self, side: str, idx: int, unit_id: str) -> None:
        roster, metas = self._pair(side)
        if not (0 <= idx < len(roster)) or roster[idx].unit_id == unit_id:
            return
        if idx < len(metas) and metas[idx] is not None and not metas[idx].confident:
            self._confirm_slot(side, idx, unit_id)
            return
        roster[idx] = replace(roster[idx], unit_id=unit_id)
        self._after_edit()

    def _set_unit_star(self, side: str, idx: int, star: int) -> None:
        roster, _ = self._pair(side)
        if 0 <= idx < len(roster) and roster[idx].star != star:
            roster[idx] = replace(roster[idx], star=star)
            self._after_edit()

    def _duplicate_unit(self, side: str, idx: int) -> None:
        new_idx = roster_ui.duplicate_in_roster(*self._pair(side), idx)
        if new_idx is not None:
            self.selected = (side, new_idx)
            self._after_edit()

    def _cycle_star(self, side: str, idx: int) -> None:
        self._set_unit_star(side, idx, (self._pair(side)[0][idx].star % 3) + 1)

    def _toggle_row(self, side: str, idx: int) -> None:
        roster_ui.toggle_row_in_roster(self._pair(side)[0], idx)
        self._after_edit()

    def _remove_unit(self, side: str, idx: int) -> None:
        roster, metas = self._pair(side)
        if 0 <= idx < len(roster):
            roster.pop(idx)
            if idx < len(metas):
                metas.pop(idx)
        if self.selected == (side, idx):
            self.selected = None
        self._after_edit()

    def _select_unit(self, side: str, idx: int) -> None:
        self.selected = (side, idx)
        self._after_edit(reset_pos=False, predict=False)

    def run_prediction(self) -> None:
        if not self.team_a or not self.team_b:
            self.verdict.set_placeholder("双方至少各上阵 1 个弈子", "添加后将自动计算实时胜率并生成单局战斗回放。")
            return
        self.c.tft_sim.predict(
            SimBoard(tuple(self.team_a), tuple(self.augments_a)),
            SimBoard(tuple(self.team_b), tuple(self.augments_b)),
            stage=self.stage,
            runs=self.runs,
        )

    # ------------------------------------------------------------------ 界面渲染
    def _rebuild(self, pred: BattlePrediction | None = None) -> None:
        clear_layout(self.groups)
        catalog = self.c.tft.catalog
        if catalog is None:
            return
        shown_pred = pred if pred is not None else (self.c.tft_sim.latest if (self.team_a and self.team_b) else None)

        if self.selected is not None:
            s_side, s_idx = self.selected
            s_roster, s_metas = self._pair(s_side)
            if 0 <= s_idx < len(s_roster):
                insp_lay = QVBoxLayout()
                insp_lay.addWidget(build_unit_inspector(
                    self.theme, catalog, s_side, s_idx, s_roster[s_idx],
                    s_metas[s_idx] if s_idx < len(s_metas) else None,
                    on_unit=self._change_unit, on_star_set=self._set_unit_star, on_row=self._toggle_row,
                    on_items=self._set_unit_items, on_duplicate=self._duplicate_unit,
                    on_confirm=self._confirm_slot, on_remove=self._remove_unit,
                ))
                self.add_group(GroupLabel(self.theme, ["快速修改"], title="选中"), insp_lay, spare=8)
        elif self.target_cell is not None:
            t_side, t_r, t_c = self.target_cell
            add_lay = QVBoxLayout()
            add_lay.addWidget(roster_ui.build_cell_adder(t_side, t_r, t_c, catalog, self._place_at_cell))
            self.add_group(GroupLabel(self.theme, ["点击放子"], title="空位"), add_lay, spare=8)

        tr_a = format_active_traits(shown_pred.team_a_traits) if shown_pred else ""
        tr_b = format_active_traits(shown_pred.team_b_traits) if shown_pred else ""
        for side, title, tr_txt in (("a", "己方", tr_a), ("b", "敌方", tr_b)):
            roster, metas = self._pair(side)
            augs = self.augments_a if side == "a" else self.augments_b
            self.add_group(
                GroupLabel(self.theme, [f"{len(roster)} 人"], title=title),
                roster_ui.build_team_box(
                    self.theme, side, roster, metas, augs, self.selected, tr_txt, catalog, self.ruled,
                    on_add=self._add_unit, on_augments=self._set_augments, on_select=self._select_unit,
                    on_star=self._cycle_star, on_row=self._toggle_row, on_remove=self._remove_unit, on_confirm=self._confirm_slot,
                ),
                spare=10,
            )
        if shown_pred is not None:
            self.add_group(GroupLabel(self.theme, [f"{shown_pred.runs} 局"], title="表现"), roster_ui.build_stats_box(shown_pred), spare=10)

    # ------------------------------------------------------------------ 预测与回放信号
    def _on_scanned(self, inferred: InferredMatch, target: str, note: str) -> None:
        self._reset_pos()
        self._scan_note = note
        if inferred.stage in STAGES:
            self.stage = inferred.stage
            self.stage_tabs.set_current(self.stage)
        if target == "enemy":
            units = inferred.team_a.units or inferred.team_b.units
            self.team_b = list(units)
            self.meta_b = list(inferred.meta_a if inferred.team_a.units else inferred.meta_b)
        else:
            if inferred.team_a.units:
                self.team_a, self.meta_a = list(inferred.team_a.units), list(inferred.meta_a)
            if inferred.team_b.units:
                self.team_b, self.meta_b = list(inferred.team_b.units), list(inferred.meta_b)
        self._update_vision_label()
        self._after_edit(reset_pos=False, predict=bool(self.team_a and self.team_b))
        if not (self.team_a and self.team_b):
            self.verdict.set_text(note, "切到对手棋盘点「识别为敌方」，或点「镜像到敌方」即可立刻算出胜率。")

    def _on_predicted(self, pred: BattlePrediction) -> None:
        title = f"己方胜率 {pred.win_rate:.1%}"
        prefix = f"{self._scan_note} · " if self._scan_note else ""
        sub = (f"{prefix}{pred.runs:,} 局模拟 · {pred.elapsed_ms:.0f} ms · "
               f"敌方 {pred.loss_rate:.1%} · 平均 {pred.avg_duration_s:.1f} 秒 · "
               f"预计对敌扣血 {pred.expected_damage_to_b:.1f} / 对己 {pred.expected_damage_to_a:.1f}")
        self.verdict.set_text(title, sub)
        self.replay_panel.set_prediction_modes(pred)
        self._rebuild(pred)

    def _on_replay_changed(self, replay: BattleReplay | None, mode: str) -> None:
        self.replay_panel.set_replay(replay, mode)

    def _on_failed(self, msg: str) -> None:
        self.verdict.set_placeholder("暂时无法预测", msg)
