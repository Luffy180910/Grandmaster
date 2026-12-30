"""出装建议：完整六件（三件套 + 鞋 + 后两件）、第四到六件候选、按对面阵容调整防装、
实测出门装参考、命运之武器参考、「升级：X」与「海克斯 → 流派」自动联动。

当数据集提供分槽位统计（``slot_item_stats``）时，第四到六件在 4~6 槽位内各自去中心化后加权，
去掉不同槽位整体的胜率抬高（但同一槽位内不同装备在长局里的选择偏差仍然存在），
并强制施加最小样本量与选取率门槛过滤长尾噪声；
缺少槽位数据时自动回退到局末成装总表（``hero_items.json``）。
"""

from __future__ import annotations

from dataclasses import dataclass, field, replace
from typing import Iterable

from grandmaster.data.aram import DESTINY_AUGMENT_ID, Dataset, Record
from grandmaster.engine.aram.augments import AugmentModel
from grandmaster.engine.aram.linkage import (
    DAMAGE_TYPES, MAGIC_LEAN, PHYSICAL_LEAN, EnemyProfile, EnemyThreatProfile, SkillAdvice,
    enemy_profile, enemy_threat_profile, magic_ratio, pick_archetype_route, rank_counter_options, skill_advice,
)
from grandmaster.engine.aram.stats import shrink

ITEM_PRIOR = 3000  # 收缩强度（局）
MIN_SHARE = 0.03  # 至少这么多比例的对局做过才进候选
SLOT_MIN_GAMES = 300  # 分槽位/出门装最小样本门槛，过滤小样本噪声
SLOT_MIN_SHARE = 0.005  # 分槽位最小选取占比
STARTER_MIN_SHARE = 0.01  # 出门装最小选取占比
BOOT_GAP_MIN_GAMES = 1000  # 鞋类胜率差提示的最小局数
BOOT_GAP_MIN_SHARE = 0.05  # 鞋类胜率差提示的最小占比
BOOT_GAP_MIN_PP = 2.0  # 鞋类胜率差达到此值才标出最优鞋
REF_MIN_SHARE = 0.01  # 计算「成装平均胜率」时用的装备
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
    archetype: str = ""


@dataclass(frozen=True)
class StarterOption:
    items: tuple[BuildItem, ...]
    win_rate: float
    delta_pp: float
    games: int
    share: float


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
    delta_pp: float  # 相对本英雄成装平均胜率（或同槽位均值）
    games: int
    owned: bool
    tags: tuple[str, ...] = ()  # 护甲 / 魔抗
    reason: str = ""  # 例如「对面法术伤害为主」

    def as_build_item(self) -> BuildItem:
        return BuildItem(self.item_id, self.name, self.icon, self.owned)


@dataclass(frozen=True)
class BuildAdvice:
    champion_id: int
    routes: tuple[BuildRoute, ...]
    destiny: tuple[DestinyOption, ...]  # 拿了命运之武器时才有
    hints: tuple[str, ...]
    next_items: tuple[ItemOption, ...] = ()  # 三件套之后的候选，好的在前
    boots: tuple[ItemOption, ...] = ()  # 常见的鞋，最常做的在前
    enemy: EnemyProfile | EnemyThreatProfile | None = None
    full_build: tuple[BuildItem, ...] = field(default=())  # 推荐的完整六件：三件套 + 鞋 + 后两件
    route_index: int = 0  # 完整六件用的是第几条三件套
    starters: tuple[StarterOption, ...] = ()  # 实测出门装组合（有 ARAMKit 数据时提供）
    skills: SkillAdvice | None = None  # 技能主加点与高胜率备选分支（有 ARAMKit 数据时提供）


def _base_item_id(item_id: int) -> int:
    """局内升级过的装备 ID（6 位）尽量还原成基础装备 ID。"""
    item_id = int(item_id)
    return item_id % 10000 if item_id >= 100000 else item_id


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


def _against(options: list[ItemOption], enemy: EnemyProfile | EnemyThreatProfile | None, dataset: Dataset) -> list[ItemOption]:
    """多特征威胁画像时按爆发/持续输出/回复/坦度/控制加权；否则退回 AP/AD 阈值。"""
    if isinstance(enemy, EnemyThreatProfile):
        return rank_counter_options(options, enemy, dataset)
    if enemy is None or enemy.lean == "mixed":
        return options
    wanted = "SpellBlock" if enemy.lean == "magic" else "Armor"
    fits = [o for o in options if (it := dataset.items.get(o.item_id)) is not None and wanted in it.types]
    if not fits:
        return options
    best = max(fits, key=lambda o: o.delta_pp)
    pct = round(enemy.magic_share * 100)
    why = f"优先补魔抗（敌方偏法术 {pct}%）" if enemy.lean == "magic" else f"优先补护甲（敌方偏物理）"
    return [replace(best, reason=why), *(o for o in options if o is not best)]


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
    known_parts = [p for p in item.parts if p in dataset.items]
    for part in sorted(known_parts, key=lambda i: -dataset.items[i].total_cost):
        for i in first_buys(dataset, part, gold, owned):
            if i not in out:
                out.append(i)
                gold -= dataset.items[i].total_cost
    return out


def _build_item(dataset: Dataset, item_id: int, owned: set[int]) -> BuildItem:
    known = dataset.items.get(item_id)
    return BuildItem(item_id, dataset.item_name(item_id), known.icon if known else "", item_id in owned)


def _routes(dataset: Dataset, champion_id: int, owned: set[int]) -> tuple[BuildRoute, ...]:
    """数据里给的几条三件套，第一条最好。"""
    return tuple(
        BuildRoute(tuple(_build_item(dataset, i, owned) for i in r.items), r.win_rate, r.games, r.pick, r.archetype)
        for r in dataset.core_builds.get(champion_id, [])
    )


def _match_route(dataset: Dataset, champion_id: int, core_ids: tuple[int, ...]):
    archs = dataset.archetype_builds.get(champion_id)
    if not archs:
        return None
    return next((r for a in archs for r in a.routes if r.items == core_ids), None)


def _slot_next_items(
    dataset: Dataset, champion_id: int, owned: set[int], core: set[int], slot_nos: tuple[int, ...] = (4, 5, 6),
) -> list[ItemOption]:
    """在指定槽位内中心化超额胜场做单次贝叶斯收缩（去掉槽位抬高并保持胜率与 Δ 口径一致）。"""
    slots = dataset.slot_item_stats.get(champion_id)
    if not slots:
        return []
    acc_excess: dict[int, float] = {}
    acc_ref: dict[int, float] = {}
    acc_games: dict[int, int] = {}
    total_slot_games = 0
    for slot_no in slot_nos:
        s_row = slots.get(slot_no)
        if not s_row:
            continue
        s_tot = sum(r.games for r in s_row.values())
        if s_tot <= 0:
            continue
        total_slot_games += s_tot
        s_ref = sum(r.wins for r in s_row.values()) / s_tot
        for iid, rec in s_row.items():
            if iid in core or rec.games <= 0:
                continue
            it = dataset.items.get(iid)
            if it is not None and ("Boots" in it.types or it.category not in ("complete_equipment", "")):
                continue
            acc_excess[iid] = acc_excess.get(iid, 0.0) + (rec.wins - rec.games * s_ref)
            acc_ref[iid] = acc_ref.get(iid, 0.0) + rec.games * s_ref
            acc_games[iid] = acc_games.get(iid, 0) + rec.games
    if total_slot_games <= 0:
        return []
    out: list[ItemOption] = []
    for iid, g in acc_games.items():
        share = g / total_slot_games
        if g < SLOT_MIN_GAMES or share < SLOT_MIN_SHARE:
            continue
        it = dataset.items.get(iid)
        delta = acc_excess[iid] / (g + ITEM_PRIOR)
        wr = max(0.0, min(1.0, acc_ref[iid] / g + delta))
        tags = tuple(label for t, label in DEFENSE_TAGS if it is not None and t in it.types)
        out.append(ItemOption(iid, dataset.item_name(iid), it.icon if it else "", share, wr, delta * 100.0, g, iid in owned, tags))
    return sorted(out, key=lambda o: o.delta_pp, reverse=True)


def _route_later_items(dataset: Dataset, champion_id: int, core_ids: tuple[int, ...], owned: set[int]) -> list[ItemOption]:
    """优先使用当前三件套路线内的 later_items，避免多流派英雄被跨流派槽位混池推错装备。"""
    rt = _match_route(dataset, champion_id, core_ids)
    if rt is None or not rt.later_items:
        return []
    ref = rt.win_rate if rt.win_rate is not None else 0.5
    core = set(core_ids)
    out: list[ItemOption] = []
    for iid, rec, pick in rt.later_items:
        if iid in core or rec.games < SLOT_MIN_GAMES or pick < SLOT_MIN_SHARE:
            continue
        it = dataset.items.get(iid)
        if it is not None and ("Boots" in it.types or it.category not in ("complete_equipment", "")):
            continue
        wr = shrink(rec.wins, rec.games, ref, ITEM_PRIOR)
        tags = tuple(label for t, label in DEFENSE_TAGS if it is not None and t in it.types)
        out.append(ItemOption(iid, dataset.item_name(iid), it.icon if it else "", pick, wr, (wr - ref) * 100.0, rec.games, iid in owned, tags))
    return sorted(out, key=lambda o: o.delta_pp, reverse=True)


def _next_items(dataset: Dataset, champion_id: int, owned: set[int], core_ids: tuple[int, ...]) -> list[ItemOption]:
    """第四到六件：流派内 later_items 为主，不足时按已购成装数向下一槽位 slots 回退补齐。"""
    core = set(core_ids)
    primary = _route_later_items(dataset, champion_id, core_ids, owned)
    owned_complete = sum(
        1 for iid in owned
        if (it := dataset.items.get(iid)) is not None and "Boots" not in it.types and it.category in ("complete_equipment", "")
    )
    next_slots = (min(6, owned_complete + 1),) if owned_complete >= 3 else (4, 5, 6)
    slotted = _slot_next_items(dataset, champion_id, owned, core, next_slots)
    if not slotted and next_slots != (4, 5, 6):
        slotted = _slot_next_items(dataset, champion_id, owned, core, (4, 5, 6))
    if primary:
        seen = {o.item_id for o in primary}
        return [*primary, *(o for o in slotted if o.item_id not in seen)]
    if slotted:
        return slotted
    stats = {
        iid: r
        for iid, r in dataset.item_stats.get(champion_id, {}).items()
        if (it := dataset.items.get(iid)) is not None
        and "Boots" not in it.types
        and it.category in ("complete_equipment", "")
    }
    options = _options(dataset, stats, dataset.item_games.get(champion_id), owned)
    return sorted((o for o in options if o.item_id not in core and o.share >= MIN_SHARE), key=lambda o: o.delta_pp, reverse=True)


def _starters(dataset: Dataset, champion_id: int, core_ids: tuple[int, ...], owned: set[int]) -> tuple[StarterOption, ...]:
    """提取当前三件套路线下的实测出门装（强制最小样本与贝叶斯收缩防噪声）。"""
    archs = dataset.archetype_builds.get(champion_id)
    if not archs:
        return ()
    matched = next((r for a in archs for r in a.routes if r.items == core_ids and r.starters), None)
    if matched is None:
        matched = next((r for a in archs for r in a.routes if r.starters), None)
    if matched is None or not matched.starters:
        return ()
    ref = matched.win_rate if matched.win_rate is not None else 0.5
    out: list[StarterOption] = []
    for st in matched.starters:
        if st.games < SLOT_MIN_GAMES or st.pick < STARTER_MIN_SHARE or not st.items:
            continue
        wr = shrink(st.wins, st.games, ref, ITEM_PRIOR)
        out.append(
            StarterOption(
                items=tuple(_build_item(dataset, i, owned) for i in st.items),
                win_rate=wr,
                delta_pp=(wr - ref) * 100.0,
                games=st.games,
                share=st.pick,
            )
        )
    out.sort(key=lambda s: s.delta_pp, reverse=True)
    return tuple(out[:3])


def _boots(dataset: Dataset, champion_id: int, core_ids: tuple[int, ...], owned: set[int]) -> list[ItemOption]:
    """优先使用当前流派路线内的实测鞋（剔除 id=0 无鞋），小样本回退全局；鞋类胜率差大时标出最优鞋。"""
    rt = _match_route(dataset, champion_id, core_ids)
    out: list[ItemOption] = []
    if rt is not None and rt.boots:
        ref = rt.win_rate if rt.win_rate is not None else 0.5
        for iid, rec, pick in rt.boots:
            if iid <= 0 or rec.games < SLOT_MIN_GAMES or pick < MIN_SHARE:
                continue
            it = dataset.items.get(iid)
            wr = shrink(rec.wins, rec.games, ref, ITEM_PRIOR)
            tags = tuple(label for t, label in DEFENSE_TAGS if it is not None and t in it.types)
            out.append(ItemOption(iid, dataset.item_name(iid), it.icon if it else "", pick, wr, (wr - ref) * 100.0, rec.games, iid in owned, tags))
        out.sort(key=lambda o: o.share, reverse=True)
    if not out:
        options = _options(dataset, dataset.boot_stats.get(champion_id, {}), dataset.boot_games.get(champion_id), owned)
        out = sorted((o for o in options if o.share >= MIN_SHARE), key=lambda o: o.share, reverse=True)
    return out


def _highlight_best_boot(boots: list[ItemOption]) -> list[ItemOption]:
    """常见鞋之间胜率差显著（>= 2.0pp）时，标出胜率最高的那双鞋（不覆盖敌方针对理由）。"""
    common = [o for o in boots if o.games >= BOOT_GAP_MIN_GAMES and o.share >= BOOT_GAP_MIN_SHARE]
    if len(common) < 2:
        return boots
    best = max(common, key=lambda o: o.win_rate)
    worst = min(common, key=lambda o: o.win_rate)
    gap = (best.win_rate - worst.win_rate) * 100.0
    if gap < BOOT_GAP_MIN_PP or best.reason:
        return boots
    return [replace(o, reason=f"胜率领先 +{gap:.1f}%") if o is best else o for o in boots]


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


def _hints(
    dataset: Dataset,
    champion_id: int,
    owned_augments: set[int],
    destiny: tuple[DestinyOption, ...],
    model: AugmentModel | None,
    switch_reason: str = "",
) -> tuple[str, ...]:
    hints = []
    if switch_reason:
        hints.append(switch_reason)
    if destiny:
        hints.append("命运之武器首件：" + " / ".join(d.name for d in destiny[:3]))
    mentioned: set[str] = set()
    for augment_id in sorted(owned_augments) if model is not None else ():
        augment = dataset.augments.get(augment_id)
        if augment is not None and (item := model.upgrade_item_name(augment)):
            hints.append(f"联动「{augment.name}」→ 优先做「{item}」")
            mentioned.add(item)
    if owned_augments:
        shown = 0
        for lk in dataset.augment_items.get(champion_id, ()):
            if lk.augment_id not in owned_augments:
                continue
            iname = dataset.item_name(lk.item_id)
            if iname in mentioned:
                continue
            aname = dataset.augments[lk.augment_id].name if lk.augment_id in dataset.augments else f"#{lk.augment_id}"
            hints.append(f"联动「{aname}」→ 专属核心装「{iname}」（+{lk.synergy_delta * 100:.1f}%）")
            mentioned.add(iname)
            shown += 1
            if shown >= 2:
                break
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
    enemy_list = tuple(int(c) for c in enemy_ids)
    has_roles = any((c := dataset.champions.get(cid)) is not None and c.roles for cid in enemy_list)
    enemy: EnemyProfile | EnemyThreatProfile | None = (
        enemy_threat_profile(dataset, enemy_list, magic_ratio) if has_roles else enemy_profile(dataset, enemy_list)
    )
    routes = _routes(dataset, champion_id, owned)
    route_index, switch_reason = pick_archetype_route(routes, dataset, champion_id, owned_augments)
    core = routes[route_index].items if routes else ()
    core_ids = tuple(i.item_id for i in core)
    next_items = _against(_next_items(dataset, champion_id, owned, core_ids), enemy, dataset)
    boots = _highlight_best_boot(_against(_boots(dataset, champion_id, core_ids, owned), enemy, dataset))
    destiny = _destiny(dataset, champion_id) if DESTINY_AUGMENT_ID in owned_augments else ()
    return BuildAdvice(
        champion_id, routes, destiny, _hints(dataset, champion_id, owned_augments, destiny, model, switch_reason),
        next_items=tuple(next_items[:5]), boots=tuple(boots[:3]), enemy=enemy,
        full_build=_full_build(core, boots, next_items), route_index=route_index,
        starters=_starters(dataset, champion_id, core_ids, owned), skills=skill_advice(dataset, champion_id),
    )
