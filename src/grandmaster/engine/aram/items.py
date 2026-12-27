"""出装建议：完整六件（三件套 + 鞋 + 后两件）、第四到六件候选、按对面阵容调整防装、
命运之武器参考、「升级：X」类海克斯联动。

成装统计（``hero_items.json``）是「对局结束时持有某件传说装备」的局数和胜场。越贵、越晚做的装备
越容易出现在打得久或者经济领先的对局里，所以胜率只在同一个英雄的装备之间比较：

    Δ = 收缩后的胜率 − 本英雄所有成装的平均胜率

样本少的装备向平均收缩。至少 3% 的对局做过的装备才进候选，避免把冷门出装的运气当成规律。

对面阵容只用来调整防装：按对面每个英雄常做的装备估算他们的伤害偏法术还是偏物理，
对面明显偏一边时，把本英雄常做的魔抗或护甲装提到前面（本英雄很少做的防装不推荐）。
"""

from __future__ import annotations

from dataclasses import dataclass, field, replace
from typing import Iterable

from grandmaster.data.aram import DESTINY_AUGMENT_ID, Dataset, Record
from grandmaster.engine.aram.augments import AugmentModel
from grandmaster.engine.aram.stats import shrink

ITEM_PRIOR = 3000  # 收缩强度（局）
MIN_SHARE = 0.03  # 至少这么多比例的对局做过才进候选
REF_MIN_SHARE = 0.01  # 计算「成装平均胜率」时用的装备
MAGIC_LEAN = 0.60  # 对面法术伤害占比高于这个算偏法术
PHYSICAL_LEAN = 0.40  # 低于这个算偏物理
DAMAGE_TYPES = ("Damage", "CriticalStrike", "AttackSpeed", "ArmorPenetration", "OnHit")
DEFENSE_TAGS = (("Armor", "护甲"), ("SpellBlock", "魔抗"))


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
class ItemOption:
    item_id: int
    name: str
    icon: str
    share: float  # 这个英雄的对局里有多少比例做了
    win_rate: float  # 收缩后
    delta_pp: float  # 相对本英雄成装平均胜率
    games: int
    owned: bool
    tags: tuple[str, ...] = ()  # 护甲 / 魔抗
    reason: str = ""  # 例如「对面法术伤害为主」

    def as_build_item(self) -> BuildItem:
        return BuildItem(self.item_id, self.name, self.icon, self.owned)


@dataclass(frozen=True)
class EnemyProfile:
    magic_share: float  # 对面伤害里法术的比例（0~1），按对面英雄常做的装备估算
    known: int  # 认出来几个对面英雄

    @property
    def lean(self) -> str:
        if self.magic_share >= MAGIC_LEAN:
            return "magic"
        if self.magic_share <= PHYSICAL_LEAN:
            return "physical"
        return "mixed"

    @property
    def label(self) -> str:
        pct = round(self.magic_share * 100)
        if self.lean == "magic":
            return f"对面法术伤害为主（约 {pct}%）"
        if self.lean == "physical":
            return f"对面物理伤害为主（法术约 {pct}%）"
        return f"对面物理、法术都有（法术约 {pct}%）"


@dataclass(frozen=True)
class BuildAdvice:
    champion_id: int
    routes: tuple[BuildRoute, ...]
    destiny: tuple[DestinyOption, ...]  # 拿了命运之武器时才有
    hints: tuple[str, ...]
    next_items: tuple[ItemOption, ...] = ()  # 三件套之后的候选，好的在前
    boots: tuple[ItemOption, ...] = ()  # 常见的鞋，最常做的在前
    enemy: EnemyProfile | None = None
    full_build: tuple[BuildItem, ...] = field(default=())  # 推荐的完整六件：三件套 + 鞋 + 后两件
    route_index: int = 0  # 完整六件用的是第几条三件套


def _base_item_id(item_id: int) -> int:
    """局内升级过的装备 ID（6 位）尽量还原成基础装备 ID。"""
    item_id = int(item_id)
    return item_id % 10000 if item_id >= 100000 else item_id


def magic_ratio(dataset: Dataset, champion_id: int) -> float | None:
    """这个英雄的伤害偏法术的程度：常做装备里法强装和物理输出装的局数比例。"""
    ap = ad = 0
    for iid, rec in dataset.item_stats.get(int(champion_id), {}).items():
        it = dataset.items.get(iid)
        if it is None:
            continue
        if "SpellDamage" in it.types:
            ap += rec.games
        elif any(t in it.types for t in DAMAGE_TYPES):
            ad += rec.games
    return ap / (ap + ad) if ap + ad else None


def enemy_profile(dataset: Dataset, enemy_ids: Iterable[int]) -> EnemyProfile | None:
    ratios = [r for r in (magic_ratio(dataset, cid) for cid in enemy_ids) if r is not None]
    if len(ratios) < 3:  # 认出来的太少，不下结论
        return None
    return EnemyProfile(sum(ratios) / len(ratios), len(ratios))


def _options(
    dataset: Dataset, stats: dict[int, Record], total: Record | None, owned: set[int]
) -> list[ItemOption]:
    if not stats or total is None or total.games <= 0:
        return []
    common = {iid: r for iid, r in stats.items() if r.games / total.games >= REF_MIN_SHARE} or stats
    g = sum(r.games for r in common.values())
    if g <= 0:
        return []
    ref = sum(r.wins for r in common.values()) / g
    out = []
    for iid, rec in stats.items():
        if rec.games <= 0:
            continue
        it = dataset.items.get(iid)
        wr = shrink(rec.wins, rec.games, ref, ITEM_PRIOR)
        tags = tuple(label for t, label in DEFENSE_TAGS if it is not None and t in it.types)
        out.append(
            ItemOption(
                item_id=iid,
                name=dataset.item_name(iid),
                icon=it.icon if it else "",
                share=rec.games / total.games,
                win_rate=wr,
                delta_pp=(wr - ref) * 100.0,
                games=rec.games,
                owned=iid in owned,
                tags=tags,
            )
        )
    return out


def _against(options: list[ItemOption], enemy: EnemyProfile | None, dataset: Dataset) -> list[ItemOption]:
    """对面的伤害明显偏一边时，把本英雄常做的、带对应防御属性的装备里最好的一件提到最前面。"""
    if enemy is None or enemy.lean == "mixed":
        return options
    wanted = "SpellBlock" if enemy.lean == "magic" else "Armor"
    fits = [o for o in options if (it := dataset.items.get(o.item_id)) is not None and wanted in it.types]
    if not fits:
        return options
    best = max(fits, key=lambda o: o.delta_pp)
    return [replace(best, reason=enemy.label), *(o for o in options if o is not best)]


def first_buys(dataset: Dataset, item_id: int, gold: float, owned: Iterable[int] = ()) -> list[int]:
    """要做这件装备，身上的钱先买什么：买得起就是它自己，买不起就买它的配件，从贵的开始挑。

    只按合成关系和价格算。资料里没写同样的配件要几个，所以每种只买一个。
    """
    item = dataset.items.get(int(item_id))
    if item is None or item.id in owned:
        return []
    if item.total_cost <= gold:
        return [item.id]
    out: list[int] = []
    for part in sorted(item.parts, key=lambda i: -dataset.items[i].total_cost):
        for i in first_buys(dataset, part, gold, owned):
            if i not in out:
                out.append(i)
                gold -= dataset.items[i].total_cost
    return out


def _routes(dataset: Dataset, champion_id: int, owned: set[int]) -> tuple[BuildRoute, ...]:
    """数据里给的几条三件套，第一条最好。"""
    def item(i: int) -> BuildItem:
        known = dataset.items.get(i)
        return BuildItem(i, dataset.item_name(i), known.icon if known else "", i in owned)

    return tuple(BuildRoute(tuple(item(i) for i in r.items), r.win_rate, r.games, r.pick) for r in dataset.core_builds.get(champion_id, []))


def _next_items(dataset: Dataset, champion_id: int, owned: set[int], core: set[int]) -> list[ItemOption]:
    """第四到六件：本英雄常做的、不在三件套里的传说装备，好的在前。"""
    stats = {iid: r for iid, r in dataset.item_stats.get(champion_id, {}).items()
             if (it := dataset.items.get(iid)) is not None and "Boots" not in it.types}
    options = _options(dataset, stats, dataset.item_games.get(champion_id), owned)
    return sorted((o for o in options if o.item_id not in core and o.share >= MIN_SHARE), key=lambda o: o.delta_pp, reverse=True)


def _boots(dataset: Dataset, champion_id: int, owned: set[int]) -> list[ItemOption]:
    """最常做的在前：鞋更看个人习惯和对面阵容，不按胜率排。"""
    options = _options(dataset, dataset.boot_stats.get(champion_id, {}), dataset.boot_games.get(champion_id), owned)
    return sorted((o for o in options if o.share >= MIN_SHARE), key=lambda o: o.share, reverse=True)


def _full_build(core: tuple[BuildItem, ...], boots: list[ItemOption], next_items: list[ItemOption]) -> tuple[BuildItem, ...]:
    """三件套 + 鞋 + 后面几件，凑满六件。"""
    full = [*core, *(o.as_build_item() for o in boots[:1])]
    have = {i.item_id for i in full}
    return tuple([*full, *(o.as_build_item() for o in next_items if o.item_id not in have)][:6])


def _destiny(dataset: Dataset, champion_id: int) -> tuple[DestinyOption, ...]:
    """拿了「命运之武器」：首件传说装备各自比本英雄总体好多少。"""
    advice = dataset.destiny.get(champion_id)
    if advice is None:
        return ()
    base = advice.baseline.win_rate
    return tuple(
        DestinyOption(it.item_id, it.name, it.win_rate,
                      (it.win_rate - base) * 100.0 if it.win_rate is not None and base is not None else None, it.games, it.low_sample)
        for it in advice.items
    )


def _hints(dataset: Dataset, owned_augments: set[int], destiny: tuple[DestinyOption, ...], model: AugmentModel | None) -> tuple[str, ...]:
    hints = []
    if destiny:
        hints.append("已拿「命运之武器」：首件传说装备参考 " + "、".join(d.name for d in destiny))
    for augment_id in sorted(owned_augments) if model is not None else ():
        augment = dataset.augments.get(augment_id)
        if augment is not None and (item := model.upgrade_item_name(augment)):
            hints.append(f"已拿「{augment.name}」→ 优先做「{item}」")
    return tuple(hints)


def build_advice(
    dataset: Dataset,
    champion_id: int,
    owned_augment_ids: Iterable[int] = (),
    owned_item_ids: Iterable[int] = (),
    model: AugmentModel | None = None,
    enemy_ids: Iterable[int] = (),
) -> BuildAdvice:
    champion_id = int(champion_id)
    owned_augments = {int(a) for a in owned_augment_ids}
    owned = {_base_item_id(i) for i in owned_item_ids} | {int(i) for i in owned_item_ids}
    enemy = enemy_profile(dataset, enemy_ids)
    routes = _routes(dataset, champion_id, owned)
    # 完整六件用哪条三件套：和已经做出来的装备重合最多的，一样多时用数据给的顺序
    route_index = max(range(len(routes)), key=lambda k: (sum(i.owned for i in routes[k].items), -k), default=0)
    core = routes[route_index].items if routes else ()
    next_items = _against(_next_items(dataset, champion_id, owned, {i.item_id for i in core}), enemy, dataset)
    boots = _against(_boots(dataset, champion_id, owned), enemy, dataset)
    destiny = _destiny(dataset, champion_id) if DESTINY_AUGMENT_ID in owned_augments else ()
    return BuildAdvice(
        champion_id,
        routes,
        destiny,
        _hints(dataset, owned_augments, destiny, model),
        next_items=tuple(next_items[:5]),
        boots=tuple(boots[:3]),
        enemy=enemy,
        full_build=_full_build(core, boots, next_items),
        route_index=route_index,
    )
