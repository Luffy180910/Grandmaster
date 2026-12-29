"""路飞菜单按键监听：云顶、大乱斗与演示模式下按住展开、松开触发、切走取消。"""

import pytest

from grandmaster.config import ARAM, TFT
from grandmaster.system.hotkey import IDLE_S, WATCH_S
from grandmaster.system.pet_keys import DEMO, PetKeys
from grandmaster.system.windows import GAME_WINDOW_CLASS, TFT_WINDOW_CLASS
from tests.system.fake_keys import FakeKeys

F7 = 0x76


@pytest.fixture()
def rig():
    seen = []
    pids = [4242]
    keys = PetKeys("f7", seen.append, lambda: seen.append("release"), lambda: seen.append("cancel"), tft_pids=lambda: pids)
    keys.keys, keys.seen, keys.pids = FakeKeys(), seen, pids
    return keys


@pytest.mark.parametrize("mode, front, pid", [
    (ARAM, GAME_WINDOW_CLASS, 0),
    (TFT, TFT_WINDOW_CLASS, 0),
    (TFT, "SomeCustomClass", 4242),
])
def test_hold_and_release_in_modes(rig, mode, front, pid):
    rig.places = frozenset({mode})
    rig.keys.front, rig.keys.pid = front, pid
    assert rig.look() == WATCH_S
    rig.keys.press(F7)
    rig.look()
    rig.look()
    assert rig.seen == [mode]
    rig.keys.release(F7)
    rig.look()
    assert rig.seen == [mode, "release"]


def test_demo_mode_works_on_any_window(rig):
    rig.demo = True
    rig.keys.front = "Desktop"
    assert rig.look() == WATCH_S
    rig.keys.press(F7)
    rig.look()
    assert rig.seen == [DEMO]
    rig.keys.release(F7)
    rig.look()
    assert rig.seen == [DEMO, "release"]


def test_idle_when_no_matching_window(rig):
    rig.places = frozenset({ARAM, TFT})
    rig.keys.front = "Chrome"
    rig.keys.press(F7)
    assert rig.look() == IDLE_S and rig.keys.asked == set()


def test_cancels_when_switching_away(rig):
    rig.places = frozenset({TFT})
    rig.keys.front = TFT_WINDOW_CLASS
    rig.look()
    rig.keys.press(F7)
    rig.look()
    rig.keys.front = "Chrome"
    rig.look()
    assert rig.seen == [TFT, "cancel"]
