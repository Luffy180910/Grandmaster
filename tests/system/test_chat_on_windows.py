"""快捷发话在 Windows 上真的按一遍：假的游戏窗口、真的键盘接口。

这里的「玩家按键」也是模拟出来的，和真键盘走的是同一条路：先经过系统的热键登记，没被占用的才到窗口。
"""

import os
import subprocess
import sys
import threading
from pathlib import Path

import pytest

if sys.platform != "win32":
    pytest.skip("只在 Windows 上跑", allow_module_level=True)

pytest.importorskip("PySide6")

from hexaram.config import CHAT_LINES, Settings  # noqa: E402
from hexaram.services import quick_chat as mod  # noqa: E402
from hexaram.services.game_watcher import GameWatcher  # noqa: E402
from hexaram.services.models import ClientSnapshot  # noqa: E402
from hexaram.services.workers import Workers  # noqa: E402
from hexaram.system import typist  # noqa: E402
from hexaram.system.windows import GAME_WINDOW_CLASS  # noqa: E402
from tests.system.game_window import FakeGame, only_one_at_a_time  # noqa: E402

TILDE, SCAN = 0xC0, 0x29


@pytest.fixture()
def game():
    with only_one_at_a_time(), FakeGame(GAME_WINDOW_CLASS) as window:
        if not window.in_front():
            pytest.skip("这台机器不让测试窗口到最前面")
        yield window


@pytest.fixture()
def player():
    """玩家的手：按下、松开。结束时把按着的都松开。"""
    keyboard, held = typist.Keyboard(), set()

    class Hand:
        def press(self, vk: int, scan: int = 0) -> None:
            held.add((vk, scan))
            assert keyboard.send([(vk, scan, 0)])

        def release(self, vk: int, scan: int = 0) -> None:
            held.discard((vk, scan))
            keyboard.send([(vk, scan, typist.KEYUP)])

    hand = Hand()
    yield hand
    for vk, scan in list(held):
        hand.release(vk, scan)


@pytest.fixture()
def chat(qapp, game):
    from PySide6.QtWidgets import QApplication

    settings = Settings(quick_chat=True)
    settings.save = lambda *a, **k: None
    workers = Workers()
    watcher = GameWatcher(settings, workers)
    service = mod.QuickChat(settings, workers, watcher)
    service.start()
    watcher.apply(ClientSnapshot(lcu_connected=True, phase="InProgress"))

    def until(condition, seconds: float = 3.0) -> bool:
        def check() -> bool:
            QApplication.processEvents()
            return condition()
        return game.pump(seconds, check)

    service.until = until
    assert until(lambda: service._keys._armed), "没能占用 ~"
    yield service
    service.stop()
    workers.shutdown()


def test_typing_into_a_window(game):
    """字、标点、英文、表情都原样进去，前后不多不少。"""
    text, result = "先退，守塔 GG 123 👍", []
    worker = threading.Thread(target=lambda: result.append(typist.type_line(text, game.in_front)))
    worker.start()
    assert game.pump(3.0, lambda: bool(game.said)) and game.said == [text]
    worker.join()
    assert result == [""] and game.box is None


def test_hold_pick_release(game, player, chat):
    player.press(TILDE, SCAN)
    assert chat.until(lambda: chat.where == "game")
    for _ in range(5):  # 一直按着，键盘会不停重复
        player.press(TILDE, SCAN)
        game.pump(0.03)
    player.press(0x32, 0x03)
    for _ in range(5):
        player.press(0x32, 0x03)
        game.pump(0.03)
    assert chat.until(lambda: game.said == [CHAT_LINES[1]]), (game, chat.where, chat.note, chat._sending)
    player.release(TILDE, SCAN)  # 先松开 ~，数字还按着
    assert chat.until(lambda: chat.where == "")
    for _ in range(5):
        player.press(0x32, 0x03)
        game.pump(0.05)
    player.release(0x32, 0x03)
    assert game.said == [CHAT_LINES[1]]  # 按住不放也只发一句
    assert not {TILDE, 0x32} & set(game.keys), game.keys  # 按过的键一个都没漏进游戏
    assert chat.until(lambda: not chat._keys._digits)
    player.press(0x32, 0x03)  # 收起以后，2 照常归游戏
    assert game.pump(1.0, lambda: 0x32 in game.keys)


def test_keys_go_back_when_it_is_not_needed(game, player, chat):
    chat.game.apply(ClientSnapshot(lcu_connected=True, phase="EndOfGame"))
    assert chat.until(lambda: not chat._keys._armed)
    player.press(TILDE, SCAN)
    assert game.pump(1.0, lambda: TILDE in game.keys) and chat.where == ""


PLAIN = r'''
import sys, time

sys.path.insert(0, sys.argv[1])
from hexaram.system import typist
from hexaram.system.chat_keys import HOLD, Win32Keys
from hexaram.system.elevation import is_admin

keys = Win32Keys()
def say(*words):
    print(*words, flush=True)
say("admin", is_admin())
say("registered", keys.register(HOLD, 0xC0))
end, got = time.time() + 5, []
while time.time() < end and not got:
    got = keys.wait(0.05)
say("pressed", got)
say("front", keys.front_class())
say("sent", typist.Keyboard().send([(0x41, 0x1E, 0), (0x41, 0x1E, 2)]))
say("done")
'''


@pytest.fixture()
def as_plain_user(tmp_path):
    """用普通身份运行一段代码，返回会不断变长的输出。"""
    from hexaram.system.elevation import is_admin

    if not is_admin() or not os.environ.get("CI"):  # 会放宽桌面的权限，不在自己的电脑上做
        pytest.skip("只在用管理员身份运行的测试机上跑")
    here, started = Path(__file__).parent, []

    def run(code: str, *args: str) -> list[str]:
        script, lines = tmp_path / "plain.py", []
        script.write_text(code, encoding="utf-8")
        program = subprocess.Popen(
            [sys.executable, str(here / "as_plain_user.py"), str(script), str(here.parents[1] / "src"), *args],
            stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, creationflags=subprocess.CREATE_NO_WINDOW)
        started.append(program)
        threading.Thread(target=lambda: lines.extend(iter(program.stdout.readline, "")), daemon=True).start()
        return lines

    yield run
    for program in started:
        subprocess.run(["taskkill", "/T", "/F", "/PID", str(program.pid)], capture_output=True)


def test_a_plain_program_and_an_admin_window(game, player, as_plain_user):
    """普通身份的程序遇上管理员身份的窗口：登记热键不报错，但按了收不到，打的字也被悄悄丢掉。

    国服的游戏就是管理员身份的，所以设置里要写明：助手也要用管理员身份打开。
    """
    lines = as_plain_user(PLAIN)
    assert game.pump(30.0, lambda: any(x.startswith("registered") for x in lines)), lines
    assert game.come_to_front()
    game.keys.clear()
    player.press(TILDE, SCAN)
    assert game.pump(20.0, lambda: "done\n" in lines), lines
    game.pump(0.3)
    report = dict(x.strip().partition(" ")[::2] for x in lines)
    assert report["admin"] == "False" and report["registered"] == "True", report
    assert report["front"] == GAME_WINDOW_CLASS and report["pressed"] == "[]", report
    assert game.keys == [TILDE], report  # 玩家按的直接进了游戏；程序打的 A 没有进去


SECOND = r'''
import sys

sys.path.insert(0, sys.argv[1])
from PySide6.QtCore import QCoreApplication
from hexaram.system.elevation import is_admin
from hexaram.system.single_instance import SingleInstance

app = QCoreApplication([])
print("admin", is_admin(), flush=True)
print("running", SingleInstance(sys.argv[2]).already_running(3000), flush=True)
print("done", flush=True)
'''


def test_a_plain_second_copy_finds_the_admin_one(qapp, as_plain_user):
    """助手用管理员身份开着时，平常双击再开一次，要能叫到它，不能又开出一个。"""
    import uuid

    from tests.helpers import wait_for

    from hexaram.system.single_instance import SingleInstance

    name, called = f"hexaram-test-{uuid.uuid4().hex[:8]}", []
    first = SingleInstance(name)
    assert first.already_running() is False
    first.on_activate(lambda: called.append(1))
    lines = as_plain_user(SECOND, name)
    assert wait_for(lambda: "done\n" in lines, timeout=40.0), lines
    assert "admin False\n" in lines and "running True\n" in lines, lines
    assert wait_for(lambda: bool(called))
    first.release()
