"""别人最近的对局：只留英雄、输赢、杀人数，和是不是海斗。"""

from dataclasses import fields

from grandmaster.data.aram.players import Played, recent_games
from tests.data.aram.match_raw import ME, match, payload


def test_newest_first_with_what_we_need():
    raw = payload(match(1, 1, champion=7, win=False, kda=(1, 2, 3)), match(3, 3, champion=9, kda=(10, 4, 20)),
                  match(2, 2, champion=8, queue=420, mode="CLASSIC"))
    raw["games"]["games"].reverse()  # 客户端给的先后不一定靠得住
    assert recent_games(raw, ME) == (
        Played(9, True, 10, 4, 20, True), Played(8, True, 5, 3, 9, False), Played(7, False, 1, 2, 3, True))
    assert not {"name", "puuid", "id"} & {f.name for f in fields(Played)}  # 不带身份信息


def test_unfinished_and_odd_rows_do_not_count():
    raw = payload(match(1, 1, early=True), match(2, 2, result="Abort_Unexpected"), match(3, 3))
    broken = match(4, 4)
    del broken["participants"][0]["stats"]["kills"]
    raw["games"]["games"] += [broken, {"gameId": 5}, "乱七八糟"]
    assert [g.kills for g in recent_games(raw, ME)] == [0, 5]
    for nonsense in (None, [], {}, {"games": None}, {"games": {"games": "x"}}):
        assert recent_games(nonsense, ME) == ()


def test_queue_list_decides_what_is_mayhem():
    raw = payload(match(1, 1, queue=9999, mode="ARAM"))
    assert not recent_games(raw, ME)[0].mayhem and recent_games(raw, ME, [9999])[0].mayhem
