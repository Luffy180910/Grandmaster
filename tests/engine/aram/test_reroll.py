import itertools

import pytest

from grandmaster.engine.aram import advise_selection, card_reroll_gains


def brute_force_gain(deltas, pool, i):
    """直接枚举：重随第 i 张卡后，最终拿到的最大值的期望 − 现在的最大值。"""
    outcomes = [max([d for j, d in enumerate(deltas) if j != i] + [x]) for x in pool]
    return sum(outcomes) / len(outcomes) - max(deltas)


@pytest.mark.parametrize(
    "deltas,pool",
    [
        ([0.05, -0.02, 0.01], [-0.05, 0.0, 0.03, 0.08]),
        ([-0.06, -0.07, -0.05], [-0.03, 0.0, 0.02, -0.01]),
        ([0.10, 0.09, 0.08], [0.0, 0.01]),
    ],
)
def test_gains_match_brute_force(deltas, pool):
    gains = card_reroll_gains(deltas, pool)
    for i in range(len(deltas)):
        assert gains[i] == pytest.approx(brute_force_gain(deltas, pool, i))


def test_non_best_rerolls_never_negative():
    for deltas in itertools.permutations([0.03, -0.01, 0.0]):
        gains = card_reroll_gains(list(deltas), [-0.1, 0.0, 0.05])
        best = max(range(3), key=lambda i: deltas[i])
        assert all(g >= 0 for i, g in enumerate(gains) if i != best)


def test_advice_picks_best(model):
    adv = advise_selection(model, 1, [102, 101, 103])
    assert adv.best_index == 1
    assert adv.cards[1].is_best and adv.cards[1].action == "pick"
    assert "金色甲" in adv.summary
    assert adv.rarity == "gold"
    # 卡池排除了当前三张、不在卡池的 104 和口径有偏差的 999
    assert adv.pool_size == 2  # 105 和 3081


def test_advice_owned_excluded_from_pool(model):
    adv = advise_selection(model, 1, [102, 101, 103], owned_ids=[3081])
    assert adv.pool_size == 1


def test_advice_suggests_free_rerolls_when_cards_are_weak(model):
    adv = advise_selection(model, 1, [102, 999])  # 两张都比卡池差
    actions = {c.score.augment.name: c.action for c in adv.cards}
    best = adv.cards[adv.best_index]
    others = [c for c in adv.cards if not c.is_best]
    assert all(c.action == "reroll" and c.gain_pp > 0 for c in others)
    assert "不会有损失" in adv.summary
    assert best.score.augment.name in actions


def test_unknown_augments_return_none(model):
    assert advise_selection(model, 1, [123456]) is None


def test_mixed_rarity_uses_every_pool(model):
    """几张卡稀有度不同（有的城邦会这样）：重随可能换成任何稀有度。"""
    same = advise_selection(model, 1, [102, 101, 103])
    mixed = advise_selection(model, 1, [102, 101, 401])
    assert not same.mixed and mixed.mixed
    assert same.pool_size == 2  # 只有金色：105、3081
    assert mixed.pool_size == 3  # 105、3081、103；同局其他稀有度里这位英雄没有别的卡
    remembered = advise_selection(model, 1, [102, 101, 103], mixed=True)
    assert remembered.mixed and remembered.pool_size == 3  # 105、3081、401
    assert all(c.edge_pp == 0 for c in same.cards + remembered.cards)  # 这次的几张稀有度相同，不用折算


def test_mixed_rarity_is_compared_on_one_scale(model):
    """棱彩 +5.0、黄金 +5.0 不一样强：同一轮里拿棱彩的人，对面也都是棱彩。第 1 轮差得最多，越往后越小。"""
    edges = []
    for r in (1, 2, 3, 4):
        adv = advise_selection(model, 1, [101, 401], round_no=r)
        gold, prismatic = adv.cards
        assert gold.edge_pp == 0  # 以出现的最低稀有度为准
        edges.append(round(prismatic.edge_pp, 1))
    assert edges == [1.8, 1.2, 1.1, 0.8]
    raw = {c.score.augment.id: c.score.delta_pp for c in adv.cards}
    assert abs(raw[101] - raw[401]) < 0.8  # Δ 本身差不多，折算后棱彩更好
    assert adv.best_index == 1


def test_pool_depends_on_the_round(model):
    """「命运之武器」（3081）只在前两轮出，后两轮的重随卡池里没有它。"""
    sizes = [advise_selection(model, 1, [102, 101, 103], round_no=r).pool_size for r in (1, 2, 3, 4)]
    assert sizes == [2, 2, 1, 1]


def test_seen_augments_never_come_back(model):
    assert advise_selection(model, 1, [102, 101, 103], seen_ids=[105, 101]).pool_size == 1


def test_rarity_shares_weight_the_pool():
    """按概率抽稀有度，再在里面等概率抽：不会因为某一档卡多就更容易抽到。"""
    pools = [(0.25, [0.10]), (0.75, [0.0, 0.0, 0.0, 0.0]), (0.5, [])]
    gains = card_reroll_gains([0.02, 0.01], pools)
    assert gains[1] == pytest.approx(0.25 * 0.08)
    assert card_reroll_gains([0.02, 0.01], [(1.0, [])]) == [0.0, 0.0]


def test_four_cards(model):
    adv = advise_selection(model, 1, [102, 101, 103, 105])
    assert len(adv.cards) == 4 and adv.best_index == 1
