"""自己的对局：配上选过的海克斯、打的哪套阵容、哪些海克斯名次好。"""

import pytest

from hexaram.data.tft.journal import Game, Offer, Piece
from hexaram.engine.tft import rate_comps
from hexaram.engine.tft_review import augment_records, record, reviews
from tests.data.tft import stats_raw


@pytest.fixture(scope="module")
def tft(tmp_path_factory):
    from hexaram.data.tft.local import load_local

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
