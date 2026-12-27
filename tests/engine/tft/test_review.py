"""自己的对局：配上选过的海克斯、打的哪套阵容、哪些海克斯名次好。"""

import pytest

from grandmaster.data.tft.details import Details
from grandmaster.data.tft.journal import Game, Offer, Piece, Round, Track
from grandmaster.engine.tft.comps import rate_comps
from grandmaster.engine.tft.review import augment_records, level_ups, merge_rounds, record, reviews
from tests.data.tft import stats_raw


@pytest.fixture(scope="module")
def tft(tmp_path_factory):
    from grandmaster.data.tft.local import load_local

    folder = tmp_path_factory.mktemp("tft")
    stats_raw.write_tft(folder)
    catalog, by_rank = load_local((folder,))
    return catalog, rate_comps(by_rank["master"], catalog)


def game(n, place, units=("DA_Ahri19",), set_no=19):
    return Game(str(n), n * 3000.0, n * 3000.0 + 2000, 1100, set_no, place, 8, tuple(Piece(u, 2) for u in units))


def offer(at, picked, choices=("a", "b", "c")):
    return Offer(at, at + 5, 19, "", choices, (), picked)


def test_offers_go_to_the_game_they_happened_in(tft):
    games = [game(2, 1), game(1, 8)]
    offers = [offer(3300, "a"), offer(6300, "b"), offer(6900, ""), offer(99999, "c")]
    rows = reviews(games, offers, tft[1], tft[0])
    assert [[o.picked for o in r.offers] for r in rows] == [["b", ""], ["a"]]


def test_leaving_early_and_starting_another_game(tft):
    """第 8 名出局就走，上一局还没打完就开了下一局：后面选的海克斯和回合都是新的那局的。"""
    first, second = Game("A", 0.0, 2300.0, 1100, 19, 8, 7, ()), Game("B", 1500.0, 3700.0, 1100, 19, 2, 9, ())
    offers = [offer(200, "a"), offer(1700, "b"), offer(2350, "c")]
    tracks = [Track(60, 1400, (Round("1-1"),)), Track(1560, 3650, (Round("5-1"),))]
    b, a = reviews([second, first], offers, tft[1], tft[0], tracks)
    assert [o.picked for o in a.offers] == ["a"] and [o.picked for o in b.offers] == ["b", "c"]
    assert [r.stage for r in a.rounds] == ["1-1"] and [r.stage for r in b.rounds] == ["5-1"]
    assert reviews([first], [offer(99999, "a")], tft[1], tft[0], [Track(9e4, 9.1e4, (Round("1-1"),))])[0].rounds == ()


def test_next_game_is_not_in_the_history_yet(tft):
    """出局以后马上开了下一局，还没打完时战绩里没有它：这时选的海克斯先不要算到上一局头上。"""
    first = Game("A", 0.0, 2300.0, 1100, 19, 8, 7, ())  # 第 1300 秒出局，整局打了 2300 秒
    offers, tracks = [offer(200, "a"), offer(1750, "b")], [Track(60, 1300, (Round("4-2"),)), Track(1560, 1750, (Round("2-1"),))]
    (a,) = reviews([first], offers, tft[1], tft[0], tracks, {"A": Details(alive=1300)})
    assert [o.picked for o in a.offers] == ["a"] and [r.stage for r in a.rounds] == ["4-2"]


def test_pieces_of_one_game_are_joined():
    """程序中途重开过：前后两段合起来，同一个回合各记了一半的互相补上。"""
    early = Track(100, 500, (Round("2-1", 10, 14, 4, 100), Round("2-10", 8, 8), Round("3-1", 30, 41, 6, None)))
    late = Track(600, 900, (Round("3-1", 12, 25, None, 80), Round("3-2", 20, 20, 6, 80)))
    assert merge_rounds([late, early]) == (Round("2-1", 10, 14, 4, 100), Round("2-10", 8, 8), Round("3-1", 12, 41, 6, 80),
                                           Round("3-2", 20, 20, 6, 80))
    assert merge_rounds([]) == ()


def test_level_ups():
    levels = (4, 4, None, 5, 7, None, 1, 7, 8)
    assert level_ups([Round(f"2-{i}", level=v) for i, v in enumerate(levels, 1)]) == [(3, 5), (4, 7), (8, 8)]
    assert level_ups([]) == [] and level_ups([Round("2-1"), Round("2-2", level=5)]) == []


def test_closest_comp(tft):
    catalog, ratings = tft
    of = lambda units, **k: reviews([game(1, 3, units, **k)], [], ratings, catalog)[0].comp  # noqa: E731
    assert of(("DA_19_Ahri", "DA_Seraphine19_Indie")).comp.carries == ("DA_Ahri19",)
    assert of(("DA_19_Ahri", "DA_Leona19")) is None  # 固定成员只上了一半
    assert of(("DA_Leona19",)) is None and of(()) is None
    assert of(("DA_19_Ahri", "DA_Seraphine19_Indie"), set_no=18) is None  # 上个赛季的不和现在的比


def test_record():
    r = record([game(i, p) for i, p in enumerate((1, 4, 5, 8))])
    assert (r.games, r.avg, r.top4, r.win) == (4, 4.5, 0.5, 0.25) and 2.2 < r.margin < 2.3
    assert record([]) is None


def test_few_games_say_little(tft):
    """选过一局、吃了鸡的，不能排到选过三十局、平均第三的前面。"""
    games = [game(i, 3 if i <= 30 else 6) for i in range(1, 61)] + [game(61, 1)]
    offers = [offer(g.start + 60, "steady" if i < 30 else "bad" if i < 60 else "lucky", ("steady", "bad", "lucky"))
              for i, g in enumerate(games)]
    got = augment_records(reviews(games, offers, *tft[::-1]), 19)
    assert [a.augment for a in got] == ["steady", "lucky", "bad"]
    steady, lucky, bad = got
    assert steady.enough and not lucky.enough and steady.gain > 0.3 > lucky.gain > 0 > bad.gain
    assert augment_records(reviews(games, [], *tft[::-1]), 19) == []
    assert augment_records(reviews(games, offers, *tft[::-1]), 20) == []  # 换了赛季重新算


def test_same_augment_twice_in_a_game_counts_once(tft):
    games = [game(1, 2)]
    got = augment_records(reviews(games, [offer(3100, "a"), offer(3900, "a")], *tft[::-1]), 19)
    assert [(a.augment, a.games) for a in got] == [("a", 1)]


def test_equally_good_augments_keep_their_order(tft):
    """局数和名次都一样的，按选的先后排，不能每次打开都换个顺序。"""
    picked = [f"海克斯{i}" for i in range(12)]
    offers = [offer(3100 + i, name) for i, name in enumerate(picked)]
    assert [a.augment for a in augment_records(reviews([game(1, 2)], offers, *tft[::-1]), 19)] == picked
