"""云顶对局预测页的队伍列表、弈子添加栏与详细战果统计行。"""

from __future__ import annotations

from collections.abc import Callable

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QHBoxLayout, QVBoxLayout, QWidget

from grandmaster.data.tft.model import Catalog
from grandmaster.engine.tft.battle_sim import BattlePrediction, SimUnit, UnitPrediction
from grandmaster.engine.tft.board_infer import SlotMeta
from grandmaster.ui.theme import Theme
from grandmaster.ui.widgets.basic import ElidedLabel, button, label, link_button, rule
from grandmaster.ui.widgets.tft.sim_controls import ROW_LABELS, WarnTag, build_augment_bar, compact_combo


def build_adder_bar(
    side: str,
    catalog: Catalog,
    on_add: Callable[[str, str, int, int, str], None],
) -> QHBoxLayout:
    bar = QHBoxLayout()
    bar.setSpacing(6)
    unit_box = compact_combo(7)
    for u in sorted(catalog.units.values(), key=lambda x: (x.cost, x.name)):
        unit_box.addItem(f"{u.cost}费 {u.name}", u.id)
    star_box = compact_combo(3)
    for st in (1, 2, 3):
        star_box.addItem(f"{st}星", st)
    star_box.setCurrentIndex(1)
    row_box = compact_combo(3)
    for r, name in ((0, "前排"), (1, "次前"), (2, "次后"), (3, "后排")):
        row_box.addItem(name, r)
    item_box = compact_combo(6)
    item_box.addItem("无装备", "")
    for it in sorted((i for i in catalog.items.values() if i.kind in (2, 3, 5, 6)), key=lambda x: (x.kind, x.name)):
        item_box.addItem(it.name, it.id)

    def add_now() -> None:
        on_add(side, str(unit_box.currentData()), int(star_box.currentData()), int(row_box.currentData()), str(item_box.currentData()))

    bar.addWidget(unit_box, 2)
    bar.addWidget(star_box)
    bar.addWidget(row_box)
    bar.addWidget(item_box, 2)
    bar.addWidget(button("添加", add_now))
    return bar


def build_unit_row(
    theme: Theme,
    side: str,
    idx: int,
    u: SimUnit,
    meta: SlotMeta | None,
    selected: bool,
    catalog: Catalog,
    *,
    on_select: Callable[[str, int], None],
    on_star: Callable[[str, int], None],
    on_row: Callable[[str, int], None],
    on_remove: Callable[[str, int], None],
    on_confirm: Callable[[str, int, str], None],
) -> QWidget:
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
        top.addWidget(WarnTag(theme))
    top.addWidget(label(f"{name} {u.star}星", "strong" if selected else "body"))
    top.addWidget(label(f"{ROW_LABELS.get(u.row, f'第{u.row + 1}排')} · 第{u.col + 1}列", "mono"))
    gear_lbl = ElidedLabel(gear)
    gear_lbl.setProperty("role", "muted")
    top.addWidget(gear_lbl, 1)
    top.addWidget(link_button("配装", lambda: on_select(side, idx)))
    top.addWidget(link_button("升星", lambda: on_star(side, idx)))
    top.addWidget(link_button("换排", lambda: on_row(side, idx)))
    top.addWidget(link_button("移除", lambda: on_remove(side, idx)))
    outer.addLayout(top)

    if meta is not None and not meta.confident:
        fix = QHBoxLayout()
        fix.setSpacing(8)
        fix.addWidget(label("快捷修正", "faint"))
        for cid, _sc in meta.candidates[:3]:
            cu = catalog.unit(cid)
            fix.addWidget(button(cu.name if cu else cid, lambda uid=cid: on_confirm(side, idx, uid)))
        picker = compact_combo(6)
        for cu in sorted(catalog.units.values(), key=lambda x: (x.cost, x.name)):
            picker.addItem(f"{cu.cost}费 {cu.name}", cu.id)
        cur = picker.findData(u.unit_id)
        if cur >= 0:
            picker.setCurrentIndex(cur)
        fix.addWidget(picker)
        fix.addWidget(link_button("确认", lambda: on_confirm(side, idx, str(picker.currentData()))))
        fix.addStretch(1)
        outer.addLayout(fix)
    return w


def build_team_box(
    theme: Theme,
    side: str,
    roster: list[SimUnit],
    metas: list[SlotMeta | None],
    augments: list[str],
    selected: tuple[str, int] | None,
    trait_summary: str,
    catalog: Catalog,
    ruled_fn: Callable[[list[QWidget]], QVBoxLayout],
    *,
    on_add: Callable[[str, str, int, int, str], None],
    on_augments: Callable[[str, list[str]], None],
    on_select: Callable[[str, int], None],
    on_star: Callable[[str, int], None],
    on_row: Callable[[str, int], None],
    on_remove: Callable[[str, int], None],
    on_confirm: Callable[[str, int, str], None],
) -> QVBoxLayout:
    col = QVBoxLayout()
    col.setSpacing(6)
    if trait_summary:
        col.addWidget(label(f"激活羁绊：{trait_summary}", "faint"))
    col.addLayout(build_adder_bar(side, catalog, on_add))
    col.addLayout(build_augment_bar(catalog, side, augments, on_augments))
    if not roster:
        col.addWidget(label("尚未添加弈子", "muted"))
        return col
    rows = [
        build_unit_row(
            theme,
            side,
            i,
            u,
            metas[i] if i < len(metas) else None,
            selected == (side, i),
            catalog,
            on_select=on_select,
            on_star=on_star,
            on_row=on_row,
            on_remove=on_remove,
            on_confirm=on_confirm,
        )
        for i, u in enumerate(roster)
    ]
    col.addLayout(ruled_fn(rows))
    return col


def build_stats_box(pred: BattlePrediction) -> QVBoxLayout:
    col = QVBoxLayout()
    col.setSpacing(4)
    ot = f" · 加时率 {pred.overtime_rate:.0%}" if pred.overtime_rate >= 0.01 else ""
    col.addWidget(label(f"己方（平均存活 {pred.team_a_survivors:.2f} 人，预计对敌扣血 {pred.expected_damage_to_b:.1f}{ot}）", "kicker"))
    for u in sorted(pred.team_a_units, key=lambda x: -x.damage_dealt):
        col.addWidget(_pred_row(u))
    col.addWidget(rule())
    col.addWidget(label(f"敌方（平均存活 {pred.team_b_survivors:.2f} 人，预计对己扣血 {pred.expected_damage_to_a:.1f}）", "kicker"))
    for u in sorted(pred.team_b_units, key=lambda x: -x.damage_dealt):
        col.addWidget(_pred_row(u))
    return col


def _pred_row(u: UnitPrediction) -> QWidget:
    w = QWidget()
    lay = QHBoxLayout(w)
    lay.setContentsMargins(0, 2, 0, 2)
    lay.setSpacing(10)
    lay.addWidget(label(f"{u.name} {u.star}星", "body"), 2)
    lay.addWidget(label(f"存活 {u.survival_rate:.0%}", "mono"), 1, Qt.AlignRight)
    lay.addWidget(label(f"伤害 {u.damage_dealt:,.0f}", "mono"), 1, Qt.AlignRight)
    lay.addWidget(label(f"护盾治疗 {u.shield_heal:,.0f}", "mono"), 1, Qt.AlignRight)
    lay.addWidget(label(f"承伤 {u.damage_taken:,.0f}", "mono"), 1, Qt.AlignRight)
    lay.addWidget(label(f"施法 {u.casts:.1f}次", "mono"), 1, Qt.AlignRight)

    fc = f"首大 {u.first_cast_s:.1f} 秒" if u.first_cast_s is not None else "未施法"
    dt = f"平均阵亡 {u.death_time_s:.1f} 秒" if u.death_time_s is not None else "全程存活"
    w.setToolTip(
        f"{u.name} {u.star}星\n"
        f"物理伤害 {u.physical_damage:,.0f} · 魔法伤害 {u.magic_damage:,.0f} · 真实伤害 {u.true_damage:,.0f}\n"
        f"护盾与治疗 {u.shield_heal:,.0f} · 承受伤害 {u.damage_taken:,.0f}\n"
        f"{fc} · {dt}"
    )
    return w
