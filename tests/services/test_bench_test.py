"""替补席测试：只在自定义房间里能点；点一下只发一次；英雄真的变了才算换到。"""

import pytest

pytest.importorskip("PySide6")

from hexaram.config import Settings  # noqa: E402
from hexaram.game.lcu import LcuClient, LcuCredentials  # noqa: E402
from hexaram.services import bench_test as mod  # noqa: E402
from hexaram.services.game_watcher import GameWatcher  # noqa: E402
from hexaram.services.models import ClientSnapshot  # noqa: E402
from hexaram.services.workers import Workers  # noqa: E402
from tests.helpers import FakeClient, wait_for  # noqa: E402

SWAP = "/lol-champ-select/v1/session/bench/swap/"
SELECTING = ClientSnapshot(lcu_connected=True, phase="ChampSelect")


class Room:
    """假的自定义房间。``holds``：冷却归服务器管，提前发过去回应成功、英雄不动（国服 2026-12 有人碰到过）。"""

    def __init__(self, client: FakeClient) -> None:
        self.mine, self.bench, self.phase, self.custom, self.holds = 1, [22, 99], "BAN_PICK", True, False
        client.routes["/lol-gameflow/v1/session"] = lambda _q: {
            "phase": "ChampSelect",
            "gameData": {"isCustomGame": self.custom, "queue": {"id": 3270 if self.custom else 2400,
                                                                "category": "Custom" if self.custom else "PvP"}}}
        client.routes["/lol-champ-select/v1/session"] = lambda _q: {
            "localPlayerCellId": 0, "myTeam": [{"cellId": 0, "championId": self.mine}], "benchEnabled": True,
            "benchChampions": [{"championId": c} for c in self.bench], "timer": {"phase": self.phase}}
        client.on_post = self.swap

    def swap(self, path: str) -> int:
        wanted = int(path.removeprefix(SWAP))
        if wanted not in self.bench:
            return 500
        if not self.holds:
            self.bench[self.bench.index(wanted)], self.mine = self.mine, wanted
        return 204


@pytest.fixture()
def rig(qapp, tmp_path, monkeypatch):
    clock = [100.0]
    monkeypatch.setattr(mod.time, "monotonic", lambda: clock[0])
    monkeypatch.setattr(mod, "LOOK_MS", 10)
    monkeypatch.setattr(mod, "SLOW_MS", 10)
    client = FakeClient(tmp_path)
    settings, workers = Settings(), Workers()
    game = GameWatcher(settings, workers)
    game._lcu = LcuClient(LcuCredentials(client.server.server_port, "secret", "http"))
    test = mod.BenchTest(workers, game)
    test.client, test.room, test.clock = client, Room(client), clock
    yield test
    test.stop()
    workers.shutdown()
    client.server.shutdown()


def enter(rig) -> None:
    rig.game.apply(SELECTING)
    assert wait_for(lambda: rig.session is not None)


def posted(rig) -> list[str]:
    return [path for path, _body in rig.client.posted]


def test_one_click_one_request(rig):
    enter(rig)
    assert rig.custom is True and rig.session.bench_champion_ids == (22, 99)
    rig.clock[0] += 0.4
    rig.swap(99)
    assert wait_for(lambda: rig.tries[0].over)
    t = rig.tries[0]
    assert posted(rig) == [SWAP + "99"] and (t.champion, t.reply.status, t.landed_ms) == (99, 204, 0)
    assert t.cooling == pytest.approx(2.6)  # 冷却还没过就发了，没有等
    assert wait_for(lambda: rig.session.my_champion_id == 99) and rig.session.bench_champion_ids == (22, 1)
    assert not wait_for(lambda: len(posted(rig)) > 1, timeout=0.2)


def test_looks_right_after_the_answer(rig, monkeypatch):
    """回应一到就去看换到没有，不等下一次定时：不然换到要多久量不准。"""
    enter(rig)
    monkeypatch.setattr(mod, "LOOK_MS", 60_000)
    wait_for(lambda: rig._timer.interval() == 60_000 and not rig._busy)
    rig.swap(99)
    assert wait_for(lambda: rig.tries[0].landed_ms is not None)


def test_an_ok_answer_is_not_a_swap(rig):
    """回应成功、英雄没动：等够时间才算没换到，中间不会自己再发。"""
    rig.room.holds = True
    enter(rig)
    rig.swap(22)
    assert wait_for(lambda: rig.tries[0].reply is not None) and rig.tries[0].reply.status == 204
    rig.clock[0] += mod.WAIT_S - 0.1
    assert not wait_for(lambda: rig.tries[0].over, timeout=0.2)
    rig.clock[0] += 0.2
    assert wait_for(lambda: rig.tries[0].over) and rig.tries[0].landed_ms is None
    assert posted(rig) == [SWAP + "22"]


def test_nothing_is_sent_in_a_matched_game(rig):
    rig.room.custom = False
    enter(rig)
    assert rig.custom is False
    rig.swap(99)
    assert rig.tries == [] and not wait_for(lambda: posted(rig), timeout=0.2)


def test_asks_again_right_before_sending(rig):
    """页面上还写着自定义房间，实际已经进了匹配到的那一局：发之前再问一次，拦下来。"""
    enter(rig)
    rig._timer.stop()
    rig.room.custom = False
    rig.swap(99)
    assert wait_for(lambda: rig.tries[0].over) and rig.tries[0].reply.sent is False and posted(rig) == []


def test_refused_and_disconnected(rig):
    enter(rig)
    rig.client.on_post = lambda path: 500
    rig.swap(99)
    assert wait_for(lambda: rig.tries[0].over) and rig.tries[0].reply == mod.SwapReply(True, 500)
    rig.swap(12345)  # 不在替补席上的点不了
    assert len(rig.tries) == 1
    rig._timer.stop()
    wait_for(lambda: not rig._busy)
    rig.client.server.server_close()
    rig.client.server.shutdown()
    rig._lcu = None
    rig.swap(22)
    assert wait_for(lambda: rig.tries[0].over) and rig.tries[0].reply.sent is False and rig.tries[0].reply.message


def test_cooldown_starts_when_it_lands_on_the_bench(rig):
    enter(rig)
    assert rig.cooling(22) == mod.COOLDOWN_S and rig.cooling(777) == 0
    rig.clock[0] += 1.0
    rig.room.bench.append(55)
    assert wait_for(lambda: 55 in rig.session.bench_champion_ids)
    assert (rig.cooling(22), rig.cooling(55)) == (pytest.approx(2.0), pytest.approx(3.0))
    rig.clock[0] += 2.5
    assert rig.cooling(22) == 0 and rig.cooling(55) == pytest.approx(0.5)
    rig.room.phase = mod.FINAL  # 进入最后阶段，整个替补席重新算
    assert wait_for(lambda: rig.session.phase == mod.FINAL) and rig.cooling(22) == rig.cooling(55) == mod.COOLDOWN_S
    rig.clock[0] += 1.0
    wait_for(lambda: False, timeout=0.1)
    assert rig.cooling(22) == pytest.approx(2.0)  # 只重新算一次


def test_only_works_while_selecting(rig):
    assert not rig._timer.isActive()
    enter(rig)
    rig.swap(99)
    assert wait_for(lambda: rig.tries[0].over)
    rig.game.apply(ClientSnapshot(lcu_connected=True, phase="InProgress"))
    assert rig.custom is rig.session is None and not rig._timer.isActive()
    assert len(rig.tries) == 1  # 结果留着，进了游戏还能看
    rig.swap(99)
    assert len(rig.tries) == 1


def test_keeps_only_the_latest(rig):
    rig.room.holds = True
    enter(rig)
    for _ in range(mod.KEEP + 3):
        rig.swap(99)
    assert len(rig.tries) == mod.KEEP
    assert wait_for(lambda: len(posted(rig)) == mod.KEEP + 3 and all(t.reply for t in rig.tries))


def test_not_in_the_public_version(qapp, monkeypatch):
    """正式版里不看、不发，也没有这一页。"""
    from hexaram import version

    for name, allowed in (("0.24.30", False), ("0.24.30-trial.131", True), (version.FROM_SOURCE, True)):
        monkeypatch.setattr(version, "app_version", lambda name=name: name)
        assert version.for_testing() is allowed, name
    monkeypatch.setattr(mod, "for_testing", lambda: False)
    workers = Workers()
    game = GameWatcher(Settings(), workers)
    test = mod.BenchTest(workers, game)
    game.apply(SELECTING)
    assert not test._timer.isActive()
    test.swap(99)
    assert test.tries == []
    workers.shutdown()
