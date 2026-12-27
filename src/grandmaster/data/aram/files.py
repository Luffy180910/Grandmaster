"""读 aramhex-data 的每个文件。可选的没有就当作空的，坏了的报 :class:`DatasetError`。

目录结构（一个版本、一种规则）::

    <dataset_dir>/
      meta.json  augments.json  heroes.json  hero_augments.json
      core_builds.json  hero_augment_items.json  item_metadata.json   （可选）
      hero_items.json + equipment_recommendation_heroes.json           （可选，成装持有和各英雄总局数）
      hero_item_holdings.json + equipment_heroes.json                  （可选，全部装备持有，只用里面的鞋）
      bands/<casual|mid|high>/heroes.json + hero_augments.json         （可选）
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from grandmaster.data.aram.model import (
    DESTINY_AUGMENT_ID,
    Augment,
    Champion,
    CoreBuild,
    DatasetError,
    DatasetMeta,
    DestinyAdvice,
    DestinyItem,
    Item,
    Record,
)

Records = dict[int, dict[int, Record]]  # 英雄 → 海克斯或装备 → 局数和胜场


def _read(path: Path) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8-sig"))
    except FileNotFoundError:
        raise
    except (OSError, ValueError) as exc:  # pragma: no cover - 损坏文件
        raise DatasetError(f"无法读取 {path.name}: {exc}") from exc


def read_optional(path: Path) -> dict:
    try:
        return _read(path) or {}
    except FileNotFoundError:
        return {}


def _record(raw: dict) -> Record:
    return Record(int(raw.get("games", 0)), int(raw.get("wins", 0)))


def read_meta(directory: Path, manifest: dict) -> DatasetMeta:
    """``meta.json`` 里没写的，用更新清单 ``manifest`` 里的。"""
    raw = read_optional(directory / "meta.json")
    return DatasetMeta(
        patch=str(raw.get("patch", manifest.get("patch", "?"))),
        mode=str(raw.get("mode", manifest.get("mode", "normal"))),
        label=str(raw.get("label", manifest.get("label", ""))),
        snapshot_at=str(raw.get("snapshot_at", manifest.get("snapshot_at", ""))),
        valid_matches=int((raw.get("matches") or {}).get("valid", manifest.get("matches", 0)) or 0),
        seq=manifest.get("seq"),
        excluded_augments={int(k): str(v) for k, v in (raw.get("excluded_augments") or {}).items()},
        low_sample_threshold=int(raw.get("low_sample_threshold") or 3000),
    )


def read_champions(directory: Path) -> dict[int, Champion]:
    return {
        int(cid): Champion(int(cid), str(v.get("name", cid)), str(v.get("title", "")), int(v.get("games", 0)), int(v.get("wins", 0)))
        for cid, v in _read(directory / "heroes.json").items()
    }


def read_champion_augments(directory: Path) -> Records:
    return {int(cid): {int(aid): _record(r) for aid, r in row.items()} for cid, row in _read(directory / "hero_augments.json").items()}


def band_dir(directory: str | Path, band: str) -> Path:
    return Path(directory) / "bands" / band


def read_band_records(directory: str | Path, band: str) -> tuple[dict[int, Champion], Records] | None:
    """只读某个分数段的英雄胜率和英雄×海克斯胜率（分段对比用）；没有这个分段返回 None。"""
    folder = band_dir(directory, band)
    if not (folder / "heroes.json").exists() or not (folder / "hero_augments.json").exists():
        return None
    return read_champions(folder), read_champion_augments(folder)


def read_augments(directory: Path, words: dict[str, str]) -> dict[int, Augment]:
    """words：海克斯编号 → 游戏里的说明。"""
    return {int(aid): Augment(int(aid), str(v["name"]), str(v.get("rarity", "")), str(words.get(aid, "")))
            for aid, v in _read(directory / "augments.json").items()}


def read_core_builds(directory: Path) -> dict[int, list[CoreBuild]]:
    return {
        int(cid): [
            CoreBuild(tuple(int(i) for i in r.get("items", [])), int(r.get("games", 0)), int(r.get("wins", 0)),
                      float(r.get("pick", 0.0)), bool(r.get("ordered", True)))
            for r in routes
        ]
        for cid, routes in read_optional(directory / "core_builds.json").items()
    }


def read_destiny(directory: Path) -> dict[int, DestinyAdvice]:
    """拿了「命运之武器」以后，每个英雄首件做什么。"""
    out = {}
    for cid, by_augment in read_optional(directory / "hero_augment_items.json").items():
        entry = by_augment.get(str(DESTINY_AUGMENT_ID))
        if entry:
            items = tuple(
                DestinyItem(int(it["item"]), str(it.get("name", it["item"])), int(it.get("games", 0)), int(it.get("wins", 0)),
                            str(it.get("style", "")), bool(it.get("low_sample", False)))
                for it in entry.get("items", [])
            )
            out[int(cid)] = DestinyAdvice(_record(entry.get("baseline") or {}), items, str(entry.get("note", "")))
    return out


def read_items(directory: Path) -> dict[int, Item]:
    raw = {iid: v for iid, v in read_optional(directory / "item_metadata.json").items() if iid.isdecimal()}
    parts: dict[str, list[int]] = {}  # 资料里写的是「能合成什么」，倒过来
    for iid, v in raw.items():
        for whole in v.get("into") or ():
            parts.setdefault(str(whole), []).append(int(iid))
    return {
        int(iid): Item(int(iid), str(v.get("name", iid)), str(v.get("icon", "")), str(v.get("category", "")),
                       tuple(v.get("types") or ()), int(v.get("total") or 0), tuple(parts.get(iid, ())))
        for iid, v in raw.items()
    }


def read_item_records(path: Path, keep: set[int] | None = None) -> Records:
    """每个英雄每件装备的局数和胜场。keep：只要这几件。"""
    return {
        int(cid): {int(iid): _record(r) for iid, r in row.items() if iid.isdecimal() and (keep is None or int(iid) in keep)}
        for cid, row in read_optional(path).items()
        if isinstance(row, dict)
    }


def read_totals(path: Path) -> dict[int, Record]:
    """每个英雄的总局数。"""
    return {int(cid): _record(r) for cid, r in read_optional(path).items() if isinstance(r, dict)}
