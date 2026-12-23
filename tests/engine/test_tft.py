"""云顶排行：小样本收缩、只比常做的装备、和官方推荐阵容对应。"""

from dataclasses import replace

import pytest

from hexaram.data.tft.stats import Place, parse_tftstats
from hexaram.data.tft.tencent import parse_catalog
from hexaram.engine.tft import AVG_PLACE, lineup_results, rate_builds, rate_comps, rate_items, shrink, tier_of
from tests.data.tft import raw, stats_raw


@pytest.fixture(scope="module")
def catalog():
    return parse_catalog(raw.files(), raw.lineups())


@pytest.fixture(scope="module")
def stats(catalog):
    return parse_tftstats(stats_raw.meta(), stats_raw.stats(), stats_raw.units(), catalog)


def test_shrink_pulls_small_samples_to_average():
    lucky, solid = Place(10, 3.0, 0.9, 0.3), Place(10000, 4.2, 0.55, 0.14)
    assert shrink(lucky, AVG_PLACE, 50) > shrink(solid, AVG_PLACE, 50)
    assert shrink(solid, AVG_PLACE, 50) == pytest.approx(4.2, abs=0.01)


def test_tiers():
    assert [tier_of(x) for x in (4.1, 4.4, 4.5, 4.7, 5.2)] == list("SABCD")


def test_rate_comps(stats, catalog):
    rows = rate_comps(stats, catalog)
    assert [(r.tier, r.name) for r in rows] == [("S", "K/DA 阿狸"), ("D", "K/DA 萨勒芬妮")]  # 60 局那套不排
    assert rows[0].margin == pytest.approx(0.047, abs=0.001)
    assert rows[0].lineup.name == "测试阵容" and rows[1].lineup is None


def test_lineup_results(stats, catalog):
    results = lineup_results(rate_comps(stats, catalog), catalog, stats)
    assert results["1"].name == "K/DA 阿狸"


def test_items_only_common_and_same_kind(stats, catalog):
    record = stats.units["DA_Ahri19"]
    rows = rate_items(record, catalog)
    # 40 局、平均第 1.5 名的那件太少见，不排；神器和散件不和成装放一起
    assert [r.items for r in rows] == [("DA_Craft1",), ("DA_InfinityEdge",)]
    assert rows[0].gain == pytest.approx(0.2, abs=0.02) and rows[1].gain == pytest.approx(-0.2, abs=0.02)
    assert [r.items for r in rate_items(record, catalog, kinds=(6,))] == [("DA_Item3",)]
    assert rate_builds(record, catalog)[0].share == 1.0


def test_no_items(stats, catalog):
    empty = replace(stats.units["DA_Ahri19"], items={}, builds={})
    assert rate_items(empty, catalog) == [] and rate_builds(empty, catalog) == []
