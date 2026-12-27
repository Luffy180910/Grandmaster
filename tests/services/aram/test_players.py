"""查队友和对手：打开了才查，只查这一局海斗里的人，一个人查一次，离开就清掉。"""

import pytest

pytest.importorskip("PySide6")

from grandmaster.config import Settings  # noqa: E402
from grandmaster.game.lcu import LcuClient, LcuCredentials  # noqa: E402
from grandmaster.game.live import LiveState  # noqa: E402
from grandmaster.services.aram import players as mod  # noqa: E402
from grandmaster.services.game_watcher import GameWatcher  # noqa: E402
from grandmaster.services.models import ClientSnapshot  # noqa: E402
from grandmaster.services.workers import Workers  # noqa: E402
from tests.data.aram.match_raw import ME, match, payload  # noqa: E402
from tests.helpers import FakeClient, wait_for  # noqa: E402

SUMMONER, MATCHES = "/lol-summoner/v2/summoners/puuid/", "/lol-match-history/v1/products/lol/"
SELECT, SESSION = "/lol-champ-select/v1/session", "/lol-gameflow/v1/session"
MATES, FOES = ("a1", "a2", "a3", "a4"), ("e1", "e2", "e3", "e4", "e5")
LIVE = LiveState("KIWI", 5.0, "", "", 3, (), False)


def cell(number: int, puuid: str, champion: int, **more) -> dict:
    return {"cellId": number, "puuid": puuid, "championId": champion, "nameVisibilityType": "VISIBLE", **more}


@pytest.fixture()
def rig(qapp, tmp_path, monkeypatch):
    """假的客户端开着真的端口；``phase`` 像平时轮询那样读一遍客户端。"""
    monkeypatch.setattr(mod, "RETRY_S", (0.02, 0.05))
    client = FakeClient(tmp_path)
    routes = client.routes
    routes["/lol-summoner/v1/current-summoner"] = {"puuid": ME}
    for i, who in enumerate((*MATES, *FOES)):
        routes[SUMMONER + who] = {"puuid": who, "gameName": f"玩家{who}", "tagLine": "1", "privacy": "PUBLIC"}
        routes[f"{MATCHES}{who}/matches"] = payload(match(10 * i + 1, 1, champion=2), match(10 * i + 2, 2, champion=3, win=False))
    routes[SELECT] = {"localPlayerCellId": 0,
                      "myTeam": [cell(0, ME, 1), *(cell(i + 1, who, i + 2) for i, who in enumerate(MATES))]}
    side = [[{"puuid": who, "championId": i + 2} for i, who in enumerate(team)] for team in ((ME, *MATES), FOES)]
    routes[SESSION] = {"gameData": {"queue": {"id": 2400}, "teamOne": side[0], "teamTwo": side[1]}}
    settings = Settings(lookup_players=True)
    settings.save = lambda *a, **k: None
    workers = Workers()
    game = GameWatcher(settings, workers)
    lookup = mod.PlayerLookup(settings, workers, game)
    lcu = LcuClient(LcuCredentials(client.server.server_port, "secret", "http"))

    def phase(name: str | None, live: LiveState | None = None) -> None:
        game._lcu = lcu if name is not None else None
        snap = ClientSnapshot(live=live)
        if name is not None:
            routes["/lol-gameflow/v1/gameflow-phase"] = name
            game._read_client(lcu, snap)
        game.apply(snap)

    lookup.client, lookup.phase, lookup.watcher = client, phase, game
    yield lookup
    lookup.stop()
    workers.shutdown()
    client.server.shutdown()


def states(lookup, ally: bool) -> list[str]:
    return [r.state for r in lookup.rows(ally)]


def asked(lookup, part: str = MATCHES) -> list[str]:
    return sorted(p.split(part)[1].split("/")[0].split("?")[0] for p in lookup.client.sent("GET", part))


def test_teammates_first_then_the_other_side(rig):
    rig.phase("ChampSelect")
    assert states(rig, True) == ["reading"] * 4 and rig.rows(False) == []
    assert wait_for(lambda: states(rig, True) == ["done"] * 4)
    first = rig.rows(True)[0]
    assert (first.name, first.champion) == ("玩家a1", 2) and (first.form.games, first.form.wins) == (2, 1)
    assert (first.form.on_games, first.form.on_wins) == (1, 1)
    assert asked(rig) == sorted(MATES)
    rig.phase("GameStart")
    assert wait_for(lambda: states(rig, False) == ["done"] * 5)
    assert states(rig, True) == ["done"] * 4 and asked(rig) == sorted((*MATES, *FOES))  # 队友不用再查一遍，也没查自己
    assert rig.client.sent("POST") == []


def test_on_by_default_and_nothing_is_read_when_turned_off(rig):
    assert Settings().lookup_players is True
    rig.set_enabled(False)
    for name in ("ChampSelect", "GameStart", "InProgress"):
        rig.phase(name)
        assert rig.watcher.snapshot.seats == ()
    assert rig.rows(True) == [] and asked(rig) == [] and asked(rig, SUMMONER) == []


def test_off_means_off_even_if_seats_are_known(rig):
    from grandmaster.game.lcu import Seat

    rig.settings.lookup_players = False
    rig.watcher.apply(ClientSnapshot(lcu_connected=True, phase="ChampSelect", queue_id=2400, seats=(Seat("a1", 1, True),)))
    assert rig.rows(True) == [] and not wait_for(lambda: asked(rig, SUMMONER), timeout=0.1)


def test_turning_it_off_forgets_and_on_again_asks(rig):
    rig.phase("ChampSelect")
    assert wait_for(lambda: states(rig, True) == ["done"] * 4)
    rig.set_enabled(False)
    assert rig.rows(True) == [] and rig.seats == () and rig._found == {}
    rig.set_enabled(True)
    rig.phase("ChampSelect")
    assert wait_for(lambda: states(rig, True) == ["done"] * 4) and len(asked(rig)) == 8


def test_hidden_and_private_players_are_left_alone(rig):
    team = rig.client.routes[SELECT]["myTeam"]
    team[1]["nameVisibilityType"], team[2]["puuid"] = "HIDDEN", ""
    rig.client.routes[SUMMONER + "a3"]["privacy"] = "PRIVATE"
    rig.phase("ChampSelect")
    assert wait_for(lambda: states(rig, True) == ["hidden", "nobody", "private", "done"])
    assert [r.name for r in rig.rows(True)] == ["", "", "玩家a3", "玩家a4"]
    assert asked(rig, SUMMONER) == ["a3", "a4"] and asked(rig) == ["a4"]


def test_other_modes_are_not_looked_up(rig):
    rig.client.routes[SESSION]["gameData"]["queue"]["id"] = 420
    rig.phase("ChampSelect")
    rig.phase("InProgress")
    assert rig.rows(True) == rig.rows(False) == []
    assert not wait_for(lambda: asked(rig), timeout=0.2)


def test_forgets_when_the_game_is_left(rig):
    rig.phase("ChampSelect")
    rig.phase("InProgress")
    assert wait_for(lambda: states(rig, False) == ["done"] * 5)
    for name in ("WaitingForStats", "PreEndOfGame", "EndOfGame", None):  # 刚打完、客户端断了一下：先留着
        rig.phase(name)
        assert states(rig, False) == ["done"] * 5, name
    seen = []
    rig.changed.connect(lambda: seen.append(len(rig.rows(False))))
    rig.phase("Lobby")
    assert rig.rows(True) == rig.rows(False) == [] and rig._found == {} and seen == [0]


def test_a_new_champ_select_starts_over(rig):
    rig.phase("ChampSelect")
    assert wait_for(lambda: states(rig, True) == ["done"] * 4)
    rig.phase("Matchmaking")  # 有人退了，重新排
    assert rig.rows(True) == []
    rig.client.routes[SELECT]["myTeam"][1:] = [cell(1, "e1", 9)]
    rig.phase("ChampSelect")
    assert wait_for(lambda: [r.name for r in rig.rows(True)] == ["玩家e1"])
    assert set(rig._found) == {"e1"}


def test_same_people_again_are_asked_again(rig):
    """连着两局是同一批人：上一局查到的不留到下一局。"""
    rig.phase("InProgress")
    assert wait_for(lambda: states(rig, False) == ["done"] * 5)
    rig.phase("EndOfGame")
    rig.phase("ChampSelect")  # 两次轮询之间就开了下一局
    assert states(rig, True) == ["reading"] * 4 and rig.rows(False) == []
    assert wait_for(lambda: states(rig, True) == ["done"] * 4) and asked(rig).count("a1") == 2


def test_only_people_in_this_game_are_kept(rig):
    rig.phase("ChampSelect")
    assert wait_for(lambda: states(rig, True) == ["done"] * 4)
    rig.client.routes[SELECT]["myTeam"][1] = cell(1, "e5", 9)  # 队友换了人
    rig.phase("ChampSelect")
    assert set(rig._found) == {"e5", "a2", "a3", "a4"}


def test_nothing_new_means_no_redraw(rig):
    rig.phase("ChampSelect")
    assert wait_for(lambda: states(rig, True) == ["done"] * 4)
    seen = []
    rig.changed.connect(lambda: seen.append(1))
    for _ in range(5):
        rig.phase("ChampSelect")
    assert seen == []


def test_late_answers_of_the_last_round_are_dropped(rig):
    rig.phase("ChampSelect")
    number = rig._round
    rig.phase("Lobby")
    rig.phase("ChampSelect")
    rig._on_done(number, "a1", mod.Found(mod.DONE, "上一局的"), ())
    assert all(r.name != "上一局的" for r in rig.rows(True))


def test_tries_again_then_says_so(rig):
    routes = rig.client.routes
    good = routes.pop(f"{MATCHES}a1/matches")
    summoner = routes.pop(SUMMONER + "a2")
    rig.phase("ChampSelect")
    assert wait_for(lambda: states(rig, True) == ["failed", "failed", "done", "done"])
    assert asked(rig).count("a1") == 1 + len(mod.RETRY_S) and asked(rig, SUMMONER).count("a2") == 1 + len(mod.RETRY_S)
    assert rig.rows(True)[0].form is None and rig.problem == "客户端没有给战绩（404）"
    routes[f"{MATCHES}a1/matches"], routes[SUMMONER + "a2"] = good, summoner  # 换到加载界面不会把查过的再查一遍
    rig.phase("GameStart")
    assert wait_for(lambda: states(rig, False) == ["done"] * 5) and states(rig, True)[0] == "failed"


def test_says_why_when_the_client_is_gone(rig, monkeypatch):
    def gone(*_args):
        raise ConnectionError("关了")

    monkeypatch.setattr(mod, "look_up", gone)
    rig.phase("ChampSelect")
    assert wait_for(lambda: states(rig, True) == ["failed"] * 4) and rig.problem == "客户端没有回应（ConnectionError）"
    rig.phase("Lobby")
    assert rig.problem == ""


def test_answer_on_the_second_try_counts(rig):
    good, tries = rig.client.routes[f"{MATCHES}a1/matches"], []

    def slow(_query):
        tries.append(1)
        return good if len(tries) > 1 else None

    rig.client.routes[f"{MATCHES}a1/matches"] = slow
    rig.phase("ChampSelect")
    assert wait_for(lambda: states(rig, True) == ["done"] * 4) and len(tries) == 2


def test_swapping_champions_changes_only_the_champion(rig):
    rig.phase("ChampSelect")
    assert wait_for(lambda: states(rig, True) == ["done"] * 4)
    before = len(rig.client.sent("GET", MATCHES))
    rig.client.routes[SELECT]["myTeam"][1]["championId"] = 3
    rig.phase("ChampSelect")
    row = rig.rows(True)[0]
    assert row.champion == 3 and (row.form.on_games, row.form.on_wins) == (1, 0)
    assert not wait_for(lambda: len(rig.client.sent("GET", MATCHES)) > before, timeout=0.2)


def test_teams_are_read_until_the_game_starts(rig):
    """刚进加载界面时客户端给的可能不全：再读；游戏开始以后就不读了。"""
    session = rig.client.routes[SESSION]["gameData"]
    foes, session["teamTwo"] = session["teamTwo"], []
    rig.phase("GameStart")
    assert rig.rows(False) == [] and len(rig.rows(True)) == 4
    session["teamTwo"] = foes
    rig.phase("InProgress")
    assert len(rig.rows(False)) == 5
    rig.phase("InProgress", LIVE)
    before = len(rig.client.sent("GET", SESSION))
    rig.phase("InProgress", LIVE)
    rig.client.routes[SESSION] = None
    rig.phase("InProgress", LIVE)
    assert len(rig.client.sent("GET", SESSION)) == before and len(rig.rows(False)) == 5


def test_results_never_reach_a_file(rig, tmp_path, monkeypatch):
    from grandmaster import config

    home = tmp_path / "home"
    monkeypatch.setattr(config, "app_data_dir", lambda: home)
    monkeypatch.setattr(config, "app_config_dir", lambda: home)
    rig.phase("ChampSelect")
    assert wait_for(lambda: states(rig, True) == ["done"] * 4)
    rig.stop()
    assert not home.exists() and sorted(p.name for p in tmp_path.iterdir()) == ["lockfile"]
