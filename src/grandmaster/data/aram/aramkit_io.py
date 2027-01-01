"""ARAMKit 数据源读取器：统一读取 stats.zip 或已解压目录、中文资源包、稀有度与英雄榜单。"""

from __future__ import annotations

import json
import zipfile
from pathlib import Path

from grandmaster.data.aram.model import Augment, Champion, DatasetError, Item, Record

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


def resolve_stats_root(source: Path) -> Path:
    if source.is_file():
        return source
    if (source / "stats.zip").is_file():
        return source / "stats.zip"
    if (source / "stats" / "all" / "champion-rankings.json").is_file():
        return source
    raise DatasetError(f"找不到 ARAMKit 统计包：{source / 'stats.zip'}")


class SourceReader:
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

    def __enter__(self) -> SourceReader:
        return self

    def __exit__(self, *_exc) -> None:
        self.close()


def record(games: int, win_rate: float) -> Record:
    n = max(0, int(games))
    w = max(0, min(n, round(n * float(win_rate))))
    return Record(n, w)


def record_pair(games: int, win_rate: float) -> tuple[int, int]:
    r = record(games, win_rate)
    return r.games, r.wins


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


def read_resources(
    res_zip: Path | None,
) -> tuple[dict[int, dict], dict[int, Augment], dict[int, Item], dict[str, str]]:
    if res_zip is None or not res_zip.is_file():
        return {}, {}, {}, dict(ARCHETYPE_LABELS)
    with zipfile.ZipFile(res_zip) as rz:
        names = set(rz.namelist())
        prefix = next((n.rsplit("champions.json", 1)[0] for n in names if n.endswith("champions.json")), "")
        raw_champs = json.loads(rz.read(f"{prefix}champions.json").decode("utf-8-sig"))
        raw_augs = json.loads(rz.read(f"{prefix}augments.json").decode("utf-8-sig"))
        raw_items = json.loads(rz.read(f"{prefix}items.json").decode("utf-8-sig"))
        raw_archs = (
            json.loads(rz.read(f"{prefix}archetypes.json").decode("utf-8-sig"))
            if f"{prefix}archetypes.json" in names
            else {}
        )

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
        is_complete = acq == "shop" and "Boots" not in cats and int(v.get("priceTotal") or 0) >= 2000
        cat = "complete_equipment" if is_complete else acq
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


def read_rarity(src: SourceReader, prefix: str) -> tuple[dict[str, dict[str, dict[str, float]]], dict[str, int]]:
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


def read_champions(src: SourceReader, prefix: str, champ_meta: dict[int, dict]) -> dict[int, Champion]:
    rows = src.read_json(f"{prefix}champion-rankings.json").get("rows", ())
    out: dict[int, Champion] = {}
    for r in rows:
        cid = int(r["id"])
        meta = champ_meta.get(cid, {})
        rec = record(r.get("sampleCount", 0), r.get("winRate", 0.5))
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


def read_all_augments(src: SourceReader, prefix: str, champ_ids: list[int]) -> dict[int, dict[int, Record]]:
    out: dict[int, dict[int, Record]] = {}
    for cid in champ_ids:
        path = f"{prefix}champion-details/{cid}.json"
        if not src.exists(path):
            continue
        detail = src.read_json(path)
        out[cid] = {
            int(a["id"]): record(a.get("sampleCount", 0), a.get("winRate", 0.5))
            for a in (detail.get("augments", {}).get("all") or ())
        }
    return out
