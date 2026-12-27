"""替补席：不论初选还是最后阶段，点一下就高频尝试秒换，没有开局冷却等待与降频；英雄真的变了才算换到。"""

import threading
import time

import pytest

pytest.importorskip("PySide6")

from grandmaster.config import Settings  # noqa: E402
from grandmaster.game.lcu import ChampSelectState, LcuClient, LcuCredentials, SwapReply  # noqa: E402
from grandmaster.services.aram import bench as mod  # noqa: E402
from grandmaster.services.game_watcher import GameWatcher  # noqa: E402
from grandmaster.services.models import ClientSnapshot  # noqa: E402
from grandmaster.services.workers import Workers  # noqa: E402
from tests.helpers import FakeClient  # noqa: E402

SESSION, SWAP = "/lol-champ-select/v1/session", "/lol-champ-select/v1/session/bench/swap/"
SELECTING = ClientSnapshot(lcu_connected=True, phase="ChampSelect")
FIRST, FINAL = "BAN_PICK", "FINALIZATION"


class Room:
    """假的大乱斗选人房间。不论 BAN_PICK 还是 FINALIZATION，点替补席都能直接换；

    ``strict``：模拟服务器对刚换下或刚交换的英雄有短暂冷却，验证高频重试能第一时间抢到。
    """

    def __init__(self, client: FakeClient, clock: list[float]) -> None:
        self.clock, self.mine, self.bench, self.custom = clock, 1, [22, 99], False
        self.asked: list[tuple[float, int]] = []  # 开始以后第几秒、要换哪个
        self.locks: dict[int, float] = {}
        self.strict = False
        self.phase = FIRST
        self.free = 0.0
        client.routes["/lol-gameflow/v1/session"] = lambda _q: {
            "phase": "ChampSelect",
            "gameData": {"isCustomGame": self.custom, "queue": {"id": 3270 if self.custom else 2400,
                                                                "category": "Custom" if self.custom else "PvP"}}}
        client.routes[SESSION] = lambda _q: {
            "localPlayerCellId": 0, "myTeam": [{"cellId": 0, "championId": self.mine}], "benchEnabled": True,
            "benchChampions": [{"championId": c} for c in self.bench],
            "timer": {"phase": self.phase}}
        client.on_post = self.swap

    def put(self, champion: int) -> None:
        """队友换下来一个。"""
        self.bench.append(champion)
        self.locks[champion] = self.clock[0] + 3.0

    def swap(self, path: str) -> int:
        now, wanted = self.clock[0], int(path.removeprefix(SWAP))
        self.asked.append((round(now - 100, 2), wanted))
        if wanted not in self.bench:
            return 500
        if not self.strict or now >= max(self.free, self.locks.get(wanted, 0)):
            self.bench[self.bench.index(wanted)], self.mine = self.mine, wanted
            self.free = now + 3.0
        return 204


@pytest.fixture()
def rig(qapp, tmp_path, monkeypatch):
    clock, looks = [100.0], []
    monkeypatch.setattr(mod.time, "monotonic", lambda: clock[0])
    for name in ("LOOK_MS", "WAIT_MS"):
        monkeypatch.setattr(mod, name, 1)
    on_look = mod.Bench._on_look
    monkeypatch.setattr(mod.Bench, "_on_look", lambda self, *a: (on_look(self, *a), looks.append(a[1])))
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


def enter(rig, phase: str = FIRST) -> None:
    """进选人。默认处于 BAN_PICK，也可直接进 FINALIZATION。"""
    rig.room.phase = phase
    rig.game.apply(SELECTING)
    assert until(lambda: rig.session is not None)


def test_no_opening_cooldown_in_ban_pick_or_finalization(rig):
    """无论初选阶段（BAN_PICK）还是刚进 FINALIZATION，都没有开局冷却，一点就换。"""
    enter(rig, FIRST)
    assert rig.session.phase == FIRST and rig.session.bench_champion_ids == (22, 99)
    assert rig.cooling(22) == 0 and rig.cooling(99) == 0
    click(rig, 99)
    t = rig.tries[0]
    assert (t.end, t.times, t.cooling) == (mod.LANDED, 1, 0)
    assert rig.want is None and rig.session.my_champion_id == 99 and rig.session.bench_champion_ids == (22, 1)

    # 切入 FINALIZATION 也不会重置出开局三秒冷却
    rig.clock[0] += 4.0
    rig.room.phase = FINAL
    assert calm(rig)
    assert rig.session.phase == FINAL and rig.cooling(22) == 0 and rig.cooling(1) == 0
    click(rig, 22)
    assert (rig.tries[0].end, rig.tries[0].times, rig.tries[0].cooling) == (mod.LANDED, 1, 0)
    assert rig.session.my_champion_id == 22


def test_high_frequency_retries_without_throttling(rig):
    """没马上换到时全程按 FAST_S 高频重试，不再降频到 1 秒一次（含 BAN_PICK 阶段）。"""
    rig.room.strict = True
    enter(rig, FIRST)
    rig.room.free = rig.clock[0] + 2.4
    click(rig, 99)
    t = rig.want
    tick(rig, 2.3)
    assert t.end == "" and t.reply == SwapReply(True, 204) and rig.session.my_champion_id == 1
    gaps = [round(b - a, 2) for (a, _), (b, _) in zip(rig.room.asked, rig.room.asked[1:])]
    assert len(rig.room.asked) >= 13 and all(0.15 <= g <= 0.21 for g in gaps)
    tick(rig, 0.2)
    assert t.end == mod.LANDED and rig.session.my_champion_id == 99
    assert 2.35 <= t.took <= 2.5
    sent = len(rig.room.asked)
    tick(rig, 1.0, 0.2)
    assert len(rig.room.asked) == sent  # 换到以后不再发


def test_after_a_swap_client_cooldown_is_bypassed_at_high_frequency(rig):
    """自己刚换过一次后立刻再换另一个：不等待冷却，直接高频尝试并在放开瞬间抢到。"""
    rig.room.strict = True
    enter(rig, FINAL)
    click(rig, 22)
    assert rig.session.bench_champion_ids == (1, 99) and rig.cooling(1) == rig.cooling(99) == mod.COOLDOWN_S
    click(rig, 99)
    tick(rig, 2.9)
    assert rig.want.champion == 99 and rig.want.times >= 18
    tick(rig, 0.2)
    assert rig.tries[0].end == mod.LANDED and 2.95 <= rig.tries[0].took <= 3.15


def test_newly_dropped_champion_tracks_its_own_cooldown_without_slowing_retries(rig):
    """选人中途队友新换上来的卡记录客户端三秒冷却，但点击后依然直接高频尝试。"""
    rig.room.strict = True
    enter(rig, FIRST)
    assert rig.cooling(22) == 0
    tick(rig, 1.0, 0.25)
    rig.room.put(55)
    tick(rig, 0.05)
    assert rig.cooling(22) == 0 and rig.cooling(55) == pytest.approx(3.0)
    click(rig, 55)
    tick(rig, 3.1)
    assert rig.tries[0].end == mod.LANDED and 2.9 <= rig.tries[0].took <= 3.1 and rig.tries[0].times >= 19


def test_syncs_immediately_from_client_snapshot(rig):
    """GameWatcher 已经读到选人快照时，不等 Bench 自己的第一次轮询就能直接点换。"""
    cs = ChampSelectState(0, 1, (), (22, 99), True, 1, FIRST)
    rig.game.apply(ClientSnapshot(lcu_connected=True, phase="ChampSelect", queue_id=2400, champ_select=cs))
    assert rig.session == cs and rig.cooling(99) == 0
    click(rig, 99)
    assert rig.tries[0].end == mod.LANDED and rig.session.my_champion_id == 99


def test_one_at_a_time(rig):
    rig.room.strict = True
    rig.room.free = rig.clock[0] + 3.0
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
    rig.room.free = rig.clock[0] + 3.0
    enter(rig)
    click(rig, 99)
    tick(rig, 0.5, 0.25)
    rig.room.bench.remove(99)
    tick(rig, 0.25, 0.25)
    sent = len(rig.room.asked)
    assert rig.tries[0].end == mod.GONE
    tick(rig, 2.0, 0.25)
    assert len(rig.room.asked) == sent


@pytest.mark.parametrize("status", [204, 500])
def test_gives_up(rig, status):
    """超过 GIVE_UP_S 还是换不到，不管客户端怎么回应都停下来，不会一直发。"""
    enter(rig)
    rig.client.on_post = lambda path: rig.room.asked.append(path) or status
    click(rig, 22)
    t = rig.want
    tick(rig, mod.GIVE_UP_S - 0.1, 0.1)
    assert rig.want is t
    tick(rig, 0.3, 0.1)
    assert t.end == mod.TOO_LATE and t.reply.status == status and t.times == len(rig.room.asked) <= mod.MOST
    tick(rig, 2.0, 0.5)
    assert t.times == len(rig.room.asked)


def test_there_is_a_limit(rig, monkeypatch):
    monkeypatch.setattr(mod, "GIVE_UP_S", 1000.0)
    enter(rig)
    rig.room.strict, rig.room.free = True, float("inf")
    click(rig, 22)
    tick(rig, 10.0, 0.2)
    assert rig.tries[0].end == mod.TOO_LATE and len(rig.room.asked) == mod.MOST


def test_waits_for_the_answer_before_asking_again(rig):
    """上一次还没回应的时候改点别的：等回应到了再发，不会几个请求叠在一起。"""
    rig.room.strict = True
    enter(rig)
    gate, room = threading.Event(), rig.room
    rig.client.on_post = lambda path: gate.wait(5) and room.swap(path)
    rig.swap(22)
    rig.swap(99)
    assert (rig.want.champion, rig.want.times) == (99, 0)
    gate.set()
    assert calm(rig) and rig.session.my_champion_id == 22  # 前一个已经发出去了，换到了
    tick(rig, 3.2)
    assert rig.tries[0].end == mod.LANDED and rig.session.my_champion_id == 99


def test_the_client_goes_away(rig):
    enter(rig)
    rig._timer.stop()
    until(lambda: not rig._busy)
    rig.client.server.shutdown()
    rig.client.server.server_close()
    rig._lcu = None
    rig._timer.start(1000)
    rig.swap(22)
    assert until(lambda: rig.tries[0].end) and rig.tries[0].end == mod.OFFLINE and rig.tries[0].reply.message


def test_one_missed_read_changes_nothing(rig):
    rig.room.strict = True
    rig.room.free = rig.clock[0] + 2.0
    enter(rig)
    click(rig, 99)
    route = rig.client.routes.pop(SESSION)
    tick(rig, 0.5, 0.25)
    assert rig.want is not None
    rig.client.routes[SESSION] = route
    ask = LcuClient.champ_select

    def broken(self):
        LcuClient.champ_select = ask  # 只坏一次
        raise OSError("断了一下")

    LcuClient.champ_select = broken
    rig._look()
    assert until(lambda: LcuClient.champ_select is ask) and calm(rig) and rig.want is not None
    tick(rig, 1.7)
    assert rig.tries[0].end == mod.LANDED and 2.0 <= rig.tries[0].took <= 2.2


def test_only_works_while_selecting_and_resets_latest_next_game(rig):
    assert not rig._timer.isActive()
    rig.room.strict = True
    rig.room.free = rig.clock[0] + 3.0
    enter(rig)
    rig.swap(99)
    assert rig.latest is rig.tries[0]
    rig.game.apply(ClientSnapshot(lcu_connected=True, phase="InProgress"))
    assert rig.session is None and rig.latest is None and not rig._timer.isActive()
    assert [t.end for t in rig.tries] == [mod.LEFT]  # 历史留着，替补席页进了游戏还能看
    rig.swap(99)
    assert len(rig.tries) == 1
    until(lambda: not rig._asking and not rig._busy)
    rig.clock[0] += 60
    enter(rig, FIRST)  # 下一局没有开局冷却，也不把上一局的记录当成当前局状态
    assert rig.want is None and rig.latest is None and rig.cooling(22) == 0


def test_keeps_only_the_latest(rig):
    rig.room.strict = True
    rig.room.free = rig.clock[0] + 10.0
    enter(rig)
    for k in range(mod.KEEP + 3):
        rig.swap((22, 99)[k % 2])
    assert len(rig.tries) == mod.KEEP and [t.end for t in rig.tries] == ["", *[mod.CANCELLED] * (mod.KEEP - 1)]
