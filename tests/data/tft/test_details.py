"""战绩里自己的其他数据：解析、缺的不当成 0、补上以前没记到的、只存自己的。"""

import json

import pytest

from grandmaster.data.tft.details import NOTHING, Details, DetailStore, TraitUse, parse_details, round_name
from grandmaster.data.tft.journal import own_rows
from tests.data.tft.history_raw import game, leaks, payload

MINE = Details(120, 2, 4, 36, 1987, "16.24", (TraitUse("DA_19_KDA", 3, 1),))


def parsed(**mine):
    return parse_details(payload(game("A", 1_000_000, **mine)), "me")["A"]


def test_other_players_are_gone_before_anything_is_read():
    ((gid, info, me),) = own_rows(payload(game("A", 1_000_000)), "me")
    assert gid == "A" and "participants" not in info and me["puuid"] == "me" and not leaks(json.dumps(info, ensure_ascii=False))


def test_parse():
    assert parsed() == MINE
    assert parse_details(payload(game("A", 1_000_000)), "不是我") == {} and parse_details({}, "me") == {}


def test_missing_is_not_zero():
    """一点伤害没打出来是 0，战绩里没写是 None。"""
    row = game("A", 1_000_000, total_damage_to_players=0, gold_left=0)
    me = row["json"]["participants"][1]
    for name in ("players_eliminated", "last_round", "time_eliminated", "traits"):
        del me[name]
    del row["json"]["game_version"]
    assert parse_details(payload(row), "me")["A"] == Details(damage=0, gold=0)


@pytest.mark.parametrize("bad", ["12", None, True, -1, float("nan"), [3], {}])
def test_values_it_cannot_read(bad):
    assert parsed(total_damage_to_players=bad).damage is None


def test_other_spelling():
    row = game("A", 1_000_000)
    me = row["json"]["participants"][1]
    me["goldLeft"], me["totalDamageToPlayers"] = me.pop("gold_left"), me.pop("total_damage_to_players")
    assert parse_details(payload(row), "me")["A"] == MINE


def test_only_active_traits():
    assert parsed(traits=[]).traits == ()
    assert parsed(traits=[{"name": "DA_R1_19", "num_units": 1, "tier_current": 0}]).traits == ()
    assert parsed(traits=[{"id": 5}, "x"]).traits is None  # 有内容但看不懂，不能说成一个都没激活
    assert parsed(traits="x").traits is None


def test_round_name():
    """Riot 的说明：在 2-1 出局的是 5。"""
    assert [round_name(n) for n in (1, 4, 5, 11, 12, 36)] == ["1-1", "1-4", "2-1", "2-7", "3-1", "6-4"]


# ---------------------------------------------------------------------- 存取
def test_round_trip_without_other_players(tmp_path):
    p = tmp_path / "d.json"
    store = DetailStore(p)
    found = parse_details(payload(game("A", 1_000_000), game("B", 1_100_000, traits=[])), "me")
    assert store.put(found, {"A", "B"}) and not store.put(found, {"A", "B"})  # 没有新东西就不写
    assert DetailStore(p).games == {"A": MINE, "B": Details(120, 2, 4, 36, 1987, "16.24", ())}
    assert not leaks(p.read_text(encoding="utf-8"))
    store.clear()
    assert not p.exists() and DetailStore(p).games == {}


def test_fills_in_what_was_missing_and_never_forgets(tmp_path):
    store = DetailStore(tmp_path / "d.json")
    store.put({"A": Details(damage=50, gold=3)}, {"A"})
    assert store.put({"A": Details(gold=3, alive=900)}, {"A"})
    assert store.games["A"] == Details(damage=50, gold=3, alive=900)
    assert not store.put({"A": NOTHING}, {"A"}) and store.games["A"].damage == 50


def test_details_go_with_their_games(tmp_path):
    """对局太多时旧的会去掉，详情跟着去掉；没有记下来的对局，也不单独存它的详情。"""
    store = DetailStore(tmp_path / "d.json")
    store.put({"A": MINE, "B": MINE, "看不懂的": MINE}, {"A", "B"})
    assert set(store.games) == {"A", "B"}
    assert store.put({}, {"B"}) and set(DetailStore(tmp_path / "d.json").games) == {"B"}


def test_reads_files_from_later_versions(tmp_path):
    """以后多记了几样、又装回这个版本：不认识的跳过，认识的照常读。"""
    p = tmp_path / "d.json"
    p.write_text(json.dumps({"games": {"A": {"damage": 9, "以后才有的": [1]}}, "别的": 1}), encoding="utf-8")
    assert DetailStore(p).games == {"A": Details(damage=9)} and not (tmp_path / "d.bad").exists()


@pytest.mark.parametrize("text", ["{", "[]", '{"games": 5}', '{"games": {"A": 5}}', '{"games": {"A": {"traits": [[1]]}}}'])
def test_broken_file_is_set_aside(tmp_path, text):
    p = tmp_path / "d.json"
    p.write_text(text, encoding="utf-8")
    assert DetailStore(p).games == {} and (tmp_path / "d.bad").read_text(encoding="utf-8") == text
