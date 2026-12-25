"""刚打完的一局怎么读：结算画面和战绩读出来要一样，重开的、看不懂的不能硬评。"""

import pytest

from grandmaster.data.aram.post_game import NotPlayedOut, from_history, from_screen
from tests.data.aram.match_raw import ME
from tests.data.aram.post_game_raw import DEALER, history, screen, ten


def test_both_sources_read_the_same():
    people = ten(p0=dict(kda=(31, 4, 9), damage=88_000, multi=5), p7=dict(taken=99_000, items=(3065, 0, 3075)))
    seen, looked_up = from_screen(screen(people)), from_history(history(people), ME)
    assert seen == looked_up and seen.id == 77 and seen.won is True
    me, tank = seen.fighters[0], seen.fighters[7]
    assert (me.champion, me.ally, me.me, me.kills, me.deaths, me.assists) == (9001, True, True, 31, 4, 9)
    assert (me.damage, me.taken, me.blocked, me.heal, me.control) == (88_000, 40_000, 40_000, 8_000, 25)
    assert me.penta and not tank.penta and me.items == (*DEALER, 3340)
    assert tank.taken == 99_000 and tank.items == (3065, 3075, 3340) and not tank.ally and not tank.me
    assert [f.ally for f in seen.fighters] == [True] * 5 + [False] * 5


def test_losing_is_read_from_my_side():
    for battle in (from_screen(screen(ten(), won=False)), from_history(history(ten(), won=False), ME)):
        assert battle.won is False and battle.fighters[0].me


def test_names_are_not_kept():
    battle = from_screen(screen(ten()))
    assert "玩家" not in repr(battle) and ME not in repr(battle) and "player-" not in repr(battle)
    assert "玩家" not in repr(from_history(history(ten()), ME))


def test_numbers_written_as_text_are_fine():
    raw = screen(ten())
    for team in raw["teams"]:
        for player in team["players"]:
            player["stats"] = {k: str(v) for k, v in player["stats"].items()}
    assert from_screen(raw) == from_screen(screen(ten()))


@pytest.mark.parametrize("raw", [screen(ten(), gameEndedInEarlySurrender=True), screen(ten(), seconds=200)])
def test_remakes_on_the_screen(raw):
    with pytest.raises(NotPlayedOut):
        from_screen(raw)


@pytest.mark.parametrize("raw", [history(ten(), early=True), history(ten(), seconds=200),
                                 history(ten(), endOfGameResult="Abort_TooFewPlayers")])
def test_remakes_in_the_history(raw):
    with pytest.raises(NotPlayedOut):
        from_history(raw, ME)


def test_a_missing_length_is_not_a_short_game():
    assert from_screen(screen(ten(), seconds=0)) is not None
    assert from_history(history(ten(), seconds=0), ME) is not None


def renamed(key: str) -> dict:
    raw = screen(ten())
    for team in raw["teams"]:
        for player in team["players"]:
            player["stats"]["NEW_" + key] = player["stats"].pop(key)
    return raw


@pytest.mark.parametrize("raw", [
    None, [], {}, {"gameId": 1}, screen(ten(), game_id=0), screen(ten()[:7]), screen(ten(p0=dict(me=False))),
    screen(ten(p4=dict(champion=0))), screen(ten(), teams=None), screen(ten(), teams=[{"players": None}]),
    renamed("TOTAL_DAMAGE_DEALT_TO_CHAMPIONS"), renamed("CHAMPIONS_KILLED"), renamed("NUM_DEATHS"), renamed("TOTAL_DAMAGE_TAKEN"),
])
def test_anything_odd_on_the_screen_is_left_alone(raw):
    """少了一边、找不到自己、字段改了名字读成 0：宁可不评，也不要评错。"""
    assert from_screen(raw) is None


@pytest.mark.parametrize("raw, who", [(None, ME), ({}, ME), (history(ten()), "someone"), (history(ten()), ""),
                                      (history(ten()[:7]), ME)])
def test_anything_odd_in_the_history_is_left_alone(raw, who):
    assert from_history(raw, who) is None


def test_quitting_and_afk_are_noticed():
    people = ten(p3=dict(leaver=True))
    raw = screen(people)
    raw["teams"][1]["players"][0]["wasAfk"] = True
    raw["teams"][1]["players"][1]["stats"]["WAS_AFK"] = 1
    assert [i for i, f in enumerate(from_screen(raw).fighters) if f.away] == [3, 5, 6]
