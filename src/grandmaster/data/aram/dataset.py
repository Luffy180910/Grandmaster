"""加载 aramhex-data 格式的统计数据。

目录结构（一个版本、一种规则）::

    <dataset_dir>/
      meta.json  augments.json  heroes.json  hero_augments.json
      core_builds.json  hero_augment_items.json  item_metadata.json   （可选）
      bands/<casual|mid|high>/heroes.json + hero_augments.json         （可选）

数据协议 CC BY-NC 4.0，来源 github.com/czgreat/aramhex-data。
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

RARITIES = ("silver", "gold", "prismatic")
RARITY_LABELS = {"silver": "白银", "gold": "黄金", "prismatic": "棱彩"}

DESTINY_AUGMENT_ID = 3081  # 命运之武器
BASIC_BOOTS_ID = 1001  # 鞋子（没升级的基础鞋，不推荐）

ATTRIBUTION = "海克斯大乱斗统计数据（github.com/czgreat/aramhex-data），CC BY-NC 4.0"


@dataclass(frozen=True)
class Record:
    games: int
    wins: int

    @property
    def win_rate(self) -> float | None:
        return self.wins / self.games if self.games else None


@dataclass(frozen=True)
class Champion:
    id: int
    name: str
    title: str
    games: int
    wins: int

    @property
    def win_rate(self) -> float | None:
        return self.wins / self.games if self.games else None


@dataclass(frozen=True)
class Augment:
    id: int
    name: str
    rarity: str  # silver / gold / prismatic
    text: str = ""  # 游戏里的说明，可能有好几行；安装包里没有这个版本的就是空的

    @property
    def rarity_label(self) -> str:
        return RARITY_LABELS.get(self.rarity, self.rarity)


@dataclass(frozen=True)
class Item:
    id: int
    name: str
    icon: str = ""
    category: str = ""
    types: tuple[str, ...] = ()
    total_cost: int = 0
    parts: tuple[int, ...] = ()  # 直接用来合成它的配件；同样的配件要两个时也只写一次


@dataclass(frozen=True)
class CoreBuild:
    items: tuple[int, ...]
    games: int
    wins: int
    pick: float
    ordered: bool = True

    @property
    def win_rate(self) -> float | None:
        return self.wins / self.games if self.games else None


@dataclass(frozen=True)
class DestinyItem:
    item_id: int
    name: str
    games: int
    wins: int
    style: str = ""
    low_sample: bool = False

    @property
    def win_rate(self) -> float | None:
        return self.wins / self.games if self.games else None


@dataclass(frozen=True)
class DestinyAdvice:
    baseline: Record
    items: tuple[DestinyItem, ...]
    note: str = ""


@dataclass(frozen=True)
class DatasetMeta:
    patch: str
    mode: str
    label: str
    snapshot_at: str
    valid_matches: int
    seq: int | None = None
    excluded_augments: dict[int, str] = field(default_factory=dict)
    regions: tuple[str, ...] = ()
    low_sample_threshold: int = 3000


class DatasetError(RuntimeError):
    pass


def _read_json(path: Path) -> Any:
    try:
        with path.open(encoding="utf-8-sig") as f:
            return json.load(f)
    except FileNotFoundError:
        raise
    except (OSError, ValueError) as exc:  # pragma: no cover - 损坏文件
        raise DatasetError(f"无法读取 {path.name}: {exc}") from exc


def _read_optional(path: Path) -> Any | None:
    try:
        return _read_json(path)
    except FileNotFoundError:
        return None


def _read_champions(path: Path) -> dict[int, Champion]:
    return {
        int(cid): Champion(
            id=int(cid),
            name=str(v.get("name", cid)),
            title=str(v.get("title", "")),
            games=int(v.get("games", 0)),
            wins=int(v.get("wins", 0)),
        )
        for cid, v in _read_json(path).items()
    }


def _read_champion_augments(path: Path) -> dict[int, dict[int, Record]]:
    return {
        int(cid): {int(aid): Record(int(r.get("games", 0)), int(r.get("wins", 0))) for aid, r in row.items()}
        for cid, row in _read_json(path).items()
    }


def read_band_records(
    directory: str | Path, band: str
) -> tuple[dict[int, Champion], dict[int, dict[int, Record]]] | None:
    """只读某个分数段的英雄胜率和英雄×海克斯胜率（分段对比用）；没有这个分段返回 None。"""
    band_dir = Path(directory) / "bands" / band
    if not (band_dir / "heroes.json").exists() or not (band_dir / "hero_augments.json").exists():
        return None
    return _read_champions(band_dir / "heroes.json"), _read_champion_augments(band_dir / "hero_augments.json")


class Dataset:
    """一个版本的统计数据（可选某个分数段）。"""

    def __init__(
        self,
        meta: DatasetMeta,
        champions: dict[int, Champion],
        augments: dict[int, Augment],
        champion_augments: dict[int, dict[int, Record]],
        core_builds: dict[int, list[CoreBuild]] | None = None,
        destiny: dict[int, DestinyAdvice] | None = None,
        items: dict[int, Item] | None = None,
        band: str = "all",
        directory: Path | None = None,
        overall_champions: dict[int, Champion] | None = None,
        overall_champion_augments: dict[int, dict[int, Record]] | None = None,
        item_stats: dict[int, dict[int, Record]] | None = None,
        item_games: dict[int, Record] | None = None,
        boot_stats: dict[int, dict[int, Record]] | None = None,
        boot_games: dict[int, Record] | None = None,
    ) -> None:
        self.meta = meta
        self.champions = champions
        self.augments = augments
        self.champion_augments = champion_augments
        self.core_builds = core_builds or {}
        self.destiny = destiny or {}
        self.items = items or {}
        self.band = band
        self.directory = directory
        # 全体数据（判断「海克斯是否在该英雄卡池」时用，分段数据样本太少）
        self.overall_champions = overall_champions if overall_champions is not None else champions
        self.overall_champion_augments = (
            overall_champion_augments if overall_champion_augments is not None else champion_augments
        )
        # 成装统计（对局结束时持有，同一人同一件只算一次）：每个英雄每件传说装备的局数和胜场，
        # 分母是该英雄的总局数；鞋子单独从「全部装备持有」里挑出来
        self.item_stats = item_stats or {}
        self.item_games = item_games or {}
        self.boot_stats = boot_stats or {}
        self.boot_games = boot_games or {}
        self._champion_by_name = {c.name: c for c in champions.values()}
        self._augment_by_name = {a.name: a for a in augments.values()}

    # ------------------------------------------------------------------ 加载
    @classmethod
    def load(
        cls, directory: str | Path, band: str = "all", manifest: dict | None = None, texts: dict | None = None
    ) -> "Dataset":
        """texts：安装包自带的海克斯说明（``bundled_augment_texts``）。"""
        directory = Path(directory)
        if not (directory / "heroes.json").exists():
            raise DatasetError(f"{directory} 不是有效的数据目录（缺少 heroes.json）")

        meta_raw = _read_optional(directory / "meta.json") or {}
        if manifest is None:
            manifest = _read_optional(directory / "manifest.json") or {}
        meta = DatasetMeta(
            patch=str(meta_raw.get("patch", manifest.get("patch", "?"))),
            mode=str(meta_raw.get("mode", manifest.get("mode", "normal"))),
            label=str(meta_raw.get("label", manifest.get("label", ""))),
            snapshot_at=str(meta_raw.get("snapshot_at", manifest.get("snapshot_at", ""))),
            valid_matches=int((meta_raw.get("matches") or {}).get("valid", manifest.get("matches", 0)) or 0),
            seq=manifest.get("seq"),
            excluded_augments={int(k): str(v) for k, v in (meta_raw.get("excluded_augments") or {}).items()},
            regions=tuple(meta_raw.get("regions") or ()),
            low_sample_threshold=int(meta_raw.get("low_sample_threshold") or 3000),
        )

        stats_dir = directory
        if band != "all":
            band_dir = directory / "bands" / band
            if (band_dir / "heroes.json").exists():
                stats_dir = band_dir
            else:
                band = "all"  # 该版本没有分段数据，退回全体

        champions = _read_champions(stats_dir / "heroes.json")
        champion_augments = _read_champion_augments(stats_dir / "hero_augments.json")
        overall_champions = overall_champion_augments = None
        if stats_dir is not directory:
            overall_champions = _read_champions(directory / "heroes.json")
            overall_champion_augments = _read_champion_augments(directory / "hero_augments.json")
            # 分段数据里的英雄名可能缺失，用全体数据补齐
            for cid, champ in list(champions.items()):
                full = overall_champions.get(cid)
                if full and (champ.name == str(cid) or not champ.title):
                    champions[cid] = Champion(cid, full.name, full.title, champ.games, champ.wins)

        # 自己联网更新过数据、换了版本的，自带的说明就不用了：里面的数字可能已经改了
        words = texts.get("texts", {}) if texts and texts.get("patch") == meta.patch else {}
        augments = {
            int(aid): Augment(int(aid), str(v["name"]), str(v.get("rarity", "")), str(words.get(aid, "")))
            for aid, v in _read_json(directory / "augments.json").items()
        }

        core_builds: dict[int, list[CoreBuild]] = {}
        for cid, routes in (_read_optional(directory / "core_builds.json") or {}).items():
            core_builds[int(cid)] = [
                CoreBuild(
                    items=tuple(int(i) for i in r.get("items", [])),
                    games=int(r.get("games", 0)),
                    wins=int(r.get("wins", 0)),
                    pick=float(r.get("pick", 0.0)),
                    ordered=bool(r.get("ordered", True)),
                )
                for r in routes
            ]

        destiny: dict[int, DestinyAdvice] = {}
        for cid, by_aug in (_read_optional(directory / "hero_augment_items.json") or {}).items():
            entry = by_aug.get(str(DESTINY_AUGMENT_ID))
            if not entry:
                continue
            base = entry.get("baseline") or {}
            destiny[int(cid)] = DestinyAdvice(
                baseline=Record(int(base.get("games", 0)), int(base.get("wins", 0))),
                items=tuple(
                    DestinyItem(
                        item_id=int(it["item"]),
                        name=str(it.get("name", it["item"])),
                        games=int(it.get("games", 0)),
                        wins=int(it.get("wins", 0)),
                        style=str(it.get("style", "")),
                        low_sample=bool(it.get("low_sample", False)),
                    )
                    for it in entry.get("items", [])
                ),
                note=str(entry.get("note", "")),
            )

        items: dict[int, Item] = {}
        raw_items = _read_optional(directory / "item_metadata.json") or {}
        parts: dict[str, list[int]] = {}  # 资料里写的是「能合成什么」，倒过来
        for iid, v in raw_items.items():
            if iid.isdecimal():
                for whole in v.get("into") or ():
                    parts.setdefault(str(whole), []).append(int(iid))
        for iid, v in raw_items.items():
            try:
                key = int(iid)
            except ValueError:
                continue
            items[key] = Item(
                id=key,
                name=str(v.get("name", iid)),
                icon=str(v.get("icon", "")),
                category=str(v.get("category", "")),
                types=tuple(v.get("types") or ()),
                total_cost=int(v.get("total") or 0),
                parts=tuple(parts.get(iid, ())),
            )

        def read_records(path: Path, keep: set[int] | None = None) -> dict[int, dict[int, Record]]:
            out: dict[int, dict[int, Record]] = {}
            for cid, row in (_read_optional(path) or {}).items():
                if not isinstance(row, dict):
                    continue
                recs = {}
                for iid, r in row.items():
                    try:
                        key = int(iid)
                    except ValueError:
                        continue
                    if keep is not None and key not in keep:
                        continue
                    recs[key] = Record(int(r.get("games", 0)), int(r.get("wins", 0)))
                out[int(cid)] = recs
            return out

        def read_totals(path: Path) -> dict[int, Record]:
            return {
                int(cid): Record(int(r.get("games", 0)), int(r.get("wins", 0)))
                for cid, r in (_read_optional(path) or {}).items()
                if isinstance(r, dict)
            }

        boot_ids = {iid for iid, it in items.items() if "Boots" in it.types and iid != BASIC_BOOTS_ID}
        return cls(
            meta, champions, augments, champion_augments, core_builds, destiny, items, band, directory,
            overall_champions, overall_champion_augments,
            item_stats=read_records(directory / "hero_items.json"),
            item_games=read_totals(directory / "equipment_recommendation_heroes.json"),
            boot_stats=read_records(directory / "hero_item_holdings.json", keep=boot_ids) if boot_ids else {},
            boot_games=read_totals(directory / "equipment_heroes.json"),
        )

    # ------------------------------------------------------------------ 查询
    def champion_name(self, champion_id: int | None) -> str:
        if champion_id is None:
            return "?"
        c = self.champions.get(int(champion_id))
        return c.name if c else f"#{champion_id}"

    def champion_by_name(self, name: str) -> Champion | None:
        return self._champion_by_name.get(name.strip())

    def champion_by_live_name(self, name: str) -> Champion | None:
        """游戏内接口给的英雄名可能是称号（例如「德玛西亚之力」而不是「盖伦」），两种都认。"""
        key = name.strip().replace(" ", "")
        if not key:
            return None
        champ = self._champion_by_name.get(key)
        if champ is not None:
            return champ
        for c in self.champions.values():
            if c.title.replace(" ", "") == key or c.name.replace(" ", "") == key:
                return c
        return None

    def augment_by_name(self, name: str) -> Augment | None:
        return self._augment_by_name.get(name.strip())

    def item_name(self, item_id: int) -> str:
        it = self.items.get(int(item_id))
        return it.name if it else f"#{item_id}"

    def augment_names(self) -> dict[int, str]:
        return {a.id: a.name for a in self.augments.values()}

    @property
    def total_participations(self) -> int:
        return sum(c.games for c in self.champions.values())

    def describe(self) -> str:
        from grandmaster.config import BANDS

        m = self.meta
        matches = f"{m.valid_matches / 1e4:.0f} 万局" if m.valid_matches else "局数未知"
        name = (m.label or m.patch).replace(" · ", " ")
        return f"{name}，{BANDS.get(self.band, self.band)}，{matches}"
