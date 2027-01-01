"""单局实时卡池消耗追踪器：汇总己方棋盘、备战席、商店与侦查到的对手，为 D 牌概率提供真实场外张数。

纯 Python 内存数据结构，不写盘、不存玩家名；按费用汇总「己方已有 / 同行持有 / 同费其他已抽」张数。
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass

from grandmaster.data.tft.model import Catalog
from grandmaster.engine.tft.battle_sim import SimUnit

STAR_COPIES = {1: 1, 2: 3, 3: 9}


def copies_for_star(star: int) -> int:
    return STAR_COPIES.get(int(star), 1)


@dataclass(frozen=True)
class CostPoolSummary:
    """某一费用（1～5 费）在当前对局已观测到的卡池消耗摘要。"""

    cost: int
    own_total: int  # 己方棋盘+备战席该费用总张数
    own_top_unit: str  # 己方持有最多的目标弈子 ID
    own_top_copies: int  # 该目标弈子己方已有张数
    contested_copies: int  # 已侦查对手手里该目标弈子的合计张数
    other_same_cost: int  # 场外（含对手与商店）同费用其他弈子已抽张数


class LivePoolTracker:
    """单局内存状态：按来源分槽保存最新观测到的弈子，避免重复累加同一家对手。"""

    def __init__(self) -> None:
        self._own_board: Counter[str] = Counter()
        self._own_bench: Counter[str] = Counter()
        self._shop: Counter[str] = Counter()
        self._scouts: dict[int, Counter[str]] = {}  # scout_slot -> Counter[unit_id]

    def reset(self) -> None:
        self._own_board.clear()
        self._own_bench.clear()
        self._shop.clear()
        self._scouts.clear()

    def update_own_board(self, units: Sequence[SimUnit]) -> None:
        self._own_board = Counter()
        for u in units:
            self._own_board[u.unit_id] += copies_for_star(u.star)

    def update_own_bench(self, items: Sequence[tuple[str, int]]) -> None:
        """items: ``[(unit_id, star), ...]``。"""
        self._own_bench = Counter()
        for uid, star in items:
            self._own_bench[uid] += copies_for_star(star)

    def update_shop(self, unit_ids: Sequence[str]) -> None:
        self._shop = Counter(unit_ids)

    def update_scout(self, slot_idx: int, units: Sequence[SimUnit], bench: Sequence[tuple[str, int]] = ()) -> None:
        c: Counter[str] = Counter()
        for u in units:
            c[u.unit_id] += copies_for_star(u.star)
        for uid, star in bench:
            c[uid] += copies_for_star(star)
        if c:
            self._scouts[slot_idx] = c
        else:
            self._scouts.pop(slot_idx, None)

    def clear_scout(self, slot_idx: int) -> None:
        self._scouts.pop(slot_idx, None)

    def has_data(self) -> bool:
        return bool(self._own_board or self._own_bench or self._shop or self._scouts)

    def summarize_cost(self, catalog: Catalog, cost: int, target_unit_id: str = "") -> CostPoolSummary:
        """汇总指定费用的真实已观测张数（可用于直接填入 D 牌概率页的已有/同行/其他已抽）。"""
        own = self._own_board + self._own_bench
        enemies: Counter[str] = Counter()
        for sc in self._scouts.values():
            enemies += sc

        cost_ids = {u.id for u in catalog.units.values() if u.cost == cost}
        own_cost = {uid: n for uid, n in own.items() if uid in cost_ids}
        enemy_cost = {uid: n for uid, n in enemies.items() if uid in cost_ids}
        shop_cost = {uid: n for uid, n in self._shop.items() if uid in cost_ids}

        if target_unit_id and target_unit_id in cost_ids:
            top_uid = target_unit_id
        elif own_cost:
            top_uid = max(own_cost, key=lambda k: (own_cost[k], k))
        elif enemy_cost:
            top_uid = max(enemy_cost, key=lambda k: (enemy_cost[k], k))
        else:
            top_uid = ""

        own_top = own_cost.get(top_uid, 0) if top_uid else 0
        contested = enemy_cost.get(top_uid, 0) if top_uid else 0
        all_cost = Counter(own_cost) + Counter(enemy_cost) + Counter(shop_cost)
        other_same = sum(n for uid, n in all_cost.items() if uid != top_uid)
        return CostPoolSummary(
            cost=cost,
            own_total=sum(own_cost.values()),
            own_top_unit=top_uid,
            own_top_copies=own_top,
            contested_copies=contested,
            other_same_cost=other_same,
        )
