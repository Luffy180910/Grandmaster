"""从离线读屏结果推断完整的双方云顶盘面（将站位、星级、装备、羁绊与伤害面板头像拼成 SimBoard）。"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

from grandmaster.data.tft.model import Catalog, Unit
from grandmaster.data.tft.stats import TftStats
from grandmaster.engine.tft.battle_sim import SimBoard, SimUnit


@dataclass(frozen=True)
class RawSlot:
    row: int
    col: int
    star: int
    items: tuple[str, ...] = ()


@dataclass(frozen=True)
class RawPanelUnit:
    unit_id: str
    star: int


@dataclass(frozen=True)
class InferredMatch:
    stage: str
    team_a: SimBoard
    team_b: SimBoard
    exact_a: bool
    exact_b: bool
    traits_matched: tuple[tuple[str, int], ...] = ()


def _trait_key(text: str) -> str:
    return "".join(ch.lower() for ch in text if "\u4e00" <= ch <= "\u9fff" or ch.isalnum())


def resolve_traits(catalog: Catalog, raw_traits: Sequence[tuple[str, int]]) -> dict[str, int]:
    """把 OCR 读到的羁绊名（中文或 K/DA、EMO 等英文）和人数对应到 Catalog 里的羁绊编号。"""
    resolved: dict[str, int] = {}
    by_key = {_trait_key(t.name): t.id for t in catalog.traits.values() if _trait_key(t.name)}
    for text, count in raw_traits:
        clean = _trait_key(text)
        if len(clean) < 2:
            continue
        tid = by_key.get(clean)
        if tid is None:
            tid = next((i for key, i in by_key.items() if clean in key or key in clean), None)
        if tid is not None and count > 0:
            resolved[tid] = max(resolved.get(tid, 0), count)
    return resolved


def _item_affinity(unit_id: str, items: tuple[str, ...], stats: TftStats | None) -> float:
    if not items or stats is None:
        return 0.0
    rec = stats.units.get(unit_id)
    if rec is None or not rec.items:
        return 0.0
    score = 0.0
    for iid in items:
        ir = rec.items.get(iid)
        if ir is not None and rec.place.n > 0:
            n = ir.n if hasattr(ir, "n") else ir.place.n
            score += min(1.5, 4.0 * n / rec.place.n)
    return score


def _row_affinity(unit: Unit, row: int) -> float:
    rng = int(unit.stats.attack_range or 1)
    if rng <= 1:
        return 1.2 if row <= 1 else (0.3 if row == 2 else -0.6)
    if rng == 2:
        return 0.8 if row in (1, 2) else 0.2
    return 1.4 if row >= 2 else -1.0


def _popularity(catalog: Catalog, stats: TftStats | None) -> dict[str, float]:
    if stats is None or not stats.units:
        return {uid: 0.1 * u.cost for uid, u in catalog.units.items()}
    peak = max((r.place.n for r in stats.units.values()), default=1) or 1
    return {uid: rec.place.n / peak for uid, rec in stats.units.items()}


def solve_units_from_traits(
    n: int,
    want_traits: dict[str, int],
    emblem_items: Sequence[str],
    catalog: Catalog,
    stats: TftStats | None,
) -> list[Unit]:
    """贪心 + 局部替换：根据激活羁绊计数和转职纹章反推场上最可能的 N 个弈子。"""
    rem = dict(want_traits)
    for iid in emblem_items:
        it = catalog.item(iid)
        if it and it.trait and it.trait in rem:
            rem[it.trait] = max(0, rem[it.trait] - 1)

    pop = _popularity(catalog, stats)
    pool = sorted(catalog.units.values(), key=lambda u: (-pop.get(u.id, 0.0), u.id))
    picked: list[Unit] = []
    used: set[str] = set()

    for _ in range(n):
        best_score, best_unit = -1e9, None
        for u in pool:
            if u.id in used:
                continue
            sc = 0.25 * pop.get(u.id, 0.0)
            for tid in u.traits:
                need = rem.get(tid, 0)
                tdef = catalog.trait(tid)
                if need > 0:
                    sc += 3.0 if (tdef and tdef.unique) else 2.0
                elif tid in want_traits:
                    sc -= 1.2
                else:
                    sc -= 2.5 if (tdef and tdef.unique) else 0.15
            if sc > best_score:
                best_score, best_unit = sc, u
        if best_unit is None:
            break
        picked.append(best_unit)
        used.add(best_unit.id)
        for tid in best_unit.traits:
            if tid in rem:
                rem[tid] -= 1
    return picked


def _assign_units_to_slots(
    slots: Sequence[RawSlot],
    candidates: Sequence[tuple[Unit, int | None]],
    stats: TftStats | None,
) -> tuple[SimUnit, ...]:
    """把候选弈子列表按星级、装备亲和度、前后排射程分配到识别出的具体六角格。"""
    remaining = list(candidates)
    assigned: list[tuple[int, SimUnit]] = []
    # 先给带装备的槽位匹配最契合的主 C / 主坦，再配白板槽位
    order = sorted(range(len(slots)), key=lambda i: (-len(slots[i].items), slots[i].row, slots[i].col))
    for si in order:
        slot = slots[si]
        if not remaining:
            break
        best_idx = max(
            range(len(remaining)),
            key=lambda ci: (
                (4.0 if remaining[ci][1] == slot.star else 0.0)
                + 2.5 * _item_affinity(remaining[ci][0].id, slot.items, stats)
                + _row_affinity(remaining[ci][0], slot.row)
            ),
        )
        unit, _star_hint = remaining.pop(best_idx)
        assigned.append((si, SimUnit(unit.id, star=slot.star, row=slot.row, col=slot.col, items=slot.items)))
    assigned.sort(key=lambda pair: pair[0])
    return tuple(u for _, u in assigned)


def _infer_fallback_board(
    slots: Sequence[RawSlot],
    catalog: Catalog,
    stats: TftStats | None,
    stage: str,
) -> tuple[SimUnit, ...]:
    """无伤害面板也无羁绊栏时（例如实战截屏中的敌方），按站位射程、装备亲和度和阶段费用挑最贴近的弈子。"""
    stage_no = int(stage.split("-")[0]) if stage and stage[0].isdigit() else 4
    pref_cost = min(5, max(1, stage_no - 1))
    pop = _popularity(catalog, stats)
    used: set[str] = set()
    out: list[SimUnit] = []
    for slot in slots:
        best_sc, best_u = -1e9, None
        for u in catalog.units.values():
            if u.id in used and len(used) < len(catalog.units):
                continue
            cost_fit = -0.35 * abs(u.cost - pref_cost)
            sc = (
                3.0 * _item_affinity(u.id, slot.items, stats)
                + 1.5 * _row_affinity(u, slot.row)
                + 0.8 * pop.get(u.id, 0.0)
                + cost_fit
            )
            if sc > best_sc:
                best_sc, best_u = sc, u
        if best_u is not None:
            used.add(best_u.id)
            out.append(SimUnit(best_u.id, star=slot.star, row=slot.row, col=slot.col, items=slot.items))
    return tuple(out)


def infer_match(
    catalog: Catalog,
    stats: TftStats | None,
    *,
    stage: str,
    slots_a: Sequence[RawSlot],
    slots_b: Sequence[RawSlot],
    panel_units: Sequence[RawPanelUnit] = (),
    raw_traits: Sequence[tuple[str, int]] = (),
) -> InferredMatch:
    """综合读屏结果推断双方 SimBoard。"""
    resolved_traits = resolve_traits(catalog, raw_traits)
    exact_a = False
    units_a: tuple[SimUnit, ...] = ()

    if slots_a:
        valid_panel = [(u, p.star) for p in panel_units if (u := catalog.unit(p.unit_id)) is not None]
        if len(valid_panel) >= len(slots_a):
            units_a = _assign_units_to_slots(slots_a, valid_panel, stats)
            exact_a = True
        elif resolved_traits:
            emblems = [iid for s in slots_a for iid in s.items]
            solved = solve_units_from_traits(len(slots_a), resolved_traits, emblems, catalog, stats)
            units_a = _assign_units_to_slots(slots_a, [(u, None) for u in solved], stats)
            exact_a = len(resolved_traits) >= 3
        else:
            units_a = _infer_fallback_board(slots_a, catalog, stats, stage)

    units_b = _infer_fallback_board(slots_b, catalog, stats, stage) if slots_b else ()
    traits_named = tuple(
        (catalog.trait(tid).name if catalog.trait(tid) else tid, cnt)
        for tid, cnt in sorted(resolved_traits.items(), key=lambda kv: -kv[1])
    )
    return InferredMatch(
        stage=stage or "4-2",
        team_a=SimBoard(units=units_a),
        team_b=SimBoard(units=units_b),
        exact_a=exact_a,
        exact_b=False,
        traits_matched=traits_named,
    )
