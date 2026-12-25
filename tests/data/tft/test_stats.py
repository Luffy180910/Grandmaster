"""云顶统计数据：格式、缓存、断网和换赛季。"""

from dataclasses import replace

import pytest

from grandmaster.data.tft.stats import StatsFormatError, parse_tftstats, tftstats_combo
from grandmaster.data.tft.stats_source import BASE_URL, StatsSource, StatsUnavailable
from grandmaster.data.tft.tencent import parse_catalog
from tests.data.tft import raw, stats_raw
from tests.helpers import FakeHttp


@pytest.fixture(scope="module")
def catalog():
    return parse_catalog(raw.files())


def test_ids_are_unified(catalog):
    site = parse_tftstats(stats_raw.meta(), stats_raw.stats(), stats_raw.units(), catalog)
    assert set(site.units) == {"DA_Ahri19", "DA_SeraphineIndie19"}  # 编号换成国服资料里的，召唤物去掉
    assert site.units["DA_Ahri19"].stars[2].avg == 4.2
    assert ("DA_Craft1", "DA_Craft1", "DA_InfinityEdge") in site.units["DA_Ahri19"].builds
    assert [(t.trait, t.count) for t in site.traits] == [("DA_Arcanist19", 10)]  # 第 2 档 = 10 人
    assert set(site.items) == {"DA_InfinityEdge", "DA_Craft1"}  # 占位条目去掉
    assert site.items["DA_Craft1"].holders == ("DA_Ahri19",) and site.items["DA_Craft1"].share == 0.1
    first = site.comps[0]
    assert first.carries == ("DA_Ahri19",) and [u.unit for u in first.core] == ["DA_Ahri19", "DA_SeraphineIndie19"]
    assert (site.patch, site.set_no) == ("19.2", 19) and "tftstats" in site.describe()


def test_new_patch_with_few_games_uses_previous():
    assert tftstats_combo(stats_raw.meta()) == ("19.2_master_all", "19.2")
    assert tftstats_combo(stats_raw.meta(boards=2000)) == ("19.1_master_all", "19.1")
    assert tftstats_combo(stats_raw.meta(), "chal") == ("19.1_chal_all", "19.1")  # 王者人少，单独看够不够
    with pytest.raises(StatsFormatError):
        tftstats_combo({"patches": ["19.2"], "combos": []})


def test_ranks(tmp_path, catalog):
    got = StatsSource(tmp_path, FakeHttp(stats_raw.serve())).sync(catalog)
    assert [(r, s.rank_label, s.patch, s.games) for r, s in got.items()] == [
        ("master", "大师以上", "19.2", 28153), ("gm", "宗师以上", "19.2", 14725), ("chal", "王者", "19.1", 20000)]


def test_rank_without_games_is_left_out(tmp_path, catalog):
    """新赛季刚开始，王者还没有足够的对局：只少这一档，换下来的旧文件也要删掉。"""
    source = StatsSource(tmp_path, FakeHttp(stats_raw.serve()))
    source.sync(catalog)
    meta = stats_raw.meta(updated="2026-12-30 00:00 UTC")
    meta["combos"] = [c for c in meta["combos"] if "_chal_" not in c["id"]]
    source.session = FakeHttp(stats_raw.serve(meta))
    assert list(source.sync(catalog)) == ["master", "gm"] == list(source.load(catalog))
    assert not (tmp_path / "stats_chal.json").exists()


def test_sync_then_offline(tmp_path, catalog):
    got = StatsSource(tmp_path, FakeHttp(stats_raw.serve())).sync(catalog)
    offline = StatsSource(tmp_path, FakeHttp({}))
    with pytest.raises(StatsUnavailable):
        offline.sync(catalog)
    assert offline.load(catalog) == got


def test_not_downloaded_again_when_unchanged(tmp_path, catalog):
    http = FakeHttp(stats_raw.serve())
    source = StatsSource(tmp_path, http)
    source.sync(catalog)
    http.calls.clear()
    source.sync(catalog)
    assert http.calls == [BASE_URL + "meta.json"]
    http.files = stats_raw.serve(stats_raw.meta(updated="2026-12-23 02:00 UTC"))
    source.sync(catalog)
    assert len(http.calls) == 1 + 7  # 看一次 meta 没变；第二次变了，meta 加三个段位各两个文件


def test_broken_download_keeps_cache(tmp_path, catalog):
    StatsSource(tmp_path, FakeHttp(stats_raw.serve())).sync(catalog)
    bad = stats_raw.serve(stats_raw.meta(updated="2026-12-23"), s={"boards": 1})
    with pytest.raises(StatsFormatError):
        StatsSource(tmp_path, FakeHttp(bad)).sync(catalog)
    assert StatsSource(tmp_path, FakeHttp({})).load(catalog)["master"].updated == "2026-12-22 14:05 UTC"


def test_other_set_is_not_used(tmp_path, catalog):
    """国服资料换了新赛季、统计还是上个赛季的，两边对不上，宁可不显示。"""
    source = StatsSource(tmp_path, FakeHttp(stats_raw.serve()))
    source.sync(catalog)
    newer = replace(catalog, season="2027.S20", _index={})
    assert source.load(newer) == {}
    with pytest.raises(StatsUnavailable, match="S20"):
        source.sync(newer)
