"""赛后小结什么时候读、读哪一局：只读刚打完的这一局海斗，先看结算画面再看战绩，下一局开始就清掉。"""

import pytest

pytest.importorskip("PySide6")

from grandmaster.config import Settings  # noqa: E402
from grandmaster.data.aram import Dataset  # noqa: E402
from grandmaster.engine.aram.post_game import CARRY, WEAK  # noqa: E402
from grandmaster.game.lcu import LcuClient, LcuCredentials  # noqa: E402
from grandmaster.game.live import LiveState  # noqa: E402
from grandmaster.services.aram import post_game as mod  # noqa: E402
from grandmaster.services.aram.data_service import DataService  # noqa: E402
from grandmaster.services.game_watcher import GameWatcher  # noqa: E402
from grandmaster.services.models import ClientSnapshot  # noqa: E402
from grandmaster.services.workers import Workers  # noqa: E402
from tests.conftest import write_dataset  # noqa: E402
from tests.data.aram.match_raw import ME  # noqa: E402
from tests.data.aram.post_game_raw import history, screen, ten  # noqa: E402
from tests.helpers import FakeClient, wait_for  # noqa: E402

SCREEN, HISTORY = "/lol-end-of-game/v1/eog-stats-block", "/lol-match-history/v1/games/"
SESSION = "/lol-gameflow/v1/session"
LIVE = LiveState("KIWI", 900.0, "", "", 15, (), False)
GAME = ten(p2=dict(damage=95_000, kda=(28, 6, 20)), p7=dict(damage=9_000, kda=(2, 18, 8)))


@pytest.fixture()
def rig(qapp, tmp_path, monkeypatch):
    """假的客户端开着真的端口；``phase`` 像平时轮询那样读一遍客户端。"""
    monkeypatch.setattr(mod, "WAITS_S", (0.02,) * 6)
    client = FakeClient(tmp_path)
    client.routes["/lol-summoner/v1/current-summoner"] = {"puuid": ME}
    settings = Settings()
    settings.save = lambda *a, **k: None
    workers = Workers()
    game = GameWatcher(settings, workers)
    data = DataService(settings, workers, None)
    data.dataset = Dataset.load(write_dataset(tmp_path / "ds"))
    post = mod.PostGame(settings, workers, game, data)
    lcu = LcuClient(LcuCredentials(client.server.server_port, "secret", "http"))

    def phase(name: str | None, live: LiveState | None = None, queue: int = 2400, game_id: int = 77) -> None:
        client.routes[SESSION] = {"gameData": {"gameId": game_id, "queue": {"id": queue}}} if name else None
        game._lcu = lcu if name is not None else None
        snap = ClientSnapshot(live=live)
        if name is not None:
            client.routes["/lol-gameflow/v1/gameflow-phase"] = name
            game._read_client(lcu, snap)
        game.apply(snap)

    post.client, post.phase, post.watcher, post.data_service = client, phase, game, data
    yield post
    post.stop()
    workers.shutdown()
    client.server.shutdown()


def play(rig, **how) -> None:
    rig.phase("ChampSelect", **how)
    rig.phase("InProgress", LIVE if how.get("queue", 2400) == 2400 else None, **how)


def marks(rig) -> dict[str, int]:
    return {g.mark: g.fighter.champion for g in rig.review.grades if g.mark}


def test_reads_the_end_screen_first(rig):
    rig.client.routes[SCREEN] = screen(GAME)
    play(rig)
    assert rig.state == mod.NOTHING and rig.client.sent("GET", SCREEN) == []  # 还在打，不读
    rig.phase("WaitingForStats")
    assert rig.state == mod.READING and rig.review is None
    assert wait_for(lambda: rig.state == mod.DONE)
    assert marks(rig) == {CARRY: 9003, WEAK: 9008} and rig.review.battle.id == 77
    assert rig.client.sent("GET", HISTORY) == [] and rig.client.sent("POST") == []
    before = len(rig.client.calls)
    rig.phase("EndOfGame")
    assert not wait_for(lambda: len(rig.client.sent("GET", SCREEN)) > 1, timeout=0.15) and len(rig.client.calls) <= before + 1


def test_falls_back_to_the_history(rig):
    play(rig)
    rig.client.routes[HISTORY + "77"] = history(GAME)
    rig.phase("WaitingForStats")
    assert wait_for(lambda: rig.state == mod.DONE)
    assert marks(rig) == {CARRY: 9003, WEAK: 9008}


def test_an_unreadable_screen_also_falls_back(rig):
    rig.client.routes[SCREEN] = screen(GAME, teams=[])
    rig.client.routes[HISTORY + "77"] = history(GAME)
    play(rig)
    rig.phase("EndOfGame")
    assert wait_for(lambda: rig.state == mod.DONE) and rig.review.battle.id == 77


def test_keeps_looking_until_it_is_there(rig):
    play(rig)
    rig.phase("WaitingForStats")
    assert wait_for(lambda: len(rig.client.sent("GET", SCREEN)) >= 2) and rig.state == mod.READING
    rig.client.routes[SCREEN] = screen(GAME)
    assert wait_for(lambda: rig.state == mod.DONE)


def test_gives_up_then_tries_once_more_on_the_end_screen(rig):
    play(rig)
    rig.phase("WaitingForStats")
    assert wait_for(lambda: rig.state == mod.FAILED)
    asked = len(rig.client.sent("GET", SCREEN))
    assert asked == len(mod.WAITS_S) and not wait_for(lambda: len(rig.client.sent("GET", SCREEN)) > asked, timeout=0.15)
    assert rig.problem == "结算画面没有数据（404），战绩里也还没有（404）"
    rig.client.routes[SCREEN] = screen(GAME)
    rig.phase("EndOfGame")
    assert wait_for(lambda: rig.state == mod.DONE) and rig.problem == ""


def test_says_when_the_data_makes_no_sense(rig):
    rig.client.routes[SCREEN] = screen(GAME, teams=[])
    rig.client.routes[HISTORY + "77"] = history(GAME, participants=[])
    play(rig)
    rig.phase("WaitingForStats")
    assert wait_for(lambda: rig.state == mod.FAILED)
    assert rig.problem == "结算画面的数据看不懂，战绩也看不懂"


def test_an_older_game_on_the_screen_is_not_this_one(rig):
    """上一局的结算数据还留在客户端里：编号对不上就不要。"""
    rig.client.routes[SCREEN] = screen(GAME, game_id=76)
    play(rig)
    rig.phase("WaitingForStats")
    assert wait_for(lambda: rig.state == mod.FAILED) and rig.review is None
    assert rig.problem == "结算画面上不是这一局，战绩里也还没有（404）"


def test_other_modes_are_left_alone(rig):
    rig.client.routes[SCREEN] = screen(GAME, mode="ARAM")
    play(rig, queue=450)
    for name in ("WaitingForStats", "PreEndOfGame", "EndOfGame"):
        rig.phase(name)
    assert not wait_for(lambda: rig.client.sent("GET", SCREEN), timeout=0.15) and rig.state == mod.NOTHING


def test_opened_on_the_end_screen(rig):
    """打开程序时已经打完了：不知道是哪一局，只认结算画面上写着是海斗的。"""
    rig.client.routes[SCREEN] = screen(GAME)
    rig.phase("EndOfGame")
    assert wait_for(lambda: rig.state == mod.DONE) and rig.review.battle.id == 77


def test_opened_on_the_end_screen_of_another_mode(rig):
    rig.client.routes[SCREEN] = screen(GAME, mode="CLASSIC")
    rig.phase("EndOfGame")
    assert wait_for(lambda: rig.state == mod.FAILED) and rig.review is None
    assert rig.client.sent("GET", HISTORY) == []


def test_client_closed_during_the_game(rig):
    """打的时候客户端关着，打完又开：还记得是哪一局。"""
    rig.client.routes[SCREEN] = screen(GAME, mode="?")
    play(rig)
    rig.phase(None, LIVE)
    rig.phase(None)
    assert rig.state == mod.READING
    rig.phase("EndOfGame")
    assert wait_for(lambda: rig.state == mod.DONE) and rig.review.battle.id == 77


@pytest.mark.parametrize("raw", [screen(GAME, gameEndedInEarlySurrender=True), screen(GAME, seconds=150),
                                 screen(ten(**{f"p{i}": dict(kda=(1, 1, 1)) for i in range(10)}))])
def test_remakes_and_very_short_games_are_skipped(rig, raw):
    rig.client.routes[SCREEN] = raw
    play(rig)
    rig.phase("EndOfGame")
    assert wait_for(lambda: rig.state == mod.SKIPPED) and rig.review is None


@pytest.mark.parametrize("start", ["ChampSelect", "InProgress"])
def test_forgets_when_the_next_game_starts(rig, start):
    rig.client.routes[SCREEN] = screen(GAME)
    play(rig)
    rig.phase("EndOfGame")
    assert wait_for(lambda: rig.state == mod.DONE)
    for name in ("None", "Lobby", "Matchmaking", "ReadyCheck"):  # 排下一局的时候还能看
        rig.phase(name)
        assert rig.review is not None, name
    seen = []
    rig.changed.connect(lambda: seen.append(rig.state))
    rig.phase(start, game_id=78)
    assert rig.review is None and rig._battle is None and seen == [mod.NOTHING]


def test_a_late_answer_does_not_show_up_in_the_next_game(rig):
    import threading

    gate = threading.Event()

    def slow(_query):
        gate.wait(3)
        return screen(GAME)

    rig.client.routes[SCREEN] = slow
    play(rig)
    rig.phase("WaitingForStats")
    assert wait_for(lambda: rig._busy)
    rig.phase("ChampSelect", game_id=78)
    gate.set()
    assert not wait_for(lambda: rig.state != mod.NOTHING, timeout=0.3) and rig.review is None


def test_waits_for_the_item_data(rig):
    """装备资料还没读好时分不清谁出的坦克装：先不评，读好了补上。"""
    data, ds = rig.data_service, rig.data_service.dataset
    data.dataset, told = None, []
    rig.client.routes[SCREEN] = screen(GAME)
    play(rig)
    rig.changed.connect(lambda: told.append(rig.state))
    rig.phase("EndOfGame")
    assert wait_for(lambda: mod.DONE in told) and rig.review is None
    data.dataset = ds
    data.changed.emit(ds)
    assert marks(rig) == {CARRY: 9003, WEAK: 9008}


def test_nothing_is_written_down(rig, tmp_path, monkeypatch):
    from grandmaster import config

    home = tmp_path / "home"
    monkeypatch.setattr(config, "app_data_dir", lambda: home)
    monkeypatch.setattr(config, "app_config_dir", lambda: home)
    rig.client.routes[SCREEN] = screen(GAME)
    play(rig)
    rig.phase("EndOfGame")
    assert wait_for(lambda: rig.state == mod.DONE)
    assert not home.exists() and "玩家" not in repr(rig.review)
