"""一个版本的大乱斗统计数据：读进来，按编号和名字查。

数据协议 CC BY-NC 4.0，来源 github.com/czgreat/aramhex-data。每个文件怎么读在 ``files.py``。
"""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path

from grandmaster.config import BANDS
from grandmaster.data.aram import files
from grandmaster.data.aram.aramkit import is_aramkit_dir, load_aramkit
from grandmaster.data.aram.files import Records
from grandmaster.data.aram.model import (
    ArchetypeBuild,
    Augment,
    AugmentItemLink,
    AugmentSynergy,
    Champion,
    CoreBuild,
    DatasetError,
    DatasetMeta,
    DestinyAdvice,
    Item,
    Record,
    SkillOrder,
)

BASIC_BOOTS_ID = 1001  # 鞋子（没升级的基础鞋，不推荐）
ATTRIBUTION = "海克斯大乱斗统计数据（github.com/czgreat/aramhex-data），CC BY-NC 4.0"


class Dataset:
    """一个版本的统计数据（可选某个分数段）。"""

    def __init__(
        self,
        meta: DatasetMeta,
        champions: dict[int, Champion],
        augments: dict[int, Augment],
        champion_augments: Records,
        core_builds: dict[int, list[CoreBuild]] | None = None,
        destiny: dict[int, DestinyAdvice] | None = None,
        items: dict[int, Item] | None = None,
        band: str = "all",
        directory: Path | None = None,
        overall_champions: dict[int, Champion] | None = None,
        overall_champion_augments: Records | None = None,
        item_stats: Records | None = None,
        item_games: dict[int, Record] | None = None,
        boot_stats: Records | None = None,
        boot_games: dict[int, Record] | None = None,
        stage_augments: dict[int, dict[int, dict[int, Record]]] | None = None,
        augment_stages: dict[int, tuple[int, ...]] | None = None,
        augment_synergies: dict[int, tuple[AugmentSynergy, ...]] | None = None,
        slot_item_stats: dict[int, dict[int, dict[int, Record]]] | None = None,
        archetype_builds: dict[int, tuple[ArchetypeBuild, ...]] | None = None,
        rarity_transitions: dict[str, dict[str, dict[str, float]]] | None = None,
        rarity_sequences: dict[str, int] | None = None,
        skill_orders: dict[int, tuple[SkillOrder, ...]] | None = None,
        augment_items: dict[int, tuple[AugmentItemLink, ...]] | None = None,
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
        # ARAMKit 扩展维度（老数据源为空，引擎自动平滑回退）
        self.stage_augments = stage_augments or {}
        self.augment_stages = augment_stages or {}
        self.augment_synergies = augment_synergies or {}
        self.slot_item_stats = slot_item_stats or {}
        self.archetype_builds = archetype_builds or {}
        self.rarity_transitions = rarity_transitions or {}
        self.rarity_sequences = rarity_sequences or {}
        self.skill_orders = skill_orders or {}
        self.augment_items = augment_items or {}
        self._champion_by_name = {c.name: c for c in champions.values()}
        self._augment_by_name = {a.name: a for a in augments.values()}

    # ------------------------------------------------------------------ 加载
    @classmethod
    def load(cls, directory: str | Path, band: str = "all", manifest: dict | None = None, texts: dict | None = None) -> "Dataset":
        """texts：安装包自带的海克斯说明（``bundled_augment_texts``）。"""
        directory = Path(directory)
        if not (directory / "heroes.json").exists() and is_aramkit_dir(directory):
            return load_aramkit(directory, band=band, manifest=manifest)
        if not (directory / "heroes.json").exists():
            raise DatasetError(f"{directory} 不是有效的数据目录（缺少 heroes.json）")
        meta = files.read_meta(directory, files.read_optional(directory / "manifest.json") if manifest is None else manifest)
        everyone, everyone_augments = files.read_champions(directory), files.read_champion_augments(directory)
        champions, champion_augments = everyone, everyone_augments
        band_dir = files.band_dir(directory, band)
        if band != "all" and (band_dir / "heroes.json").exists():
            champions = _with_names(files.read_champions(band_dir), everyone)
            champion_augments = files.read_champion_augments(band_dir)
        else:
            band = "all"  # 该版本没有分段数据，退回全体
        # 自己联网更新过数据、换了版本的，自带的说明就不用了：里面的数字可能已经改了
        words = texts.get("texts", {}) if texts and texts.get("patch") == meta.patch else {}
        items = files.read_items(directory)
        boots = {i.id for i in items.values() if "Boots" in i.types and i.id != BASIC_BOOTS_ID}
        return cls(
            meta, champions, files.read_augments(directory, words), champion_augments,
            files.read_core_builds(directory), files.read_destiny(directory), items, band, directory,
            everyone, everyone_augments,
            item_stats=files.read_item_records(directory / "hero_items.json"),
            item_games=files.read_totals(directory / "equipment_recommendation_heroes.json"),
            boot_stats=files.read_item_records(directory / "hero_item_holdings.json", keep=boots) if boots else {},
            boot_games=files.read_totals(directory / "equipment_heroes.json"),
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

    def describe(self) -> str:
        m = self.meta
        matches = f"{m.valid_matches / 1e4:.0f} 万局" if m.valid_matches else "局数未知"
        name = (m.label or m.patch).replace(" · ", " ")
        return f"{name}，{BANDS.get(self.band, self.band)}，{matches}"


def _with_names(champions: dict[int, Champion], everyone: dict[int, Champion]) -> dict[int, Champion]:
    """分段数据里的英雄名可能缺失，用全体数据补齐。"""
    return {cid: replace(c, name=full.name, title=full.title)
            if (full := everyone.get(cid)) and (c.name == str(cid) or not c.title) else c
            for cid, c in champions.items()}
