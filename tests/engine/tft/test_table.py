"""对局排成表：每一列是什么、筛选、排序，和导出的两张表。"""

import pytest

from grandmaster.data.tft.details import Details, TraitUse, parse_details
from grandmaster.data.tft.journal import Game, Offer, Piece, Round, Track, parse_history
from grandmaster.engine.tft.comps import rate_comps
from grandmaster.engine.tft.review import reviews
from grandmaster.engine.tft.table import SORTS, build, game_sheet, of_kind, queue_name, round_sheet, sort_rows
from tests.data.tft import stats_raw
from tests.data.tft.history_raw import game as raw_game
from tests.data.tft.history_raw import leaks, payload


@pytest.fixture(scope="module")
def tft(tmp_path_factory):
    from grandmaster.data.tft.local import load_local

    folder = tmp_path_factory.mktemp("tft")
    stats_raw.write_tft(folder)
    catalog, by_rank = load_local((folder,))
    return catalog, rate_comps(by_rank["master"], catalog)


AHRI = (Piece("DA_Seraphine19_Indie", 3), Piece("DA_19_Ahri", 2, ("DA_InfinityEdge", "DA_Craft1")))
OTHERS = (Piece("DA_FillerAA19", 1, ("DA_Craft2",)), Piece("DA_FillerAB19", 2), Piece("DA_FillerAE19", 2, ("以前的装备",)),
          Piece("以前的弈子", 1))


def game(n, place=3, queue=1100, pieces=AHRI, level=8, set_no=19):
    return Game(f"G{n}", n * 3000.0, n * 3000.0 + 2000, queue, set_no, place, level, pieces)


def table(tft, games, details=None, offers=(), tracks=()):
    catalog, ratings = tft
    return build(reviews(games, offers, ratings, catalog, tracks), details or {}, catalog)


def cells(sheet, row=1):
    return dict(zip(sheet[0], sheet[row], strict=True))


def test_comp_or_the_units_with_most_items(tft):
    known, unknown, empty = table(tft, [game(3), game(2, pieces=OTHERS), game(1, pieces=())])
    assert known.comp == "K/DA 阿狸" and [p.name for p in known.board] == ["阿狸", "萨勒芬妮"]
    assert unknown.comp == "" and unknown.leads == "路人4、路人0"  # 装备一样多时贵的在前
    assert unknown.board[-1].name == "以前的弈子" and unknown.board[0].items == ("以前的装备",)  # 资料里没有的写编号
    assert (empty.comp, empty.leads, empty.board) == ("", "", ())


def test_traits_from_strong_to_weak(tft):
    uses = (TraitUse("DA_19_Arcanist", 2, 1), TraitUse("以前的羁绊", 6, 2), TraitUse("DA_KDA19", 5, 2))
    a, b, c = table(tft, [game(3), game(2), game(1)], {"G3": Details(traits=uses), "G2": Details(traits=())})
    assert a.traits == ("K/DA 5", "法师 2", "以前的羁绊 6") and b.traits == () and c.traits is None


def test_filter(tft):
    rows = table(tft, [game(4, queue=1100), game(3, queue=1090), game(2, queue=1160), game(1, queue=7)])
    ids = lambda kind: [r.game.id for r in of_kind(rows, kind)]  # noqa: E731
    assert ids("all") == ["G4", "G3", "G2", "G1"] and ids("ranked") == ["G4"] and ids("normal") == ["G3"] and ids("other") == ["G2", "G1"]
    assert [queue_name(r.game.queue) for r in rows] == ["排位", "匹配", "双人作战", "其他"]


def test_sort_keeps_unknown_last(tft):
    rows = table(tft, [game(4, 2), game(3, 1), game(2, 2), game(1, 8)],
                 {"G4": Details(damage=0), "G2": Details(damage=90), "G1": Details(damage=90)})
    ids = lambda key, down: [r.game.id for r in sort_rows(rows, key, down)]  # noqa: E731
    assert ids("time", True) == ["G4", "G3", "G2", "G1"] == ids("time", False)[::-1]
    assert ids("place", False) == ["G3", "G4", "G2", "G1"]  # 一样的，新的在前
    assert ids("damage", True) == ["G2", "G1", "G4", "G3"] and ids("damage", False) == ["G4", "G2", "G1", "G3"]
    assert all(len(sort_rows(rows, key, down)) == 4 for key in SORTS for down in (True, False))


# ---------------------------------------------------------------------- 导出
def test_game_sheet(tft):
    details = {"G1": Details(120, 2, 0, 36, 1987, "16.24", (TraitUse("DA_KDA19", 3, 1),))}
    offers = [Offer(3400.0, 3410.0, 19, "3-2", ("DA_Aug9", "DA_AdvancedLoan", ""), ("DA_LevelUp",), "DA_AdvancedLoan"),
              Offer(3200.0, 3210.0, 19, "2-1", ("DA_Aug10", "DA_Aug11", "DA_Aug12"), (), "DA_Aug10", True),
              Offer(3900.0, 3910.0, 19, "", ("DA_Aug20",), ())]
    row = cells(game_sheet(table(tft, [game(1)], details, offers)))
    assert (row["对局编号"], row["赛季"], row["游戏版本"], row["模式"], row["名次"], row["等级"], row["阵容"]) == \
        ("G1", 19, "16.24", "排位", 3, 8, "K/DA 阿狸")
    assert (row["对玩家伤害"], row["淘汰人数"], row["剩余金币"], row["存活分钟"]) == (120, 2, 0, 33.1)
    assert (row["结束阶段"], row["结束回合"]) == (6, 4)
    assert row["羁绊"] == "K/DA 3" and row["弈子和装备"] == "阿狸 2 星（无尽之刃、成装1）；萨勒芬妮 3 星"
    assert (row["2-1 海克斯"], row["3-2 海克斯"], row["没读出回合的 海克斯"]) == ("符文10", "高级贷款", "")
    assert row["3-2 给过的"] == "符文9、高级贷款、升级咯！" and row["没读出回合的 给过的"] == "符文20"
    assert row["4-2 海克斯"] == "" and row["海克斯有几个是猜的"] == 1  # 自己点过的不算猜的


def test_unknown_cells_are_empty(tft):
    row = cells(game_sheet(table(tft, [game(1, queue=7, level=0, set_no=0)])))
    empty = ("赛季", "游戏版本", "等级", "对玩家伤害", "淘汰人数", "剩余金币", "结束阶段", "结束回合", "存活分钟", "羁绊", "海克斯有几个是猜的")
    assert [row[name] for name in empty] == [None] * len(empty)
    assert row["模式"] == "其他 7"  # 国服的编号还没核对过，写出来才查得到


def test_round_sheet(tft):
    track = Track(3100.0, 4800.0, (Round("2-1", 10, 14, 4, 100), Round("2-2"), Round("2-10", 0, 3, 5, 88)))
    sheet = round_sheet(table(tft, [game(2), game(1)], tracks=[track]))
    assert [row[0] for row in sheet[1:]] == ["G1"] * 3
    assert [row[3:] for row in sheet[1:]] == [[2, 1, 10, 14, 4, 100], [2, 2, None, None, None, None], [2, 10, 0, 3, 5, 88]]
    assert cells(sheet)["名次"] == 3


def test_nothing_looks_like_a_date_or_a_formula(tft):
    """「3-2」这种，Excel 打开会改成 3 月 2 日；等号、加减号开头的会当成公式。"""
    track = Track(3100.0, 4800.0, (Round("3-2", 10, 14, 4, 100),))
    offers = [Offer(3400.0, 3410.0, 19, "3-2", ("DA_Aug9",), (), "DA_Aug9")]
    rows = table(tft, [game(1)], {"G1": Details(last_round=13)}, offers, [track])
    texts = [c for sheet in (game_sheet(rows), round_sheet(rows)) for row in sheet for c in row if isinstance(c, str) and c]
    assert "3-2" not in texts and not [t for t in texts if t[0] in "=+-@"]


def test_sheets_have_nothing_about_other_players(tft):
    raw = payload(raw_game("A", 1_000_000), raw_game("B", 1_100_000, place=1))
    rows = table(tft, parse_history(raw, "me"), parse_details(raw, "me"))
    text = repr((game_sheet(rows), round_sheet(rows)))
    assert "K/DA 3" in text and "阿狸" in text and not leaks(text)
