"""自动接受对局：默认关闭；倒数时能取消；自己点过的以自己点的为准；同一次只接受一回。"""

import base64
import json
import os
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

pytest.importorskip("PySide6")

from hexaram.config import Settings  # noqa: E402
from hexaram.game.lcu import ReadyCheck  # noqa: E402
from hexaram.services import auto_accept as mod  # noqa: E402
from hexaram.services.auto_accept import AcceptState, AutoAccept, countdown  # noqa: E402
from hexaram.services.game_watcher import GameWatcher  # noqa: E402
from hexaram.services.models import ClientSnapshot  # noqa: E402
from hexaram.services.workers import Workers  # noqa: E402

WAITING = ReadyCheck("InProgress", "None")


class Rig:
    """不连客户端：直接喂客户端状态，手动拨倒数的钟，记下有没有去接受。"""

    def __init__(self, on: bool = True) -> None:
        self.settings = Settings(auto_accept=on)
        self.workers = Workers()
        self.game = GameWatcher(self.settings, self.workers)
        self.auto = AutoAccept(self.settings, self.game)
        self.sent, self.seen = [], []
        self.game.accept_ready_check = lambda: self.sent.append(1)
        self.auto.changed.connect(self.seen.append)

    def client(self, phase: str | None, check: ReadyCheck | None = None) -> None:
        self.game.apply(ClientSnapshot(lcu_connected=phase is not None, phase=phase, queue_id=2400, ready_check=check))

    def found(self, check: ReadyCheck = WAITING) -> None:
        self.client("ReadyCheck", check)

    def seconds(self, n: int) -> None:
        for _ in range(n):
            if self.auto._timer.isActive():
                self.auto._tick()


@pytest.fixture()
def rig(qapp):
    made = []

    def make(on: bool = True) -> Rig:
        made.append(Rig(on))
        return made[-1]

    yield make
    for r in made:
        r.auto.stop()
        r.workers.shutdown()


def left(*seconds: int) -> list:
    return [AcceptState(left=s) for s in seconds]


def test_off_unless_the_player_turns_it_on(rig):
    assert Settings().auto_accept is False
    r = rig(on=False)
    for _ in range(3):
        r.found()
        r.seconds(10)
    assert r.sent == [] and r.seen == []


def test_counts_down_then_accepts_once_per_match(rig):
    r = rig()
    r.client("Matchmaking")
    r.found()
    r.seconds(4)
    assert r.seen == left(5, 4, 3, 2, 1) and r.sent == []
    r.found()  # 倒数的时候还在一直读客户端，不能重新数
    r.seconds(1)
    assert r.sent == [1] and r.seen[-1] is None
    for check in (WAITING, ReadyCheck("InProgress", "Accepted"), ReadyCheck("EveryoneReady", "Accepted")):
        r.found(check)
        r.seconds(10)
    assert r.sent == [1]  # 等别人确认的时候不再点

    r.client("Matchmaking")  # 有人没接受，重新排队，又找到一局
    r.found()
    r.seconds(5)
    assert r.sent == [1, 1]


def test_cancel_holds_for_this_match_only(rig):
    r = rig()
    r.found()
    r.seconds(2)
    r.auto.cancel()
    assert r.seen[-1] is None
    r.found()
    r.client(None)  # 断开一下又连上，还是同一个确认框
    r.found()
    r.seconds(10)
    assert r.sent == [] and r.seen[-1] is None

    r.client("Lobby")
    r.found()
    r.seconds(5)
    assert r.sent == [1]


@pytest.mark.parametrize("response", ["Accepted", "Declined"])
def test_own_click_in_the_client_wins(rig, response):
    r = rig()
    r.found()
    r.seconds(2)
    r.found(ReadyCheck("InProgress", response))
    assert r.seen[-1] is None
    r.seconds(10)
    assert r.sent == []


@pytest.mark.parametrize("phase", ["Matchmaking", "Lobby", "ChampSelect", "None", None])
def test_stops_when_the_ready_check_is_gone(rig, phase):
    r = rig()
    r.found()
    r.seconds(3)
    r.client(phase)
    assert r.seen[-1] is None
    r.seconds(10)
    assert r.sent == []


def test_switching_off_while_counting_stops_it(rig):
    r = rig()
    r.found()
    r.seconds(2)
    r.settings.auto_accept = False
    r.seconds(10)
    assert r.sent == [] and r.seen[-1] is None


def test_failure_is_shown_until_the_ready_check_ends(rig):
    r = rig()
    r.found()
    r.seconds(5)
    r.game.accepted.emit(False)
    assert r.seen[-1] == AcceptState(failed=True)
    r.found()
    assert r.seen[-1] == AcceptState(failed=True)  # 还没点，一直提醒
    r.found(ReadyCheck("InProgress", "Accepted"))
    assert r.seen[-1] is None
    r.client("ChampSelect")
    r.game.accepted.emit(False)  # 结果来晚了，确认框早就没了
    assert r.seen[-1] is None


def test_countdown_is_shorter_when_noticed_late():
    assert [countdown(s) for s in (0, 1.4, 3.5, 6.2, 7.9, 30)] == [5, 5, 4, 1, 1, 1]


# ====================================================================== 连一个假的客户端，走一遍真的请求
class FakeClient:
    """本机上的假客户端，只有自动接受用得到的几个接口。"""

    def __init__(self, folder) -> None:
        self.phase = "Matchmaking"
        self.check: dict | None = None
        self.calls: list[tuple[str, str, str | None]] = []  # 方法、地址、验证信息
        self.accept_status = 204
        outer = self

        class Handler(BaseHTTPRequestHandler):
            def answer(self, status: int, body=None) -> None:
                outer.calls.append((self.command, self.path, self.headers.get("Authorization")))
                data = b"" if body is None else json.dumps(body).encode()
                self.send_response(status)
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

            def do_GET(self) -> None:  # noqa: N802
                body = {"/lol-gameflow/v1/gameflow-phase": outer.phase, mod_path: outer.check}.get(self.path)
                self.answer(404 if body is None else 200, body)

            def do_POST(self) -> None:  # noqa: N802
                if self.path == mod_path + "/accept" and outer.accept_status < 400:
                    outer.check = {**outer.check, "playerResponse": "Accepted"}
                self.answer(outer.accept_status)

            def log_message(self, *args) -> None:
                pass

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        (folder / "lockfile").write_text(f"LeagueClient:{os.getpid()}:{self.server.server_port}:secret:http", encoding="utf-8")

    def find_match(self) -> None:
        self.check = {"state": "InProgress", "playerResponse": "None", "timer": 0.5, "declinerIds": []}
        self.phase = "ReadyCheck"

    @property
    def posts(self) -> list[str]:
        return [path for method, path, _auth in self.calls if method != "GET"]


mod_path = "/lol-matchmaking/v1/ready-check"


@pytest.fixture()
def live(qapp, tmp_path, monkeypatch):
    """真的轮询、真的请求，只是客户端是假的；倒数缩短到 1 秒。"""
    monkeypatch.setattr(mod, "COUNTDOWN_S", 1)
    client = FakeClient(tmp_path)
    settings = Settings(extra_lockfile_dirs=[str(tmp_path)])
    workers = Workers()
    game = GameWatcher(settings, workers)
    auto = AutoAccept(settings, game)
    yield client, settings, game, auto
    game.stop()
    auto.stop()
    workers.shutdown()
    client.server.shutdown()


def test_accepts_through_the_client(live):
    from tests.helpers import wait_for

    client, settings, game, auto = live
    settings.auto_accept = True
    seen = []
    auto.changed.connect(seen.append)
    game.start()
    assert wait_for(lambda: game.snapshot.phase == "Matchmaking")
    client.find_match()
    assert wait_for(lambda: client.posts)
    assert client.posts == [mod_path + "/accept"]
    assert client.calls[-1][2] == "Basic " + base64.b64encode(b"riot:secret").decode()
    assert not wait_for(lambda: len(client.posts) > 1, timeout=1.5)
    assert seen == [AcceptState(left=1), None]


def test_does_not_touch_the_ready_check_when_off(live):
    from tests.helpers import wait_for

    client, settings, game, auto = live
    client.find_match()
    game.start()
    assert wait_for(lambda: game.snapshot.phase == "ReadyCheck")
    assert not wait_for(lambda: any(path.startswith(mod_path) for _m, path, _a in client.calls), timeout=2.5)


def test_declining_at_the_last_moment_is_respected(live):
    """倒数完才拒绝、程序还没读到：发之前再看一眼，不替玩家改主意。"""
    from tests.helpers import wait_for

    client, settings, game, auto = live
    settings.auto_accept = True
    results = []
    game.accepted.connect(results.append)
    client.find_match()
    game.start()
    assert wait_for(lambda: auto.state is not None)
    game.stop()
    client.check["playerResponse"] = "Declined"
    assert wait_for(lambda: results)
    assert results == [True] and client.posts == []


def test_says_so_when_the_client_refuses(live):
    from tests.helpers import wait_for

    client, settings, game, auto = live
    settings.auto_accept = True
    client.accept_status = 500
    client.find_match()
    game.start()
    assert wait_for(lambda: auto.state == AcceptState(failed=True))
    client.phase = "Matchmaking"
    assert wait_for(lambda: auto.state is None)
    assert client.posts == [mod_path + "/accept"]  # 失败了不反复点
