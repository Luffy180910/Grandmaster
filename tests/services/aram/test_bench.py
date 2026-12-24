"""替补席：只在自定义房间里能点；冷却中的点了也马上换，没换到就接着试；英雄真的变了才算换到。"""

import threading
import time

import pytest

pytest.importorskip("PySide6")

from grandmaster.config import Settings  # noqa: E402
from grandmaster.game.lcu import LcuClient, LcuCredentials, SwapReply  # noqa: E402
from grandmaster.services.aram import bench as mod  # noqa: E402
from grandmaster.services.game_watcher import GameWatcher  # noqa: E402
from grandmaster.services.models import ClientSnapshot  # noqa: E402
from grandmaster.services.workers import Workers  # noqa: E402
from tests.helpers import FakeClient  # noqa: E402

SESSION, SWAP = "/lol-champ-select/v1/session", "/lol-champ-select/v1/session/bench/swap/"
SELECTING = ClientSnapshot(lcu_connected=True, phase="ChampSelect")
FIRST = "BAN_PICK"  # 初选


class Room:
    """假的自定义房间。那三秒只是客户端界面上的，直接换就换到（国服的自定义房间就是这样）；初选还没结束时回应成功、英雄不动。

    ``strict``：服务器也在等那三秒。没有碰到过，不过碰到了也要换得成。要等的几种照英雄联盟维基写的来。
    """

    def __init__(self, client: FakeClient, clock: list[float]) -> None:
        self.clock, self.mine, self.bench, self.custom = clock, 1, [22, 99], True
        self.asked: list[tuple[float, int]] = []  # 开始以后第几秒、要换哪个
        self.locks: dict[int, float] = {}
        self.strict = False
        self.begin(FIRST)
        client.routes["/lol-gameflow/v1/session"] = lambda _q: {
            "phase": "ChampSelect",
            "gameData": {"isCustomGame": self.custom, "queue": {"id": 3270 if self.custom else 2400,
                                                                "category": "Custom" if self.custom else "PvP"}}}
        client.routes[SESSION] = lambda _q: {
            "localPlayerCellId": 0, "myTeam": [{"cellId": 0, "championId": self.mine}], "benchEnabled": True,
            "benchChampions": [{"championId": c} for c in self.bench],
            "timer": {"phase": self.phase}}
        client.on_post = self.swap

    def begin(self, phase: str, ago: float = 0.0) -> None:
        self.phase = phase
        self.free = self.clock[0] - ago + 3.0  # 整个替补席什么时候能换

    def put(self, champion: int) -> None:
        """队友换下来一个。"""
        self.bench.append(champion)
        self.locks[champion] = self.clock[0] + 3.0

    def swap(self, path: str) -> int:
        now, wanted = self.clock[0], int(path.removeprefix(SWAP))
        self.asked.append((round(now - 100, 2), wanted))
        if wanted not in self.bench:
            return 500
        if self.phase == mod.FINAL and (not self.strict or now >= max(self.free, self.locks.get(wanted, 0))):
            self.bench[self.bench.index(wanted)], self.mine = self.mine, wanted
            self.free = now + 3.0  # 自己刚换过，也要等
        return 204


@pytest.fixture()
def rig(qapp, tmp_path, monkeypatch):
    clock, looks = [100.0], []
    monkeypatch.setattr(mod.time, "monotonic", lambda: clock[0])
    for name in ("LOOK_MS", "WAIT_MS", "SLOW_MS"):
        monkeypatch.setattr(mod, name, 1)
    on_look = mod.Bench._on_look
    monkeypatch.setattr(mod.Bench, "_on_look", lambda self, *a: (on_look(self, *a), looks.append(a[2])))
    client = FakeClient(tmp_path)
    settings, workers = Settings(), Workers()
    game = GameWatcher(settings, workers)
    game._lcu = LcuClient(LcuCredentials(client.server.server_port, "secret", "http"))
    test = mod.Bench(workers, game)
    test.client, test.room, test.clock, test.looks = client, Room(client, clock), clock, looks
    yield test
    test.stop()
    workers.shutdown()
    client.server.shutdown()


def until(condition, timeout: float = 5.0) -> bool:
    from PySide6.QtWidgets import QApplication

    end = time.time() + timeout
    while time.time() < end:
        QApplication.processEvents()
        if condition():
            return True
        time.sleep(0.001)
    return False


def calm(rig) -> bool:
    """这一刻该看的看过了，该试的也试完了。"""
    return until(lambda: rig.looks and rig.looks[-1] >= rig.clock[0] and not rig._asking and not rig._busy)


def tick(rig, seconds: float, step: float = 0.05) -> None:
    for _ in range(round(seconds / step)):
        rig.clock[0] = round(rig.clock[0] + step, 3)
        assert calm(rig)


def click(rig, champion: int) -> None:
    """点一下，等马上试的那一次有了结果。"""
    rig.swap(champion)
    assert calm(rig)


def enter(rig, phase: str = mod.FINAL) -> None:
    """进选人。先是初选，然后马上进最后阶段。"""
    rig.game.apply(SELECTING)
    assert until(lambda: rig.session is not None)
    if phase == mod.FINAL and rig.room.phase == FIRST:
        rig.clock[0] += 0.01
        rig.room.begin(phase)
        assert calm(rig)


def test_when_to_try():
    """刚点先试一次；冷却中隔一秒试一次；快结束时开始勤起来，结束一会儿以后再慢下来。"""
    tried, last = [], mod.NEVER
    for k in range(700):
        if mod.due(k / 100, last, opens=3.0):
            tried.append(k / 100)
            last = k / 100
    assert tried[:4] == [0.0, 1.0, 2.0, 2.7]
    gaps = [(at, round(b - at, 2)) for at, b in zip(tried, tried[1:])]
    assert all(0.15 <= gap <= 0.17 for at, gap in gaps if 2.7 <= at < 4.3) and gaps[-1][1] >= 1.0
    assert len(tried) < mod.MOST


def test_a_cooling_one_is_taken_at_once(rig):
    """最平常的情况：冷却还没过就点，一次就换到，换下来的马上又能换回来。"""
    enter(rig)
    assert rig.custom is True and rig.session.bench_champion_ids == (22, 99)
    tick(rig, 0.4)
    click(rig, 99)
    t = rig.tries[0]
    assert (t.end, t.times, t.early) == (mod.LANDED, 1, False) and t.cooling == pytest.approx(2.6)
    assert rig.want is None and rig.session.my_champion_id == 99 and rig.session.bench_champion_ids == (22, 1)
    click(rig, 1)
    assert rig.session.my_champion_id == 1 and rig.room.asked == [(0.41, 99), (0.41, 1)]
    tick(rig, 4.0, 0.2)
    assert len(rig.room.asked) == 2  # 换到以后不再发


def test_when_the_server_waits_too(rig):
    """服务器也在等那三秒：回应成功、英雄不动，接着试，一结束就换到。"""
    rig.room.strict = True
    enter(rig)
    tick(rig, 0.4)
    click(rig, 99)
    t = rig.want
    tick(rig, 2.5)
    assert t.end == "" and t.reply == SwapReply(True, 204) and rig.session.my_champion_id == 1
    tick(rig, 0.4)
    assert t.end == mod.LANDED and rig.session.my_champion_id == 99
    assert 2.6 <= t.took <= 2.8 and t.times == len(rig.room.asked) <= 8 and {c for _at, c in rig.room.asked} == {99}
    tick(rig, 2.0)
    assert len(rig.room.asked) == t.times


def test_a_free_one_is_taken_at_once(rig):
    enter(rig)
    tick(rig, 3.5)
    click(rig, 22)
    t = rig.tries[0]
    assert (t.end, t.times, t.cooling, t.took) == (mod.LANDED, 1, 0, 0)


def test_after_a_swap_everything_waits_again(rig):
    """自己换过一次以后，客户端上换下来的和别的都要等三秒。"""
    rig.room.strict = True
    enter(rig)
    tick(rig, 3.5)
    click(rig, 22)
    assert rig.session.bench_champion_ids == (1, 99) and rig.cooling(1) == rig.cooling(99) == mod.COOLDOWN_S
    click(rig, 99)
    tick(rig, 2.9)
    assert rig.want.champion == 99
    tick(rig, 0.4)
    assert rig.tries[0].end == mod.LANDED and 3.0 <= rig.tries[0].took <= 3.2


def test_each_one_has_its_own_cooldown(rig):
    rig.room.strict = True
    enter(rig)
    assert rig.cooling(22) == mod.COOLDOWN_S
    tick(rig, 5.0, 0.5)
    rig.room.put(55)
    tick(rig, 0.05)
    assert rig.cooling(22) == 0 and rig.cooling(55) == pytest.approx(3.0)
    click(rig, 55)
    tick(rig, 3.3)
    assert rig.tries[0].end == mod.LANDED and 2.9 <= rig.tries[0].took <= 3.2


def test_waits_for_the_first_picks(rig):
    """初选还没结束就点了：隔一秒试一次，不放弃；最后阶段一开始马上换。"""
    enter(rig, FIRST)
    tick(rig, 1.0, 0.5)
    click(rig, 99)
    t = rig.want
    tick(rig, 12.0, 0.25)
    assert t.early and rig.want is t and t.times <= 13
    tick(rig, 0.1)  # 刚试过不久
    sent = len(rig.room.asked)
    rig.room.begin(mod.FINAL)
    tick(rig, 0.05)
    assert t.end == mod.LANDED and len(rig.room.asked) == sent + 1  # 不用等下一次


def test_waits_for_the_first_picks_and_the_server(rig):
    rig.room.strict = True
    enter(rig, FIRST)
    click(rig, 99)
    tick(rig, 10.0, 0.25)
    rig.room.begin(mod.FINAL)
    tick(rig, 0.05)
    assert rig.cooling(99) == pytest.approx(3.0)
    tick(rig, 2.7)
    assert rig.want is not None
    tick(rig, 0.4)
    assert rig.tries[0].end == mod.LANDED and rig.tries[0].times <= 24


def test_opened_in_the_middle(rig):
    """选到一半才打开助手，不知道冷却什么时候开始的：照样一点就换。"""
    rig.room.strict = True
    rig.room.begin(mod.FINAL, ago=10.0)
    enter(rig)
    tick(rig, 0.5)
    assert rig.cooling(22) == pytest.approx(2.5)
    click(rig, 22)
    assert (rig.tries[0].end, rig.tries[0].times) == (mod.LANDED, 1)


def test_a_free_one_that_does_not_move(rig):
    """冷却早就过了，点了却没换到（比如队友刚好也在换）：从点的时候起勤快地再试几次，不是马上放弃。"""
    rig.room.strict = True
    enter(rig)
    tick(rig, 20.0, 1.0)
    rig.room.free = rig.clock[0] + 0.5
    click(rig, 22)
    assert rig.want is not None
    tick(rig, 0.8)
    assert rig.tries[0].end == mod.LANDED and rig.tries[0].took <= 0.7 and rig.tries[0].times <= 6


def test_one_at_a_time(rig):
    rig.room.strict = True
    enter(rig)
    rig.swap(22)
    rig.swap(99)
    assert [(t.champion, t.end) for t in rig.tries] == [(99, ""), (22, mod.CANCELLED)]
    rig.swap(12345)  # 不在替补席上的点不了，排着的不动
    assert rig.want.champion == 99 and len(rig.tries) == 2
    click(rig, 99)  # 再点一次是取消
    assert rig.want is None and len(rig.tries) == 2
    sent = len(rig.room.asked)
    tick(rig, 4.0, 0.2)
    assert len(rig.room.asked) == sent and rig.session.my_champion_id == 1


def test_taken_by_someone_else(rig):
    rig.room.strict = True
    enter(rig)
    click(rig, 99)
    tick(rig, 1.0, 0.25)
    rig.room.bench.remove(99)
    tick(rig, 0.25, 0.25)
    sent = len(rig.room.asked)
    assert rig.tries[0].end == mod.GONE
    tick(rig, 4.0, 0.25)
    assert len(rig.room.asked) == sent


@pytest.mark.parametrize("status", [204, 500])
def test_gives_up(rig, status):
    """冷却结束好几秒了还是换不到，不管客户端怎么回应：停下来，不会一直发。"""
    enter(rig)
    rig.client.on_post = lambda path: rig.room.asked.append(path) or status
    click(rig, 22)
    t = rig.want
    tick(rig, mod.COOLDOWN_S + mod.GIVE_UP_S - 0.2, 0.1)
    assert rig.want is t
    tick(rig, 0.4, 0.1)
    assert t.end == mod.TOO_LATE and t.reply.status == status and t.times == len(rig.room.asked) < 25
    tick(rig, 3.0, 0.5)
    assert t.times == len(rig.room.asked)


def test_there_is_a_limit(rig, monkeypatch):
    monkeypatch.setattr(mod, "GIVE_UP_S", 1000.0)
    enter(rig)
    rig.room.strict, rig.room.free = True, float("inf")
    click(rig, 22)
    tick(rig, 60.0, 1.0)
    assert rig.tries[0].end == mod.TOO_LATE and len(rig.room.asked) == mod.MOST


def test_nothing_is_sent_in_a_matched_game(rig):
    rig.room.custom = False
    rig.game.apply(SELECTING)
    assert until(lambda: rig.custom is False) and rig.session is None
    rig.swap(99)
    tick(rig, 4.0, 0.5)
    assert rig.tries == [] and rig.room.asked == []
    assert SESSION not in rig.client.sent("GET")  # 替补席上有谁也不看


def test_asks_again_right_before_every_request(rig):
    """页面上还写着自定义房间，实际已经是匹配到的那一局：发之前再问一次，拦下来。"""
    enter(rig)
    rig._timer.stop()
    rig.room.custom = False
    rig.swap(99)
    assert until(lambda: rig.tries[0].end) and rig.tries[0].end == mod.NOT_CUSTOM and rig.room.asked == []


def test_waits_for_the_answer_before_asking_again(rig):
    """上一次还没回应的时候改点别的：等回应到了再发，不会几个请求叠在一起。"""
    rig.room.strict = True
    enter(rig)
    tick(rig, 3.5)
    gate, room = threading.Event(), rig.room
    rig.client.on_post = lambda path: gate.wait(5) and room.swap(path)
    rig.swap(22)
    rig.swap(99)
    assert (rig.want.champion, rig.want.times) == (99, 0)
    gate.set()
    assert calm(rig) and rig.session.my_champion_id == 22  # 前一个已经发出去了，换到了
    tick(rig, 3.3)
    assert rig.tries[0].end == mod.LANDED and rig.session.my_champion_id == 99


def test_stops_when_the_room_turns_out_to_be_matched(rig):
    rig.room.strict = True
    enter(rig)
    click(rig, 99)
    rig._asking = True  # 正好没在试
    rig.room.custom = False
    rig.clock[0] += mod.ROOM_S  # 隔一秒会重新问一次
    assert until(lambda: rig.custom is False) and rig.tries[0].end == mod.NOT_CUSTOM
    rig.swap(22)  # 之后也点不了
    assert len(rig.tries) == 1


def test_the_client_goes_away(rig):
    enter(rig)
    rig._timer.stop()
    until(lambda: not rig._busy)
    rig.client.server.shutdown()
    rig.client.server.server_close()
    rig._lcu = None
    rig.swap(22)
    assert until(lambda: rig.tries[0].end) and rig.tries[0].end == mod.OFFLINE and rig.tries[0].reply.message


def test_one_missed_read_changes_nothing(rig):
    rig.room.strict = True
    enter(rig)
    tick(rig, 1.0, 0.25)
    click(rig, 99)
    route = rig.client.routes.pop(SESSION)
    tick(rig, 0.5, 0.25)
    assert rig.want is not None and rig.cooling(99) == pytest.approx(1.5)
    rig.client.routes[SESSION] = route
    ask = LcuClient.in_custom_room

    def broken(self):
        LcuClient.in_custom_room = ask  # 只坏一次
        raise OSError("断了一下")

    LcuClient.in_custom_room = broken
    rig._look()
    rig._room_at = mod.NEVER  # 正好轮到重新问是不是自定义房间
    assert until(lambda: LcuClient.in_custom_room is ask) and calm(rig) and rig.custom is True and rig.want is not None
    tick(rig, 1.7)
    assert rig.tries[0].end == mod.LANDED and 2.0 <= rig.tries[0].took <= 2.2


def test_only_works_while_selecting(rig):
    assert not rig._timer.isActive()
    rig.room.strict = True
    enter(rig)
    rig.swap(99)
    rig.game.apply(ClientSnapshot(lcu_connected=True, phase="InProgress"))
    assert rig.custom is rig.session is None and not rig._timer.isActive()
    assert [t.end for t in rig.tries] == [mod.LEFT]  # 结果留着，进了游戏还能看
    rig.swap(99)
    assert len(rig.tries) == 1
    until(lambda: not rig._asking and not rig._busy)
    rig.clock[0] += 60
    rig.room.begin(FIRST)
    enter(rig, FIRST)  # 下一局重新算
    assert rig.early and rig.want is None and rig.cooling(22) > 0


def test_keeps_only_the_latest(rig):
    enter(rig)
    for k in range(mod.KEEP + 3):
        rig.swap((22, 99)[k % 2])
    assert len(rig.tries) == mod.KEEP and [t.end for t in rig.tries] == ["", *[mod.CANCELLED] * (mod.KEEP - 1)]
