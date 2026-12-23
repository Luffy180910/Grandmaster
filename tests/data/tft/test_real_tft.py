"""用真实的官网文件检查（可选）。

先 ``hexaram tft --dir <目录> update``，再 ``HEXARAM_REAL_TFT=<目录> pytest tests/data/tft/test_real_tft.py``。
新赛季第一次跑不过时，先看是官网格式变了，还是赛季机制变了（例如多了 6 费弈子）。
"""

import os
from collections import Counter

import pytest

from hexaram.data.tft import AUGMENT_TIERS, ITEM_KINDS, TftSource, match_key

pytestmark = pytest.mark.skipif(not os.environ.get("HEXARAM_REAL_TFT"), reason="没有设置 HEXARAM_REAL_TFT")


@pytest.fixture(scope="module")
def catalog():
    c = TftSource(os.environ["HEXARAM_REAL_TFT"]).load()
    assert c is not None
    return c


def test_sizes(catalog):
    assert 50 <= len(catalog.units) <= 130
    assert 25 <= len(catalog.traits) <= 80
    assert len(catalog.items) >= 100 and len(catalog.augments) >= 150
    costs = Counter(u.cost for u in catalog.units.values())
    assert min(costs) == 1 and all(costs[c] >= 8 for c in range(1, 6)), costs


def test_everything_is_linked(catalog):
    assert not [w for w in catalog.warnings if "不在" in w or "跳过" in w]
    assert all(u.name and u.traits and u.skill_text and len(u.stats.health) == 3 for u in catalog.units.values())
    assert all(t.name and t.levels for t in catalog.traits.values())


def test_known_kinds(catalog):
    assert {i.kind for i in catalog.items.values()} <= set(ITEM_KINDS)
    assert {a.tier for a in catalog.augments.values()} <= set(AUGMENT_TIERS)
    crafted = [i for i in catalog.items.values() if i.recipe]
    assert len(crafted) >= 36 and all(len(i.recipe) == 2 for i in crafted)
    emblems = [i for i in catalog.items.values() if i.kind_label == "纹章"]
    assert len(emblems) >= 15 and all(catalog.trait(i.trait) for i in emblems)
    assert not [i.name for i in catalog.items.values() if "纹章" in i.name and i not in emblems]


def test_text_is_clean(catalog):
    texts = [u.skill_text for u in catalog.units.values()] + [a.text for a in catalog.augments.values()]
    texts += [i.text for i in catalog.items.values()] + [lv.text for t in catalog.traits.values() for lv in t.levels]
    dirty = [t for t in texts if "%i:" in t or "<" in t]
    assert not dirty, dirty[:5]


def test_id_matching_has_no_collisions(catalog):
    for table in (catalog.units, catalog.traits, catalog.items, catalog.augments):
        keys = Counter(match_key(i, catalog.set_no) for i in table)
        assert not [k for k, n in keys.items() if n > 1]


def test_lineups(catalog):
    assert len(catalog.lineups) >= 5
    for l in catalog.lineups:
        assert l.author and l.name and 6 <= len(l.final) <= 13, l.name
        assert all(1 <= s.row <= 4 and 1 <= s.col <= 7 for s in l.final), l.name
        assert len({(s.row, s.col) for s in l.final}) == len(l.final), l.name
        assert any(s.items for s in l.final), l.name


# ---------------------------------------------------------------------- 统计数据
@pytest.fixture(scope="module")
def stats(catalog):
    from pathlib import Path

    from hexaram.data.tft.stats_source import StatsSource, choose

    found = choose(StatsSource(Path(os.environ["HEXARAM_REAL_TFT"]) / "stats").load_all(catalog), catalog)
    assert found is not None
    return found


def test_stats_cover_the_set(catalog, stats):
    assert stats.set_no == catalog.set_no and stats.boards == stats.games * 8
    assert len(stats.units) >= 0.95 * len(catalog.units)  # 编号对得上
    assert 20 <= len(stats.comps) <= 200
    assert all(r.place.n and 1 <= r.place.avg <= 8 for r in stats.units.values())


def test_stats_average_is_sane(stats):
    """每局八个名次，所以全部阵容按局数加权的平均名次一定在 4.5 附近；不是的话说明口径变了。"""
    n = sum(c.place.n for c in stats.comps)
    assert n >= 0.6 * stats.boards
    assert sum(c.place.n * c.place.avg for c in stats.comps) / n == pytest.approx(4.5, abs=0.15)


def test_ratings_on_real_stats(catalog, stats):
    from hexaram.engine.tft import lineup_results, rate_comps, rate_items

    ratings = rate_comps(stats, catalog)
    assert {"S", "D"} <= {r.tier for r in ratings}
    assert len(lineup_results(ratings, catalog, stats)) >= 0.5 * len(catalog.lineups)
    assert sum(bool(rate_items(r, catalog)) for r in stats.units.values()) >= 0.8 * len(stats.units)
