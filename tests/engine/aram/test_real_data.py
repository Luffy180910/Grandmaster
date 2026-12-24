"""用真实的 aramhex-data 做的检查。设置 GRANDMASTER_REAL_DATA=<仓库根目录或数据目录> 时运行。"""

import json
import os
from collections import Counter
from pathlib import Path

import pytest

REAL = os.environ.get("GRANDMASTER_REAL_DATA")
pytestmark = pytest.mark.skipif(not REAL, reason="未设置 GRANDMASTER_REAL_DATA")


@pytest.fixture(scope="module")
def real():
    from grandmaster.data.aram import Dataset
    from grandmaster.engine.aram import AugmentModel

    root = Path(REAL)
    if (root / "latest.json").exists():
        root = root / json.loads((root / "latest.json").read_text(encoding="utf-8-sig"))["path"]
    ds = Dataset.load(root)
    return ds, AugmentModel(ds)


def test_augment_names_normalize_uniquely(real):
    from grandmaster.vision.matcher import AugmentMatcher, normalize

    ds, _ = real
    # 归一化后同名的只允许是「只差感叹号」的情况（例如 罪恶快感 / 罪恶快感！）
    norms = Counter(normalize(a.name) for a in ds.augments.values())
    for n, count in norms.items():
        if count > 1:
            bangs = [a.name.count("！") + a.name.count("!") for a in ds.augments.values() if normalize(a.name) == n]
            assert len(set(bangs)) == count, n
    m = AugmentMatcher(ds.augment_names())
    for a in ds.augments.values():
        assert m.match_text(a.name) == (a.id, 100.0)
        spaced = " ".join(a.name)  # Windows OCR 中文字符之间带空格
        assert m.match_text(spaced)[0] == a.id


def test_tier_distribution_is_reasonable(real):
    ds, model = real
    tiers = Counter(s.tier for cid in ds.champions for s in model.ranking(cid))
    total = sum(tiers.values())
    assert 0.02 < tiers["S"] / total < 0.12
    assert 0.10 < tiers["D"] / total < 0.45


def test_every_champion_has_a_pool(real):
    ds, model = real
    for cid in ds.champions:
        sizes = {r: len(model.ranking(cid, r)) for r in ("silver", "gold", "prismatic")}
        assert all(n >= 10 for n in sizes.values()), (ds.champion_name(cid), sizes)


def test_reroll_advice_on_real_data(real):
    from grandmaster.engine.aram import advise_selection

    ds, model = real
    cid = max(ds.champions.values(), key=lambda c: c.games).id
    ranking = model.ranking(cid, "gold")
    adv = advise_selection(model, cid, [ranking[-1].augment.id, ranking[0].augment.id, ranking[len(ranking) // 2].augment.id])
    assert adv.best_index == 1
    assert adv.cards[0].action == "keep" or adv.cards[0].gain_pp >= 0


def test_band_gaps_are_rare_and_balanced(real):
    """分段对比只标出少数明显的组合，前 5% 相对娱乐局没有整体的放大或压缩。"""
    from grandmaster.engine.aram import BandComparison

    ds, _ = real
    bc = BandComparison.load(ds.directory, excluded=ds.meta.excluded_augments)
    assert bc is not None
    total = flagged = 0
    for cid in ds.champions:
        common = set(bc._high_aug.get(cid, {})) & set(bc._casual_aug.get(cid, {}))
        total += len(common)
        flagged += len(bc.for_champion(cid))
    assert 0.01 < flagged / total < 0.10
    for cid in list(ds.champions)[:20]:
        for g in bc.for_champion(cid):
            assert g.high_games >= 300 and g.casual_games >= 300 and abs(g.z) >= 3 and abs(g.gap_pp) >= 2


def test_full_builds_on_real_data(real):
    """每个有三件套的英雄都能凑出完整出装；伤害类型估算对典型英雄说得通。"""
    from grandmaster.engine.aram.items import build_advice, magic_ratio

    ds, model = real
    short = []
    for cid in ds.champions:
        b = build_advice(ds, cid, model=model)
        if not b.routes:
            continue
        if len(b.full_build) < 5:
            short.append(ds.champion_name(cid))
        assert all(o.share >= 0.03 for o in b.next_items)
        assert len({i.item_id for i in b.full_build}) == len(b.full_build)
    assert len(short) <= 5, short
    assert magic_ratio(ds, ds.champion_by_name("拉克丝").id) > 0.9
    assert magic_ratio(ds, ds.champion_by_name("金克丝").id) < 0.1


def test_first_buys_on_real_data(real):
    """开局 1400 金币，每个英雄的第一件装备都要说得出先买什么，而且买得起。"""
    from grandmaster.engine.aram.items import first_buys

    ds, _ = real
    for cid, routes in ds.core_builds.items():
        buys = first_buys(ds, routes[0].items[0], 1400)
        assert buys and sum(ds.items[i].total_cost for i in buys) <= 1400, ds.champion_name(cid)
    for item in ds.items:  # 合成关系没有绕圈的
        assert sum(ds.items[i].total_cost for i in first_buys(ds, item, 700)) <= 700
