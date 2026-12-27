"""对局里的组合键：只在游戏窗口里算数，按一次叫一次。"""

import sys
import threading

import pytest

from grandmaster.system import hotkey as mod
from grandmaster.system.hotkey import IDLE_S, WATCH_S, GameHotkeys, parse_hotkey
from grandmaster.system.windows import GAME_WINDOW_CLASS
from tests.system.fake_keys import FakeKeys

CTRL, ALT, SHIFT, WIN, RIGHT_WIN, H, B = 0x11, 0x12, 0x10, 0x5B, 0x5C, ord("H"), ord("B")


def test_parse():
    assert parse_hotkey("ctrl+alt+h") == ({"ctrl", "alt"}, H)
    assert parse_hotkey("Shift + F9") == ({"shift"}, 0x78)
    assert parse_hotkey("control+win+1") == ({"ctrl", "win"}, ord("1"))
    assert parse_hotkey("f24") == (set(), 0x87)
    for wrong in ("ctrl+alt", "", "ctrl+F25", "ctrl+f0", "ctrl+é", "ctrl+回", "ctrl++"):
        with pytest.raises(ValueError):
            parse_hotkey(wrong)


@pytest.fixture()
def rig():
    keys, seen = FakeKeys(GAME_WINDOW_CLASS), []
    hotkeys = GameHotkeys()
    hotkeys.add("ctrl+alt+h", lambda: seen.append("scan"))
    hotkeys.add("ctrl+alt+b", lambda: seen.append("build"))
    hotkeys.keys, hotkeys.seen = keys, seen
    hotkeys.look()
    return hotkeys


def test_one_press_one_call(rig):
    rig.keys.press(CTRL, ALT)
    rig.look()
    assert rig.seen == []
    rig.keys.press(H)
    for _ in range(5):  # 按着不放
        assert rig.look() == WATCH_S
    assert rig.seen == ["scan"]
    rig.keys.release(H)
    rig.look()
    rig.keys.press(H)
    rig.look()
    rig.keys.release(H)
    rig.keys.press(B)
    rig.look()
    assert rig.seen == ["scan", "scan", "build"]


def test_only_the_exact_combination(rig):
    for held in ((H,), (CTRL, H), (ALT, H), (CTRL, ALT, SHIFT, H), (CTRL, ALT, WIN, H), (CTRL, ALT, RIGHT_WIN, H)):
        rig.keys.press(*held)
        rig.look()
        rig.keys.down.clear()
        rig.look()
    assert rig.seen == []


def test_only_while_the_game_is_in_front(rig):
    rig.keys.front, rig.keys.asked = "Chrome", set()
    rig.keys.press(CTRL, ALT, H)
    assert rig.look() == IDLE_S and rig.keys.asked == set()  # 别的窗口在最前面时，按键一个都不问
    rig.keys.front = GAME_WINDOW_CLASS
    rig.look()
    assert rig.seen == []  # 按着切进游戏的不算
    rig.keys.release(H)
    rig.look()
    rig.keys.press(H)
    rig.look()
    assert rig.seen == ["scan"]


def test_some_work_in_other_windows_too(rig):
    rig.add("ctrl+alt+j", lambda: rig.seen.append("note"), (GAME_WINDOW_CLASS, "RCLIENT"))
    for front in ("RCLIENT", GAME_WINDOW_CLASS):
        rig.keys.front = front
        rig.look()
        rig.keys.press(CTRL, ALT, H, ord("J"))
        assert rig.look() == WATCH_S
        rig.keys.down.clear()
        rig.look()
    assert sorted(rig.seen) == ["note", "note", "scan"]  # 识别那个在客户端里不算数


def test_asks_only_about_its_own_keys(rig):
    rig.keys.press(CTRL, ALT, H, B, ord("Q"))
    rig.look()
    assert rig.keys.asked <= {CTRL, ALT, SHIFT, WIN, RIGHT_WIN, H, B}


def test_a_wrong_one_does_not_stop_the_others():
    hotkeys = GameHotkeys()
    with pytest.raises(ValueError):
        hotkeys.add("ctrl+", print)
    hotkeys.add("f8", print)
    assert len(hotkeys._combos) == 1


def test_runs_in_its_own_thread():
    keys, pressed = FakeKeys(GAME_WINDOW_CLASS), threading.Event()
    hotkeys = GameHotkeys(lambda: keys)
    hotkeys.add("f8", pressed.set)
    assert hotkeys.start()
    for _ in range(200):
        if 0x77 in keys.asked:
            break
        threading.Event().wait(0.01)
    keys.press(0x77)
    assert pressed.wait(2.0)
    hotkeys.stop()
    assert not hotkeys._thread.is_alive()


@pytest.mark.skipif(sys.platform == "win32", reason="Windows 上能用")
def test_does_nothing_elsewhere():
    hotkeys = GameHotkeys()
    assert hotkeys.start() is False
    hotkeys.stop()


def test_every_name_it_can_hold_down():
    assert set(mod.MODIFIERS) == {"ctrl", "alt", "shift", "win"}
