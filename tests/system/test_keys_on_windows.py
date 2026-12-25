"""对局里的组合键在 Windows 上真的按一遍：假的游戏窗口、真的键盘接口。"""

import sys

import pytest

if sys.platform != "win32":
    pytest.skip("只在 Windows 上跑", allow_module_level=True)

import ctypes  # noqa: E402

from grandmaster.system.hotkey import GameHotkeys  # noqa: E402
from grandmaster.system.windows import GAME_WINDOW_CLASS  # noqa: E402
from tests.system.game_window import FakeGame, Hand, only_one_at_a_time  # noqa: E402

CTRL, ALT, H, F8 = (0x11, 0x1D), (0x12, 0x38), (0x48, 0x23), (0x77, 0x42)  # 虚拟键、扫描码


@pytest.fixture()
def hand():
    with only_one_at_a_time():
        player = Hand()
        yield player
        player.let_go()


def in_front(game: FakeGame) -> FakeGame:
    if not game.in_front():
        pytest.skip("这台机器不让测试窗口到最前面")
    return game


@pytest.mark.parametrize("blocks", [True, False])
def test_why_hotkeys_are_not_registered(hand, blocks):
    """游戏说了不让别的程序的热键生效时，登记照样说成功，按了却没有通知，键直接进了游戏。"""
    user32 = ctypes.WinDLL("user32")
    with FakeGame(GAME_WINDOW_CLASS, blocks_hotkeys=blocks) as game:
        in_front(game)
        assert user32.RegisterHotKey(None, 1, 0x4000, F8[0])
        try:
            hand.press(*F8)
            game.pump(0.3)
            hand.release(*F8)
            game.pump(0.1)
        finally:
            user32.UnregisterHotKey(None, 1)
        assert (game.hotkeys, game.keys) == ((0, [F8[0]]) if blocks else (1, []))


def test_hotkeys_work_in_the_game(hand):
    seen, hotkeys = [], GameHotkeys()
    hotkeys.add("ctrl+alt+h", lambda: seen.append("scan"))
    hotkeys.add("f8", lambda: seen.append("f8"))
    with FakeGame(GAME_WINDOW_CLASS) as game:
        in_front(game)
        assert hotkeys.start()
        try:
            game.pump(0.3)
            for number in (1, 2):
                for key in (CTRL, ALT, H):
                    hand.press(*key)
                assert game.pump(2.0, lambda n=number: len(seen) == n), (seen, game)
                game.pump(0.2)  # 按着不放也只算一次
                hand.let_go()
                game.pump(0.15)
            hand.press(*F8)
            assert game.pump(2.0, lambda: len(seen) == 3), (seen, game)
        finally:
            hotkeys.stop()
    assert seen == ["scan", "scan", "f8"]
