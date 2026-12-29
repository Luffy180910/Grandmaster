"""云顶 D 牌数学期望与概率模型测试：概率归一化、精确马尔可夫递推与闭式误差、右偏分位数、升级盈亏与同行博弈。"""

from __future__ import annotations

import pytest

from grandmaster.engine.tft.roll_odds import (
    DEFAULT_POOL_KINDS,
    POOL_COPIES,
    SHOP_ODDS,
    RollQuery,
    analyze_roll,
    expected_gold_closed,
    expected_rolls_exact,
    single_roll_pmf,
)


def test_single_roll_pmf_is_normalized_and_handles_edge_cases():
    pmf = single_roll_pmf(0.30, 10, 140)
    assert len(pmf) == 6
    assert sum(pmf) == pytest.approx(1.0, abs=1e-12)
    assert all(p >= 0.0 for p in pmf)
    # 极端情况：卡池只剩 2 张目标卡、总卡池 2 张，刷出 0 张仅当 5 个槽全没选到该费用
    tiny = single_roll_pmf(0.30, 2, 2)
    assert tiny[0] == pytest.approx(0.70 ** 5, abs=1e-9)
    assert sum(tiny) == pytest.approx(1.0, abs=1e-12)
    # 概率为 0 或目标剩 0 时不可能命中
    assert single_roll_pmf(0.0, 10, 140) == (1.0, 0.0, 0.0, 0.0, 0.0, 0.0)
    assert single_roll_pmf(0.30, 0, 140) == (1.0, 0.0, 0.0, 0.0, 0.0, 0.0)


@pytest.mark.parametrize("cost, level, need, closed_ref", [
    (1, 4, 3, 32.3),
    (1, 4, 9, 106.5),
    (2, 6, 3, 41.3),
    (2, 6, 9, 140.4),
    (3, 7, 3, 42.1),
    (3, 7, 9, 154.2),
    (4, 7, 3, 187.6),
    (4, 8, 3, 63.1),
    (4, 8, 9, 347.2),
    (4, 9, 3, 57.4),
    (5, 8, 3, 450.1),
    (5, 9, 3, 90.7),
    (5, 10, 3, 54.7),
])
def test_exact_markov_matches_closed_form_within_half_percent(cost, level, need, closed_ref):
    k0 = POOL_COPIES[cost]
    n0 = k0 * DEFAULT_POOL_KINDS[cost]
    p = SHOP_ODDS[level][cost]
    rolls, marginals = expected_rolls_exact(p, k0, n0, need)
    closed = expected_gold_closed(p, k0, n0, need)
    assert rolls is not None and closed is not None
    assert len(marginals) == need
    exact_g = rolls * 2.0
    assert closed == pytest.approx(closed_ref, abs=0.15)
    assert abs(exact_g - closed) / exact_g < 0.006


def test_right_skewed_distribution_and_quantiles_for_4_cost_2_star():
    """4-2 无同行（d=30）带刚好等于期望值的 50g 搜四费两星，命中率仅约 58%~60%，80%/90% 稳妥需约 1.4x / 1.75x。"""
    a = analyze_roll(RollQuery(cost=4, level=8, target=3, owned=0, contested=0, diluted=30, budget=50))
    assert a.exact_roll_gold == pytest.approx(49.4, abs=0.3)
    assert 0.56 <= a.hit_at_budget <= 0.62
    assert a.p80_gold is not None and a.p90_gold is not None
    assert 68 <= a.p80_gold <= 74
    assert 84 <= a.p90_gold <= 90
    # 逐张边际成本严格递增（越抽越贵）
    m_vals = [g for _, g in a.marginal_gold]
    assert m_vals[0] < m_vals[1] < m_vals[2]


def test_upgrade_breakeven_and_contest_dead_end():
    # 7 级追四费两星：先花 60g 升 8 再 D 比在 7 级裸 D 便宜超过 60g
    l7 = analyze_roll(RollQuery(cost=4, level=7, target=3, owned=0, contested=0, diluted=0, budget=60))
    assert "升 8 级再 D" in l7.advice

    # 8 级找哪怕 1 张指定五费：先花 68g 上 9 再 D 总成本远低于 8 级硬搜
    l8_5 = analyze_roll(RollQuery(cost=5, level=8, target=1, owned=0, contested=0, diluted=0, budget=60))
    assert "升 9 级再 D" in l8_5.advice

    # 4 费卡池只有 10 张，追三星（需 9 张）时外面拿走 2 张直接判无法凑齐
    dead = analyze_roll(RollQuery(cost=4, level=8, target=9, owned=0, contested=2, diluted=30, budget=100))
    assert dead.exact_roll_gold is None and dead.hit_at_budget == 0.0


def test_flex2_and_bench_filter_marginal_gain():
    a = analyze_roll(RollQuery(cost=4, level=8, target=3, owned=0, contested=0, diluted=30, budget=50, bench_filter=6))
    assert a.filter_prob_gain == pytest.approx(110 / 104 - 1.0, abs=1e-4)
    assert a.filter_gold_saved == pytest.approx(2.7, abs=0.2)
    assert a.flex2_roll_gold is not None and a.exact_roll_gold is not None
    # 摇摆双核显著降低期望（~35%）且压低 P90 尾部风险（~35%）
    assert a.flex2_roll_gold < a.exact_roll_gold * 0.72
    assert a.flex2_p90_gold is not None and a.p90_gold is not None and a.flex2_p90_gold <= a.p90_gold * 0.68
