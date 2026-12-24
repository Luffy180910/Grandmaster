"""按住一个键、再按数字：什么时候占用哪些键，什么时候放开。"""

import sys
import threading

import pytest

from hexaram.system import chat_keys as mod
from hexaram.system.chat_keys import DIGITS, GAME, HOLD, SELECT, ChatKeys
from hexaram.system.windows import CLIENT_WINDOW_CLASS, GAME_WINDOW_CLASS

TILDE_VK = 0xC0


class FakeApi:
    """假的键盘：``press`` 按下一个键，登记过的才会通知，没登记的就是传给游戏了。"""

    def __init__(self) -> None:
        self.front, self.down, self.registered, self.queue = "", set(), {}, []
        self.leaked: list[int] = []  # 传给游戏的键
        self.refused: set[int] = set()  # 被别的程序占了的键
        self.visible = True  # 看不看得到键有没有按着

    def code(self, key: str) -> int:
        return TILDE_VK if key == "~" else mod.parse_hotkey(key)[1]

    def front_class(self) -> str:
        return self.front

    def register(self, number: int, vk: int) -> bool:
        assert number not in self.registered, "登记了两次"
        if vk in self.refused:
            return False
        self.registered[number] = vk
        return True

    def unregister(self, number: int) -> None:
        del self.registered[number]

    def is_down(self, vk: int) -> bool:
        return self.visible and vk in self.down

    def wait(self, _seconds: float) -> list[int]:
        got, self.queue = self.queue, []
        return got

    def press(self, vk: int) -> None:
        self.down.add(vk)
        number = next((n for n, code in self.registered.items() if code == vk), None)
        self.queue.append(number) if number is not None else self.leaked.append(vk)

    def release(self, vk: int) -> None:
        self.down.discard(vk)


@pytest.fixture()
def rig(monkeypatch):
    api, seen, clock = FakeApi(), [], [100.0]
    monkeypatch.setattr(mod.time, "monotonic", lambda: clock[0])
    keys = ChatKeys("~", lambda where, held: seen.append(("open", where, held)), lambda n: seen.append(n),
                    lambda: seen.append("close"), lambda taken: seen.append(("taken", taken)), lambda: api)
    keys._begin()
    keys.api_, keys.seen, keys.clock = api, seen, clock
    keys.step = lambda: keys._step(0)
    return keys


def ready(rig, place: str = GAME) -> FakeApi:
    """窗口在最前面，也到了能用的阶段。"""
    rig.api_.front = {GAME: GAME_WINDOW_CLASS, SELECT: CLIENT_WINDOW_CLASS}[place]
    rig.places = frozenset({place})
    rig.step()
    return rig.api_


def test_takes_the_key_only_where_it_is_useful(rig):
    api = rig.api_
    for front, places in (("", {GAME}), ("Chrome", {GAME, SELECT}), (GAME_WINDOW_CLASS, set()),
                          (GAME_WINDOW_CLASS, {SELECT}), (CLIENT_WINDOW_CLASS, {GAME})):
        api.front, rig.places = front, frozenset(places)
        rig.step()
        assert api.registered == {}, (front, places)
    ready(rig)
    assert api.registered == {HOLD: TILDE_VK}  # 数字键还没占用
    api.press(DIGITS[1])
    assert api.leaked == [DIGITS[1]]  # 平时按 1 照常用装备
    api.front = "Chrome"  # 切出去就还回去
    rig.step()
    assert api.registered == {} and rig.seen == []


def test_hold_pick_release(rig):
    api = ready(rig)
    api.press(TILDE_VK)
    rig.step()
    assert rig.seen == [("open", GAME, True)] and set(api.registered) == {HOLD, *DIGITS}
    api.press(DIGITS[3])
    rig.step()
    api.release(DIGITS[3])
    api.press(DIGITS[9])
    rig.step()
    assert rig.seen[1:] == [3, 9] and api.leaked == []
    api.release(DIGITS[9])
    api.release(TILDE_VK)
    rig.step()
    assert rig.seen[3:] == ["close"] and api.registered == {HOLD: TILDE_VK}


def test_repeats_are_ignored_when_windows_lets_them_through(rig):
    """有的键盘按住不放时会不停发「按下」，系统认不出是重复：面板不能收起，也不能一直发。"""
    api = ready(rig)
    for _ in range(3):
        api.press(TILDE_VK)
        rig.step()
    for _ in range(3):
        api.press(DIGITS[1])
        rig.step()
    assert rig.seen == [("open", GAME, True), 1]
    api.release(DIGITS[1])
    rig.step()
    api.press(DIGITS[1])  # 抬起来再按才算第二次
    rig.step()
    assert rig.seen[2:] == [1] and api.leaked == []


def test_a_digit_still_held_does_not_reach_the_game(rig):
    """先松开 ~、数字还按着：那个数字要占到它抬起来，不然会接着传给游戏，用掉装备。"""
    api = ready(rig)
    api.press(TILDE_VK)
    rig.step()
    api.press(DIGITS[1])
    rig.step()
    api.release(TILDE_VK)
    rig.step()
    assert rig.seen[-1] == "close" and set(api.registered) == {HOLD, 1}
    rig.step()
    assert 1 in api.registered
    api.press(TILDE_VK)  # 还没抬起来又按住：不会登记两次
    rig.step()
    assert set(api.registered) == {HOLD, *DIGITS}
    api.release(TILDE_VK)
    api.release(DIGITS[1])
    rig.step()
    assert api.registered == {HOLD: TILDE_VK}


def test_closes_when_the_window_changes(rig):
    api = ready(rig)
    api.press(TILDE_VK)
    rig.step()
    api.front = "Chrome"
    rig.step()
    assert rig.seen == [("open", GAME, True), "close"] and api.registered == {}


def test_closes_when_the_game_ends(rig):
    api = ready(rig)
    api.press(TILDE_VK)
    rig.step()
    rig.places = frozenset()
    rig.step()
    assert rig.seen[-1] == "close" and api.registered == {}


def test_game_run_as_admin_is_noticed(rig):
    """看不到键按着没有，说明游戏的权限比我们高：告诉外面，不占用数字键，过一会儿自己收起。"""
    api = ready(rig)
    api.visible = False
    api.press(TILDE_VK)
    rig.step()
    assert rig.seen == [("open", GAME, False)] and api.registered == {HOLD: TILDE_VK}
    rig.clock[0] += mod.UNSEEN_S - 0.1
    rig.step()
    assert len(rig.seen) == 1
    rig.clock[0] += 0.2
    rig.step()
    assert rig.seen[1:] == ["close"]


def test_client_run_as_admin_still_works_in_champ_select(rig):
    api = ready(rig, SELECT)
    api.visible = False
    api.press(TILDE_VK)
    rig.step()
    assert rig.seen == [("open", SELECT, False)] and set(api.registered) == {HOLD, *DIGITS}
    api.press(DIGITS[2])
    rig.step()
    assert rig.seen[1:] == [2, "close"] and api.registered == {HOLD: TILDE_VK}  # 选完就收起
    api.press(TILDE_VK)
    rig.step()
    api.press(TILDE_VK)  # 再按一下也收起
    rig.step()
    assert rig.seen[3:] == [("open", SELECT, False), "close"]


def test_key_taken_by_another_program(rig):
    api = rig.api_
    api.refused = {TILDE_VK}
    ready(rig)
    rig.step()
    assert rig.seen == [("taken", True)]  # 只说一次
    api.refused = set()
    rig.step()
    assert rig.seen[1:] == [("taken", False)] and api.registered == {HOLD: TILDE_VK}


def test_a_taken_digit_is_skipped(rig):
    api = ready(rig)
    api.refused = {DIGITS[5]}
    api.press(TILDE_VK)
    rig.step()
    assert set(api.registered) == {HOLD, *DIGITS} - {5}


def test_stopping_gives_everything_back(rig):
    api = ready(rig)
    api.press(TILDE_VK)
    rig.step()
    rig._end()
    assert api.registered == {} and rig.seen[-1] == "close"


def test_runs_in_its_own_thread():
    api, opened = FakeApi(), threading.Event()
    api.front = GAME_WINDOW_CLASS
    keys = ChatKeys("f6", lambda *_: opened.set(), print, lambda: None, print, lambda: api)
    keys.places = frozenset({GAME})
    assert keys.start()
    for _ in range(200):
        if api.registered:
            break
        threading.Event().wait(0.01)
    api.press(0x75)
    assert opened.wait(2.0)
    keys.stop()
    assert api.registered == {} and not keys._thread.is_alive()


@pytest.mark.skipif(sys.platform == "win32", reason="Windows 上能用")
def test_does_nothing_elsewhere():
    keys = ChatKeys("~", print, print, print, print)
    assert keys.start() is False
    keys.stop()
