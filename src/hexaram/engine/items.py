"""出装建议：三件套路线 + 命运之武器参考 + 「升级：X」类海克斯联动。"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Iterable

from hexaram.data.dataset import DESTINY_AUGMENT_ID, Dataset
from hexaram.engine.augments import AugmentModel


@dataclass(frozen=True)
class BuildItem:
    item_id: int
    name: str
    icon: str
    owned: bool


@dataclass(frozen=True)
class BuildRoute:
    items: tuple[BuildItem, ...]
    win_rate: float | None
    games: int
    pick: float


@dataclass(frozen=True)
class DestinyOption:
    item_id: int
    name: str
    win_rate: float | None
    delta_pp: float | None  # 相对本英雄总体
    games: int
    low_sample: bool


@dataclass(frozen=True)
class BuildAdvice:
    champion_id: int
    routes: tuple[BuildRoute, ...]
    destiny: tuple[DestinyOption, ...]  # 拿了命运之武器时才有
    hints: tuple[str, ...]


def _base_item_id(item_id: int) -> int:
    """局内升级过的装备 ID（6 位）尽量还原成基础装备 ID。"""
    item_id = int(item_id)
    return item_id % 10000 if item_id >= 100000 else item_id


def build_advice(
    dataset: Dataset,
    champion_id: int,
    owned_augment_ids: Iterable[int] = (),
    owned_item_ids: Iterable[int] = (),
    model: AugmentModel | None = None,
) -> BuildAdvice:
    champion_id = int(champion_id)
    owned_augments = {int(a) for a in owned_augment_ids}
    owned_items = {_base_item_id(i) for i in owned_item_ids} | {int(i) for i in owned_item_ids}

    routes = []
    for r in dataset.core_builds.get(champion_id, []):
        items = tuple(
            BuildItem(
                item_id=i,
                name=dataset.item_name(i),
                icon=(dataset.items.get(i).icon if dataset.items.get(i) else ""),
                owned=i in owned_items,
            )
            for i in r.items
        )
        routes.append(BuildRoute(items, r.win_rate, r.games, r.pick))

    destiny: list[DestinyOption] = []
    hints: list[str] = []
    adv = dataset.destiny.get(champion_id)
    if DESTINY_AUGMENT_ID in owned_augments and adv:
        base = adv.baseline.win_rate
        for it in adv.items:
            wr = it.win_rate
            destiny.append(
                DestinyOption(
                    item_id=it.item_id,
                    name=it.name,
                    win_rate=wr,
                    delta_pp=(wr - base) * 100.0 if (wr is not None and base is not None) else None,
                    games=it.games,
                    low_sample=it.low_sample,
                )
            )
        if destiny:
            hints.append("已拿「命运之武器」：首件传说装备参考 " + "、".join(d.name for d in destiny))

    if model is not None:
        for aid in sorted(owned_augments):
            aug = dataset.augments.get(aid)
            if aug is None:
                continue
            item_name = model.upgrade_item_name(aug)
            if item_name:
                hints.append(f"已拿「{aug.name}」→ 优先做「{item_name}」")

    return BuildAdvice(champion_id, tuple(routes), tuple(destiny), tuple(hints))
