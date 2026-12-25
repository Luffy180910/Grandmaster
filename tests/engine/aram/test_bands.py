"""分段对比：前 5% vs 娱乐局。"""

from grandmaster.data.aram import Champion, Record
from grandmaster.engine.aram import BandComparison


def champs(**games_wins):
    return {int(k[1:]): Champion(int(k[1:]), k, "", g, w) for k, (g, w) in games_wins.items()}


def make(high_aug, casual_aug, **kwargs):
    high = (champs(c1=(10000, 5000)), {1: {a: Record(g, w) for a, (g, w) in high_aug.items()}})
    casual = (champs(c1=(40000, 20000)), {1: {a: Record(g, w) for a, (g, w) in casual_aug.items()}})
    return BandComparison(high, casual, **kwargs)


def test_flags_clear_gap_and_describes_it():
    # 前 5%：55% vs 英雄 50% → +5；娱乐局：48% vs 50% → −2；差 +7
    bc = make({10: (3000, 1650)}, {10: (8000, 3840)})
    gap = bc.get(1, 10)
    assert gap is not None and gap.favors_high
    assert abs(gap.gap_pp - 7.0) < 1e-6 and gap.z > 3
    assert gap.short == "高分段 +7.0"
    assert "多赢 7.0%" in gap.text and "3,000 局" in gap.detail
    assert bc.for_champion(1) == [gap]


def test_casual_side_wording():
    bc = make({10: (3000, 1350)}, {10: (8000, 4160)})  # 前 5% −5，娱乐局 +2
    gap = bc.get(1, 10)
    assert gap is not None and not gap.favors_high
    assert gap.short == "娱乐局 +7.0" and "少赢 7.0%" in gap.text


def test_noise_small_samples_and_tiny_gaps_are_dropped():
    bc = make(
        {
            10: (250, 175),  # 差得多（+20）但前 5% 只有 250 局
            11: (1500, 795),  # +3 vs +0：差 3，但随机波动下 z 不到 3
        },
        {10: (8000, 4000), 11: (8000, 4000)},
    )
    raw = bc.compute(1, 11)
    assert raw is not None and abs(raw.gap_pp - 3.0) < 1e-6 and abs(raw.z) < 3
    assert bc.compute(1, 10).z > 3  # 局数不够，z 再高也不标
    assert bc.for_champion(1) == []

    # 样本极大、z 很高，但只差 1.5 个百分点：没有实际意义，不标
    big = BandComparison(
        (champs(c1=(1_000_000, 500_000)), {1: {12: Record(100_000, 50_750)}}),
        (champs(c1=(1_000_000, 500_000)), {1: {12: Record(100_000, 49_250)}}),
    )
    assert big.compute(1, 12).z > 3 and abs(big.compute(1, 12).gap_pp - 1.5) < 1e-6
    assert big.get(1, 12) is None


def test_excluded_and_missing():
    bc = make({10: (3000, 1650)}, {10: (8000, 3840)}, excluded=[10])
    assert bc.get(1, 10) is None
    assert bc.get(1, 99) is None and bc.get(7, 10) is None


def test_load_from_directory(mini_dir, tmp_path):
    from tests.conftest import write_dataset

    bc = BandComparison.load(mini_dir)
    gaps = {(g.champion_id, g.augment_id) for cid in (1, 2) for g in bc.for_champion(cid)}
    assert gaps == {(2, 102)}
    assert not bc.get(2, 102).favors_high
    assert BandComparison.load(write_dataset(tmp_path / "noband", with_band=False)) is None
