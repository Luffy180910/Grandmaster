"""云顶统计数据：两个来源的格式、缓存、选用哪一份。"""

import json
from dataclasses import replace

import pytest

from hexaram.data.tft.stats import RIOT, TFTSTATS, Place, StatsFormatError, parse_riot, parse_tftstats, tftstats_combo
from hexaram.data.tft.stats_source import MIN_OWN_GAMES, OWN_MIRRORS, TFTSTATS_BASE, StatsSource, StatsUnavailable, choose
from hexaram.data.tft.tencent import parse_catalog
from tests.data.tft import raw, stats_raw
from tests.helpers import FakeHttp


@pytest.fixture(scope="module")
def catalog():
    return parse_catalog(raw.files(), raw.lineups())


@pytest.fixture
def site(catalog):
    return parse_tftstats(stats_raw.meta(), stats_raw.stats(), stats_raw.units(), catalog)


def own(games=5000, patch="19.2"):
    return {"schema": 1, "source": "riot", "set": 19, "patch": patch, "updated": "2026-12-23 08:00 UTC", "games": games,
            "boards": games * 8, "regions": {"KR": games},
            "units": {"DA_Ahri19": {"r": [100, 400, 60, 10], "stars": {"2": [100, 400, 60, 10]},
                                    "items": {"DA_InfinityEdge": [50, 200, 30, 5]},
                                    "builds": {"DA_Craft1+DA_Craft1+DA_InfinityEdge": [20, 80, 12, 2]}}},
            "traits": {"DA_KDA19:3": [40, 180, 20, 4]},
            "comps": [{"key": "DA_Ahri19|DA_KDA19", "carries": ["DA_Ahri19"], "trait": "DA_KDA19", "r": [100, 400, 60, 10],
                       "level": 8.4, "reroll": False, "units": {"DA_Ahri19": [100, 400, 190]}, "items": {"DA_Ahri19": ["DA_InfinityEdge"]}}]}


def test_tftstats_ids_are_unified(site):
    assert set(site.units) == {"DA_Ahri19", "DA_SeraphineIndie19"}  # 编号换成国服资料里的，召唤物去掉
    assert site.units["DA_Ahri19"].stars[2].avg == 4.2
    assert ("DA_Craft1", "DA_Craft1", "DA_InfinityEdge") in site.units["DA_Ahri19"].builds
    assert [(t.trait, t.count) for t in site.traits] == [("DA_Arcanist19", 10)]  # 第 2 档 = 10 人
    first = site.comps[0]
    assert first.carries == ("DA_Ahri19",) and [u.unit for u in first.core] == ["DA_Ahri19", "DA_SeraphineIndie19"]
    assert (site.source, site.patch, site.set_no) == (TFTSTATS, "19.2", 19)


def test_tftstats_new_patch_with_few_games_uses_previous():
    assert tftstats_combo(stats_raw.meta()) == ("19.2_master_all", "19.2")
    assert tftstats_combo(stats_raw.meta(boards=2000)) == ("19.1_master_all", "19.1")
    with pytest.raises(StatsFormatError):
        tftstats_combo({"patches": ["19.2"], "combos": []})


def test_own_format(catalog):
    s = parse_riot(own(), catalog)
    assert s.units["DA_Ahri19"].place == Place(100, 4.0, 0.6, 0.1)
    assert s.comps[0].units[0].star == 1.9 and s.comps[0].share == 100 / 40000
    assert (s.traits[0].trait, s.traits[0].count) == ("DA_KDA19", 3)
    with pytest.raises(StatsFormatError, match="格式版本"):
        parse_riot({**own(), "schema": 2}, catalog)
    with pytest.raises(StatsFormatError):
        parse_riot({**own(), "units": [1]}, catalog)


def test_sync_both_then_offline(tmp_path, catalog):
    urls = {**stats_raw.serve(), OWN_MIRRORS[1]: json.dumps(own()).encode()}  # 第一个镜像连不上，换下一个
    got, errors = StatsSource(tmp_path, FakeHttp(urls)).sync(catalog)
    assert set(got) == {RIOT, TFTSTATS} and not errors
    offline, errors = StatsSource(tmp_path, FakeHttp({})).sync(catalog)
    assert offline == got and set(errors) == {RIOT, TFTSTATS}


def test_tftstats_not_downloaded_again_when_unchanged(tmp_path, catalog):
    http = FakeHttp(stats_raw.serve())
    source = StatsSource(tmp_path, http)
    source.sync_tftstats(catalog)
    http.calls.clear()
    source.sync_tftstats(catalog)
    assert http.calls == [TFTSTATS_BASE + "meta.json"]
    http.files = stats_raw.serve(stats_raw.meta(updated="2026-12-23 02:00 UTC"))
    source.sync_tftstats(catalog)
    assert len(http.calls) == 4


def test_broken_download_keeps_cache(tmp_path, catalog):
    StatsSource(tmp_path, FakeHttp(stats_raw.serve())).sync_tftstats(catalog)
    bad = stats_raw.serve(stats_raw.meta(updated="2026-12-23"), s={"boards": 1})
    with pytest.raises(StatsFormatError):
        StatsSource(tmp_path, FakeHttp(bad)).sync_tftstats(catalog)
    assert StatsSource(tmp_path, FakeHttp({})).load(TFTSTATS, catalog).updated == "2026-12-22 14:05 UTC"


def test_own_missing_everywhere(tmp_path, catalog):
    with pytest.raises(StatsUnavailable):
        StatsSource(tmp_path, FakeHttp({})).sync_riot(catalog)


def test_choose(catalog, site):
    def pick(games=5000, patch="19.2", prefer="auto"):
        return choose({RIOT: parse_riot(own(games, patch), catalog), TFTSTATS: site}, catalog, prefer).source

    assert pick() == RIOT
    assert pick(games=MIN_OWN_GAMES - 1) == TFTSTATS  # 自己采的还太少
    assert pick(patch="19.1") == TFTSTATS  # 自己采的是旧版本
    assert pick(games=10, prefer=RIOT) == RIOT and pick(prefer=TFTSTATS) == TFTSTATS
    assert choose({TFTSTATS: site}, catalog, RIOT).source == TFTSTATS  # 指定的没有，就用有的
    assert choose({TFTSTATS: replace(site, patch="18.7")}, catalog) is None  # 上个赛季的不能用
