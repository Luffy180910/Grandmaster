"""ARAMKit 扩展维度单元测试：分轮次海克斯评分、双卡超额协同、分槽位去噪、实测出门装、马尔可夫转移。"""

from __future__ import annotations

import json
import zipfile
from pathlib import Path

from grandmaster.data.aram import (
    ArchetypeBuild,
    ArchetypeRoute,
    Augment,
    AugmentSynergy,
    Champion,
    CoreBuild,
    Dataset,
    DatasetMeta,
    Item,
    Record,
    StarterBuild,
    load_aramkit,
)
from grandmaster.engine.aram.augments import AugmentModel
from grandmaster.engine.aram.items import build_advice
from grandmaster.engine.aram.reroll import advise_selection
from grandmaster.engine.aram.rounds import appears, rarity_share


def _synthetic_dataset() -> Dataset:
    meta = DatasetMeta(patch="16.24", mode="aramkit", label="16.24 ARAMKit", snapshot_at="2026-12-25", valid_matches=100000)
    champs = {1: Champion(1, "亚索", "疾风剑豪", 100000, 52000)}
    augs = {
        10: Augment(10, "装甲冲击", "gold"),
        11: Augment(11, "普通卡", "gold"),
        20: Augment(20, "无限循环往复", "prismatic"),
        21: Augment(21, "大法师", "prismatic"),
        22: Augment(22, "普通棱彩", "prismatic"),
    }
    champ_augs = {
        1: {
            10: Record(20000, 12000),
            11: Record(20000, 10000),
            20: Record(15000, 7800),
            21: Record(15000, 7800),
            22: Record(15000, 7500),
        }
    }
    # 第 1 轮装甲冲击极强（68% vs 基准 50%），第 4 轮回落到 52%
    stage_augs = {
        1: {
            1: {10: Record(10000, 6800), 11: Record(10000, 5000)},
            4: {10: Record(10000, 5200), 11: Record(10000, 5000)},
        }
    }
    synergies = {1: (AugmentSynergy((20, 21), games=9000, wins=7200, pick=0.01),)}
    items = {
        100: Item(100, "电刀", category="complete_equipment", total_cost=2600),
        101: Item(101, "无尽", category="complete_equipment", total_cost=3400),
        102: Item(102, "死舞", category="complete_equipment", total_cost=3300),
        200: Item(200, "好后期装", category="complete_equipment", total_cost=3000),
        201: Item(201, "差后期装", category="complete_equipment", total_cost=3000),
        202: Item(202, "小样本噪声装", category="complete_equipment", total_cost=2600),
        300: Item(300, "守护者之刃", category="shop", total_cost=950),
        301: Item(301, "长剑", category="shop", total_cost=350),
        302: Item(302, "锯齿短匕", category="shop", total_cost=1000),
    }
    # 槽位 4~6：202 仅有 80 局高胜率噪声，应被过滤；200 应排在 201 之前
    slot_stats = {
        1: {
            4: {200: Record(5000, 3000), 201: Record(5000, 2400), 202: Record(80, 70)},
        }
    }
    starters = (
        StarterBuild((300, 301), games=5000, wins=3100, pick=0.45),
        StarterBuild((302,), games=5000, wins=2500, pick=0.40),
        StarterBuild((301,), games=50, wins=45, pick=0.002),  # 噪声，应被过滤
    )
    route = ArchetypeRoute("暴击", (100, 101, 102), games=12000, wins=7200, pick=0.35, starters=starters)
    return Dataset(
        meta=meta,
        champions=champs,
        augments=augs,
        champion_augments=champ_augs,
        core_builds={1: [CoreBuild((100, 101, 102), 12000, 7200, 0.35, ordered=True, archetype="暴击")]},
        items=items,
        stage_augments=stage_augs,
        augment_stages={20: (1, 2)},
        augment_synergies=synergies,
        slot_item_stats=slot_stats,
        archetype_builds={1: (ArchetypeBuild("暴击", 20000, 12000, 0.6, (route,)),)},
    )


def test_stage_aware_scoring_separates_early_and_late_power():
    ds = _synthetic_dataset()
    model = AugmentModel(ds)
    s1 = model.score(1, 10, round_no=1)
    s4 = model.score(1, 10, round_no=4)
    assert s1 is not None and s4 is not None
    assert s1.delta_pp > s4.delta_pp + 5.0
    assert "第 1 轮" in s1.reasons[0]


def test_synergy_bonus_boosts_paired_augment_and_advise_selection():
    ds = _synthetic_dataset()
    model = AugmentModel(ds)
    alone = model.score(1, 20)
    paired = model.score(1, 20, owned_ids=[21])
    assert alone is not None and paired is not None
    assert paired.win_rate > alone.win_rate + 0.08
    assert any("正协同" in r for r in paired.reasons)
    assert any("联动「大法师」" in lnk for lnk in paired.links)

    adv = advise_selection(model, 1, [20, 22], owned_ids=[21])
    assert adv is not None and adv.best_index == 0
    assert "联动「大法师」" in adv.summary
    assert adv.cards[0].label == "直接拿"


def test_synergy_ignores_negative_pairs():
    ds = _synthetic_dataset()
    ds.augment_synergies = {1: (AugmentSynergy((20, 21), games=9000, wins=2000, pick=0.01),)}
    model = AugmentModel(ds)
    alone = model.score(1, 20)
    paired = model.score(1, 20, owned_ids=[21])
    assert alone is not None and paired is not None
    assert paired.win_rate == alone.win_rate


def test_slot_next_items_and_starters_filter_small_sample_noise():
    ds = _synthetic_dataset()
    adv = build_advice(ds, 1)
    assert adv.routes[0].archetype == "暴击"
    ids = [o.item_id for o in adv.next_items]
    assert ids == [200, 201]  # 202 (n=80) 被过滤
    assert len(adv.starters) == 2  # 噪声出门装 (n=50) 被过滤
    assert [i.item_id for i in adv.starters[0].items] == [300, 301]


def test_full_sequence_rarity_probabilities_and_stage_agnostic():
    sgg = rarity_share(4, prev_rarities=("silver", "gold", "gold"))
    pgg = rarity_share(4, prev_rarities=("prismatic", "gold", "gold"))
    assert abs(sgg["prismatic"] - 0.3636) < 0.005
    assert abs(pgg["prismatic"] - 0.1709) < 0.005
    assert appears(20, 1, augment_stages={20: (1, 2)})
    assert not appears(20, 3, augment_stages={20: (1, 2)})
    # stageAgnostic（空列表）视为四轮均可出
    assert all(appears(12317, r, augment_stages={12317: ()}) for r in (1, 2, 3, 4))


def test_load_aramkit_zip_roundtrip(tmp_path: Path):
    stats_zip = tmp_path / "stats.zip"
    res_zip = tmp_path / "resources-zh-CN.zip"
    (tmp_path / "client-data-state.json").write_text(
        json.dumps({"gameVersion": "16.24", "dataDate": "2026-12-25", "allMatches": 10000}), encoding="utf-8"
    )
    with zipfile.ZipFile(res_zip, "w") as rz:
        rz.writestr("zh-CN/resources/champions.json", json.dumps({"157": {"name": "疾风剑豪", "title": "亚索"}}))
        rz.writestr("zh-CN/resources/augments.json", json.dumps({"3048": {"name": "弹跳蜜蜂", "rarity": "prismatic"}}))
        rz.writestr("zh-CN/resources/items.json", json.dumps({"3031": {"name": "无尽之刃", "priceTotal": 3400, "acquisition": "shop", "categories": ["Damage"]}}))
    with zipfile.ZipFile(stats_zip, "w") as sz:
        sz.writestr("stats/all/champion-rankings.json", json.dumps({"rows": [{"id": 157, "sampleCount": 10000, "winRate": 0.55}]}))
        sz.writestr("stats/all/augment-rarity.json", json.dumps({
            "transitions": {},
            "sequences": {"sampleCount": 100, "rows": [{"rarities": ["silver", "gold", "gold", "prismatic"], "sampleCount": 100}]},
        }))
        sz.writestr("stats/all/champion-details/157.json", json.dumps({
            "augments": {
                "all": [
                    {"id": 3048, "sampleCount": 2000, "winRate": 0.65, "availableStages": [1, 2]},
                    {"id": 12317, "sampleCount": 500, "winRate": 0.52, "stageAgnostic": True, "availableStages": []},
                ],
                "stages": {"1": [{"id": 3048, "sampleCount": 1200, "winRate": 0.68}]},
            },
            "augmentCombinations": [],
            "items": {"filtered": {"all": [{"id": 3031, "sampleCount": 5000, "winRate": 0.58}], "slots": {"1": [{"id": 3031, "sampleCount": 4000, "winRate": 0.58}]}}},
            "builds": {"filtered": {"archetypes": [{"key": "crit", "sampleCount": 8000, "winRate": 0.58, "pickRate": 0.8, "profiles": [{"routes": [{"purchaseOrder": [{"id": 3031}], "sampleCount": 5000, "winRate": 0.58, "pickRate": 0.5, "starters": [], "boots": [], "laterItems": []}]}]}]}},
        }))
    ds = Dataset.load(tmp_path)
    assert ds.champions[157].name == "亚索"
    assert ds.augments[3048].name == "弹跳蜜蜂"
    assert ds.items[3031].icon.endswith("/3031.png")
    assert ds.augment_stages[3048] == (1, 2)
    assert 12317 not in ds.augment_stages  # stageAgnostic 不会被空列表误过滤
    assert ds.rarity_sequences == {"sggp": 100}
    assert ds.core_builds[157][0].archetype == "暴击"
    assert load_aramkit(stats_zip, manifest={"seq": 29}).meta.seq == 29


def test_aramkit_fixes_first_buys_missing_part_synergy_cap_and_band_comparison(tmp_path: Path):
    from grandmaster.engine.aram.bands import BandComparison
    from grandmaster.engine.aram.items import first_buys

    # 1) first_buys 遇到缺失配件 ID 不会 KeyError
    ds = _synthetic_dataset()
    ds.items[999] = Item(999, "含未知配件装", category="complete_equipment", total_cost=3000, parts=(301, 888888))
    assert first_buys(ds, 999, 500) == [301]

    # 2) 多张已选卡正协同叠加受总上限约束
    ds.augment_synergies = {
        1: (
            AugmentSynergy((20, 21), games=9000, wins=8500, pick=0.01),
            AugmentSynergy((20, 22), games=9000, wins=8500, pick=0.01),
        )
    }
    model = AugmentModel(ds)
    bonus, _, links = model.synergy_bonus(1, 20, owned_ids=[21, 22])
    assert bonus <= 0.6 + 1e-9
    assert len(links) == 2

    # 3) ARAMKit stats.zip 的高分段 vs 非高分段能被 BandComparison.load 正常读取
    stats_zip = tmp_path / "stats.zip"
    with zipfile.ZipFile(stats_zip, "w") as sz:
        sz.writestr("stats/all/champion-rankings.json", json.dumps({"rows": [{"id": 1, "sampleCount": 50000, "winRate": 0.50}]}))
        sz.writestr("stats/high/champion-rankings.json", json.dumps({"rows": [{"id": 1, "sampleCount": 10000, "winRate": 0.50}]}))
        sz.writestr("stats/all/champion-details/1.json", json.dumps({"augments": {"all": [{"id": 10, "sampleCount": 10000, "winRate": 0.512}]}}))
        sz.writestr("stats/high/champion-details/1.json", json.dumps({"augments": {"all": [{"id": 10, "sampleCount": 2000, "winRate": 0.60}]}}))
    bc = BandComparison.load(tmp_path)
    assert bc is not None
    gap = bc.get(1, 10)
    assert gap is not None and gap.favors_high and gap.gap_pp > 8.0


def test_round_tracker_remembers_previous_rarity():
    from grandmaster.services.aram.round_tracker import RoundTracker

    rt = RoundTracker()
    r1 = rt.see([101, 102, 103], level=3)
    assert r1 == 1 and rt.prev_rarity(r1) is None and rt.prev_rarities(r1) == ()
    rt.record_rarity(r1, "silver")
    r2 = rt.see([201, 202, 203], level=7)
    assert r2 == 2 and rt.prev_rarity(r2) == "silver" and rt.prev_rarities(r2) == ("silver",)
    rt.record_rarity(r2, "gold")
    r3 = rt.see([301, 302, 303], level=11)
    assert r3 == 3 and rt.prev_rarities(r3) == ("silver", "gold")
    rt.reset()
    assert rt.rarities == {}


def test_high_band_hierarchical_shrinkage_uses_independent_rest_prior():
    """high 分段以独立 rest = all - high 后验为先验，低样本高分段不被小样本波动带偏。"""
    meta = DatasetMeta(patch="16.24", mode="aramkit", label="16.24 ARAMKit", snapshot_at="", valid_matches=100000)
    hi_champs = {1: Champion(1, "亚索", "疾风剑豪", 10000, 5200)}
    all_champs = {1: Champion(1, "亚索", "疾风剑豪", 60000, 31200)}
    augs = {10: Augment(10, "强卡", "gold"), 11: Augment(11, "普通卡", "gold")}
    # high 样本极少（50 局，凑巧只赢 18 局 = 36%），但 rest 有 10000 局胜率 62%
    hi_augs = {1: {10: Record(50, 18), 11: Record(5000, 2600)}}
    all_augs = {1: {10: Record(10050, 6218), 11: Record(30000, 15600)}}
    ds_hi = Dataset(meta, hi_champs, augs, hi_augs, band="high", overall_champions=all_champs, overall_champion_augments=all_augs)
    s = AugmentModel(ds_hi).score(1, 10)
    assert s is not None
    # 若只向全局收缩会被 36% 拉低到基线以下；向独立 rest (62%) 分层收缩后应稳健高于 58%
    assert s.win_rate > 0.58 and s.tier == "S"


def test_route_later_items_boots_skill_orders_and_augment_specific_linkage():
    """流派内 later_items 优先于跨流派混池，过滤 id=0 无鞋并标出胜率领先鞋，输出加点与海克斯专属装联动。"""
    from grandmaster.data.aram import AugmentItemLink, SkillOrder

    ds = _synthetic_dataset()
    ds.items[210] = Item(210, "流派专属后置装", category="complete_equipment", total_cost=3000)
    ds.items[211] = Item(211, "霸王血铠", category="complete_equipment", total_cost=3300)
    ds.items[3008] = Item(3008, "暴食胫甲", category="shop", types=("Boots",), total_cost=1100)
    ds.items[3006] = Item(3006, "狂战士胫甲", category="shop", types=("Boots",), total_cost=1100)
    # 路线内 later_items 含 210，boots 含 id=0（应被滤掉）以及胜率差 > 2pp 的两双鞋
    rt = ArchetypeRoute(
        "暴击", (100, 101, 102), games=12000, wins=7200, pick=0.35,
        boots=(
            (0, Record(6000, 3600), 0.50),
            (3006, Record(3000, 1740), 0.25),  # 58%
            (3008, Record(2400, 1584), 0.20),  # 66% -> 领先显著
        ),
        later_items=((210, Record(2000, 1320), 0.16),),
    )
    ds.archetype_builds = {1: (ArchetypeBuild("暴击", 20000, 12000, 0.6, (rt,)),)}
    ds.skill_orders = {
        1: (
            SkillOrder("Q>E>W", 80000, 47600, 0.79),  # 59.5%
            SkillOrder("E>Q>W", 18000, 11196, 0.18),  # 62.2% (+2.7pp)
        )
    }
    ds.augment_items = {1: (AugmentItemLink(10, 211, 5000, 3100, 0.35, 0.08),)}

    model = AugmentModel(ds)
    score = model.score(1, 10)
    assert score is not None and "联动出装「霸王血铠」" in score.links

    adv = build_advice(ds, 1, owned_augment_ids=[10], model=model)
    assert adv.next_items[0].item_id == 210  # 优先流派内 later_items，再用 slots 补齐
    assert 200 in [o.item_id for o in adv.next_items]
    assert all(b.item_id > 0 for b in adv.boots)  # id=0 已过滤
    best_boot = next(b for b in adv.boots if b.item_id == 3008)
    assert "胜率领先" in best_boot.reason
    assert adv.skills is not None and adv.skills.alt == "E>Q>W" and "高胜率备选 E>Q>W" in adv.skills.text
    assert any("专属核心装「霸王血铠」" in h for h in adv.hints)

