"""完整出装：三件套 + 鞋 + 后两件、候选排序、按对面阵容调整防装。"""

from grandmaster.data.aram import Dataset
from grandmaster.engine.aram.items import build_advice, enemy_profile, magic_ratio


def test_dataset_reads_item_and_boot_stats(mini_dir):
    ds = Dataset.load(mini_dir)
    assert ds.item_stats[1][3157].games == 60000 and ds.item_games[1].games == 100000
    assert set(ds.boot_stats[1]) == {3006, 3111, 3047}  # 只留鞋，基础鞋子不算
    assert ds.boot_games[1].games == 100000


def test_full_build_core_boots_and_next(mini_dir):
    ds = Dataset.load(mini_dir)
    b = build_advice(ds, 1)
    assert [i.item_id for i in b.full_build] == [3157, 3089, 3031, 3006, 3036, 3065]
    ids = [o.item_id for o in b.next_items]
    assert ids[0] == 3036 and 3999 not in ids  # 太冷门的不进候选
    assert not any(o.item_id in (3157, 3089, 3031) for o in b.next_items)  # 三件套里的不重复
    assert [o.item_id for o in b.boots][0] == 3006  # 最常做的鞋
    assert b.enemy is None and not any(o.reason for o in b.next_items)
    best = b.next_items[0]
    assert best.delta_pp > 0 and 0.19 < best.share < 0.21


def test_magic_ratio_and_enemy_profile(mini_dir):
    ds = Dataset.load(mini_dir)
    assert magic_ratio(ds, 3) == 1.0 and magic_ratio(ds, 2) == 0.0
    assert enemy_profile(ds, [3, 3]) is None  # 认出来的少于 3 个不下结论
    prof = enemy_profile(ds, [3, 3, 3, 2])
    assert prof.lean == "magic" and "法术伤害为主" in prof.label


def test_magic_heavy_enemies_promote_magic_resist(mini_dir):
    ds = Dataset.load(mini_dir)
    b = build_advice(ds, 1, enemy_ids=[3, 3, 3])
    assert b.next_items[0].item_id == 3065 and "法术" in b.next_items[0].reason
    assert b.boots[0].item_id == 3111 and b.boots[0].reason
    assert [i.item_id for i in b.full_build][3:5] == [3111, 3065]


def test_physical_enemies_promote_armor(mini_dir):
    ds = Dataset.load(mini_dir)
    b = build_advice(ds, 1, enemy_ids=[2, 2, 2])
    assert b.enemy.lean == "physical"
    assert b.next_items[0].item_id == 3075 and "护甲" in b.next_items[0].tags
    assert b.boots[0].item_id == 3047


def test_owned_items_marked_and_route_follows_owned(mini_dir):
    ds = Dataset.load(mini_dir)
    b = build_advice(ds, 1, owned_item_ids=[3036])
    assert any(o.owned for o in b.next_items if o.item_id == 3036)
    assert any(i.owned for i in b.full_build if i.item_id == 3036)


def test_live_parses_enemy_champions():
    from grandmaster.game.live import parse_live

    data = {
        "gameData": {"gameMode": "KIWI", "gameTime": 100},
        "activePlayer": {"riotId": "me#1", "level": 5},
        "allPlayers": [
            {"riotId": "me#1", "championName": "盖伦", "team": "ORDER", "items": []},
            {"riotId": "a#1", "championName": "拉克丝", "team": "ORDER"},
            {"riotId": "b#1", "championName": "安妮", "team": "CHAOS"},
            {"riotId": "c#1", "championName": "金克丝", "team": "CHAOS"},
        ],
    }
    st = parse_live(data)
    assert st.enemy_champions == ("安妮", "金克丝")


def test_first_buys_follow_the_recipe_and_the_gold(mini_ds):
    from grandmaster.engine.aram.items import first_buys

    assert mini_ds.items[3157].parts == (1058, 1026) and mini_ds.items[3031].parts == ()
    assert first_buys(mini_ds, 3157, 3250) == [3157]  # 钱够就直接买整件
    assert first_buys(mini_ds, 3157, 2050) == [1058, 1026]
    assert first_buys(mini_ds, 3157, 1600) == [1058, 1052]  # 爆裂魔杖差一点，先买它的配件
    assert first_buys(mini_ds, 3157, 1200) == [1058]  # 刚好够
    assert first_buys(mini_ds, 3157, 900) == [1026]
    assert first_buys(mini_ds, 3157, 900, owned=(1026,)) == [] == first_buys(mini_ds, 3157, 9000, owned=(3157,))
    assert first_buys(mini_ds, 3157, 100) == [] == first_buys(mini_ds, 3031, 100)  # 买不起，或者不知道配件
    assert first_buys(mini_ds, 7, 5000) == []  # 资料里没有这件
