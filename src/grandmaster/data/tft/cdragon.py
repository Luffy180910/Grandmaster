"""CommunityDragon 云顶当季结构化数值加载与裁剪：供模拟器精准校准弈子、羁绊、装备与海克斯。

纯 Python 数据模块，零 Qt；打包时由 ``packaging/bundle_tft.py`` 裁剪为约 190 KB 的 ``cdragon.json``
放入安装包，客户端离线直接加载，缺少或损坏时无缝回退国服官网解析。
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any, Mapping

from grandmaster.data.tft.model import Catalog, match_key

CDRAGON_URL = "https://raw.communitydragon.org/latest/cdragon/tft/zh_cn.json"
CDRAGON_META_URL = "https://raw.communitydragon.org/latest/content-metadata.json"
CDRAGON_FILE = "cdragon.json"


@dataclass(frozen=True)
class CDragonUnit:
    api_name: str
    stats: Mapping[str, float]
    variables: Mapping[str, tuple[float, ...]]  # 变量名 → (v0, 1★, 2★, 3★)


@dataclass(frozen=True)
class CDragonTraitEffect:
    min_units: int
    max_units: int
    style: int
    variables: Mapping[str, float]


@dataclass(frozen=True)
class CDragonTrait:
    api_name: str
    effects: tuple[CDragonTraitEffect, ...]


@dataclass(frozen=True)
class CDragonItem:
    api_name: str
    stat_line: str
    effects: Mapping[str, float]
    tags: tuple[str, ...] = ()


@dataclass(frozen=True)
class CDragonAugment:
    api_name: str
    tier: str  # Silver / Gold / Prismatic / ""
    desc: str
    effects: Mapping[str, float]
    tags: tuple[str, ...] = ()


@dataclass(frozen=True)
class CDragonData:
    """当季裁剪后的 CommunityDragon 结构化数值集合，支持按 ``match_key`` 无缝兼容国服/外服编号。"""

    set_no: int
    version: str
    units: Mapping[str, CDragonUnit]
    traits: Mapping[str, CDragonTrait]
    items: Mapping[str, CDragonItem]
    augments: Mapping[str, CDragonAugment]
    _index: dict[str, dict[str, str]] = field(default_factory=dict, repr=False, compare=False)

    def _lookup(self, table: str, raw_id: str) -> str | None:
        rows: Mapping[str, Any] = getattr(self, table)
        if raw_id in rows:
            return raw_id
        if table not in self._index:
            self._index[table] = {match_key(k, self.set_no): k for k in rows}
        return self._index[table].get(match_key(raw_id, self.set_no))

    def unit(self, raw_id: str) -> CDragonUnit | None:
        key = self._lookup("units", raw_id)
        return self.units[key] if key else None

    def trait(self, raw_id: str) -> CDragonTrait | None:
        key = self._lookup("traits", raw_id)
        return self.traits[key] if key else None

    def item(self, raw_id: str) -> CDragonItem | None:
        key = self._lookup("items", raw_id)
        return self.items[key] if key else None

    def augment(self, raw_id: str) -> CDragonAugment | None:
        key = self._lookup("augments", raw_id)
        return self.augments[key] if key else None


def _num_map(raw: Mapping[str, Any] | None) -> dict[str, float]:
    out: dict[str, float] = {}
    if not isinstance(raw, Mapping):
        return out
    for k, v in raw.items():
        if isinstance(v, (int, float)) and not isinstance(v, bool):
            out[str(k)] = float(v)
    return out


def trim_cdragon_payload(raw_data: Mapping[str, Any], set_no: int, version: str = "") -> dict[str, Any] | None:
    """从完整的 CommunityDragon ``zh_cn.json`` 或已提取的 ``s<N>_full.json`` 裁剪出精简结构化载荷。"""
    mutator = f"TFTSet{set_no}"
    champions: list[dict[str, Any]]
    traits: list[dict[str, Any]]
    items_list: list[dict[str, Any]]
    augs_list: list[dict[str, Any]]

    if "setData" in raw_data:
        set_entry = next(
            (s for s in (raw_data.get("setData") or ()) if s.get("mutator") == mutator),
            None,
        )
        if set_entry is None:
            set_entry = next(
                (s for s in (raw_data.get("setData") or ()) if s.get("number") == set_no),
                None,
            )
        if set_entry is None:
            return None
        by_api = {it["apiName"]: it for it in (raw_data.get("items") or ()) if isinstance(it, Mapping) and it.get("apiName")}
        champions = list(set_entry.get("champions") or ())
        traits = list(set_entry.get("traits") or ())
        items_list = [by_api[i] for i in dict.fromkeys(set_entry.get("items") or ()) if i in by_api]
        augs_list = [by_api[a] for a in dict.fromkeys(set_entry.get("augments") or ()) if a in by_api]
    elif "champions" in raw_data and "traits" in raw_data:
        meta = raw_data.get("meta") or {}
        if meta.get("set_number") and int(meta["set_number"]) != set_no:
            return None
        version = version or str(meta.get("version") or "")
        champions = list(raw_data.get("champions") or ())
        traits = list(raw_data.get("traits") or ())
        items_list = list(raw_data.get("items") or ())
        augs_list = list(raw_data.get("augments") or ())
    else:
        return None

    return {
        "set_no": int(set_no),
        "version": str(version),
        "units": {
            str(c["apiName"]): {
                "stats": _num_map(c.get("stats")),
                "vars": {
                    str(v["name"]): [float(x) for x in v["value"][:4] if isinstance(x, (int, float))]
                    for v in ((c.get("ability") or {}).get("variables") or ())
                    if isinstance(v, Mapping) and v.get("name") and isinstance(v.get("value"), list)
                },
            }
            for c in champions
            if isinstance(c, Mapping) and c.get("apiName")
        },
        "traits": {
            str(t["apiName"]): [
                {
                    "min": int(e.get("minUnits") or 0),
                    "max": int(e.get("maxUnits") or 0),
                    "style": int(e.get("style") or 0),
                    "vars": _num_map(e.get("variables")),
                }
                for e in (t.get("effects") or ())
                if isinstance(e, Mapping)
            ]
            for t in traits
            if isinstance(t, Mapping) and t.get("apiName")
        },
        "items": {
            str(i["apiName"]): {
                "statLine": str(i.get("statLine") or ""),
                "effects": _num_map(i.get("effects")),
                "tags": [str(x) for x in (i.get("tags") or ()) if x],
            }
            for i in items_list
            if isinstance(i, Mapping) and i.get("apiName")
        },
        "augments": {
            str(a["apiName"]): {
                "tier": str(a.get("tier") or ""),
                "desc": str(a.get("desc") or ""),
                "effects": _num_map(a.get("effects")),
                "tags": [str(x) for x in (a.get("tags") or ()) if x],
            }
            for a in augs_list
            if isinstance(a, Mapping) and a.get("apiName")
        },
    }


def parse_cdragon(payload: Mapping[str, Any]) -> CDragonData | None:
    """把精简 JSON 载荷解析为只读 :class:`CDragonData`。"""
    try:
        set_no = int(payload.get("set_no") or 0)
        if set_no <= 0:
            return None
        units = {
            k: CDragonUnit(
                api_name=k,
                stats=_num_map(v.get("stats")),
                variables={
                    vk: tuple(float(x) for x in vv)
                    for vk, vv in (v.get("vars") or {}).items()
                    if isinstance(vv, list) and vv
                },
            )
            for k, v in (payload.get("units") or {}).items()
            if isinstance(v, Mapping)
        }
        traits = {
            k: CDragonTrait(
                api_name=k,
                effects=tuple(
                    CDragonTraitEffect(
                        min_units=int(e.get("min") or 0),
                        max_units=int(e.get("max") or 0),
                        style=int(e.get("style") or 0),
                        variables=_num_map(e.get("vars")),
                    )
                    for e in (v or ())
                    if isinstance(e, Mapping)
                ),
            )
            for k, v in (payload.get("traits") or {}).items()
        }
        items = {
            k: CDragonItem(
                api_name=k,
                stat_line=str(v.get("statLine") or ""),
                effects=_num_map(v.get("effects")),
                tags=tuple(str(x) for x in (v.get("tags") or ())),
            )
            for k, v in (payload.get("items") or {}).items()
            if isinstance(v, Mapping)
        }
        augments = {
            k: CDragonAugment(
                api_name=k,
                tier=str(v.get("tier") or ""),
                desc=str(v.get("desc") or ""),
                effects=_num_map(v.get("effects")),
                tags=tuple(str(x) for x in (v.get("tags") or ())),
            )
            for k, v in (payload.get("augments") or {}).items()
            if isinstance(v, Mapping)
        }
        if not units:
            return None
        return CDragonData(
            set_no=set_no,
            version=str(payload.get("version") or ""),
            units=units,
            traits=traits,
            items=items,
            augments=augments,
        )
    except (TypeError, ValueError, KeyError):
        return None


def load_cdragon(path: Path, expected_set: int | None = None) -> CDragonData | None:
    """从本地 JSON 文件（支持精简版与原始全量版）加载 :class:`CDragonData`。"""
    if not path.is_file():
        return None
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if not isinstance(raw, Mapping):
        return None
    if "units" in raw and "set_no" in raw:
        data = parse_cdragon(raw)
    elif expected_set is not None:
        trimmed = trim_cdragon_payload(raw, expected_set)
        data = parse_cdragon(trimmed) if trimmed else None
    else:
        return None
    if data is None or (expected_set is not None and data.set_no != expected_set):
        return None
    return data


def with_cdragon(catalog: Catalog, data: CDragonData | None) -> Catalog:
    if data is None or (catalog.set_no is not None and data.set_no != catalog.set_no):
        return catalog
    return replace(catalog, cdragon=data)


def fetch_cdragon_set(set_no: int, session=None, timeout: tuple[float, float] = (10.0, 45.0)) -> dict[str, Any] | None:
    """从 CommunityDragon 下载并裁剪当季精简数据；网络异常或未收录该赛季时返回 None。"""
    if session is None:
        import requests

        session = requests.Session()
    version = ""
    try:
        mr = session.get(CDRAGON_META_URL, timeout=(5.0, 10.0))
        if getattr(mr, "status_code", 0) == 200:
            version = str(json.loads(mr.content.decode("utf-8", errors="replace")).get("version") or "")
    except Exception:  # noqa: BLE001
        pass
    try:
        resp = session.get(CDRAGON_URL, timeout=timeout)
        if getattr(resp, "status_code", 0) != 200:
            return None
        raw = json.loads(resp.content.decode("utf-8", errors="replace"))
    except Exception:  # noqa: BLE001
        return None
    return trim_cdragon_payload(raw, set_no, version=version) if isinstance(raw, Mapping) else None
