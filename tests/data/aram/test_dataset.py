import pytest

from grandmaster.data.aram import DESTINY_AUGMENT_ID, Dataset, DatasetError


def test_load_basic(mini_ds):
    ds = mini_ds
    assert ds.meta.patch == "16.99"
    assert ds.meta.valid_matches == 123456
    assert ds.meta.excluded_augments == {999: "任务完成后替换成其他强化，结算持有有偏差"}
    assert len(ds.champions) == 3
    assert ds.champion_by_name("强英雄").id == 1
    assert ds.augment_by_name("升级：中娅").rarity == "prismatic"
    assert ds.champion_augments[1][101].games == 20000
    assert ds.item_name(3157) == "中娅沙漏"
    assert ds.item_name(42) == "#42"
    assert ds.core_builds[1][0].items == (3157, 3089, 3031)
    assert ds.destiny[1].items[0].name == "无尽之刃"
    assert DESTINY_AUGMENT_ID == 3081
    assert "16.99" in ds.describe()


def test_band_uses_band_stats_but_overall_pool(mini_dir):
    ds = Dataset.load(mini_dir, band="high")
    assert ds.band == "high"
    assert ds.champions[1].games == 10000  # 分段数据
    assert ds.champions[1].name == "强英雄"
    assert ds.champion_augments[1][105].games == 10
    # 判断卡池仍用全体数据
    assert ds.overall_champion_augments[1][105].games == 8000
    assert 3 in ds.overall_champions


def test_missing_band_falls_back(mini_dir):
    ds = Dataset.load(mini_dir, band="mid")  # 测试数据只有 high 和 casual
    assert ds.band == "all"
    assert ds.champions[1].games == 100000


def test_invalid_dir(tmp_path):
    with pytest.raises(DatasetError):
        Dataset.load(tmp_path)


def test_augment_texts_need_the_same_patch(mini_dir):
    texts = {"patch": "16.99", "texts": {"101": "获得20%攻击力。"}}
    ds = Dataset.load(mini_dir, texts=texts)
    assert ds.augments[101].text == "获得20%攻击力。" and ds.augments[102].text == ""
    assert Dataset.load(mini_dir, texts={**texts, "patch": "16.98"}).augments[101].text == ""  # 数字可能已经改了


def test_champion_from_live_title(mini_dir):
    from grandmaster.data.aram import Dataset

    ds = Dataset.load(mini_dir)
    champ = ds.champions[1]
    assert ds.champion_by_live_name(champ.title).id == 1
    assert ds.champion_by_live_name(champ.name).id == 1
    assert ds.champion_by_live_name("不存在") is None and ds.champion_by_live_name("") is None
