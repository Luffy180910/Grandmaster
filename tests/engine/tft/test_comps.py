"""云顶排行：小样本收缩、只比常做的装备、装备强度不受带的人影响。"""

from dataclasses import replace

import pytest

from grandmaster.data.tft.stats import ItemRecord, Place, UnitRecord, parse_tftstats
from grandmaster.data.tft.tencent import parse_catalog
from grandmaster.engine.tft.comps import (
    AVG_PLACE,
    average_place,
    item_group,
    rank_items,
    rate_builds,
    rate_comps,
    rate_items,
    shrink,
    tier_of,
)
from tests.data.tft import raw, stats_raw


@pytest.fixture(scope="module")
def catalog():
    return parse_catalog(raw.files())


@pytest.fixture(scope="module")
def stats(catalog):
    return parse_tftstats(stats_raw.meta(), stats_raw.stats(), stats_raw.units(), catalog)


def test_shrink_pulls_small_samples_to_average():
    lucky, solid = Place(10, 3.0, 0.9, 0.3), Place(10000, 4.2, 0.55, 0.14)
    assert shrink(lucky, AVG_PLACE, 50) > shrink(solid, AVG_PLACE, 50)
    assert shrink(solid, AVG_PLACE, 50) == pytest.approx(4.2, abs=0.01)


def test_tiers():
    assert [tier_of(x) for x in (4.1, 4.4, 4.5, 4.7, 5.2)] == list("SABCD")
    assert [tier_of(x, base=4.05) for x in (3.8, 4.05, 4.2, 4.5)] == list("SBCD")  # 王者里第 4.2 名已经低于平均


def test_rate_comps(stats, catalog):
    rows = rate_comps(stats, catalog)
    assert [(r.tier, r.name) for r in rows] == [("S", "K/DA 阿狸"), ("D", "K/DA 萨勒芬妮")]  # 60 局那套不排
    assert rows[0].margin == pytest.approx(0.047, abs=0.001)


def test_higher_rank_is_graded_against_its_own_average(stats, catalog):
    """王者的名次整体更好，但档位和大师以上一样，不能全变成 S。"""
    higher = parse_tftstats(stats_raw.meta(), stats_raw.higher(20000, 0.45), stats_raw.units(), catalog, "chal")
    assert average_place(higher) == pytest.approx(average_place(stats) - 0.45, abs=0.001)
    assert [r.tier for r in rate_comps(higher, catalog)] == [r.tier for r in rate_comps(stats, catalog)] == ["S", "D"]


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


def test_item_strength_ignores_who_wears_it(stats, catalog):
    """甲装备总是弱的弈子带、乙装备总是强的弈子带，但在同一个弈子身上甲更好：甲应该排前面。"""
    def unit(uid, base, n_a, n_b):
        return UnitRecord(uid, Place(n_a + n_b, base, 0.5, 0.1), {}, {
            "DA_Craft1": Place(n_a, base - 0.2, 0.5, 0.1), "DA_Craft2": Place(n_b, base + 0.2, 0.5, 0.1)}, {})

    place = {"DA_Craft1": Place(10000, 4.7, 0.5, 0.1), "DA_Craft2": Place(10000, 4.1, 0.5, 0.1)}
    mixed = replace(stats, units={"DA_Ahri19": unit("DA_Ahri19", 5.0, 9000, 1000), "DA_Leona19": unit("DA_Leona19", 4.0, 1000, 9000)},
                    items={i: ItemRecord(i, p, 0.1, ()) for i, p in place.items()})
    rows = rank_items(mixed, catalog)["crafted"]
    assert [r.item for r in rows] == ["DA_Craft1", "DA_Craft2"]
    assert rows[0].gain == pytest.approx(0.4, abs=0.02) and (rows[0].tier, rows[1].tier) == ("S", "D")


def test_few_games_do_not_top_the_item_list(stats, catalog):
    items = {"DA_Craft1": Place(9000, 4.4, 0.5, 0.1), "DA_Craft2": Place(9000, 4.6, 0.5, 0.1), "DA_Craft3": Place(12, 1.5, 1, 0.5)}
    lucky = replace(stats, units={"DA_Ahri19": UnitRecord("DA_Ahri19", Place(18012, 4.5, 0.5, 0.1), {}, items, {})},
                    items={i: ItemRecord(i, p, 0.1, ()) for i, p in items.items()})
    assert [r.item for r in rank_items(lucky, catalog)["crafted"]] == ["DA_Craft1", "DA_Craft2"]


def test_crowns_are_not_compared_with_normal_items(catalog):
    from grandmaster.data.tft import Item

    parts = {i: Item(i, i, 1, "") for i in ("DA_Component_Spatula", "DA_Component_FryingPan", "DA_Component_BFSword")}
    c = replace(catalog, items={**catalog.items, **parts})
    crown = Item("DA_TacticiansCrown", "金铲铲冠冕", 2, "", ("DA_Component_Spatula", "DA_Component_FryingPan"))
    assert item_group(crown, c) == "emblem"
    assert item_group(replace(crown, recipe=("DA_Component_Spatula", "DA_Component_BFSword")), c) == "crafted"
    assert item_group(parts["DA_Component_Spatula"], c) == ""
