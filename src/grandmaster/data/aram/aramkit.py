"""读取 ARAMKit 统计包（stats.zip + resources-zh-CN.zip + 可选 client-data-state.json，兼容解压目录）。

把 ARAMKit 的分轮次海克斯、双卡正协同候选、流派/分槽位/购买顺序/实测出门装，
以及完整 81 条 4 轮稀有度序列统一映射为 :class:`~grandmaster.data.aram.dataset.Dataset`。
"""

from __future__ import annotations

import json
import zipfile
from pathlib import Path

from grandmaster.data.aram.model import (
    ArchetypeBuild, ArchetypeRoute, Augment, AugmentItemLink, AugmentSynergy,
    Champion, CoreBuild, DatasetError, DatasetMeta, Item, Record, SkillOrder, StarterBuild,
)

ARCHETYPE_LABELS = {
    "ad": "AD", "ap": "AP", "bruiser": "战士", "crit": "暴击",
    "hybrid": "混伤", "lethality": "穿甲", "on_hit": "特效", "tank": "坦克", "utility": "功能",
}
_RARITY_CODE = {"silver": "s", "gold": "g", "prismatic": "p"}
_ITEM_ICON_URL = "https://game.gtimg.cn/images/lol/act/img/item/{id}.png"


def is_aramkit_dir(directory: str | Path) -> bool:
    """判断一个目录是否为 ARAMKit 数据包目录（压缩包或已解压目录）。"""
    p = Path(directory)
    return (p / "stats.zip").is_file() or (p / "stats" / "all" / "champion-rankings.json").is_file()


class _SourceReader:
    """统一读取 stats.zip 或已解压的 ARAMKit 目录。"""

    def __init__(self, root: Path) -> None:
        self._zf = zipfile.ZipFile(root) if root.is_file() else None
        self._dir = None if self._zf is not None else root
        self._names = set(self._zf.namelist()) if self._zf is not None else None

    def exists(self, rel: str) -> bool:
        if self._names is not None:
            return rel in self._names
        assert self._dir is not None
        return (self._dir / rel).is_file()

    def read_json(self, rel: str) -> dict:
        if self._zf is not None:
            return json.loads(self._zf.read(rel).decode("utf-8-sig"))
        assert self._dir is not None
        return json.loads((self._dir / rel).read_text(encoding="utf-8-sig"))

    def close(self) -> None:
        if self._zf is not None:
            self._zf.close()

    def __enter__(self) -> "_SourceReader": return self
    def __exit__(self, *_exc) -> None: self.close()


def _record(games: int, win_rate: float) -> Record:
    n = max(0, int(games))
    w = max(0, min(n, round(n * float(win_rate))))
    return Record(n, w)


def _extract_tooltip(tooltip: object) -> tuple[str, tuple[str, ...]]:
    """从 ARAMKit 结构化 tooltip 提取纯文本与 semantic 语义标签。"""
    if not isinstance(tooltip, dict):
        return "", ()
    texts: list[str] = []
    tags: list[str] = []
    for block in tooltip.get("blocks") or ():
        if not isinstance(block, dict):
            continue
        for sp in block.get("spans") or ():
            if not isinstance(sp, dict):
                continue
            txt = sp.get("text")
            if isinstance(txt, str) and txt:
                texts.append(txt)
            sem = sp.get("semantic")
            if isinstance(sem, str) and sem and sem not in tags:
                tags.append(sem)
    return "".join(texts), tuple(tags)


def _read_resources(res_zip: Path | None) -> tuple[dict[int, dict], dict[int, Augment], dict[int, Item], dict[str, str]]:
    if res_zip is None or not res_zip.is_file():
        return {}, {}, {}, dict(ARCHETYPE_LABELS)
    with zipfile.ZipFile(res_zip) as rz:
        names = set(rz.namelist())
        prefix = next((n.rsplit("champions.json", 1)[0] for n in names if n.endswith("champions.json")), "")
        raw_champs = json.loads(rz.read(f"{prefix}champions.json").decode("utf-8-sig"))
        raw_augs = json.loads(rz.read(f"{prefix}augments.json").decode("utf-8-sig"))
        raw_items = json.loads(rz.read(f"{prefix}items.json").decode("utf-8-sig"))
        raw_archs = json.loads(rz.read(f"{prefix}archetypes.json").decode("utf-8-sig")) if f"{prefix}archetypes.json" in names else {}

    champ_meta = {int(k): v for k, v in raw_champs.items()}
    augments: dict[int, Augment] = {}
    for k, v in raw_augs.items():
        aid = int(k)
        rarity = str(v.get("rarity") or "gold").lower()
        tip_text, sem_tags = _extract_tooltip(v.get("tooltip"))
        text = str(v.get("description") or v.get("summary") or tip_text)
        augments[aid] = Augment(aid, str(v.get("name") or f"#{aid}"), rarity, text, sem_tags)

    known_item_ids = {int(k) for k in raw_items if str(k).isdecimal()}
    items: dict[int, Item] = {}
    for k, v in raw_items.items():
        if not str(k).isdecimal():
            continue
        iid = int(k)
        cats = tuple(str(c) for c in (v.get("categories") or ()))
        acq = str(v.get("acquisition") or "shop")
        cat = "complete_equipment" if acq == "shop" and "Boots" not in cats and int(v.get("priceTotal") or 0) >= 2000 else acq
        raw_icon = v.get("icon")
        icon = raw_icon if isinstance(raw_icon, str) and raw_icon.startswith("http") else _ITEM_ICON_URL.format(id=iid)
        parts = tuple(int(p) for p in (v.get("from") or ()) if int(p) in known_item_ids)
        items[iid] = Item(
            iid, str(v.get("name") or f"#{iid}"), icon, cat, cats,
            int(v.get("priceTotal") or 0), parts,
        )
    arch_labels = {
        **ARCHETYPE_LABELS,
        **{k: str(v.get("name") if isinstance(v, dict) else v) for k, v in raw_archs.items()},
    }
    return champ_meta, augments, items, arch_labels


def _read_rarity(src: _SourceReader, prefix: str) -> tuple[dict[str, dict[str, dict[str, float]]], dict[str, int]]:
    path = f"{prefix}augment-rarity.json"
    if not src.exists(path):
        return {}, {}
    data = src.read_json(path)
    transitions: dict[str, dict[str, dict[str, float]]] = {}
    for edge, block in (data.get("transitions") or {}).items():
        rows = block.get("rows") if isinstance(block, dict) else ()
        transitions[str(edge)] = {
            str(r["rarity"]): {str(nx["rarity"]): float(nx["probability"]) for nx in r.get("next", ())}
            for r in rows
        }
    seq_block = data.get("sequences") or {}
    sequences: dict[str, int] = {}
    for r in seq_block.get("rows") if isinstance(seq_block, dict) else ():
        rars = r.get("rarities") or ()
        if len(rars) == 4 and all(x in _RARITY_CODE for x in rars):
            sequences["".join(_RARITY_CODE[x] for x in rars)] = int(r.get("sampleCount", 0))
    return transitions, sequences


def _read_champions(src: _SourceReader, prefix: str, champ_meta: dict[int, dict]) -> dict[int, Champion]:
    rows = src.read_json(f"{prefix}champion-rankings.json").get("rows", ())
    out: dict[int, Champion] = {}
    for r in rows:
        cid = int(r["id"])
        meta = champ_meta.get(cid, {})
        rec = _record(r.get("sampleCount", 0), r.get("winRate", 0.5))
        # ARAMKit 的 title 是英雄常用名（如「亚索」），name 是称号（如「疾风剑豪」）
        name = str(meta.get("title") or meta.get("name") or f"#{cid}")
        title = str(meta.get("name") or "")
        roles = tuple(str(x) for x in (meta.get("roles") or ()))
        balance = {
            str(m["key"]): float(m["value"])
            for m in ((meta.get("balance") or {}).get("modifiers") or ())
            if isinstance(m, dict) and "key" in m and "value" in m
        }
        out[cid] = Champion(cid, name, title, rec.games, rec.wins, roles=roles, balance=balance)
    return out


def _read_all_augments(src: _SourceReader, prefix: str, champ_ids: list[int]) -> dict[int, dict[int, Record]]:
    out: dict[int, dict[int, Record]] = {}
    for cid in champ_ids:
        path = f"{prefix}champion-details/{cid}.json"
        if not src.exists(path):
            continue
        detail = src.read_json(path)
        out[cid] = {
            int(a["id"]): _record(a.get("sampleCount", 0), a.get("winRate", 0.5))
            for a in (detail.get("augments", {}).get("all") or ())
        }
    return out


def _select_diverse_cores(flat_cores: list[CoreBuild], limit: int = 6) -> list[CoreBuild]:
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


def _resolve_stats_root(source: Path) -> Path:
    if source.is_file():
        return source
    if (source / "stats.zip").is_file():
        return source / "stats.zip"
    if (source / "stats" / "all" / "champion-rankings.json").is_file():
        return source
    raise DatasetError(f"找不到 ARAMKit 统计包：{source / 'stats.zip'}")


def read_aramkit_band_records(directory: str | Path) -> tuple[tuple[dict[int, Champion], dict[int, dict[int, Record]]], tuple[dict[int, Champion], dict[int, dict[int, Record]]]] | None:
    """从 ARAMKit 统计包读取高分段（stats/high）与非高分段（stats/all - stats/high）对比数据。"""
    p = Path(directory)
    if not is_aramkit_dir(p):
        return None
    root = _resolve_stats_root(p)
    with _SourceReader(root) as src:
        if not (src.exists("stats/high/champion-rankings.json") and src.exists("stats/all/champion-rankings.json")):
            return None
        high_champs = _read_champions(src, "stats/high/", {})
        all_champs = _read_champions(src, "stats/all/", {})
        high_augs = _read_all_augments(src, "stats/high/", list(high_champs))
        all_augs = _read_all_augments(src, "stats/all/", list(all_champs))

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
    stats_root = _resolve_stats_root(src_path)
    res_path = Path(resources_zip) if resources_zip else (base_dir / "resources-zh-CN.zip")
    state_path = Path(state_json) if state_json else (base_dir / "client-data-state.json")

    state = json.loads(state_path.read_text(encoding="utf-8-sig")) if state_path.is_file() else {}
    champ_meta, augments, items, arch_labels = _read_resources(res_path if res_path.is_file() else None)
    boots_ids = {i.id for i in items.values() if "Boots" in i.types and i.id != 1001}

    with _SourceReader(stats_root) as reader:
        tier_dir = "high" if band == "high" and reader.exists("stats/high/champion-rankings.json") else "all"
        prefix = f"stats/{tier_dir}/"
        all_prefix = "stats/all/"

        champions = _read_champions(reader, prefix, champ_meta)
        overall_champions = champions if tier_dir == "all" else _read_champions(reader, all_prefix, champ_meta)
        rarity_transitions, rarity_sequences = _read_rarity(reader, prefix)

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
            detail = reader.read_json(path)

            augs_block = detail.get("augments") or {}
            row_all: dict[int, Record] = {}
            for a in augs_block.get("all") or ():
                aid = int(a["id"])
                row_all[aid] = _record(a.get("sampleCount", 0), a.get("winRate", 0.5))
                if aid not in augments:
                    augments[aid] = Augment(aid, f"#{aid}", "gold")
                if a.get("stageAgnostic"):
                    stage_agnostic_ids.add(aid)
                else:
                    for st in a.get("availableStages") or ():
                        augment_stages_sets.setdefault(aid, set()).add(int(st))
            champ_augments[cid] = row_all

            stage_augments[cid] = {
                int(st_key): {int(a["id"]): _record(a.get("sampleCount", 0), a.get("winRate", 0.5)) for a in rows}
                for st_key, rows in (augs_block.get("stages") or {}).items()
            }

            syns: list[AugmentSynergy] = []
            for comb in detail.get("augmentCombinations") or ():
                ids = comb.get("augmentIds") or ()
                if len(ids) == 2:
                    rec = _record(comb.get("sampleCount", 0), comb.get("winRate", 0.5))
                    a1, a2 = sorted((int(ids[0]), int(ids[1])))
                    syns.append(AugmentSynergy((a1, a2), rec.games, rec.wins, float(comb.get("pickRate", 0.0))))
            if syns:
                augment_synergies[cid] = tuple(syns)

            items_f = (detail.get("items") or {}).get("filtered") or {}
            i_row: dict[int, Record] = {}
            b_row: dict[int, Record] = {}
            for it in items_f.get("all") or ():
                iid = int(it["id"])
                rec = _record(it.get("sampleCount", 0), it.get("winRate", 0.5))
                (b_row if iid in boots_ids else i_row)[iid] = rec
            item_stats[cid], item_games[cid] = i_row, Record(champ.games, champ.wins)
            if b_row:
                boot_stats[cid], boot_games[cid] = b_row, Record(champ.games, champ.wins)

            slot_item_stats[cid] = {
                int(sk): {int(it["id"]): _record(it.get("sampleCount", 0), it.get("winRate", 0.5)) for it in s_rows}
                for sk, s_rows in (items_f.get("slots") or {}).items()
            }
            if aug_links := _parse_augment_items((detail.get("items") or {}).get("unfiltered") or {}, items):
                augment_items[cid] = aug_links
            if sk_rows := tuple(
                SkillOrder(str(s["order"]), *_record_pair(s.get("sampleCount", 0), s.get("winRate", 0.5)), float(s.get("pickRate", 0.0)))
                for s in (detail.get("skills") or ()) if s.get("order")
            ):
                skill_orders[cid] = sk_rows

            archs_out: list[ArchetypeBuild] = []
            flat_cores: list[CoreBuild] = []
            for arch in ((detail.get("builds") or {}).get("filtered") or {}).get("archetypes") or ():
                akey = str(arch.get("key") or arch.get("archetypeId") or arch.get("id") or "")
                alabel = arch_labels.get(akey, akey)
                arec = _record(arch.get("sampleCount", 0), arch.get("winRate", 0.5))
                routes_out: list[ArchetypeRoute] = []
                for prof in arch.get("profiles") or ():
                    for rt in prof.get("routes") or ():
                        order = tuple(int(x["id"] if isinstance(x, dict) else x) for x in (rt.get("purchaseOrder") or ()))
                        if not order:
                            continue
                        rrec = _record(rt.get("sampleCount", 0), rt.get("winRate", 0.5))
                        rpick = float(rt.get("pickRate", 0.0))
                        starters = tuple(
                            StarterBuild(
                                tuple(int(x["id"] if isinstance(x, dict) else x) for x in (st.get("items") or ())),
                                *_record_pair(st.get("sampleCount", 0), st.get("winRate", 0.5)),
                                float(st.get("pickRate", 0.0)),
                            )
                            for st in (rt.get("starters") or ())
                        )
                        r_boots = tuple(
                            (bid, _record(bt.get("sampleCount", 0), bt.get("winRate", 0.5)), float(bt.get("pickRate", 0.0)))
                            for bt in (rt.get("boots") or ()) if (bid := _entry_item_id(bt)) > 0
                        )
                        r_later = tuple(
                            (_entry_item_id(lt), _record(lt.get("sampleCount", 0), lt.get("winRate", 0.5)), float(lt.get("pickRate", 0.0)))
                            for lt in (rt.get("laterItems") or ())
                        )
                        routes_out.append(ArchetypeRoute(alabel, order, rrec.games, rrec.wins, rpick, starters, r_boots, r_later))
                        flat_cores.append(CoreBuild(order, rrec.games, rrec.wins, rpick, ordered=True, archetype=alabel))
                if routes_out:
                    archs_out.append(ArchetypeBuild(alabel, arec.games, arec.wins, float(arch.get("pickRate", 0.0)), tuple(routes_out)))
            if archs_out:
                archetype_builds[cid] = tuple(archs_out)
            if flat_cores:
                core_builds[cid] = _select_diverse_cores(flat_cores, limit=6)

        overall_augments = champ_augments if tier_dir == "all" else _read_all_augments(reader, all_prefix, list(overall_champions))

    patch = str(state.get("gameVersion") or (manifest or {}).get("patch") or "unknown")
    matches = int(state.get("highMatches" if tier_dir == "high" else "allMatches") or 0)
    seq = (manifest or {}).get("seq")
    meta = DatasetMeta(
        patch=patch, mode="aramkit", label=f"{patch} ARAMKit",
        snapshot_at=str(state.get("updatedAtUtc") or state.get("dataDate") or ""),
        valid_matches=matches, seq=int(seq) if seq is not None else None,
    )
    augment_stages = {aid: tuple(sorted(sts)) for aid, sts in augment_stages_sets.items() if sts and aid not in stage_agnostic_ids}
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


def _parse_augment_items(items_u: dict, items: dict[int, Item]) -> tuple[AugmentItemLink, ...]:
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
                links.append(AugmentItemLink(int(sp["id"]), iid, *_record_pair(g, sp.get("winRate", 0.5)), pick, sd))
    links.sort(key=lambda x: x.synergy_delta, reverse=True)
    return tuple(links)


def _entry_item_id(entry: dict) -> int:
    item = entry.get("item")
    return int(item["id"]) if isinstance(item, dict) else int(entry["id"])


def _record_pair(games: int, win_rate: float) -> tuple[int, int]:
    r = _record(games, win_rate)
    return r.games, r.wins
