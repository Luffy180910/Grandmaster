"""自己的对局记录：解析战绩、存取、标记选了哪张。"""

import json

from hexaram.data.tft.journal import Journal, Offer, parse_history
from tests.data.tft.history_raw import game, payload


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
    assert "别人" not in text and "名字" not in text and '"me"' not in text  # 别人的和自己的身份都不存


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
    j.clear()
    assert not p.exists() and j.offers == []
