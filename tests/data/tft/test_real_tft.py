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
