"""按住一个键挑短语：什么时候算按住，什么时候算松开，什么时候什么都不算。"""

import threading

import pytest

from grandmaster.system.chat_keys import GAME, MOUSE, SELECT, ChatKeys, key_code
from grandmaster.system.hotkey import IDLE_S, WATCH_S
from grandmaster.system.windows import CLIENT_WINDOW_CLASS, GAME_WINDOW_CLASS
from tests.system.fake_keys import FakeKeys

F6 = 0x75


@pytest.fixture()
def rig():
    seen = []
    keys = ChatKeys("f6", seen.append, lambda: seen.append("release"), lambda: seen.append("cancel"))
    keys.keys, keys.seen = FakeKeys(), seen
    return keys


def ready(rig, place: str = GAME) -> None:
    """窗口在最前面，也到了能用的阶段。"""
    rig.keys.front = {GAME: GAME_WINDOW_CLASS, SELECT: CLIENT_WINDOW_CLASS}[place]
    rig.places = frozenset({place})
    assert rig.look() == WATCH_S


@pytest.mark.parametrize("place", [GAME, SELECT])
def test_hold_and_release(rig, place):
    ready(rig, place)
    for _ in range(2):
        rig.keys.press(F6)
        for _ in range(4):  # 一直按着，只算一次
            rig.look()
        assert rig.seen == [place]
        rig.keys.release(F6)
        rig.look()
        rig.look()
        assert rig.seen == [place, "release"]
        rig.seen.clear()


def test_asks_only_where_it_is_useful(rig):
    """别的窗口在最前面、不在选人也不在对局的时候，这个键一次都不问。"""
    rig.keys.press(F6)
    for front, places in (("", {GAME}), ("Chrome", {GAME, SELECT}), (GAME_WINDOW_CLASS, set()),
                          (GAME_WINDOW_CLASS, {SELECT}), (CLIENT_WINDOW_CLASS, {GAME})):
        rig.keys.front, rig.places = front, frozenset(places)
        assert rig.look() == IDLE_S and rig.keys.asked == set(), (front, places)
    rig.keys.release(F6)
    ready(rig)
    rig.look()
    assert rig.keys.asked == {F6} and rig.seen == []


def test_a_key_held_since_before_does_not_count(rig):
    rig.keys.press(F6)  # 按着切进游戏
    ready(rig)
    rig.look()
    assert rig.seen == []
    rig.keys.release(F6)
    rig.look()
    rig.keys.press(F6)
    rig.look()
    assert rig.seen == [GAME]


def test_leaving_the_window_cancels(rig):
    ready(rig)
    rig.keys.press(F6)
    rig.look()
    rig.keys.front = "Chrome"
    rig.look()
    assert rig.seen == [GAME, "cancel"]
    rig.keys.front = GAME_WINDOW_CLASS  # 按着切回来：要松开重按
    rig.look()
    rig.keys.release(F6)
    rig.look()
    assert rig.seen == [GAME, "cancel"]


def test_the_end_of_the_game_cancels(rig):
    ready(rig)
    rig.keys.press(F6)
    rig.look()
    rig.places = frozenset()
    rig.look()
    assert rig.seen == [GAME, "cancel"]


def test_key_names():
    keys = FakeKeys()
    assert key_code(keys, "f8") == 0x77 and key_code(keys, "~") == 0xC0
    assert [key_code(keys, name) for name in MOUSE] == [0x05, 0x06]
    keys.at = lambda scan: 0xDE if scan == 0x29 else 0  # 有的键盘上，那个位置是别的编号
    assert key_code(keys, "~") == 0xDE
    keys.at = lambda scan: 0
    assert key_code(keys, "~") == 0xC0


def test_runs_in_its_own_thread():
    fake, opened, released = FakeKeys(GAME_WINDOW_CLASS), threading.Event(), threading.Event()
    keys = ChatKeys("f6", lambda _where: opened.set(), released.set, print, lambda: fake)
    keys.places = frozenset({GAME})
    assert keys.start()
    for _ in range(200):
        if F6 in fake.asked:
            break
        threading.Event().wait(0.01)
    fake.press(F6)
    assert opened.wait(2.0)
    fake.release(F6)
    assert released.wait(2.0)
    keys.stop()
    assert not keys._thread.is_alive()
