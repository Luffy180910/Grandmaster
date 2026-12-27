"""记录云顶对局的服务：没打开时什么都不做，打开后把看到的记下来，读战绩出错时说清楚。"""

import time

import pytest

pytest.importorskip("PySide6")

from grandmaster.data.tft.journal import Round, parse_history  # noqa: E402
from grandmaster.geometry import Rect  # noqa: E402
from grandmaster.vision.tft.cards import Choice, card_area  # noqa: E402
from grandmaster.vision.tft.hud import Hud  # noqa: E402
from tests.data.tft import stats_raw  # noqa: E402
from tests.data.tft.history_raw import game, leaks, payload  # noqa: E402
from tests.helpers import wait_for  # noqa: E402

WINDOW = Rect(0, 0, 1920, 1080)


@pytest.fixture
def rec(qapp, tmp_path, monkeypatch):
    from grandmaster.config import Settings
    from grandmaster.data.tft.local import load_local
    from grandmaster.services.models import ClientSnapshot
    from grandmaster.services.tft import recorder as mod
    from grandmaster.services.workers import Workers
    from grandmaster.system.windows import Foreground

    folder = tmp_path / "tft"
    stats_raw.write_tft(folder)
    catalog = load_local((folder,))[0]
    settings = Settings(tft_record=True)
    settings.save = lambda *a, **k: None
    calls = {"command": 0, "look": 0, "numbers": 0}

    class Scanner:
        choice = None

        def look(self, window):
            calls["look"] += 1
            return self.choice

    class Numbers:
        seen = None

        def look(self, window):
            calls["numbers"] += 1
            return self.seen

    def command(_pid):
        calls["command"] += 1
        return "-LeagueClientPort=5 -LeagueClientAuthToken=t"

    monkeypatch.setattr(mod, "process_ids", lambda name: [7])
    monkeypatch.setattr(mod, "command_line", command)
    monkeypatch.setattr(mod, "foreground_window", lambda: Foreground(calls.get("front", 7), WINDOW))
    monkeypatch.setattr(mod, "cursor_position", lambda: calls.get("cursor"))
    monkeypatch.setattr(mod, "TftScanner", lambda *a, **k: calls["scanner"])
    monkeypatch.setattr(mod, "HudReader", lambda: calls["hud"])
    monkeypatch.setattr(mod.LcuClient, "my_tft_matches", lambda self, begin=0: calls.get("matches"))
    calls["scanner"], calls["hud"] = Scanner(), Numbers()
    workers, backend = Workers(), object()
    watcher = type("G", (), {"snapshot": ClientSnapshot(tft_open=True)})()
    tft = type("T", (), {"catalog": catalog, "start": lambda self: None})()
    r = mod.TftRecorder(settings, workers, watcher, lambda: backend, tft, path=tmp_path / "j.json")
    r.calls = calls
    yield r
    workers.shutdown()


def run(rec, seconds=0.0, until=lambda: False):
    end = time.time() + max(seconds, 0.05)
    while time.time() < end and not until():
        rec.tick()
        wait_for(lambda: not rec._busy and not rec._reading, timeout=1)
        time.sleep(0.02)


def test_does_nothing_until_turned_on(rec):
    rec.settings.tft_record = False
    run(rec, 0.3)
    assert rec.calls["look"] == rec.calls["numbers"] == rec.calls["command"] == 0 and rec.status == "没有打开记录"
    rec.settings.tft_record, rec.game.snapshot.tft_open = True, False
    run(rec, 0.3)
    assert rec.calls["look"] == rec.calls["command"] == 0 and "打开云顶客户端" in rec.status


def test_other_windows_are_never_looked_at(rec):
    rec.calls["front"] = 8
    run(rec, 0.3)
    assert rec.calls["look"] == rec.calls["numbers"] == 0


def test_records_a_choice(rec):
    rec._prepare()
    ids = rec._ids
    second = card_area(WINDOW, 1)
    rec.calls["cursor"] = (second.left + 20, second.top + 20)
    rec.calls["scanner"].choice = Choice(WINDOW, (0, 1, None), "3-2")
    run(rec, 0.3)
    assert rec.tracker.active and rec.journal.offers == []
    rec.calls["scanner"].choice = None
    run(rec, 2, until=lambda: rec.journal.offers)
    (offer,) = rec.journal.offers
    assert offer.choices == (ids[0], ids[1], "") and offer.picked == ids[1] and offer.stage == "3-2" and offer.set_no == 19
    assert not offer.confirmed
    rec.pick(offer.at, ids[0])
    assert rec.journal.offers[0].picked == ids[0] and rec.journal.offers[0].confirmed


@pytest.fixture
def quick(monkeypatch):
    """不用真等半秒看一眼、二十秒没看到才算打完。"""
    monkeypatch.setattr("grandmaster.services.tft.recorder.IDLE_GAP_S", 0.0)
    monkeypatch.setattr("grandmaster.services.tft.rounds.GONE_S", 0.2)


def test_records_my_numbers_every_round(rec, quick):
    hud, seen = rec.calls["hud"], []
    rec.changed.connect(lambda: seen.append([t.rounds for t in rec.journal.tracks]))
    hud.seen = Hud("3-1", 40, 6, 88)
    run(rec, 2, until=lambda: rec.calls["numbers"] > 12)
    assert rec.journal.tracks == []
    hud.seen = Hud("3-2", 52, 7, 88)
    run(rec, 2, until=lambda: rec.calls["numbers"] > 24)
    first = (Round("3-1", 40, 40, 6, 88),)
    assert [t.rounds for t in rec.journal.tracks] == [first]  # 每过一个回合存一次，中途退出也不会全丢
    hud.seen = None
    run(rec, 2, until=lambda: any(len(rounds) == 2 for (rounds,) in filter(None, seen)))
    assert [t.rounds for t in rec.journal.tracks] == [(*first, Round("3-2", 52, 52, 7, 88))]


def test_closing_or_turning_off_keeps_the_current_round(rec, quick):
    hud = rec.calls["hud"]
    hud.seen = Hud("2-1", 10, 4, 100)
    run(rec, 2, until=lambda: rec.calls["numbers"] > 12)
    rec.stop()
    assert [t.rounds for t in rec.journal.tracks] == [(Round("2-1", 10, 10, 4, 100),)]
    hud.seen = Hud("2-1", 4, 5, 100)
    before = rec.calls["numbers"]
    run(rec, 2, until=lambda: rec.calls["numbers"] > before + 12)
    rec.set_enabled(False)
    assert [t.rounds for t in rec.journal.tracks] == [(Round("2-1", 4, 10, 5, 100),)]
    rec.clear()
    assert rec.journal.tracks == [] and rec.rounds.miss(1e12) is None


def test_numbers_are_not_read_while_choosing(rec, quick):
    """选海克斯的界面盖在棋盘上，这时候不读数字。"""
    rec.calls["scanner"].choice = Choice(WINDOW, (0, 1, None), "3-2")
    run(rec, 0.3)
    assert rec.calls["look"] > 3 and rec.calls["numbers"] == 0


def test_tells_the_pet_what_it_saw(rec, quick):
    """桌宠不自己截屏，每看一眼把看到的递给它。云顶不在最前面时是 None。"""
    from grandmaster.services.tft.recorder import Look

    looks, hud = [], rec.calls["hud"]
    rec.seen.connect(looks.append)
    hud.seen = Hud("3-1", 40, 6, 88)
    settled = Round("3-1", 40, 40, 6, 88)
    run(rec, 2, until=lambda: looks and looks[-1].now == settled)
    assert looks[0] == Look(WINDOW) and looks[-1] == Look(WINDOW, now=settled, began=looks[-1].began)  # 还没认准的数字不给
    assert looks[-1].began > 0
    hud.seen = Hud("3-2", 45, 6, 80)
    before = len(looks)
    run(rec, 2, until=lambda: len(looks) > before)
    assert looks[before] == Look(WINDOW)  # 回合号刚变，手上还是上一回合的数字
    rec.calls["scanner"].choice = Choice(WINDOW, (0, 1, None), "3-2")
    run(rec, 2, until=lambda: looks[-1].choosing)
    assert looks[-1] == Look(WINDOW, True)
    rec.calls["front"] = 8
    run(rec, 2, until=lambda: looks[-1] is None)
    assert looks[-1] is None
    rec.settings.tft_record = False
    before = len(looks)
    run(rec, 0.2)
    assert len(looks) == before


def test_reads_my_history_and_reports_problems(rec):
    rec.read_history()
    assert wait_for(lambda: not rec._reading) and "没有返回战绩" in rec.status
    rec.calls["matches"] = ("me", payload(game("A", 1_000_000)))
    rec.read_history()
    assert wait_for(lambda: not rec._reading) and [g.id for g in rec.journal.games] == ["A"] and rec.status == "正在记录"
    before = rec.calls["command"]
    run(rec, 0.3)
    assert rec.calls["command"] == before  # 三分钟内不重复读


def test_keeps_the_other_numbers_too(rec, tmp_path):
    """伤害、羁绊这些和名次一次读完，不多发请求；以前记过的对局，客户端里还翻得到的就补上。"""
    old = game("A", 1_000_000)
    rec.journal.add_games(parse_history(payload(old, game("更早的", 900_000)), "me"))
    assert rec.details.games == {}
    changes = []
    rec.changed.connect(lambda: changes.append(1))
    rec.calls["matches"] = ("me", payload(old, game("B", 1_100_000, total_damage_to_players=66)))
    rec.read_history()
    assert wait_for(lambda: not rec._reading)
    assert {gid: d.damage for gid, d in rec.details.games.items()} == {"A": 120, "B": 66} and len(rec.journal.games) == 3
    assert rec.calls["command"] == 1 and len(changes) == 1
    rec.read_history()
    assert wait_for(lambda: not rec._reading) and len(changes) == 1  # 没有新东西，页面不用重画
    files = {p.name: p.read_text(encoding="utf-8") for p in tmp_path.glob("*.json")}
    assert set(files) == {"j.json", "tft-details.json"} and not any(leaks(text) for text in files.values())
    rec.clear()
    assert rec.details.games == {} and rec.journal.games == [] and [p.name for p in tmp_path.glob("*.json")] == ["j.json"]


def test_cleared_games_come_back_only_when_asked(rec):
    """以前清空以后三分钟内，客户端里还有的又自己冒出来。"""
    rec.calls["matches"] = ("me", payload(game("A", int(time.time()) - 600)))
    rec.read_history()
    assert wait_for(lambda: not rec._reading) and len(rec.journal.games) == 1
    rec.clear()
    rec.read_history()
    assert wait_for(lambda: not rec._reading) and rec.journal.games == []
    rec.read_history(everything=True)
    assert "往前翻" in rec.status
    assert wait_for(lambda: not rec.digging) and len(rec.journal.games) == 1 and rec.status == "正在记录"


def test_without_ocr_only_the_choices_are_missing(rec, quick):
    """没装中文识别组件：记不了海克斯，自己的数字和战绩照常。"""
    rec.ocr = lambda: None
    rec.calls["matches"] = ("me", payload(game("A", 1_000_000)))
    rec.calls["hud"].seen = Hud("3-1", 40, 6, 88)
    run(rec, 2, until=lambda: rec.calls["numbers"] > 12)
    assert rec.journal.games and rec.calls["look"] == 0 and "记不了海克斯" in rec.status
    rec.stop()
    assert [t.rounds for t in rec.journal.tracks] == [(Round("3-1", 40, 40, 6, 88),)]


def test_looks_again_at_once_when_a_number_just_changed(rec, monkeypatch):
    """连着花钱时一个数只停留一会儿，等下一个半秒就漏了。"""
    monkeypatch.setattr("grandmaster.services.tft.recorder.IDLE_GAP_S", 60.0)
    hud = rec.calls["hud"]
    hud.seen = Hud("3-1", 40, 6, 88)
    run(rec, 0.3)
    assert rec.calls["numbers"] == 1  # 刚打开时回合还没认准，不着急
    rec.rounds.see("3-1", 40, 6, 88, time.time())
    for _ in range(8):
        rec.rounds.see("3-1", 40, 6, 88, time.time())
    hud.seen, rec._last_look = Hud("3-1", 60, 6, 88), 0.0
    run(rec, 0.5)
    assert rec.calls["numbers"] == 3  # 看到变了，马上再看一次就认准了，然后又歇着
    assert rec.rounds.miss(1e12).rounds == (Round("3-1", 60, 60, 6, 88),)


def test_names_shared_by_two_augments_are_listed_once(rec):
    from grandmaster.services.tft.recorder import augment_names

    ids, names = augment_names(rec.tft.catalog)
    assert len(ids) == len(names) == len(set(names.values())) and all(i in rec.tft.catalog.augments for i in ids)
