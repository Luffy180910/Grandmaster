"""自己的海斗战绩什么时候读：连上客户端、打完一局各读一次，只读自己的。"""

import time

import pytest

pytest.importorskip("PySide6")

from grandmaster.config import Settings  # noqa: E402
from grandmaster.game.lcu import LcuClient, LcuCredentials  # noqa: E402
from grandmaster.services.aram import my_record as mod  # noqa: E402
from grandmaster.services.game_watcher import GameWatcher  # noqa: E402
from grandmaster.services.models import ClientSnapshot  # noqa: E402
from grandmaster.services.workers import Workers  # noqa: E402
from tests.data.aram.match_raw import ME, match, payload  # noqa: E402
from tests.helpers import FakeClient, wait_for  # noqa: E402

DAY = 86_400.0
SUMMONER, MATCHES = "/lol-summoner/v1/current-summoner", f"/lol-match-history/v1/products/lol/{ME}/matches"


@pytest.fixture()
def rig(qapp, tmp_path, monkeypatch):
    """假的客户端开着真的端口；客户端状态直接喂。等的时间都缩短。"""
    monkeypatch.setattr(mod, "AFTER_CONNECT_S", (0.02, 0.5))
    monkeypatch.setattr(mod, "AFTER_GAME_S", (0.02, 0.05, 0.5, 0.5))
    client = FakeClient(tmp_path)
    client.routes[SUMMONER] = {"puuid": ME, "gameName": "我"}
    client.routes[MATCHES] = payload(match(1, 1), match(2, 2))
    workers = Workers()
    game = GameWatcher(Settings(), workers)
    record = mod.MyRecord(game.settings, workers, game, path=tmp_path / "record.json")

    def phase(name: str | None, queue: int = 2400) -> None:
        on = name is not None
        game._lcu = LcuClient(LcuCredentials(client.server.server_port, "secret", "http")) if on else None
        game.apply(ClientSnapshot(lcu_connected=on, phase=name, queue_id=queue if on else None))

    record.client, record.phase = client, phase
    yield record
    record.stop()
    workers.shutdown()
    client.server.shutdown()


def ids(record) -> list[int]:
    return [int(g.id) for g in record.games]


def settled(record) -> bool:
    return not record.reading and not record._timer.isActive()


def test_reads_once_after_connecting(rig):
    seen = []
    rig.changed.connect(lambda: seen.append(rig.status))
    assert rig.status == mod.OFFLINE and rig.games == []
    rig.phase("None")
    assert wait_for(lambda: ids(rig) == [2, 1]) and settled(rig)
    assert "正在读战绩" in seen and rig.status == "每打完一局自动记一次"
    asked = len(rig.client.calls)
    for name in ("Lobby", "Matchmaking", "ChampSelect", "Lobby"):
        rig.phase(name)
    assert not wait_for(lambda: len(rig.client.calls) > asked, timeout=0.3)  # 连着的时候不会反复读
    assert all(path.startswith((SUMMONER, MATCHES)) for _m, path, _a in rig.client.calls)
    assert rig.client.sent("POST") == []


def test_waits_for_the_game_that_just_ended(rig):
    rig.phase("None")
    assert wait_for(lambda: settled(rig) and rig.games)
    before = len(rig.client.sent("GET", MATCHES))
    rig.phase("InProgress")
    rig.phase("WaitingForStats")
    assert wait_for(lambda: len(rig.client.sent("GET", MATCHES)) >= before + 2)  # 还没进战绩，隔一会儿再看
    rig.client.routes[MATCHES] = payload(match(1, 1), match(2, 2), match(3, 3, win=False))
    assert wait_for(lambda: ids(rig) == [3, 2, 1]) and settled(rig)


def test_gives_up_after_a_few_tries(rig):
    rig.phase("InProgress")
    rig.phase("EndOfGame")
    rig.client.routes[MATCHES] = payload()
    assert wait_for(lambda: len(rig.client.sent("GET", MATCHES)) == len(mod.AFTER_GAME_S) and settled(rig))
    assert not wait_for(lambda: len(rig.client.sent("GET", MATCHES)) > len(mod.AFTER_GAME_S), timeout=0.3)


def test_other_modes_do_not_trigger_a_read(rig):
    rig.phase("InProgress", queue=420)
    rig.phase("EndOfGame", queue=420)
    assert not wait_for(lambda: rig.client.calls, timeout=0.3)


def test_tells_what_went_wrong_and_tries_again(rig):
    del rig.client.routes[SUMMONER]
    rig.phase("None")
    assert wait_for(lambda: "没有给战绩" in rig.status)
    rig.client.routes[SUMMONER] = {"puuid": ME}  # 登录好了
    assert wait_for(lambda: ids(rig) == [2, 1]) and rig.status == "每打完一局自动记一次"


def test_client_closing_in_the_middle_is_not_fatal(rig):
    rig.phase("None")
    assert wait_for(lambda: settled(rig) and rig.games)
    rig.client.server.shutdown()
    rig.client.server.server_close()
    rig.read(everything=True)
    assert wait_for(lambda: "读战绩出错" in rig.status and not rig.reading) and ids(rig) == [2, 1]
    rig.phase(None)
    rig.read()
    assert rig.status == mod.OFFLINE and not rig.reading and ids(rig) == [2, 1]


def test_clearing_starts_over_from_now(rig):
    rig.phase("None")
    assert wait_for(lambda: settled(rig) and rig.games)
    rig.clear()
    assert rig.games == []
    rig.read()
    assert wait_for(lambda: settled(rig)) and rig.games == []  # 平时不会又把旧的读回来
    today = match(9, time.time() / DAY + 0.01)
    rig.client.routes[MATCHES] = payload(match(1, 1), match(2, 2), today)
    rig.read()
    assert wait_for(lambda: ids(rig) == [9])
    rig.read(everything=True)  # 自己点「重新读战绩」才找回来
    assert wait_for(lambda: ids(rig) == [9, 2, 1])


def test_says_when_the_record_cannot_be_saved(rig):
    rig.store.unsaved = "拒绝访问"
    assert rig.status == "记录没能写进文件：拒绝访问"


def test_slow_history_does_not_block_reading_the_client(rig):
    """客户端取战绩有时要好几秒，这时候选人、阵亡照样要马上看到。"""
    rig.client.routes[SUMMONER] = lambda _query: time.sleep(0.6) or {"puuid": ME}
    rig.phase("None")
    assert wait_for(lambda: rig.reading)
    start = time.time()
    rig.workers.poll.submit(lambda: None).result(timeout=0.4)
    assert time.time() - start < 0.4 and rig.reading
    assert wait_for(lambda: ids(rig) == [2, 1])
