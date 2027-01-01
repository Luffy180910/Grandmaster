"""ARAMKit 单英雄详情解析：海克斯分轮次、双卡协同、装备/流派路线与专属装备联动。"""

from __future__ import annotations

from dataclasses import dataclass

from grandmaster.data.aram.aramkit_io import record, record_pair
from grandmaster.data.aram.model import (
    ArchetypeBuild,
    ArchetypeRoute,
    Augment,
    AugmentItemLink,
    AugmentSynergy,
    CoreBuild,
    Item,
    Record,
    SkillOrder,
    StarterBuild,
)


@dataclass(frozen=True)
class ParsedChampDetail:
    """单个英雄详情文件解析出的全量统计切片。"""

    augments_all: dict[int, Record]
    stage_augments: dict[int, dict[int, Record]]
    synergies: tuple[AugmentSynergy, ...]
    items: dict[int, Record]
    boots: dict[int, Record]
    slot_items: dict[int, dict[int, Record]]
    augment_items: tuple[AugmentItemLink, ...]
    skill_orders: tuple[SkillOrder, ...]
    archetypes: tuple[ArchetypeBuild, ...]
    cores: list[CoreBuild]


def select_diverse_cores(flat_cores: list[CoreBuild], limit: int = 6) -> list[CoreBuild]:
    """优先为每个主要流派保底保留一条最高场次路线，再按总场次补满，避免次要流派被截断。"""
    if len(flat_cores) <= limit:
        return sorted(flat_cores, key=lambda c: c.games, reverse=True)
    by_games = sorted(flat_cores, key=lambda c: c.games, reverse=True)
    picked: list[CoreBuild] = []
    seen_arch: set[str] = set()
    for c in by_games:
        if c.archetype and c.archetype not in seen_arch:
            seen_arch.add(c.archetype)
            picked.append(c)
            if len(picked) >= limit:
                break
    for c in by_games:
        if len(picked) >= limit:
            break
        if c not in picked:
            picked.append(c)
    picked.sort(key=lambda c: c.games, reverse=True)
    return picked


def _entry_item_id(entry: dict) -> int:
    item = entry.get("item")
    return int(item["id"]) if isinstance(item, dict) else int(entry["id"])


def parse_augment_items(items_u: dict, items: dict[int, Item]) -> tuple[AugmentItemLink, ...]:
    """提取 items.unfiltered 中带 augmentSpecific 且具正协同的商店成装联动。"""
    links: list[AugmentItemLink] = []
    for entry in items_u.get("all") or ():
        iid = int(entry["id"])
        it = items.get(iid)
        if it is not None and it.category not in ("complete_equipment", ""):
            continue
        for sp in entry.get("augmentSpecific") or ():
            g = int(sp.get("sampleCount", 0))
            pick = float(sp.get("pickRate", 0.0))
            sd = float(sp.get("synergyDelta", 0.0))
            if g >= 1000 and pick >= 0.15 and sd >= 0.015:
                links.append(AugmentItemLink(int(sp["id"]), iid, *record_pair(g, sp.get("winRate", 0.5)), pick, sd))
    links.sort(key=lambda x: x.synergy_delta, reverse=True)
    return tuple(links)


def _parse_archetypes(
    detail: dict,
    arch_labels: dict[str, str],
) -> tuple[tuple[ArchetypeBuild, ...], list[CoreBuild]]:
    archs_out: list[ArchetypeBuild] = []
    flat_cores: list[CoreBuild] = []
    for arch in ((detail.get("builds") or {}).get("filtered") or {}).get("archetypes") or ():
        akey = str(arch.get("key") or arch.get("archetypeId") or arch.get("id") or "")
        alabel = arch_labels.get(akey, akey)
        arec = record(arch.get("sampleCount", 0), arch.get("winRate", 0.5))
        routes_out: list[ArchetypeRoute] = []
        for prof in arch.get("profiles") or ():
            for rt in prof.get("routes") or ():
                order = tuple(int(x["id"] if isinstance(x, dict) else x) for x in (rt.get("purchaseOrder") or ()))
                if not order:
                    continue
                rrec = record(rt.get("sampleCount", 0), rt.get("winRate", 0.5))
                rpick = float(rt.get("pickRate", 0.0))
                starters = tuple(
                    StarterBuild(
                        tuple(int(x["id"] if isinstance(x, dict) else x) for x in (st.get("items") or ())),
                        *record_pair(st.get("sampleCount", 0), st.get("winRate", 0.5)),
                        float(st.get("pickRate", 0.0)),
                    )
                    for st in (rt.get("starters") or ())
                )
                r_boots = tuple(
                    (bid, record(bt.get("sampleCount", 0), bt.get("winRate", 0.5)), float(bt.get("pickRate", 0.0)))
                    for bt in (rt.get("boots") or ()) if (bid := _entry_item_id(bt)) > 0
                )
                r_later = tuple(
                    (_entry_item_id(lt), record(lt.get("sampleCount", 0), lt.get("winRate", 0.5)), float(lt.get("pickRate", 0.0)))
                    for lt in (rt.get("laterItems") or ())
                )
                routes_out.append(ArchetypeRoute(alabel, order, rrec.games, rrec.wins, rpick, starters, r_boots, r_later))
                flat_cores.append(CoreBuild(order, rrec.games, rrec.wins, rpick, ordered=True, archetype=alabel))
        if routes_out:
            archs_out.append(ArchetypeBuild(alabel, arec.games, arec.wins, float(arch.get("pickRate", 0.0)), tuple(routes_out)))
    return tuple(archs_out), select_diverse_cores(flat_cores, limit=6) if flat_cores else []


def parse_champion_detail(
    detail: dict,
    *,
    augments: dict[int, Augment],
    items: dict[int, Item],
    boots_ids: set[int],
    arch_labels: dict[str, str],
    augment_stages_sets: dict[int, set[int]],
    stage_agnostic_ids: set[int],
) -> ParsedChampDetail:
    """解析单个 champion-details/<cid>.json，同时补充全局海克斯可用轮次元数据。"""
    augs_block = detail.get("augments") or {}
    row_all: dict[int, Record] = {}
    for a in augs_block.get("all") or ():
        aid = int(a["id"])
        row_all[aid] = record(a.get("sampleCount", 0), a.get("winRate", 0.5))
        if aid not in augments:
            augments[aid] = Augment(aid, f"#{aid}", "gold")
        if a.get("stageAgnostic"):
            stage_agnostic_ids.add(aid)
        else:
            for st in a.get("availableStages") or ():
                augment_stages_sets.setdefault(aid, set()).add(int(st))

    stage_augs = {
        int(st_key): {int(a["id"]): record(a.get("sampleCount", 0), a.get("winRate", 0.5)) for a in rows}
        for st_key, rows in (augs_block.get("stages") or {}).items()
    }

    syns: list[AugmentSynergy] = []
    for comb in detail.get("augmentCombinations") or ():
        ids = comb.get("augmentIds") or ()
        if len(ids) == 2:
            rec = record(comb.get("sampleCount", 0), comb.get("winRate", 0.5))
            a1, a2 = sorted((int(ids[0]), int(ids[1])))
            syns.append(AugmentSynergy((a1, a2), rec.games, rec.wins, float(comb.get("pickRate", 0.0))))

    items_f = (detail.get("items") or {}).get("filtered") or {}
    i_row: dict[int, Record] = {}
    b_row: dict[int, Record] = {}
    for it in items_f.get("all") or ():
        iid = int(it["id"])
        rec = record(it.get("sampleCount", 0), it.get("winRate", 0.5))
        (b_row if iid in boots_ids else i_row)[iid] = rec

    slot_items = {
        int(sk): {int(it["id"]): record(it.get("sampleCount", 0), it.get("winRate", 0.5)) for it in s_rows}
        for sk, s_rows in (items_f.get("slots") or {}).items()
    }
    aug_links = parse_augment_items((detail.get("items") or {}).get("unfiltered") or {}, items)
    skills = tuple(
        SkillOrder(
            str(s["order"]),
            *record_pair(s.get("sampleCount", 0), s.get("winRate", 0.5)),
            float(s.get("pickRate", 0.0)),
        )
        for s in (detail.get("skills") or ()) if s.get("order")
    )
    archs, cores = _parse_archetypes(detail, arch_labels)
    return ParsedChampDetail(
        augments_all=row_all,
        stage_augments=stage_augs,
        synergies=tuple(syns),
        items=i_row,
        boots=b_row,
        slot_items=slot_items,
        augment_items=aug_links,
        skill_orders=skills,
        archetypes=archs,
        cores=cores,
    )
