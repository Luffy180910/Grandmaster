"""云顶之弈 D 牌数学期望与概率分布引擎（二项选费 + 超几何无放回抽卡 + 吸收马尔可夫链）。

纯 Python 标准库实现，不依赖 Qt。支持：
- 单次刷新（5 槽）精确边缘概率分布；
- 吸收马尔可夫链精确递推期望与调和级数闭式对照；
- 动态规划精确计算任意预算命中率与 P50 / P80 / P90 分位金币（揭示右偏长尾风险）；
- 人口升级盈亏平衡、同行竞争与卡池稀释博弈、摇摆双核与备战席滤牌边际收益。
"""

from __future__ import annotations

import math
from dataclasses import dataclass

from grandmaster.data.tft.model import Catalog

SLOTS_PER_ROLL = 5
ROLL_COST = 2
COSTS = (1, 2, 3, 4, 5)
LEVELS = (4, 5, 6, 7, 8, 9, 10)

# 1~5 费单卡上限与标准基础英雄种类数（若赛季含解锁扩展卡池，可传入实际种类数或额外非目标张数）
POOL_COPIES: dict[int, int] = {1: 30, 2: 25, 3: 18, 4: 10, 5: 9}
DEFAULT_POOL_KINDS: dict[int, int] = {1: 14, 2: 13, 3: 14, 4: 14, 5: 10}
GOLDEN_LEVEL: dict[int, int] = {1: 4, 2: 6, 3: 7, 4: 8, 5: 9}

# 等级 → {费用: 单槽刷新概率}（与国服 S19 实机商店概率一致）
SHOP_ODDS: dict[int, dict[int, float]] = {
    3: {1: 0.75, 2: 0.25, 3: 0.00, 4: 0.00, 5: 0.00},
    4: {1: 0.55, 2: 0.30, 3: 0.15, 4: 0.00, 5: 0.00},
    5: {1: 0.45, 2: 0.33, 3: 0.20, 4: 0.02, 5: 0.00},
    6: {1: 0.30, 2: 0.40, 3: 0.25, 4: 0.05, 5: 0.00},
    7: {1: 0.16, 2: 0.30, 3: 0.43, 4: 0.10, 5: 0.01},
    8: {1: 0.15, 2: 0.20, 3: 0.32, 4: 0.30, 5: 0.03},
    9: {1: 0.10, 2: 0.17, 3: 0.25, 4: 0.33, 5: 0.15},
    10: {1: 0.05, 2: 0.10, 3: 0.20, 4: 0.40, 5: 0.25},
}

# 从当前等级升到下一级所需的经验金币（0 经验起算）
LEVEL_UP_GOLD: dict[int, int] = {3: 6, 4: 10, 5: 20, 6: 36, 7: 60, 8: 68, 9: 84}


def catalog_pool_kinds(catalog: Catalog | None) -> dict[int, int]:
    """统计当前赛季资料中 1~5 费弈子种类数；没有资料或某费用为空时回退标准规格。"""
    if catalog is None or not catalog.units:
        return dict(DEFAULT_POOL_KINDS)
    counts = {c: sum(1 for u in catalog.units.values() if u.cost == c) for c in COSTS}
    return {c: (counts[c] if counts[c] > 0 else DEFAULT_POOL_KINDS[c]) for c in COSTS}


def level_up_cost(from_level: int, to_level: int) -> int:
    """从 from_level 升到 to_level 所需的标准经验金币。"""
    if to_level <= from_level:
        return 0
    return sum(LEVEL_UP_GOLD.get(lv, 0) for lv in range(from_level, to_level))


def single_roll_pmf(p_cost: float, remaining_target: int, remaining_total: int, slots: int = SLOTS_PER_ROLL) -> tuple[float, ...]:
    """单次刷新（slots 槽）刷出 x=0..slots 张目标卡的精确边缘概率分布（二项选费 + 超几何无放回）。"""
    if p_cost <= 0.0 or remaining_target <= 0 or remaining_total <= 0:
        return (1.0,) + (0.0,) * slots
    k = min(remaining_target, remaining_total)
    n = remaining_total
    other = n - k
    probs = [0.0] * (slots + 1)
    q = 1.0 - p_cost
    for m in range(slots + 1):
        p_m = math.comb(slots, m) * (p_cost ** m) * (q ** (slots - m))
        if p_m <= 0.0:
            continue
        draw = min(m, n)
        denom = math.comb(n, draw)
        if denom <= 0:
            continue
        x_lo = max(0, draw - other)
        x_hi = min(draw, k)
        for x in range(x_lo, x_hi + 1):
            probs[x] += p_m * (math.comb(k, x) * math.comb(other, draw - x) / denom)
    total = sum(probs)
    if total > 0.0:
        probs = [v / total for v in probs]
    return tuple(probs)


def expected_rolls_exact(p_cost: float, k0: int, n0: int, need: int) -> tuple[float | None, tuple[float, ...]]:
    """吸收马尔可夫链精确递推：返回 ``(期望总刷新次数, 每一张的边际刷新次数)``。卡池不足时返回 ``(None, ())``。"""
    if need <= 0:
        return 0.0, ()
    if p_cost <= 0.0 or k0 < need or n0 < need:
        return None, ()
    e = [0.0] * (need + 1)
    for s in range(need - 1, -1, -1):
        pmf = single_roll_pmf(p_cost, k0 - s, n0 - s)
        hit = 1.0 - pmf[0]
        if hit <= 1e-12:
            return None, ()
        tail = sum(pmf[x] * e[min(need, s + x)] for x in range(1, len(pmf)))
        e[s] = (1.0 + tail) / hit
    marginals = tuple(e[s] - e[s + 1] for s in range(need))
    return e[0], marginals


def expected_gold_closed(p_cost: float, k0: int, n0: int, need: int) -> float | None:
    """调和级数闭式期望纯 D 牌金币（含 0.8g 末尾槽位溢出项，与精确递推误差 < 0.5%）。"""
    if need <= 0:
        return 0.0
    if p_cost <= 0.0 or k0 < need or n0 < need:
        return None
    harmonic = sum(1.0 / k for k in range(k0 - need + 1, k0 + 1))
    return 0.8 + (ROLL_COST / (SLOTS_PER_ROLL * p_cost)) * (need + (n0 - k0) * harmonic)


def hit_distribution(
    p_cost: float,
    k0: int,
    n0: int,
    need: int,
    budget_gold: int,
    *,
    max_rolls: int = 500,
) -> tuple[float, int | None, int | None, int | None, tuple[tuple[int, float], ...]]:
    """吸收马尔可夫链动态规划：返回 ``(预算命中率, P50金币, P80金币, P90金币, (金币,命中率)曲线)``。"""
    if need <= 0:
        return 1.0, 0, 0, 0, ((0, 1.0), (max(20, budget_gold), 1.0))
    if p_cost <= 0.0 or k0 < need or n0 < need:
        return 0.0, None, None, None, ((0, 0.0), (max(20, budget_gold), 0.0))

    trans = [single_roll_pmf(p_cost, k0 - s, n0 - s) for s in range(need)]
    budget_rolls = max(0, budget_gold // ROLL_COST)
    limit = min(max_rolls, max(budget_rolls + 10, 60))

    dp = [0.0] * (need + 1)
    dp[0] = 1.0
    p50 = p80 = p90 = None
    prob_budget = 0.0
    all_pts: list[tuple[int, float]] = [(0, 0.0)]

    step = 0
    while step < max_rolls:
        step += 1
        nxt = [0.0] * (need + 1)
        nxt[need] = dp[need]
        for s in range(need):
            prob_s = dp[s]
            if prob_s <= 1e-15:
                continue
            pmf = trans[s]
            for x, px in enumerate(pmf):
                if px > 0.0:
                    nxt[min(need, s + x)] += prob_s * px
        dp = nxt
        hit = min(1.0, dp[need])
        gold = step * ROLL_COST
        all_pts.append((gold, hit))
        if step == budget_rolls:
            prob_budget = hit
        if p50 is None and hit >= 0.50:
            p50 = gold
        if p80 is None and hit >= 0.80:
            p80 = gold
        if p90 is None and hit >= 0.90:
            p90 = gold
        if step >= limit and hit >= 0.95:
            break

    if budget_rolls == 0:
        prob_budget = 0.0
    elif budget_rolls > step:
        prob_budget = all_pts[-1][1]

    # 下采样曲线到最多 80 个点，绘图平滑且轻量
    if len(all_pts) > 80:
        stride = max(1, len(all_pts) // 80)
        sampled = all_pts[::stride]
        if sampled[-1] != all_pts[-1]:
            sampled.append(all_pts[-1])
        curve = tuple(sampled)
    else:
        curve = tuple(all_pts)
    return prob_budget, p50, p80, p90, curve


# ====================================================================== 综合决策分析
@dataclass(frozen=True)
class RollQuery:
    cost: int = 4  # 1..5 费
    level: int = 8  # 当前人口 4..10
    target: int = 3  # 目标总张数：1=一星，3=两星，9=三星
    owned: int = 0  # 已持有张数
    contested: int = 0  # 同行已拿走张数
    diluted: int = 30  # 其他同费非目标卡已被抽走张数
    budget: int = 50  # 手头纯 D 牌预算金币
    flex_units: int = 1  # 摇摆核心数（1=单核，2=同时搜 2 张同费主 C）
    pool_kinds: int = 14  # 该费用卡池英雄种类数
    bench_filter: int = 6  # 用于估算备战席买几张同费废卡滤牌


@dataclass(frozen=True)
class LevelCompare:
    level: int
    odds: float
    roll_gold: float | None
    upgrade_gold: int
    total_gold: float | None  # 升级费 + 纯 D 牌费
    is_current: bool
    is_golden: bool


@dataclass(frozen=True)
class ContestRow:
    contested: int
    remaining_target: int
    remaining_other: int
    roll_gold: float | None
    p80_gold: int | None
    delta_pct: float | None  # 相对无同行（c=0）的变化百分比
    verdict: str
    is_current: bool


@dataclass(frozen=True)
class RollAnalysis:
    query: RollQuery
    need: int
    odds: float
    remaining_target: int
    remaining_other: int
    remaining_total: int
    exact_roll_gold: float | None
    closed_roll_gold: float | None
    buy_gold: int
    total_gold: float | None
    hit_at_budget: float
    p50_gold: int | None
    p80_gold: int | None
    p90_gold: int | None
    marginal_gold: tuple[tuple[int, float], ...]  # (第 k 张, 边际纯 D 牌费)
    curve: tuple[tuple[int, float], ...]
    level_rows: tuple[LevelCompare, ...]
    contest_rows: tuple[ContestRow, ...]
    flex2_roll_gold: float | None
    flex2_p90_gold: int | None
    filter_prob_gain: float  # 备战席滤牌后单槽命中率相对提升（如 0.0577）
    filter_gold_saved: float  # 整个搜牌周期省下的纯 D 牌金币
    headline: str
    advice: str


def _pool_state(q: RollQuery, *, contested: int | None = None, flex_units: int | None = None, extra_diluted: int = 0) -> tuple[int, int, int]:
    """返回 ``(剩余目标张数 K0, 剩余非目标张数, 剩余同费总数 N0)``。"""
    copies = POOL_COPIES[q.cost]
    kinds = max(1, q.pool_kinds)
    flex = max(1, min(kinds, q.flex_units if flex_units is None else flex_units))
    taken = max(0, q.contested if contested is None else contested)
    owned = max(0, q.owned)
    k0 = max(0, copies * flex - owned - taken)
    other_cap = max(0, (kinds - flex) * copies)
    rem_other = max(0, other_cap - max(0, q.diluted) - max(0, extra_diluted))
    return k0, rem_other, k0 + rem_other


def _contest_verdict(k0: int, need: int, pct: float | None) -> str:
    if k0 < need:
        return "卡池不足，放弃"
    if pct is None or pct <= 0.05:
        return "独家窗口，最省"
    if pct <= 0.30:
        return "可搜，红利已抵消"
    if pct <= 0.60:
        return "偏贵，需备足经济"
    if pct <= 1.40:
        return "红线区，极易崩盘"
    return "数学绝境，换核"


def _build_advice(
    q: RollQuery,
    need: int,
    k0: int,
    exact_gold: float | None,
    hit_at_budget: float,
    p80: int | None,
    levels: tuple[LevelCompare, ...],
) -> tuple[str, str]:
    if need <= 0:
        return "已凑齐目标张数", "无需继续刷新商店。"
    if exact_gold is None:
        return f"卡池剩余 {k0} 张，凑不齐还缺的 {need} 张", "场上同行拿走了太多目标卡，必须留妮蔻、换主 C 或等同行出局卡池回流。"

    headline = f"期望 {exact_gold:.1f}g · {q.budget}g 命中 {hit_at_budget:.1%}"
    if p80 is not None:
        headline += f" · 80% 稳妥 {p80}g"

    notes: list[str] = []
    # 检查「先升一级再 D」是否比当前裸 D 更省钱
    cur_row = next((r for r in levels if r.is_current), None)
    up_row = next((r for r in levels if r.level == q.level + 1 and r.total_gold is not None), None)
    if cur_row and cur_row.roll_gold is not None and up_row and up_row.total_gold is not None:
        save = cur_row.roll_gold - up_row.total_gold
        if save > 2.0:
            notes.append(f"建议先花 {up_row.upgrade_gold}g 升 {up_row.level} 级再 D（总计 {up_row.total_gold:.1f}g，比在 {q.level} 级裸 D 省 {save:.1f}g 还多 1 人口）")
        elif q.cost == 4 and q.level == 8 and q.target <= 3:
            notes.append(f"不要为追四费两星硬上 9 级（升 9 需 {up_row.upgrade_gold}g，仅省下 {cur_row.roll_gold - (up_row.roll_gold or 0):.1f}g D 牌费）")
    if q.contested >= 1 and q.cost >= 3:
        notes.append("已有同行竞争，宁可提前一回合抢抽，不要为了吃 5g 利息等同行先拿光")
    elif q.contested == 0 and q.diluted < 20 and q.cost >= 4:
        notes.append("独家无同行，可等别人先启动稀释卡池再 D（场上每多抽走 10 张其他同费卡，约省 4~5g）")
    if q.budget >= exact_gold * 0.9 and hit_at_budget < 0.70 and p80 is not None:
        notes.append(f"等待时间呈右偏长尾，预算刚好等于期望时命中率仅约 {hit_at_budget:.0%}，求稳建议留到 {p80}g 或兼容双核摇摆")
    return headline, "；".join(notes) if notes else f"当前在 {q.level} 级单槽概率 {SHOP_ODDS[q.level][q.cost]:.0%}，买牌本金另需 {need * q.cost}g。"


def _flex2_stats(p_cost: float, k_each: int, n0: int, need: int, *, max_rolls: int = 400) -> tuple[float | None, int | None]:
    """摇摆双核（兼容 2 张同费主 C，任一先凑够 need 张即成）的精确期望纯 D 牌费与 P90 金币。"""
    if need <= 0:
        return 0.0, 0
    if p_cost <= 0.0 or k_each < need or n0 < 2 * k_each:
        return None, None
    if need == 1:
        rolls, _ = expected_rolls_exact(p_cost, 2 * k_each, n0, 1)
        return (None if rolls is None else rolls * ROLL_COST), hit_distribution(p_cost, 2 * k_each, n0, 1, 0, max_rolls=max_rolls)[3]

    # 对称化二维状态 (a, b) 满足 0 <= b <= a < need；吸收态为任一 >= need
    states = [(a, b) for a in range(need) for b in range(a + 1)]
    idx_of, abs_i = {st: i for i, st in enumerate(states)}, len(states)
    q = 1.0 - p_cost

    def trans_of(a: int, b: int) -> dict[int, float]:
        ka, kb, nt = k_each - a, k_each - b, n0 - a - b
        other, out = max(0, nt - ka - kb), {}
        for m in range(SLOTS_PER_ROLL + 1):
            p_m = math.comb(SLOTS_PER_ROLL, m) * (p_cost ** m) * (q ** (SLOTS_PER_ROLL - m))
            draw = min(m, nt)
            denom = math.comb(nt, draw) if p_m > 0.0 else 0
            if denom <= 0:
                continue
            for xa in range(min(draw, ka) + 1):
                ca = math.comb(ka, xa)
                for xb in range(min(draw - xa, kb) + 1):
                    xo = draw - xa - xb
                    if xo > other:
                        continue
                    prob = p_m * (ca * math.comb(kb, xb) * math.comb(other, xo) / denom)
                    if prob > 0.0:
                        na, nb = a + xa, b + xb
                        key = abs_i if (na >= need or nb >= need) else idx_of[(max(na, nb), min(na, nb))]
                        out[key] = out.get(key, 0.0) + prob
        return out

    trans, e = [trans_of(a, b) for a, b in states], [0.0] * (abs_i + 1)
    for st in sorted(states, key=lambda x: -(x[0] + x[1])):
        i = idx_of[st]
        stay = trans[i].get(i, 0.0)
        if 1.0 - stay <= 1e-12:
            return None, None
        e[i] = (1.0 + sum(p * e[j] for j, p in trans[i].items() if j != i)) / (1.0 - stay)

    dp, p90 = [1.0] + [0.0] * abs_i, None
    for step in range(1, max_rolls + 1):
        nxt = [0.0] * (abs_i + 1)
        nxt[abs_i] = dp[abs_i]
        for i in range(abs_i):
            if dp[i] > 1e-15:
                for j, pij in trans[i].items():
                    nxt[j] += dp[i] * pij
        dp = nxt
        if dp[abs_i] >= 0.90:
            p90 = step * ROLL_COST
            break
    return e[0] * ROLL_COST, p90


def analyze_roll(query: RollQuery) -> RollAnalysis:
    """对当前 D 牌场景做全套精确概率、等级对比、同行敏感性与滤牌分析。"""
    cost = min(5, max(1, query.cost))
    level = min(10, max(4, query.level))
    target = max(1, min(9, query.target))
    owned = max(0, min(target, query.owned))
    q = RollQuery(
        cost=cost, level=level, target=target, owned=owned,
        contested=max(0, query.contested), diluted=max(0, query.diluted),
        budget=max(0, query.budget), flex_units=max(1, min(3, query.flex_units)),
        pool_kinds=max(1, query.pool_kinds), bench_filter=max(0, min(9, query.bench_filter)),
    )
    need = max(0, q.target - q.owned)
    p_cost = SHOP_ODDS[q.level][q.cost]
    k0, rem_other, n0 = _pool_state(q)

    rolls, marginals = expected_rolls_exact(p_cost, k0, n0, need)
    exact_gold = None if rolls is None else rolls * ROLL_COST
    closed_gold = expected_gold_closed(p_cost, k0, n0, need)
    buy_gold = need * q.cost
    total_gold = None if exact_gold is None else exact_gold + buy_gold
    hit_budget, p50, p80, p90, curve = hit_distribution(p_cost, k0, n0, need, q.budget)
    marginal_gold = tuple((q.owned + i + 1, m * ROLL_COST) for i, m in enumerate(marginals))

    # 1) 人口等级与升级盈亏对比
    golden = GOLDEN_LEVEL[q.cost]
    cand_levels = sorted({lv for lv in (q.level - 1, q.level, q.level + 1, golden, golden - 1, golden + 1) if lv in SHOP_ODDS and lv >= 4})
    level_rows: list[LevelCompare] = []
    for lv in cand_levels:
        p_lv = SHOP_ODDS[lv][q.cost]
        r_lv, _ = expected_rolls_exact(p_lv, k0, n0, need)
        g_lv = None if r_lv is None else r_lv * ROLL_COST
        up = level_up_cost(q.level, lv)
        tot = None if g_lv is None else (g_lv + up)
        level_rows.append(LevelCompare(lv, p_lv, g_lv, up, tot, lv == q.level, lv == golden))

    # 2) 同行竞争敏感性表（按当前稀释度）
    base_k0, base_other, base_n0 = _pool_state(q, contested=0)
    base_rolls, _ = expected_rolls_exact(p_cost, base_k0, base_n0, need)
    base_gold = None if base_rolls is None else base_rolls * ROLL_COST
    default_steps = (0, 2, 3, 5, 6, 7) if q.cost == 4 else (0, 3, 6, 9) if q.cost == 3 else (0, 2, 4, 6)
    c_steps = sorted({*default_steps, q.contested})
    contest_rows: list[ContestRow] = []
    for c_taken in c_steps:
        ck, co, cn = _pool_state(q, contested=c_taken)
        cr, _ = expected_rolls_exact(p_cost, ck, cn, need)
        cg = None if cr is None else cr * ROLL_COST
        _, _, cp80, _, _ = hit_distribution(p_cost, ck, cn, need, q.budget)
        pct = None if (cg is None or base_gold is None or base_gold <= 1e-6) else (cg - base_gold) / base_gold
        contest_rows.append(ContestRow(c_taken, ck, co, cg, cp80, pct, _contest_verdict(ck, need, pct), c_taken == q.contested))

    # 3) 摇摆双核收益（兼容 2 张同费主 C，任一先凑够即成）
    flex2_gold, flex2_p90 = _flex2_stats(p_cost, min(POOL_COPIES[q.cost], k0), n0, need) if q.pool_kinds >= 2 else (None, None)

    # 4) 备战席买同费废卡滤牌边际收益
    fk0, _, fn0 = _pool_state(q, extra_diluted=q.bench_filter)
    f_rolls, _ = expected_rolls_exact(p_cost, fk0, fn0, need)
    filter_prob_gain = ((n0 / fn0) - 1.0) if (fn0 > 0 and n0 > fn0) else 0.0
    filter_gold_saved = max(0.0, exact_gold - f_rolls * ROLL_COST) if (exact_gold is not None and f_rolls is not None) else 0.0

    headline, advice = _build_advice(q, need, k0, exact_gold, hit_budget, p80, tuple(level_rows))
    return RollAnalysis(
        query=q, need=need, odds=p_cost, remaining_target=k0, remaining_other=rem_other, remaining_total=n0,
        exact_roll_gold=exact_gold, closed_roll_gold=closed_gold, buy_gold=buy_gold, total_gold=total_gold,
        hit_at_budget=hit_budget, p50_gold=p50, p80_gold=p80, p90_gold=p90,
        marginal_gold=marginal_gold, curve=curve, level_rows=tuple(level_rows), contest_rows=tuple(contest_rows),
        flex2_roll_gold=flex2_gold, flex2_p90_gold=flex2_p90,
        filter_prob_gain=filter_prob_gain, filter_gold_saved=filter_gold_saved,
        headline=headline, advice=advice,
    )
