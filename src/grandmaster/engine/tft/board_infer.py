"""从离线读屏结果推断完整的双方云顶盘面（联合融合 3D 视觉 Few-shot、伤害面板、左侧羁绊、装备与站位）。"""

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
    visual: tuple[tuple[str, float], ...] = ()  # 3D 视觉检索 Top-K: ((unit_id, score), ...)
    visual_confident: bool = False  # 视觉检索达到高置信阈值，直接锁定


@dataclass(frozen=True)
class RawPanelUnit:
    unit_id: str
    star: int


@dataclass(frozen=True)
class SlotMeta:
    """单个槽位的识别来源、置信度与 Top-3 快捷候选（供界面标黄修正与防污染自动入库）。"""

    confident: bool = False
    source: str = "fallback"  # visual / panel+visual / panel / traits+visual / traits / visual_low / fallback
    score: float = 0.0
    candidates: tuple[tuple[str, float], ...] = ()


@dataclass(frozen=True)
class InferredMatch:
    stage: str
    team_a: SimBoard
    team_b: SimBoard
    exact_a: bool
    exact_b: bool
    traits_matched: tuple[tuple[str, int], ...] = ()
    meta_a: tuple[SlotMeta, ...] = ()
    meta_b: tuple[SlotMeta, ...] = ()


def _trait_key(text: str) -> str:
    return "".join(ch.lower() for ch in text if "\u4e00" <= ch <= "\u9fff" or ch.isalnum())


def resolve_traits(catalog: Catalog, raw_traits: Sequence[tuple[str, int]]) -> dict[str, int]:
    """把零 OCR 图标认出的羁绊编号或 OCR 读到的羁绊名和人数对应到 Catalog 里的羁绊编号。"""
    resolved: dict[str, int] = {}
    by_key = {_trait_key(t.name): t.id for t in catalog.traits.values() if _trait_key(t.name)}
    for text, count in raw_traits:
        if count <= 0:
            continue
        direct = catalog.trait(text)
        if direct is not None:
            resolved[direct.id] = max(resolved.get(direct.id, 0), count)
            continue
        clean = _trait_key(text)
        if len(clean) < 2:
            continue
        tid = by_key.get(clean) or next((i for key, i in by_key.items() if clean in key or key in clean), None)
        if tid is not None:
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


def _visual_map(slot: RawSlot, catalog: Catalog) -> dict[str, float]:
    out: dict[str, float] = {}
    for uid, sc in slot.visual:
        u = catalog.unit(uid)
        if u is not None:
            out[u.id] = max(out.get(u.id, -1.0), float(sc))
    return out


def _item_forced_unit(items: tuple[str, ...], catalog: Catalog) -> Unit | None:
    """识别弈子专属绑定装备（如 S19 巴德的旅者号角），无需猜即可 100% 锁定对应弈子。"""
    for iid in items:
        it = catalog.item(iid)
        if it is None:
            continue
        if "旅者号角" in it.name or "bard" in iid.lower():
            u = next((x for x in catalog.units.values() if "巴德" in x.name or "bard" in x.id.lower()), None)
            if u is not None:
                return u
    return None


def _emblem_traits(items: tuple[str, ...], catalog: Catalog) -> set[str]:
    return {it.trait for iid in items if (it := catalog.item(iid)) is not None and it.trait}


def _top_visual(slot: RawSlot, catalog: Catalog) -> tuple[Unit | None, float]:
    for uid, sc in slot.visual:
        u = catalog.unit(uid)
        if u is not None:
            return u, float(sc)
    return None, 0.0


def _merge_candidates(slot: RawSlot, catalog: Catalog, ranked_extra: Sequence[tuple[str, float]], picked: str) -> tuple[tuple[str, float], ...]:
    """生成给界面展示的 Top-3 快捷候选：优先视觉候选，再用综合推断补齐到 3 个且去重。"""
    seen: set[str] = set()
    out: list[tuple[str, float]] = []
    for uid, sc in (*slot.visual, (picked, 0.0), *ranked_extra):
        u = catalog.unit(uid)
        if u is None or u.id in seen:
            continue
        seen.add(u.id)
        out.append((u.id, float(sc)))
        if len(out) >= 3:
            break
    return tuple(out)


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

    pop = _popularity(catalog, stats)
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
    vis_maps = [_visual_map(s, catalog) for s in slots]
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
        top_u, _ = _top_visual(slot, catalog)

        def pair_score(ci: int) -> float:
            u, star_hint = remaining[ci]
            vsc = vmap.get(u.id, 0.0)
            lock_bonus = 20.0 if (slot.visual_confident and top_u is not None and u.id == top_u.id) else 0.0
            star_bonus = 4.0 if star_hint == slot.star else (-1.5 if star_hint is not None else 0.0)
            return lock_bonus + 18.0 * vsc + star_bonus + 2.5 * _item_affinity(u.id, slot.items, stats) + _row_affinity(u, slot.row)

        scored = sorted(((pair_score(ci), ci) for ci in range(len(remaining))), reverse=True)
        best_ci = scored[0][1]
        unit, star_hint = remaining.pop(best_ci)
        vsc = vmap.get(unit.id, 0.0)
        vis_agreed = top_u is not None and top_u.id == unit.id
        unique_star = source_tag == "panel" and star_hint == slot.star and star_counts_slots.get(slot.star) == 1 and star_counts_cands.get(slot.star) == 1
        confident = (
            bool(slot.visual_confident and vis_agreed)
            or unique_star
            or (source_tag == "panel" and vis_agreed and vsc >= 0.42)
            or (source_tag == "traits" and vis_agreed and vsc >= 0.40)
        )
        src = f"{source_tag}+visual" if (vis_agreed and vsc > 0.0) else source_tag
        extra = [(remaining[ci][0].id, sc) for sc, ci in scored[1:4] if ci < len(remaining)]
        cands = _merge_candidates(slot, catalog, extra, unit.id)
        assigned[si] = (
            SimUnit(unit.id, star=slot.star, row=slot.row, col=slot.col, items=slot.items),
            SlotMeta(confident=confident, source=src, score=vsc, candidates=cands),
        )

    units = tuple(assigned[i][0] for i in range(len(slots)) if i in assigned)
    metas = tuple(assigned[i][1] for i in range(len(slots)) if i in assigned)
    return units, metas


def _pack_assigned(slots: Sequence[RawSlot], assigned: dict[int, tuple[SimUnit, SlotMeta]]) -> tuple[tuple[SimUnit, ...], tuple[SlotMeta, ...]]:
    return (
        tuple(assigned[i][0] for i in range(len(slots)) if i in assigned),
        tuple(assigned[i][1] for i in range(len(slots)) if i in assigned),
    )


def _try_lock(slot: RawSlot, catalog: Catalog) -> tuple[Unit, str, float] | None:
    if (forced := _item_forced_unit(slot.items, catalog)) is not None:
        return forced, "item", 1.0
    top_u, top_sc = _top_visual(slot, catalog)
    return (top_u, "visual", top_sc) if (slot.visual_confident and top_u is not None) else None


def _infer_with_visual_and_fallback(
    slots: Sequence[RawSlot],
    catalog: Catalog,
    stats: TftStats | None,
    stage: str,
) -> tuple[tuple[SimUnit, ...], tuple[SlotMeta, ...]]:
    """无伤害面板也无羁绊栏时：高置信视觉直接锁定，其余槽位融合低置信视觉、装备、站位与阶段费用。"""
    stage_no = int(stage.split("-")[0]) if stage and stage[0].isdigit() else 4
    pref_cost = min(5, max(1, stage_no - 1))
    pop = _popularity(catalog, stats)
    assigned: dict[int, tuple[SimUnit, SlotMeta]] = {}
    used: set[str] = set()

    for i, slot in enumerate(slots):
        if (hit := _try_lock(slot, catalog)) is not None:
            u, src, sc = hit
            assigned[i] = (
                SimUnit(u.id, star=slot.star, row=slot.row, col=slot.col, items=slot.items),
                SlotMeta(confident=True, source=src, score=sc, candidates=_merge_candidates(slot, catalog, (), u.id)),
            )
            used.add(u.id)

    rem_order = sorted(
        (i for i in range(len(slots)) if i not in assigned),
        key=lambda i: (-max((sc for _, sc in slots[i].visual), default=0.0), -len(slots[i].items), i),
    )
    for i in rem_order:
        slot = slots[i]
        vmap = _visual_map(slot, catalog)
        emblems = _emblem_traits(slot.items, catalog)
        scored: list[tuple[float, Unit]] = []
        for u in catalog.units.values():
            if emblems and any(t in emblems for t in u.traits):
                continue  # 无法给自带该羁绊的弈子佩戴同款纹章
            vsc = vmap.get(u.id, 0.0)
            dup_pen = -2.4 if u.id in used else 0.0
            rare_pen = -6.0 if (u.cost >= 7 and (stage_no < 5 or vsc < 0.48)) else 0.0
            sc = 20.0 * vsc + 2.2 * _item_affinity(u.id, slot.items, stats) + _row_affinity(u, slot.row) + 0.6 * pop.get(u.id, 0.0) - 0.45 * abs(min(5, u.cost) - pref_cost) + dup_pen + rare_pen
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
            SlotMeta(confident=False, source="visual_low" if vsc > 0.0 else "fallback", score=vsc, candidates=_merge_candidates(slot, catalog, extra, best_u.id)),
        )
    return _pack_assigned(slots, assigned)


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
        if (hit := _try_lock(slot, catalog)) is not None:
            u, src, sc = hit
            assigned[i] = (
                SimUnit(u.id, star=slot.star, row=slot.row, col=slot.col, items=slot.items),
                SlotMeta(confident=True, source=src, score=sc, candidates=_merge_candidates(slot, catalog, (), u.id)),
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
            for uid, sc in _visual_map(s, catalog).items():
                vis_priors[uid] = max(vis_priors.get(uid, 0.0), sc)
        solved = solve_units_from_traits(len(open_slots), rem_traits, emblems, catalog, stats, visual_priors=vis_priors, exclude_ids=locked_ids)
        sub_units, sub_metas = _assign_candidates_to_slots(open_slots, [(u, None) for u in solved], catalog, stats, source_tag="traits")
        for idx, u, m in zip(open_idxs, sub_units, sub_metas):
            assigned[idx] = (u, m)
    return _pack_assigned(slots, assigned)


def _traits_fit_score(slots: Sequence[RawSlot], traits: dict[str, int], catalog: Catalog) -> float:
    """衡量左侧羁绊栏与某一方视觉候选的吻合度，识别客场/观战时左侧栏属于敌方的情况。"""
    score = 0.0
    for s in slots:
        u, vsc = _top_visual(s, catalog)
        if u is None or vsc < 0.35:
            continue
        w = 2.0 if s.visual_confident else 1.0
        hits = sum(1 for tid in u.traits if tid in traits)
        score += w * (hits / max(1, len(u.traits))) if hits else -0.4 * w
    return score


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
            or _traits_fit_score(slots_b, resolved_traits, catalog)
            >= _traits_fit_score(slots_a, resolved_traits, catalog) + 2.5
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
