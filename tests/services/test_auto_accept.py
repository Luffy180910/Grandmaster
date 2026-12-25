"""自动接受对局：默认关闭；打开后找到对局就接受；自己点过的以自己点的为准。"""

import base64

import pytest

pytest.importorskip("PySide6")

from grandmaster.config import Settings  # noqa: E402
from grandmaster.services import game_watcher as mod  # noqa: E402
from grandmaster.services.workers import Workers  # noqa: E402
from tests.helpers import FakeClient, wait_for  # noqa: E402

PHASE, CHECK = "/lol-gameflow/v1/gameflow-phase", "/lol-matchmaking/v1/ready-check"


@pytest.fixture()
def live(qapp, tmp_path, monkeypatch):
    """真的轮询、真的请求，只是客户端是假的；读得勤一点，不用等那么久。"""
    monkeypatch.setattr(mod, "POLL_IDLE_MS", 50)
    client = FakeClient(tmp_path)
    client.routes[PHASE] = "Matchmaking"

    def accept(path: str) -> int:
        client.routes[CHECK] = {**client.routes[CHECK], "playerResponse": "Accepted"}
        return 204

    client.on_post = accept
    settings = Settings(extra_lockfile_dirs=[str(tmp_path)], auto_accept=True)
    workers = Workers()
    game = mod.GameWatcher(settings, workers)
    yield client, settings, game
    game.stop()
    workers.shutdown()
    client.server.shutdown()


def find_match(client, response: str = "None") -> None:
    client.routes[CHECK] = {"state": "InProgress", "playerResponse": response, "timer": 0.5, "declinerIds": []}
    client.routes[PHASE] = "ReadyCheck"


def test_off_by_default():
    assert Settings().auto_accept is False


def test_accepts_every_match_once(live):
    client, _settings, game = live
    game.start()
    assert wait_for(lambda: game.snapshot.phase == "Matchmaking") and client.sent("POST") == []
    find_match(client)
    assert wait_for(lambda: client.sent("POST"))
    assert client.sent("POST") == [CHECK + "/accept"]
    assert client.calls[-1][2] == "Basic " + base64.b64encode(b"riot:secret").decode()
    assert not wait_for(lambda: len(client.sent("POST")) > 1, timeout=0.5)  # 接受过了，不再点
    client.routes[PHASE] = "Matchmaking"  # 有人没接，继续排
    assert wait_for(lambda: game.snapshot.phase == "Matchmaking")
    find_match(client)
    assert wait_for(lambda: len(client.sent("POST")) == 2)


def test_does_not_touch_the_ready_check_when_off(live):
    client, settings, game = live
    settings.auto_accept = False
    find_match(client)
    game.start()
    assert wait_for(lambda: game.snapshot.phase == "ReadyCheck")
    assert not wait_for(lambda: any(CHECK in path for _m, path, _a in client.calls), timeout=0.5)


@pytest.mark.parametrize("answer", ["Declined", "Accepted"])
def test_my_own_answer_wins(live, answer):
    client, _settings, game = live
    find_match(client, answer)
    game.start()
    assert wait_for(lambda: len(client.sent("GET", CHECK)) >= 3)
    assert client.sent("POST") == []


def test_tries_again_when_the_client_refuses(live):
    client, _settings, game = live
    ok, client.on_post = client.on_post, lambda path: 500
    find_match(client)
    game.start()
    assert wait_for(lambda: len(client.sent("POST")) >= 2)
    assert game.snapshot.lcu_connected  # 只是没接受成功，不当作断开
    client.on_post = ok
    assert wait_for(lambda: client.routes[CHECK]["playerResponse"] == "Accepted")
