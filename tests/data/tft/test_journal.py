"""自己的对局记录：解析战绩、存取、标记选了哪张。"""

import json

from grandmaster.data.tft.journal import Journal, Offer, Round, Track, parse_history, stage_order
from tests.data.tft.history_raw import game, leaks, payload


def test_parse_keeps_only_me():
    old, new = parse_history(payload(game("A", 1_000_000), game("B", 1_100_000, place=1), game("B", 1_100_000)), "me")[::-1]
    assert (old.id, old.place, new.id, new.place) == ("A", 3, "B", 1)
    assert (old.start, old.end, old.queue, old.set_no, old.level) == (997_950, 1_000_000, 1100, 19, 8)
    assert [(p.unit, p.star, p.items) for p in old.pieces] == [("DA_19_Ahri", 2, ("DA_InfinityEdge",)), ("DA_Seraphine19_Indie", 3, ())]


def test_parse_other_shapes():
    g = game("A", 1_000_000)
    as_text = {**g, "json": json.dumps(g["json"])}
    assert parse_history({"games": {"games": [as_text]}}, "me")[0].id == "A"
    g["json"].pop("gameCreation")
    assert parse_history(payload(g), "me")[0].start == 998_000  # 没有开始时间就用结束减时长


def test_parse_skips_what_it_cannot_read():
    bad = [None, 5, {}, {"json": "不是 JSON"}, {"json": "[1]"}, game("X", 1_000_000, place=0), {"json": {"participants": "x"}}]
    assert parse_history({"games": bad}, "me") == [] and parse_history({}, "me") == []
    assert parse_history(payload(game("A", 1_000_000)), "查不到的人") == []


def test_journal_round_trip_without_other_players(tmp_path):
    j = Journal(tmp_path / "j.json")
    assert j.add_games(parse_history(payload(game("A", 1_000_000)), "me"))
    assert not j.add_games(parse_history(payload(game("A", 1_000_000)), "me"))  # 已经有的不重复记
    offer = Offer(999_000.5, 999_020.0, 19, "3-2", ("a", "", "c"), ("d",), "a")
    j.put_offer(offer)
    again = Journal(tmp_path / "j.json")
    assert again.games == j.games and again.offers == [offer]
    text = (tmp_path / "j.json").read_text(encoding="utf-8")
    assert not leaks(text)  # 别人的和自己的身份都不存


def test_old_versions_can_still_read_the_file(tmp_path):
    """旧版本用 Game(**g) 读，多一项就会把整个记录当成坏文件。要多记的放进 details.py 的那个文件。"""
    j = Journal(tmp_path / "j.json")
    j.add_games(parse_history(payload(game("A", 1_000_000)), "me"))
    raw = json.loads((tmp_path / "j.json").read_text(encoding="utf-8"))
    assert set(raw) == {"schema", "games", "offers", "tracks", "cleared"} and raw["schema"] == 1
    assert set(raw["games"][0]) == {"id", "start", "end", "queue", "set_no", "place", "level", "pieces"}
    assert set(raw["games"][0]["pieces"][0]) == {"unit", "star", "items"}


def test_rounds_are_kept_and_replaced(tmp_path):
    """一局里每过一个回合存一次，换掉原来那条；没读出来的空着。"""
    j = Journal(tmp_path / "j.json")
    j.put_track(Track(50.0, 60.0, (Round("1-1", 0, 0, 1, 100),)))
    whole = Track(10.0, 30.0, (Round("2-1", 10, 14, 4, 100), Round("2-2", None, None, None, 88)))
    for t in (Track(10.0, 20.0, whole.rounds[:1]), whole):
        j.put_track(t)
    again = Journal(tmp_path / "j.json")
    assert [t.at for t in again.tracks] == [10.0, 50.0] and again.tracks[0] == whole
    again.clear(70.0)
    empty = Journal(tmp_path / "j.json")
    assert again.tracks == empty.tracks == [] and empty.cleared == 70.0


def test_files_from_before_rounds_were_kept(tmp_path):
    p = tmp_path / "j.json"
    j = Journal(p)
    j.add_games(parse_history(payload(game("A", 1_000_000)), "me"))
    old = json.loads(p.read_text(encoding="utf-8"))
    assert old.pop("tracks") == [] and old.pop("cleared") == 0 and old["schema"] == 1  # 编号不能变：装回旧版本时，旧版本会把不认识的当成空文件
    p.write_text(json.dumps(old), encoding="utf-8")
    again = Journal(p)
    assert again.games == j.games and again.tracks == [] and not (tmp_path / "j.bad").exists()


def test_old_rounds_go_with_their_games(tmp_path, monkeypatch):
    monkeypatch.setattr("grandmaster.data.tft.journal.MAX_GAMES", 2)
    j = Journal(tmp_path / "j.json")
    for at in (100, 5_000, 9_000):
        j.put_track(Track(at, at + 1_000, (Round("1-1"),)))
    j.add_games(parse_history(payload(game("A", 2_000), game("B", 6_500), game("C", 11_000)), "me"))
    assert [g.id for g in j.games] == ["C", "B"] and [t.at for t in j.tracks] == [5_000, 9_000]


def test_stage_order():
    assert sorted(["4-1", "3-10", "", "3-2", "1-4"], key=stage_order) == ["", "1-4", "3-2", "3-10", "4-1"]


def test_pick_is_a_toggle(tmp_path):
    j = Journal(tmp_path / "j.json")
    j.put_offer(Offer(1.0, 2.0, 19, "", ("a", "b", ""), (), "a"))
    j.pick(1.0, "a")  # 猜对了，点一下确认
    assert (j.offers[0].picked, j.offers[0].confirmed) == ("a", True)
    j.pick(1.0, "b")
    assert (j.offers[0].picked, j.offers[0].confirmed) == ("b", True)
    j.pick(1.0, "b")
    assert (j.offers[0].picked, j.offers[0].confirmed) == ("", False)
    j.pick(1.0, "没有的")
    j.pick(9.0, "a")
    assert j.offers[0].picked == ""


def test_broken_file_is_kept_aside(tmp_path):
    p = tmp_path / "j.json"
    p.write_text("{坏的", encoding="utf-8")
    j = Journal(p)
    assert j.games == [] and (tmp_path / "j.bad").exists()
    j.put_offer(Offer(1.0, 2.0, 19, "", ("a", "", "")))
    j.clear(3.0)
    assert j.offers == [] and "\"a\"" not in p.read_text(encoding="utf-8")
