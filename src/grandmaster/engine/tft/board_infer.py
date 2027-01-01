"""从离线读屏结果推断完整的双方云顶盘面（联合融合 3D 视觉 Few-shot、伤害面板、左侧羁绊、装备与站位）。"""

from __future__ import annotations

from collections.abc import Sequence

from grandmaster.data.tft.model import Catalog, Unit
from grandmaster.data.tft.stats import TftStats
from grandmaster.engine.tft.battle_sim import SimBoard, SimUnit
from grandmaster.engine.tft.board_infer_score import (
    InferredMatch,
    RawPanelUnit,
    RawSlot,
    SlotMeta,
    emblem_traits,
    item_affinity,
    merge_candidates,
    pack_assigned,
    pair_score,
    popularity,
    resolve_traits,
    row_affinity,
    top_visual,
    traits_fit_score,
    try_lock,
    visual_map,
)

__all__ = [
    "InferredMatch",
    "RawPanelUnit",
    "RawSlot",
    "SlotMeta",
    "infer_match",
    "resolve_traits",
    "solve_units_from_traits",
]


def solve_units_from_traits(
    n: int,
    want_traits: dict[str, int],
    emblem_items: Sequence[str],
    catalog: Catalog,
    stats: TftStats | None,
    visual_priors: dict[str, float] | None = None,
    exclude_ids: set[str] | None = None,
) -> list[Unit]:
    """贪心反推场上最可能的 N 个弈子，融合激活羁绊、纹章、热度与 3D 视觉先验分。"""
    rem = dict(want_traits)
    for iid in emblem_items:
        it = catalog.item(iid)
        if it and it.trait and it.trait in rem:
            rem[it.trait] = max(0, rem[it.trait] - 1)

    pop = popularity(catalog, stats)
    vis = visual_priors or {}
    pool = sorted(catalog.units.values(), key=lambda u: (-vis.get(u.id, 0.0), -pop.get(u.id, 0.0), u.id))
    picked: list[Unit] = []
    used: set[str] = set(exclude_ids or ())

    for _ in range(n):
        best_score, best_unit = -1e9, None
        for u in pool:
            if u.id in used:
                continue
            sc = 0.25 * pop.get(u.id, 0.0) + 2.8 * max(0.0, vis.get(u.id, 0.0))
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


def _assign_candidates_to_slots(
    slots: Sequence[RawSlot],
    candidates: Sequence[tuple[Unit, int | None]],
    catalog: Catalog,
    stats: TftStats | None,
    *,
    source_tag: str,
) -> tuple[tuple[SimUnit, ...], tuple[SlotMeta, ...]]:
    """按视觉相似度、星级、装备亲和度与前后排射程，把候选弈子精准匹配到每个槽位。"""
    vis_maps = [visual_map(s, catalog) for s in slots]
    remaining = list(candidates)
    slot_order = sorted(
        range(len(slots)),
        key=lambda i: (
            0 if slots[i].visual_confident else 1,
            -max(vis_maps[i].values(), default=0.0),
            -len(slots[i].items),
            slots[i].row,
            slots[i].col,
        ),
    )
    star_counts_slots = {st: sum(1 for s in slots if s.star == st) for st in (1, 2, 3)}
    star_counts_cands = {st: sum(1 for _, cst in candidates if cst == st) for st in (1, 2, 3)}

    assigned: dict[int, tuple[SimUnit, SlotMeta]] = {}
    for si in slot_order:
        slot = slots[si]
        if not remaining:
            break
        vmap = vis_maps[si]
        top_u, _ = top_visual(slot, catalog)

        scored = sorted(
            ((pair_score(u, sh, slot, vmap, top_u, stats), ci) for ci, (u, sh) in enumerate(remaining)),
            reverse=True,
        )
        best_ci = scored[0][1]
        unit, star_hint = remaining.pop(best_ci)
        vsc = vmap.get(unit.id, 0.0)
        vis_agreed = top_u is not None and top_u.id == unit.id
        unique_star = (
            source_tag == "panel"
            and star_hint == slot.star
            and star_counts_slots.get(slot.star) == 1
            and star_counts_cands.get(slot.star) == 1
        )
        confident = (
            bool(slot.visual_confident and vis_agreed)
            or unique_star
            or (source_tag == "panel" and vis_agreed and vsc >= 0.42)
            or (source_tag == "traits" and vis_agreed and vsc >= 0.40)
        )
        src = f"{source_tag}+visual" if (vis_agreed and vsc > 0.0) else source_tag
        extra = [(remaining[ci][0].id, sc) for sc, ci in scored[1:4] if ci < len(remaining)]
        cands = merge_candidates(slot, catalog, extra, unit.id)
        assigned[si] = (
            SimUnit(unit.id, star=slot.star, row=slot.row, col=slot.col, items=slot.items),
            SlotMeta(confident=confident, source=src, score=vsc, candidates=cands),
        )

    return pack_assigned(slots, assigned)


def _infer_with_visual_and_fallback(
    slots: Sequence[RawSlot],
    catalog: Catalog,
    stats: TftStats | None,
    stage: str,
) -> tuple[tuple[SimUnit, ...], tuple[SlotMeta, ...]]:
    """无伤害面板也无羁绊栏时：高置信视觉直接锁定，其余槽位融合低置信视觉、装备、站位与阶段费用。"""
    stage_no = int(stage.split("-")[0]) if stage and stage[0].isdigit() else 4
    pref_cost = min(5, max(1, stage_no - 1))
    pop = popularity(catalog, stats)
    assigned: dict[int, tuple[SimUnit, SlotMeta]] = {}
    used: set[str] = set()

    for i, slot in enumerate(slots):
        if (hit := try_lock(slot, catalog)) is not None:
            u, src, sc = hit
            assigned[i] = (
                SimUnit(u.id, star=slot.star, row=slot.row, col=slot.col, items=slot.items),
                SlotMeta(confident=True, source=src, score=sc, candidates=merge_candidates(slot, catalog, (), u.id)),
            )
            used.add(u.id)

    rem_order = sorted(
        (i for i in range(len(slots)) if i not in assigned),
        key=lambda i: (-max((sc for _, sc in slots[i].visual), default=0.0), -len(slots[i].items), i),
    )
    for i in rem_order:
        slot = slots[i]
        vmap = visual_map(slot, catalog)
        emblems = emblem_traits(slot.items, catalog)
        scored: list[tuple[float, Unit]] = []
        for u in catalog.units.values():
            if emblems and any(t in emblems for t in u.traits):
                continue  # 无法给自带该羁绊的弈子佩戴同款纹章
            vsc = vmap.get(u.id, 0.0)
            dup_pen = -2.4 if u.id in used else 0.0
            rare_pen = -6.0 if (u.cost >= 7 and (stage_no < 5 or vsc < 0.48)) else 0.0
            sc = (
                20.0 * vsc
                + 2.2 * item_affinity(u.id, slot.items, stats)
                + row_affinity(u, slot.row)
                + 0.6 * pop.get(u.id, 0.0)
                - 0.45 * abs(min(5, u.cost) - pref_cost)
                + dup_pen
                + rare_pen
            )
            scored.append((sc, u))
        if not scored:
            continue
        scored.sort(key=lambda pair: -pair[0])
        best_u = scored[0][1]
        used.add(best_u.id)
        vsc = vmap.get(best_u.id, 0.0)
        extra = [(u.id, vmap.get(u.id, 0.0)) for _, u in scored[:4]]
        assigned[i] = (
            SimUnit(best_u.id, star=slot.star, row=slot.row, col=slot.col, items=slot.items),
            SlotMeta(
                confident=False,
                source="visual_low" if vsc > 0.0 else "fallback",
                score=vsc,
                candidates=merge_candidates(slot, catalog, extra, best_u.id),
            ),
        )
    return pack_assigned(slots, assigned)


def _infer_with_traits(
    slots: Sequence[RawSlot],
    resolved_traits: dict[str, int],
    catalog: Catalog,
    stats: TftStats | None,
) -> tuple[tuple[SimUnit, ...], tuple[SlotMeta, ...]]:
    """先锁专属装备与高置信视觉槽位并扣除其羁绊，剩余槽位用羁绊 + 视觉先验联合反推。"""
    assigned: dict[int, tuple[SimUnit, SlotMeta]] = {}
    rem_traits = dict(resolved_traits)
    locked_ids: set[str] = set()
    for i, slot in enumerate(slots):
        if (hit := try_lock(slot, catalog)) is not None:
            u, src, sc = hit
            assigned[i] = (
                SimUnit(u.id, star=slot.star, row=slot.row, col=slot.col, items=slot.items),
                SlotMeta(confident=True, source=src, score=sc, candidates=merge_candidates(slot, catalog, (), u.id)),
            )
            if u.id not in locked_ids:  # 同名弈子只计一次羁绊
                locked_ids.add(u.id)
                for tid in u.traits:
                    if tid in rem_traits:
                        rem_traits[tid] = max(0, rem_traits[tid] - 1)

    open_idxs = [i for i in range(len(slots)) if i not in assigned]
    if open_idxs:
        open_slots = [slots[i] for i in open_idxs]
        emblems = [iid for s in slots for iid in s.items]
        vis_priors: dict[str, float] = {}
        for s in open_slots:
            for uid, sc in visual_map(s, catalog).items():
                vis_priors[uid] = max(vis_priors.get(uid, 0.0), sc)
        solved = solve_units_from_traits(
            len(open_slots), rem_traits, emblems, catalog, stats, visual_priors=vis_priors, exclude_ids=locked_ids,
        )
        sub_units, sub_metas = _assign_candidates_to_slots(
            open_slots, [(u, None) for u in solved], catalog, stats, source_tag="traits",
        )
        for idx, u, m in zip(open_idxs, sub_units, sub_metas):
            assigned[idx] = (u, m)
    return pack_assigned(slots, assigned)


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
    """综合读屏结果推断双方 SimBoard，并输出每个槽位的置信度与 Top-3 候选。"""
    resolved_traits = resolve_traits(catalog, raw_traits)
    traits_for_b = bool(
        resolved_traits
        and slots_b
        and (
            not slots_a
            or traits_fit_score(slots_b, resolved_traits, catalog)
            >= traits_fit_score(slots_a, resolved_traits, catalog) + 2.5
        )
    )
    exact_a = False
    units_a: tuple[SimUnit, ...] = ()
    meta_a: tuple[SlotMeta, ...] = ()

    if slots_a:
        valid_panel = [(u, p.star) for p in panel_units if (u := catalog.unit(p.unit_id)) is not None]
        if len(valid_panel) >= len(slots_a):
            units_a, meta_a = _assign_candidates_to_slots(slots_a, valid_panel, catalog, stats, source_tag="panel")
            exact_a = True
        elif resolved_traits and not traits_for_b:
            units_a, meta_a = _infer_with_traits(slots_a, resolved_traits, catalog, stats)
            exact_a = len(resolved_traits) >= 3 or all(m.confident for m in meta_a)
        else:
            units_a, meta_a = _infer_with_visual_and_fallback(slots_a, catalog, stats, stage)
            exact_a = bool(meta_a) and all(m.confident for m in meta_a)

    units_b: tuple[SimUnit, ...] = ()
    meta_b: tuple[SlotMeta, ...] = ()
    exact_b = False
    if slots_b:
        if resolved_traits and traits_for_b:
            units_b, meta_b = _infer_with_traits(slots_b, resolved_traits, catalog, stats)
            exact_b = len(resolved_traits) >= 3 or all(m.confident for m in meta_b)
        else:
            units_b, meta_b = _infer_with_visual_and_fallback(slots_b, catalog, stats, stage)
            exact_b = bool(meta_b) and all(m.confident for m in meta_b)

    traits_named = tuple(
        (catalog.trait(tid).name if catalog.trait(tid) else tid, cnt)
        for tid, cnt in sorted(resolved_traits.items(), key=lambda kv: -kv[1])
    )
    return InferredMatch(
        stage=stage or "4-2",
        team_a=SimBoard(units=units_a),
        team_b=SimBoard(units=units_b),
        exact_a=exact_a,
        exact_b=exact_b,
        traits_matched=traits_named,
        meta_a=meta_a,
        meta_b=meta_b,
    )
