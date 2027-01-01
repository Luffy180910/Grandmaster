"""云顶读屏推断的数据结构与候选打分/亲和度辅助。"""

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


def item_affinity(unit_id: str, items: tuple[str, ...], stats: TftStats | None) -> float:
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


def row_affinity(unit: Unit, row: int) -> float:
    rng = int(unit.stats.attack_range or 1)
    if rng <= 1:
        return 1.2 if row <= 1 else (0.3 if row == 2 else -0.6)
    if rng == 2:
        return 0.8 if row in (1, 2) else 0.2
    return 1.4 if row >= 2 else -1.0


def popularity(catalog: Catalog, stats: TftStats | None) -> dict[str, float]:
    if stats is None or not stats.units:
        return {uid: 0.1 * u.cost for uid, u in catalog.units.items()}
    peak = max((r.place.n for r in stats.units.values()), default=1) or 1
    return {uid: rec.place.n / peak for uid, rec in stats.units.items()}


def visual_map(slot: RawSlot, catalog: Catalog) -> dict[str, float]:
    out: dict[str, float] = {}
    for uid, sc in slot.visual:
        u = catalog.unit(uid)
        if u is not None:
            out[u.id] = max(out.get(u.id, -1.0), float(sc))
    return out


def item_forced_unit(items: tuple[str, ...], catalog: Catalog) -> Unit | None:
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


def emblem_traits(items: tuple[str, ...], catalog: Catalog) -> set[str]:
    return {it.trait for iid in items if (it := catalog.item(iid)) is not None and it.trait}


def top_visual(slot: RawSlot, catalog: Catalog) -> tuple[Unit | None, float]:
    for uid, sc in slot.visual:
        u = catalog.unit(uid)
        if u is not None:
            return u, float(sc)
    return None, 0.0


def merge_candidates(
    slot: RawSlot,
    catalog: Catalog,
    ranked_extra: Sequence[tuple[str, float]],
    picked: str,
) -> tuple[tuple[str, float], ...]:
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


def pair_score(
    unit: Unit,
    star_hint: int | None,
    slot: RawSlot,
    vmap: dict[str, float],
    top_u: Unit | None,
    stats: TftStats | None,
) -> float:
    """单个候选弈子与棋盘槽位的综合匹配分（视觉、星级、装备亲和、前后排站位）。"""
    vsc = vmap.get(unit.id, 0.0)
    lock_bonus = 20.0 if (slot.visual_confident and top_u is not None and unit.id == top_u.id) else 0.0
    star_bonus = 4.0 if star_hint == slot.star else (-1.5 if star_hint is not None else 0.0)
    return lock_bonus + 18.0 * vsc + star_bonus + 2.5 * item_affinity(unit.id, slot.items, stats) + row_affinity(unit, slot.row)


def try_lock(slot: RawSlot, catalog: Catalog) -> tuple[Unit, str, float] | None:
    if (forced := item_forced_unit(slot.items, catalog)) is not None:
        return forced, "item", 1.0
    top_u, top_sc = top_visual(slot, catalog)
    return (top_u, "visual", top_sc) if (slot.visual_confident and top_u is not None) else None


def pack_assigned(
    slots: Sequence[RawSlot],
    assigned: dict[int, tuple[SimUnit, SlotMeta]],
) -> tuple[tuple[SimUnit, ...], tuple[SlotMeta, ...]]:
    return (
        tuple(assigned[i][0] for i in range(len(slots)) if i in assigned),
        tuple(assigned[i][1] for i in range(len(slots)) if i in assigned),
    )


def traits_fit_score(slots: Sequence[RawSlot], traits: dict[str, int], catalog: Catalog) -> float:
    """衡量左侧羁绊栏与某一方视觉候选的吻合度，识别客场/观战时左侧栏属于敌方的情况。"""
    score = 0.0
    for s in slots:
        u, vsc = top_visual(s, catalog)
        if u is None or vsc < 0.35:
            continue
        w = 2.0 if s.visual_confident else 1.0
        hits = sum(1 for tid in u.traits if tid in traits)
        score += w * (hits / max(1, len(u.traits))) if hits else -0.4 * w
    return score
