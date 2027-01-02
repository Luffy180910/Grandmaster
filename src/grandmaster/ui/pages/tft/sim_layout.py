"""云顶「对局预测」页的顶部工具栏、读屏条、分组列表构建与文案格式化。"""

from __future__ import annotations

from collections.abc import Callable

from PySide6.QtWidgets import QHBoxLayout, QLabel, QVBoxLayout

from grandmaster.engine.tft.battle_sim import RUN_COUNTS, STAGES, BattlePrediction
from grandmaster.ui.widgets.basic import Segmented, button, clear_layout, label, link_button
from grandmaster.ui.widgets.tft import sim_roster as roster_ui
from grandmaster.ui.widgets.tft.sim_controls import build_unit_inspector, format_active_traits
from grandmaster.ui.widgets.tft.table import GroupLabel


def build_toolbar(
    stage: str,
    runs: int,
    *,
    on_stage: Callable[[str], None],
    on_runs: Callable[[str], None],
    on_featured: Callable[[], None],
    on_mirror: Callable[[], None],
    on_swap: Callable[[], None],
    on_clear: Callable[[], None],
) -> tuple[QHBoxLayout, Segmented, Segmented]:
    row = QHBoxLayout()
    row.setSpacing(10)
    stage_tabs = Segmented([(s, s) for s in STAGES], stage)
    stage_tabs.changed.connect(on_stage)
    runs_tabs = Segmented([(str(n), f"{n} 局") for n in RUN_COUNTS], str(runs))
    runs_tabs.changed.connect(on_runs)
    for w in (label("阶段", "kicker"), stage_tabs, label("模拟", "kicker"), runs_tabs):
        row.addWidget(w)
    row.addStretch(1)
    for w in (
        button("载入热门对阵", on_featured),
        button("镜像到敌方", on_mirror),
        link_button("互换", on_swap),
        link_button("清空", on_clear),
    ):
        row.addWidget(w)
    return row, stage_tabs, runs_tabs


def build_scan_bar(
    *,
    on_scan_auto: Callable[[], None],
    on_scan_enemy: Callable[[], None],
    on_pick_shot: Callable[[], None],
) -> tuple[QHBoxLayout, QLabel]:
    row = QHBoxLayout()
    row.setSpacing(8)
    vision_label = label("", "faint")
    for w in (
        label("离线读屏", "kicker"),
        button("识别当前画面", on_scan_auto, "primary"),
        button("识别为敌方", on_scan_enemy),
        link_button("从截图识别", on_pick_shot),
    ):
        row.addWidget(w)
    row.addStretch(1)
    row.addWidget(vision_label)
    return row, vision_label


def format_vision_status(ready: bool, units: int, samples: int) -> str:
    if not ready:
        return ""
    if units:
        return f"视觉库：已记 {units} 个弈子（{samples} 张）"
    return "视觉库：待学习（点选待确认即可记住）"


def format_prediction_verdict(pred: BattlePrediction, scout_name: str, scan_note: str) -> tuple[str, str]:
    title = f"己方胜率 {pred.win_rate:.1%}（{scout_name}）"
    prefix = f"{scan_note} · " if scan_note else ""
    cal = f" · 真机校准 {pred.calibrated_win_rate:.1%}" if pred.calibrated_win_rate is not None else ""
    sub = (
        f"{prefix}{pred.runs:,} 局模拟{cal} · {pred.elapsed_ms:.0f} ms · 敌方 {pred.loss_rate:.1%} · "
        f"平均 {pred.avg_duration_s:.1f} 秒 · 预计对敌扣血 {pred.expected_damage_to_b:.1f} / 对己 {pred.expected_damage_to_a:.1f}"
    )
    return title, sub


def rebuild_sim_groups(page, pred: BattlePrediction | None = None) -> None:
    """按当前选中弈子、目标空位、双方阵容与模拟统计重建下方分组列表。"""
    clear_layout(page.groups)
    if (catalog := page.c.tft.catalog) is None:
        return
    shown_pred = pred if pred is not None else (page.c.tft_sim.latest if (page.team_a and page.team_b) else None)
    if page.selected is not None:
        s_side, s_idx = page.selected
        s_roster, s_metas = page._pair(s_side)
        if 0 <= s_idx < len(s_roster):
            insp_lay = QVBoxLayout()
            insp_lay.addWidget(build_unit_inspector(
                page.theme,
                catalog,
                s_side,
                s_idx,
                s_roster[s_idx],
                s_metas[s_idx] if s_idx < len(s_metas) else None,
                on_unit=page._change_unit,
                on_star_set=page._set_unit_star,
                on_row=page._toggle_row,
                on_items=page._set_unit_items,
                on_duplicate=page._duplicate_unit,
                on_confirm=page._confirm_slot,
                on_remove=page._remove_unit,
            ))
            page.add_group(GroupLabel(page.theme, ["快速修改"], title="选中"), insp_lay, spare=8)
    elif page.target_cell is not None:
        add_lay = QVBoxLayout()
        add_lay.addWidget(roster_ui.build_cell_adder(*page.target_cell, catalog, page._place_at_cell))
        page.add_group(GroupLabel(page.theme, ["点击放子"], title="空位"), add_lay, spare=8)

    tr_a = format_active_traits(shown_pred.team_a_traits) if shown_pred else ""
    tr_b = format_active_traits(shown_pred.team_b_traits) if shown_pred else ""
    for side, title, tr_txt in (("a", "己方", tr_a), ("b", page.scout.current.name, tr_b)):
        roster, metas = page._pair(side)
        augs = page.augments_a if side == "a" else page.augments_b
        page.add_group(
            GroupLabel(page.theme, [f"{len(roster)} 人"], title=title),
            roster_ui.build_team_box(
                page.theme,
                side,
                roster,
                metas,
                augs,
                page.selected,
                tr_txt,
                catalog,
                page.ruled,
                on_add=page._add_unit,
                on_augments=page._set_augments,
                on_select=page._select_unit,
                on_star=page._cycle_star,
                on_row=page._toggle_row,
                on_remove=page._remove_unit,
                on_confirm=page._confirm_slot,
            ),
            spare=10,
        )
    if shown_pred is not None:
        page.add_group(
            GroupLabel(page.theme, [f"{shown_pred.runs} 局"], title="表现"),
            roster_ui.build_stats_box(shown_pred),
            spare=10,
        )
