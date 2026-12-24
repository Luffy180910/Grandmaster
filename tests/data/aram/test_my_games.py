"""自己的海斗对局：从客户端的战绩里只取自己的那一份，攒在本机。"""

import json

import pytest

from grandmaster.data.aram.my_games import (
    MAX_GAMES,
    MAX_PAGES,
    PAGE,
    MyGame,
    MyGames,
    history_rows,
    is_mayhem,
    parse_game,
    read_history,
    started,
)
from tests.data.aram.match_raw import ME, OTHER, match, payload

DAY = 86_400.0


def test_only_my_own_part_is_kept():
    expected = MyGame("7", 3 * DAY, 2, (101, 102), False)
    alone = match(7, 3, champion=2, augments=(101, 0, 102, 101), win=False)  # 空格子和重复的都去掉
    assert parse_game(alone, ME) == expected
    assert parse_game({**alone, "participants": match(7, 3, 2, (101, 102), False, others=9)["participants"],
                       "participantIdentities": match(7, 3, 2, others=9)["participantIdentities"]}, ME) == expected
    assert parse_game(match(7, 3, others=9), "nobody") is None  # 十个人里找不到自己


def test_games_that_do_not_count():
    assert parse_game(match(1, 1, early=True), ME) is None  # 重开的
    assert parse_game(match(1, 1, result="Abort_Unexpected"), ME) is None
    for broken in ({}, {"gameId": 1}, {**match(1, 1), "participants": "?"}, {**match(1, 1), "participants": [{"stats": 3}]},
                   {**match(1, 1), "participants": [{"championId": 1, "stats": {"win": "Win"}}]},
                   {**match(1, 1, others=9), "participantIdentities": None}):
        assert parse_game(broken, ME) is None


def test_mode_is_told_by_name_or_queue():
    assert is_mayhem(match(1, 1)) and is_mayhem(match(1, 1, mode="ARAM")) and is_mayhem(match(1, 1, queue=0))
    assert not is_mayhem(match(1, 1, mode="ARAM", queue=450)) and is_mayhem(match(1, 1, mode="ARAM", queue=450), [450])


def test_history_rows_of_odd_payloads():
    rows = history_rows(payload(match(1, 1), match(2, 2)))
    assert [r["gameId"] for r in rows] == [2, 1] and started(rows[0]) == 2 * DAY
    assert history_rows({"games": [match(1, 1), "?", {"gameId": None}]}) == [match(1, 1)]
    assert parse_game({**match(5, 1), "gameId": "5"}, ME) == parse_game(match(5, 1), ME)  # 编号写成文字也认
    for odd in (None, [], {}, {"games": None}, {"games": {"games": "?"}}, {"games": {}}):
        assert history_rows(odd) == []
    assert started({}) == 0


def game(gid: int, day: float = 0.0, champion: int = 1, augments=(101,), win: bool = True) -> MyGame:
    return MyGame(str(gid), (day or gid) * DAY, champion, tuple(augments), win)


def test_store_keeps_games_across_restarts(tmp_path):
    path = tmp_path / "folder" / "record.json"
    store = MyGames(path)
    assert store.games == [] and store.seen == 0 and not path.exists()
    assert store.add([game(1), game(3)], 3 * DAY)
    assert not store.add([game(3)], 3 * DAY)  # 记过的不重复记
    assert store.add([game(2)], 2 * DAY) and store.seen == 3 * DAY
    again = MyGames(path)
    assert again.games == [game(3), game(2), game(1)] == store.games and again.seen == 3 * DAY
    text = path.read_text(encoding="utf-8")
    assert set(json.loads(text)["games"][0]) == {"id", "at", "champion", "augments", "win"}
    assert ME not in text and OTHER not in text


def test_seen_time_is_kept_even_without_new_games(tmp_path):
    store = MyGames(tmp_path / "r.json")
    assert not store.add([], 5 * DAY)  # 最近打的都是别的模式
    assert MyGames(tmp_path / "r.json").seen == 5 * DAY


def test_clearing_does_not_bring_old_games_back(tmp_path):
    store = MyGames(tmp_path / "r.json")
    store.add([game(1)], DAY)
    store.clear(9 * DAY)
    assert store.games == [] and store.seen == 9 * DAY and MyGames(tmp_path / "r.json").seen == 9 * DAY


@pytest.mark.parametrize("text", ["{", "[]", '{"schema": 1}', '{"schema": 1, "seen": 1, "games": [{"id": "1"}]}',
                                  '{"schema": 1, "seen": "?", "games": []}', '{"schema": 2, "seen": 1, "games": []}'])
def test_broken_file_is_set_aside(tmp_path, text):
    path = tmp_path / "r.json"
    path.write_text(text, encoding="utf-8")
    store = MyGames(path)
    assert store.games == [] and store.seen == 0 and (tmp_path / "r.bad").read_text(encoding="utf-8") == text
    assert store.add([game(1)], DAY) and MyGames(path).games == [game(1)]


def test_says_when_the_file_cannot_be_written(tmp_path, monkeypatch):
    """杀毒软件占着文件、磁盘满了：不能报错退出，下次有新对局时再写。"""
    from pathlib import Path

    path = tmp_path / "r.json"
    store, replace = MyGames(path), Path.replace

    def busy(self, target):
        raise PermissionError(13, "拒绝访问")

    monkeypatch.setattr(Path, "replace", busy)
    assert store.add([game(1)], DAY) and store.games == [game(1)] and store.unsaved == "拒绝访问" and not path.exists()
    monkeypatch.setattr(Path, "replace", replace)
    assert store.add([game(2)], 2 * DAY) and store.unsaved == "" and MyGames(path).games == [game(2), game(1)]


def test_oldest_games_make_room(tmp_path):
    store = MyGames(tmp_path / "r.json")
    store.add([game(i) for i in range(1, MAX_GAMES + 6)], DAY)
    assert len(store.games) == MAX_GAMES and store.games[-1].id == "6"


# ---------------------------------------------------------------------- 往前翻几页
class Pages:
    """假的客户端：给几局就按页给几局；``fixed`` 是国服那样，不管要第几页都给同样的。"""

    def __init__(self, *matches, fixed: int = 0, details=()) -> None:
        self.rows = payload(*matches)["games"]["games"]
        self.fixed, self.details = fixed, {m["gameId"]: m for m in details}
        self.asked, self.looked = [], []

    def my_puuid(self):
        return ME

    def my_matches(self, puuid, first, last):
        assert puuid == ME
        self.asked.append((first, last))
        return payload(*(self.rows[:self.fixed] if self.fixed else self.rows[first:last + 1]))

    def my_match(self, game_id):
        self.looked.append(game_id)
        return self.details.get(game_id)


def read(lcu, since=0.0, known=()):
    games, newest = read_history(lcu, [2400], since, frozenset(known))
    return [int(g.id) for g in games], newest


def test_goes_back_page_by_page():
    lcu = Pages(*(match(i, i) for i in range(1, 46)))
    ids, newest = read(lcu)
    assert ids == list(range(45, 0, -1)) and newest == 45 * DAY
    assert lcu.asked == [(0, 19), (20, 39), (40, 59), (60, 79)] and lcu.looked == []
    many = Pages(*(match(i, i) for i in range(1, 400)))
    assert len(read(many)[0]) == PAGE * MAX_PAGES and len(many.asked) == MAX_PAGES


def test_stops_when_every_page_is_the_same():
    lcu = Pages(*(match(i, i) for i in range(1, 60)), fixed=21)
    ids, _ = read(lcu)
    assert ids == list(range(59, 38, -1)) and len(lcu.asked) == 2


def test_reads_only_what_came_after_last_time():
    lcu = Pages(*(match(i, i) for i in range(1, 60)))
    assert read(lcu, since=57 * DAY) == ([59, 58], 59 * DAY) and len(lcu.asked) == 1
    assert read(lcu, since=59 * DAY) == ([], 59 * DAY)
    assert read(lcu, known=("59", "58"))[0][:2] == [57, 56]  # 从头翻时，记过的跳过


def test_other_modes_are_skipped_but_remembered_as_seen():
    lcu = Pages(match(1, 1), match(2, 2, mode="CLASSIC", queue=420), match(3, 3, early=True))
    assert read(lcu) == ([1], 3 * DAY)


def test_looks_up_a_game_when_the_list_has_no_augments():
    bare, full = match(1, 1, augments=()), match(1, 1, augments=(101, 102), others=9)
    lcu = Pages(bare, match(2, 2), details=[full])
    games, _ = read_history(lcu, [2400], 0.0, frozenset())
    assert [g.augments for g in games] == [(101,), (101, 102)] and lcu.looked == [1]
    lost = Pages(bare)  # 单独查也查不到：照样记输赢
    assert [g.augments for g in read_history(lost, [2400], 0.0, frozenset())[0]] == [()] and lost.looked == [1]
    assert read_history(lost, [2400], 0.0, frozenset({"1"}))[0] == [] and lost.looked == [1]  # 记过的不再查


def test_nothing_to_read_yet():
    lcu = Pages()
    assert read(lcu, since=5.0) == ([], 5.0)
    lcu.my_matches = lambda *a: None
    assert read_history(lcu, [2400], 0.0, frozenset()) is None
    lcu.my_puuid = lambda: None  # 还没登录
    assert read_history(lcu, [2400], 0.0, frozenset()) is None
