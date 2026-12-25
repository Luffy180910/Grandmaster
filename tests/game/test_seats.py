"""这一局里有谁：藏起名字的不给编号。"""

from grandmaster.game.lcu.seats import Seat, both_teams, teammates

NOBODY = "00000000-0000-0000-0000-000000000000"


def member(cell: int, puuid: str = "", champion: int = 0, **more) -> dict:
    return {"cellId": cell, "puuid": puuid, "championId": champion, "nameVisibilityType": "VISIBLE",
            "obfuscatedPuuid": "", **more}


def test_teammates_without_me():
    session = {"localPlayerCellId": 1, "myTeam": [member(0, "aa-1", 22), member(1, "me", 5), member(2, "bb-2", 0, championPickIntent=9),
                                                  member(3, "cc-3")], "theirTeam": [member(5, "enemy", 7)]}
    assert teammates(session) == (Seat("aa-1", 22, True), Seat("bb-2", 9, True), Seat("cc-3", 0, True))


def test_hidden_names_are_not_given_away():
    """游戏藏起来的名字，就算接口里漏了编号也不拿；打乱过的编号更不碰。"""
    session = {"localPlayerCellId": 0, "myTeam": [
        member(0, "me", 5), member(1, "", 6, nameVisibilityType="HIDDEN", obfuscatedPuuid="scrambled-1"),
        member(2, "leaked", 7, nameVisibilityType="HIDDEN", obfuscatedPuuid="scrambled-2"), member(3, NOBODY, 8)]}
    seats = teammates(session)
    assert seats == (Seat("", 6, True, True), Seat("", 7, True, True), Seat("", 8, True))
    assert "scrambled" not in repr(seats) and "leaked" not in repr(seats)


def test_both_teams_mine_first():
    one = [{"puuid": "e1", "championId": 1, "summonerName": "路人"}, {"puuid": NOBODY, "championId": 2}]
    two = [{"puuid": "a1", "championId": 3}, {"puuid": "me", "championId": 4}]
    seats = both_teams({"gameData": {"teamOne": one, "teamTwo": two}}, "me")
    assert seats == (Seat("a1", 3, True), Seat("e1", 1, False), Seat("", 2, False))
    assert "路人" not in repr(seats)
    assert both_teams({"gameData": {"teamOne": two, "teamTwo": one}}, "me") == seats  # 自己在哪一边都一样


def test_nothing_when_i_am_not_in_it():
    data = {"gameData": {"teamOne": [{"puuid": "a"}], "teamTwo": [{"puuid": "b"}]}}
    assert both_teams(data, "me") == () and both_teams(data, None) == ()
    for nonsense in (None, [], {}, {"gameData": None}, {"gameData": {"teamOne": None, "teamTwo": [1, None]}}):
        assert both_teams(nonsense, "me") == ()
    for nonsense in (None, [], {}, {"myTeam": None}, {"myTeam": ["x"]}):
        assert teammates(nonsense) == ()


def test_odd_ids_are_not_put_into_an_address():
    session = {"localPlayerCellId": 0, "myTeam": [member(1, "../../evil?x=1", 6), member(2, "a" * 200, 7), member(3, 12345, 8)]}
    assert [s.puuid for s in teammates(session)] == ["", "", ""]
