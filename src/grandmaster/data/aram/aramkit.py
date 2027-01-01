"""读取 ARAMKit 统计包（stats.zip + resources-zh-CN.zip + 可选 client-data-state.json，兼容解压目录）。

把 ARAMKit 的分轮次海克斯、双卡正协同候选、流派/分槽位/购买顺序/实测出门装，
以及完整 81 条 4 轮稀有度序列统一映射为 :class:`~grandmaster.data.aram.dataset.Dataset`。
"""

from __future__ import annotations

import json
from pathlib import Path

from grandmaster.data.aram.aramkit_io import (
    ARCHETYPE_LABELS,
    SourceReader,
    is_aramkit_dir,
    read_all_augments,
    read_champions,
    read_rarity,
    read_resources,
    resolve_stats_root,
)
from grandmaster.data.aram.aramkit_parse import parse_champion_detail
from grandmaster.data.aram.model import (
    ArchetypeBuild,
    AugmentItemLink,
    AugmentSynergy,
    Champion,
    CoreBuild,
    DatasetMeta,
    Record,
    SkillOrder,
)

_SourceReader = SourceReader

__all__ = [
    "ARCHETYPE_LABELS",
    "is_aramkit_dir",
    "load_aramkit",
    "read_aramkit_band_records",
]


def read_aramkit_band_records(
    directory: str | Path,
) -> tuple[
    tuple[dict[int, Champion], dict[int, dict[int, Record]]],
    tuple[dict[int, Champion], dict[int, dict[int, Record]]],
] | None:
    """从 ARAMKit 统计包读取高分段（stats/high）与非高分段（stats/all - stats/high）对比数据。"""
    p = Path(directory)
    if not is_aramkit_dir(p):
        return None
    root = resolve_stats_root(p)
    with SourceReader(root) as src:
        if not (src.exists("stats/high/champion-rankings.json") and src.exists("stats/all/champion-rankings.json")):
            return None
        high_champs = read_champions(src, "stats/high/", {})
        all_champs = read_champions(src, "stats/all/", {})
        high_augs = read_all_augments(src, "stats/high/", list(high_champs))
        all_augs = read_all_augments(src, "stats/all/", list(all_champs))

    rest_champs: dict[int, Champion] = {}
    for cid, c_all in all_champs.items():
        c_hi = high_champs.get(cid)
        g = max(0, c_all.games - (c_hi.games if c_hi else 0))
        w = max(0, min(g, c_all.wins - (c_hi.wins if c_hi else 0)))
        rest_champs[cid] = Champion(cid, c_all.name, c_all.title, g, w)

    rest_augs: dict[int, dict[int, Record]] = {}
    for cid, row_all in all_augs.items():
        row_hi = high_augs.get(cid, {})
        rest_row: dict[int, Record] = {}
        for aid, r_all in row_all.items():
            r_hi = row_hi.get(aid)
            g = max(0, r_all.games - (r_hi.games if r_hi else 0))
            w = max(0, min(g, r_all.wins - (r_hi.wins if r_hi else 0)))
            if g > 0:
                rest_row[aid] = Record(g, w)
        rest_augs[cid] = rest_row
    return (high_champs, high_augs), (rest_champs, rest_augs)


def load_aramkit(
    source: str | Path,
    band: str = "all",
    *,
    resources_zip: str | Path | None = None,
    state_json: str | Path | None = None,
    manifest: dict | None = None,
):
    """加载 ARAMKit 数据目录或 ``stats.zip``，返回完整 ``Dataset``。"""
    from grandmaster.data.aram.dataset import Dataset

    src_path = Path(source)
    base_dir = src_path if src_path.is_dir() else src_path.parent
    stats_root = resolve_stats_root(src_path)
    res_path = Path(resources_zip) if resources_zip else (base_dir / "resources-zh-CN.zip")
    state_path = Path(state_json) if state_json else (base_dir / "client-data-state.json")

    state = json.loads(state_path.read_text(encoding="utf-8-sig")) if state_path.is_file() else {}
    champ_meta, augments, items, arch_labels = read_resources(res_path if res_path.is_file() else None)
    boots_ids = {i.id for i in items.values() if "Boots" in i.types and i.id != 1001}

    with SourceReader(stats_root) as reader:
        tier_dir = "high" if band == "high" and reader.exists("stats/high/champion-rankings.json") else "all"
        prefix = f"stats/{tier_dir}/"
        all_prefix = "stats/all/"

        champions = read_champions(reader, prefix, champ_meta)
        overall_champions = champions if tier_dir == "all" else read_champions(reader, all_prefix, champ_meta)
        rarity_transitions, rarity_sequences = read_rarity(reader, prefix)

        champ_augments: dict[int, dict[int, Record]] = {}
        stage_augments: dict[int, dict[int, dict[int, Record]]] = {}
        augment_stages_sets: dict[int, set[int]] = {}
        stage_agnostic_ids: set[int] = set()
        augment_synergies: dict[int, tuple[AugmentSynergy, ...]] = {}
        item_stats: dict[int, dict[int, Record]] = {}
        item_games: dict[int, Record] = {}
        boot_stats: dict[int, dict[int, Record]] = {}
        boot_games: dict[int, Record] = {}
        slot_item_stats: dict[int, dict[int, dict[int, Record]]] = {}
        archetype_builds: dict[int, tuple[ArchetypeBuild, ...]] = {}
        core_builds: dict[int, list[CoreBuild]] = {}
        skill_orders: dict[int, tuple[SkillOrder, ...]] = {}
        augment_items: dict[int, tuple[AugmentItemLink, ...]] = {}

        for cid, champ in champions.items():
            path = f"{prefix}champion-details/{cid}.json"
            if not reader.exists(path):
                continue
            parsed = parse_champion_detail(
                reader.read_json(path),
                augments=augments,
                items=items,
                boots_ids=boots_ids,
                arch_labels=arch_labels,
                augment_stages_sets=augment_stages_sets,
                stage_agnostic_ids=stage_agnostic_ids,
            )
            champ_augments[cid] = parsed.augments_all
            stage_augments[cid] = parsed.stage_augments
            if parsed.synergies:
                augment_synergies[cid] = parsed.synergies
            item_stats[cid], item_games[cid] = parsed.items, Record(champ.games, champ.wins)
            if parsed.boots:
                boot_stats[cid], boot_games[cid] = parsed.boots, Record(champ.games, champ.wins)
            slot_item_stats[cid] = parsed.slot_items
            if parsed.augment_items:
                augment_items[cid] = parsed.augment_items
            if parsed.skill_orders:
                skill_orders[cid] = parsed.skill_orders
            if parsed.archetypes:
                archetype_builds[cid] = parsed.archetypes
            if parsed.cores:
                core_builds[cid] = parsed.cores

        overall_augments = (
            champ_augments if tier_dir == "all" else read_all_augments(reader, all_prefix, list(overall_champions))
        )

    patch = str(state.get("gameVersion") or (manifest or {}).get("patch") or "unknown")
    matches = int(state.get("highMatches" if tier_dir == "high" else "allMatches") or 0)
    seq = (manifest or {}).get("seq")
    meta = DatasetMeta(
        patch=patch, mode="aramkit", label=f"{patch} ARAMKit",
        snapshot_at=str(state.get("updatedAtUtc") or state.get("dataDate") or ""),
        valid_matches=matches, seq=int(seq) if seq is not None else None,
    )
    augment_stages = {
        aid: tuple(sorted(sts)) for aid, sts in augment_stages_sets.items() if sts and aid not in stage_agnostic_ids
    }
    return Dataset(
        meta=meta, champions=champions, augments=augments, champion_augments=champ_augments,
        core_builds=core_builds, items=items, band=tier_dir, directory=base_dir,
        overall_champions=overall_champions, overall_champion_augments=overall_augments,
        item_stats=item_stats, item_games=item_games, boot_stats=boot_stats, boot_games=boot_games,
        stage_augments=stage_augments, augment_stages=augment_stages, augment_synergies=augment_synergies,
        slot_item_stats=slot_item_stats, archetype_builds=archetype_builds,
        rarity_transitions=rarity_transitions, rarity_sequences=rarity_sequences,
        skill_orders=skill_orders, augment_items=augment_items,
    )
