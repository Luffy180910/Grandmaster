"""云顶小局对局胜负预测与战斗可视化页：8×7 纸墨棋盘、30Hz 回放、装备乘区闭环体检、3 对手侦查槽位与自动站位。"""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path

from PySide6.QtWidgets import QFileDialog, QHBoxLayout, QVBoxLayout

from grandmaster.engine.tft.battle_sim import STAGES, BattlePrediction, BattleReplay, SimBoard, SimUnit
from grandmaster.engine.tft.board_audit import audit_board
from grandmaster.engine.tft.board_infer import InferredMatch, SlotMeta
from grandmaster.engine.tft.pos_search import PositioningCandidate
from grandmaster.ui.context import UiContext
from grandmaster.ui.pages.tft.common import TftPage
from grandmaster.ui.pages.tft.sim_layout import (
    build_scan_bar,
    build_toolbar,
    format_prediction_verdict,
    format_vision_status,
    rebuild_sim_groups,
)
from grandmaster.ui.widgets.basic import clear_layout, rule
from grandmaster.ui.widgets.tft import sim_roster as roster_ui
from grandmaster.ui.widgets.tft.sim_audit import SimAuditPanel
from grandmaster.ui.widgets.tft.sim_controls import SimReplayPanel
from grandmaster.ui.widgets.tft.sim_pos_bar import SimPosBar
from grandmaster.ui.widgets.tft.sim_scout import ScoutPool, SimScoutBar

NOTE = "基于 tft-sim 0.2 确定性 30Hz 六角格引擎蒙特卡洛模拟（含装备乘区/EHP 体检、3 名潜在对手综合寻优与真实技能数值）。"


class TftSimPage(TftPage):
    def __init__(self, ctx: UiContext) -> None:
        super().__init__(ctx, "对局预测")
        self.team_a: list[SimUnit] = []
        self.augments_a: list[str] = []
        self.meta_a: list[SlotMeta | None] = []
        self.scout = ScoutPool()
        self.selected: tuple[str, int] | None = None
        self.target_cell: tuple[str, int, int] | None = None
        self.stage, self.runs, self._seeded, self._scan_note = "4-2", 1000, False, ""

        sim = self.c.tft_sim
        for sig, slot in (
            (sim.predicted, self._on_predicted), (sim.poolPredicted, self._on_pool_predicted),
            (sim.replayChanged, self._on_replay_changed), (sim.boardScanned, self._on_scanned),
            (sim.galleryChanged, self._update_vision_label), (sim.failed, self._on_failed),
            (sim.pos.busyChanged, lambda b: self.pos_bar.set_busy(b)),
            (sim.pos.progress, lambda bd, note: self.pos_bar.push_progress(bd, note)),
            (sim.pos.optimized, lambda res: self.pos_bar.show_result(res)),
            (sim.pos.overlayVisibleChanged, lambda v: self.pos_bar.set_overlay_visible(v)),
            (sim.pos.failed, lambda msg: self.pos_bar.show_error(msg)),
        ):
            sig.connect(slot)

        self.scout_bar = SimScoutBar(
            self.theme, on_select=self.select_scout_slot,
            on_scan_next=lambda: self.c.tft_sim.scan_screen("enemy_next"), on_clear_slot=self.clear_current_scout,
        )
        self.audit_panel = SimAuditPanel(self.theme)
        self.pos_bar = SimPosBar(
            self.theme, on_optimize=self.optimize_positions,
            on_preview_board=self._preview_pos_board, on_pick_candidate=self._apply_pos_candidate,
            on_toggle_overlay=self._toggle_pos_overlay,
        )
        self.replay_panel = SimReplayPanel(
            self.theme, self.icons, self._on_board_cell_clicked, sim.request_replay,
            on_cell_dragged=self._on_board_cell_dragged, on_cell_right_clicked=self._on_board_right_clicked,
        )
        toolbar, self.stage_tabs, self.runs_tabs = build_toolbar(
            self.stage, self.runs,
            on_stage=self._set_stage, on_runs=self._set_runs, on_featured=self.load_featured,
            on_mirror=self.mirror_to_b, on_swap=self.swap_teams, on_clear=self.clear_boards,
        )
        scan_bar, self.vision_label = build_scan_bar(
            on_scan_auto=lambda: self.c.tft_sim.scan_screen("auto"),
            on_scan_enemy=lambda: self.c.tft_sim.scan_screen("enemy"),
            on_pick_shot=self.pick_screenshot,
        )
        self.add_head(self.verdict)
        lay = self.body
        for item, gap in (
            (toolbar, 6), (scan_bar, 4), (self.scout_bar, 4), (self.pos_bar, 4),
            (rule(), 6), (self.audit_panel, 4), (rule(), 6), (self.replay_panel, 0), (self.groups, 4),
        ):
            if gap:
                lay.addSpacing(gap)
            (lay.addLayout if isinstance(item, (QHBoxLayout, QVBoxLayout)) else lay.addWidget)(item)
        lay.addSpacing(8)
        self.add_note(NOTE)
        lay.addStretch(1)

    team_b = property(lambda self: self.scout.current.units, lambda self, v: setattr(self.scout.current, "units", list(v)))
    augments_b = property(lambda self: self.scout.current.augments, lambda self, v: setattr(self.scout.current, "augments", list(v)))
    meta_b = property(lambda self: self.scout.current.meta, lambda self, v: setattr(self.scout.current, "meta", list(v)))

    def _update_vision_label(self) -> None:
        self.vision_label.setText(format_vision_status(*self.c.tft_sim.vision_status()))

    def pick_screenshot(self) -> None:
        if (path := QFileDialog.getOpenFileName(self, "选择云顶对局截图", "", "图片 (*.png *.jpg *.jpeg *.bmp)")[0]):
            self.c.tft_sim.scan_screen("auto", image_path=Path(path))

    def refresh(self) -> None:
        if not self.has_catalog():
            clear_layout(self.groups)
            return
        self._update_vision_label()
        if not self.c.tft_sim.is_available():
            clear_layout(self.groups)
            self.replay_panel.hide()
            self.audit_panel.hide()
            self.verdict.set_placeholder("未安装模拟内核", "请先在 tft-sim 仓库执行 maturin develop --release。")
            return
        self.replay_panel.show()
        self.audit_panel.show()
        if not self._seeded and not self.team_a and not self.team_b:
            self._seeded = True
            self._fill_initial_boards()
        self._after_edit(reset_pos=False, predict=True)

    def _fill_initial_boards(self) -> None:
        if (catalog := self.c.tft.catalog) is None:
            return
        self.team_a, self.team_b = roster_ui.initial_boards(catalog, self.c.tft.ratings)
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

    def _refresh_audit(self) -> None:
        if (catalog := self.c.tft.catalog) is not None:
            sel = self.selected[1] if (self.selected and self.selected[0] == "a") else None
            self.audit_panel.set_audit(audit_board(catalog, SimBoard(tuple(self.team_a), tuple(self.augments_a))), sel)

    def _reset_pos(self) -> None:
        self.c.tft_sim.pos.cancel()
        self.c.tft_sim.pos.hide_overlay()
        self.pos_bar.clear_result()

    def _after_edit(self, *, reset_pos: bool = True, predict: bool = True) -> None:
        if reset_pos:
            self._reset_pos()
            self.scout.clear_win_rates()
        self._sync_board_canvas()
        self._refresh_audit()
        self.scout_bar.sync(self.scout)
        rebuild_sim_groups(self)
        if predict:
            self.run_prediction()

    def select_scout_slot(self, idx: int) -> None:
        if 0 <= idx < len(self.scout.slots) and idx != self.scout.active:
            self.scout.active = idx
            self.selected = None if (self.selected and self.selected[0] == "b") else self.selected
            self.target_cell = None
            self._after_edit(reset_pos=False, predict=True)

    def clear_current_scout(self) -> None:
        self.scout.current.clear()
        self.selected = None if (self.selected and self.selected[0] == "b") else self.selected
        self._after_edit(reset_pos=True, predict=True)

    def optimize_positions(self) -> None:
        if not self.team_a:
            self.pos_bar.show_error("请先添加至少 1 名己方弈子")
            return
        team_a = SimBoard(tuple(self.team_a), tuple(self.augments_a))
        filled = [(name, b) for _, name, b in self.scout.filled_boards()]
        if len(filled) >= 2:
            self.c.tft_sim.pos.optimize(team_a, opponents=filled, stage=self.stage)
        else:
            enemy = SimBoard(tuple(self.team_b), tuple(self.augments_b)) if self.team_b else None
            self.c.tft_sim.pos.optimize(team_a, enemy, stage=self.stage)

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

    def _on_board_cell_clicked(self, side: str, row: int, col: int) -> None:
        roster, _ = self._pair(side)
        hit = next((i for i, u in enumerate(roster) if (u.row, u.col) == (row, col)), None)
        if hit is not None:
            self.selected, self.target_cell = (None if self.selected == (side, hit) else (side, hit)), None
            self._after_edit(reset_pos=False, predict=False)
            return
        if self.selected is not None and self.selected[0] == side and 0 <= self.selected[1] < len(roster):
            roster[self.selected[1]] = replace(roster[self.selected[1]], row=row, col=col)
            self.target_cell = None
            self._after_edit()
            return
        self.selected, self.target_cell = None, (side, row, col)
        self._after_edit(reset_pos=False, predict=False)

    def _on_board_cell_dragged(self, ss: str, sr: int, sc: int, ds: str, dr: int, dc: int) -> None:
        if ss == ds and (moved := roster_ui.drag_move_or_swap(self._pair(ss)[0], sr, sc, dr, dc)) is not None:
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
        self.team_b, self.augments_b, self.meta_b = list(self.team_a), list(self.augments_a), [None] * len(self.team_a)
        self._after_edit()

    def swap_teams(self) -> None:
        a_u, a_g, a_m = list(self.team_a), list(self.augments_a), list(self.meta_a)
        self.team_a, self.augments_a, self.meta_a = list(self.team_b), list(self.augments_b), list(self.meta_b)
        self.team_b, self.augments_b, self.meta_b = a_u, a_g, a_m
        self.selected = None
        self._after_edit()

    def clear_boards(self) -> None:
        for lst in (self.team_a, self.augments_a, self.meta_a):
            lst.clear()
        self.scout.clear_all()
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

    def _add_unit(self, side: str, unit_id: str, star: int, row_idx: int, item_id: str) -> None:
        pref = (self.target_cell[1], self.target_cell[2]) if (self.target_cell and self.target_cell[0] == side) else None
        if (idx := roster_ui.add_to_roster(*self._pair(side), unit_id, star, row_idx, item_id, preferred=pref)) is not None:
            self.selected, self.target_cell = (side, idx), None
            self._after_edit()

    def _place_at_cell(self, side: str, unit_id: str, star: int, row: int, col: int, item_id: str) -> None:
        roster, metas = self._pair(side)
        if not any((u.row, u.col) == (row, col) for u in roster):
            if (idx := roster_ui.add_to_roster(roster, metas, unit_id, star, row, item_id, preferred=(row, col))) is not None:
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
        if (new_idx := roster_ui.duplicate_in_roster(*self._pair(side), idx)) is not None:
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
        board_a = SimBoard(tuple(self.team_a), tuple(self.augments_a))
        self.c.tft_sim.predict(board_a, SimBoard(tuple(self.team_b), tuple(self.augments_b)), stage=self.stage, runs=self.runs)
        filled = [(i, b) for i, _, b in self.scout.filled_boards()]
        if len(filled) >= 2:
            self.c.tft_sim.predict_pool(board_a, filled, stage=self.stage, runs=min(300, self.runs))

    def _on_scanned(self, inferred: InferredMatch, target: str, note: str) -> None:
        self._reset_pos()
        if inferred.stage in STAGES:
            self.stage = inferred.stage
            self.stage_tabs.set_current(self.stage)
        if target == "enemy" or target.startswith("enemy"):
            units = list(inferred.team_a.units or inferred.team_b.units)
            metas = list(inferred.meta_a if inferred.team_a.units else inferred.meta_b)
            slot_name = self.scout.apply_enemy_scan(target, units, metas)
            self._scan_note = f"{note}（已存入{slot_name}）"
        else:
            self._scan_note = note
            if inferred.team_a.units:
                self.team_a, self.meta_a = list(inferred.team_a.units), list(inferred.meta_a)
            if not self.augments_a and (live_augs := getattr(self.c.journal, "current_augments", lambda: ())()):
                self.augments_a = list(live_augs)
            if inferred.team_b.units:
                self.team_b, self.meta_b = list(inferred.team_b.units), list(inferred.meta_b)
        self._update_vision_label()
        self._after_edit(reset_pos=False, predict=bool(self.team_a and self.team_b))
        if not (self.team_a and self.team_b):
            self.verdict.set_text(self._scan_note, "切到对手棋盘点「识别为敌方」，或点「镜像到敌方」即可立刻算出胜率。")

    def _on_predicted(self, pred: BattlePrediction) -> None:
        self.scout.current.win_rate = pred.win_rate
        self.scout_bar.sync(self.scout)
        title, sub = format_prediction_verdict(pred, self.scout.current.name, self._scan_note)
        self.verdict.set_text(title, sub)
        self.replay_panel.set_prediction_modes(pred)
        rebuild_sim_groups(self, pred)

    def _on_pool_predicted(self, results: list) -> None:
        self.scout.apply_pool_predictions(results)
        self.scout_bar.sync(self.scout)

    def _on_replay_changed(self, replay: BattleReplay | None, mode: str) -> None:
        self.replay_panel.set_replay(replay, mode)

    def _on_failed(self, msg: str) -> None:
        self.verdict.set_placeholder("暂时无法预测", msg)
