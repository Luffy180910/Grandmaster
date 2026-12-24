import pytest

from grandmaster.engine.aram import ChampionAdvisor, build_advice
from grandmaster.engine.aram.items import _base_item_id


def test_bench_swap_recommended(mini_ds):
    adv = ChampionAdvisor(mini_ds).advise(current_id=2, bench_ids=[1, 3], teammate_ids=[], rerolls_remaining=1)
    assert adv.current.name == "弱英雄"
    assert adv.best_swap is not None and adv.best_swap.champion_id == 1
    assert adv.bench[0].recommended
    assert adv.bench[0].delta_pp > 10
    assert "强英雄" in adv.summary


def test_no_swap_below_threshold(mini_ds):
    adv = ChampionAdvisor(mini_ds).advise(current_id=1, bench_ids=[2, 3], threshold_pp=1.0)
    assert adv.best_swap is None
    assert "保持" in adv.summary
    assert all(o.delta_pp < 0 for o in adv.bench)


def test_reroll_expectations(mini_ds):
    advisor = ChampionAdvisor(mini_ds)
    adv = advisor.advise(current_id=2, rerolls_remaining=2)
    # 池子 = 除自己外的 1 和 3
    pool = [advisor.rate(1), advisor.rate(3)]
    ref = advisor.rate(2)
    assert adv.reroll_mean_pp == pytest.approx((sum(pool) / 2 - ref) * 100)
    assert adv.reroll_gain_pp >= adv.reroll_mean_pp
    assert advisor.advise(current_id=2, rerolls_remaining=0).reroll_gain_pp is None
    # 拥有英雄池限制
    only3 = advisor.advise(current_id=2, rerolls_remaining=1, reroll_pool_ids=[3])
    assert only3.reroll_mean_pp == pytest.approx((advisor.rate(3) - ref) * 100)


def test_waiting_for_champion(mini_ds):
    adv = ChampionAdvisor(mini_ds).advise(current_id=None, bench_ids=[1])
    assert adv.current is None and adv.summary == "等待分配英雄"


def test_build_routes_and_owned_items(mini_ds, model):
    adv = build_advice(mini_ds, 1, owned_item_ids=[3157], model=model)
    assert len(adv.routes) == 2
    first = adv.routes[0]
    assert [i.name for i in first.items] == ["中娅沙漏", "灭世者的死亡之帽", "无尽之刃"]
    assert first.items[0].owned and not first.items[1].owned
    assert first.win_rate == pytest.approx(1900 / 3000)
    assert adv.destiny == ()  # 没拿命运之武器


def test_build_destiny_and_upgrade_hints(mini_ds, model):
    adv = build_advice(mini_ds, 1, owned_augment_ids=[3081, 401], model=model)
    assert adv.destiny[0].name == "无尽之刃"
    assert adv.destiny[0].delta_pp == pytest.approx((1300 / 2000 - 0.6) * 100)
    assert any("中娅沙漏" in h for h in adv.hints)
    assert any("命运之武器" in h for h in adv.hints)


def test_upgraded_item_ids():
    assert _base_item_id(123157) == 3157
    assert _base_item_id(3157) == 3157
