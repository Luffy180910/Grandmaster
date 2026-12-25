import pytest

from grandmaster.data.aram import Augment, Champion, Dataset, DatasetMeta, Record
from grandmaster.engine.aram import AugmentModel, tier_for


def test_ordering_and_delta(model):
    s101, s102, s103 = (model.score(1, a) for a in (101, 102, 103))
    assert s101.delta > s103.delta > s102.delta
    # 101：65% vs 基线 ~60%，Δ 约 +5 个百分点（有少量收缩）
    assert 3.5 < s101.delta_pp < 5.5
    assert s101.tier == "S"
    assert s101.games == 20000
    assert s101.raw_win_rate == pytest.approx(0.65)


def test_baseline_shrinks_small_champion(model):
    assert model.global_rate == pytest.approx(106000 / 202000)
    assert model.baseline(1) == pytest.approx((60000 + model.global_rate * 2000) / 102000)
    # 冷门英雄 2000 局、50% → 被拉向全局平均（收缩强度 2000 局，正好一半一半）
    assert model.baseline(3) == pytest.approx((0.5 + model.global_rate) / 2)


def test_unavailable_augment_excluded_from_ranking(model):
    ids = [s.augment.id for s in model.ranking(1, "gold")]
    assert 104 not in ids  # 只有 3 局
    s = model.score(1, 104)
    assert s is not None and not s.available and s.rank == 0
    assert "卡池" in s.reasons[0]


def test_ranking_sorted_and_ranked(model):
    ranking = model.ranking(1, "gold")
    deltas = [s.delta for s in ranking]
    assert deltas == sorted(deltas, reverse=True)
    assert [s.rank for s in ranking] == list(range(1, len(ranking) + 1))
    assert all(s.rank_total == len(ranking) for s in ranking)


def test_no_data_combination_uses_prior(model):
    s = model.score(3, 102)  # 冷门英雄没有 102 的样本（数据太稀疏，不做卡池过滤）
    assert s.available
    assert s.games == 0
    assert s.win_rate == pytest.approx(s.prior)
    assert "无样本" in s.reasons[0]


def test_hero_adjusted_effect_removes_confounding():
    """强英雄大量拿 X、弱英雄很少拿 X，但两人内部 X 都没有提升 → 校正后效应应接近 0。"""
    champs = {
        1: Champion(1, "强", "", 1_000_000, 600_000),
        2: Champion(2, "弱", "", 1_000_000, 400_000),
    }
    augs = {1: Augment(1, "X", "gold"), 2: Augment(2, "Y", "gold")}
    ca = {
        1: {1: Record(500_000, 300_000), 2: Record(10_000, 6_000)},
        2: {1: Record(10_000, 4_000), 2: Record(500_000, 200_000)},
    }
    meta = DatasetMeta("t", "normal", "", "", 0)
    ds = Dataset(meta, champs, augs, ca)
    m = AugmentModel(ds, pool_filter_min=1)
    # 原始合并胜率：X ≈ 59.6%，Y ≈ 40.4%，差了近 20 个百分点
    pooled_x = (300_000 + 4_000) / 510_000
    pooled_y = (6_000 + 200_000) / 510_000
    assert pooled_x - pooled_y > 0.15
    assert abs(m.effects[1]) < 0.01 and abs(m.effects[2]) < 0.01
    assert abs(m.score(1, 1).delta_pp) < 0.3


def test_tier_thresholds():
    assert tier_for(10) == "S"
    assert tier_for(2.0) == "A"
    assert tier_for(0.1) == "B"
    assert tier_for(-1) == "C"
    assert tier_for(-10) == "D"


def test_upgrade_item_and_core_build_reason(model):
    aug = model.ds.augment_by_name("升级：中娅")
    assert model.upgrade_item_name(aug) == "中娅沙漏"
    assert model.upgrade_item_name(model.ds.augment_by_name("金色甲")) is None
    s = model.score(1, aug.id)
    assert any("核心出装含「中娅沙漏」" in r for r in s.reasons)


def test_excluded_augment_flagged_and_not_in_pool(model):
    assert model.score(1, 999).unreliable
    assert len(model.pool(1, "gold")) == len(model.ranking(1, "gold")) - 1
