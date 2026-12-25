"""快捷发话在 Windows 上真的按一遍：假的游戏窗口、真的键盘接口。

假的游戏和国服的一样，不让别的程序登记的热键生效（见 test_keys_on_windows.py）。
"""

import json
import os
import subprocess
import sys
import threading
from pathlib import Path

import pytest

if sys.platform != "win32":
    pytest.skip("只在 Windows 上跑", allow_module_level=True)

pytest.importorskip("PySide6")

from grandmaster.config import CHAT_LINES, Settings  # noqa: E402
from grandmaster.services import quick_chat as mod  # noqa: E402
from grandmaster.services.game_watcher import GameWatcher  # noqa: E402
from grandmaster.services.models import ClientSnapshot  # noqa: E402
from grandmaster.services.workers import Workers  # noqa: E402
from grandmaster.system import typist  # noqa: E402
from grandmaster.system.elevation import is_admin  # noqa: E402
from grandmaster.system.windows import GAME_WINDOW_CLASS  # noqa: E402
from tests.helpers import wait_for  # noqa: E402
from tests.system.game_window import FakeGame, Hand, only_one_at_a_time  # noqa: E402
from tests.system.windows_rights import plain_user  # noqa: E402

HERE = Path(__file__).parent
F6, SCAN = 0x75, 0x40


@pytest.fixture()
def game():
    with only_one_at_a_time(), FakeGame(GAME_WINDOW_CLASS) as window:
        if not window.in_front():
            pytest.skip("这台机器不让测试窗口到最前面")
        yield window


@pytest.fixture()
def player():
    hand = Hand()
    yield hand
    hand.let_go()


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
    until(lambda: False, 0.4)  # 等它看到游戏窗口、看到键是松开的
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


def test_hold_choose_release(game, player, chat):
    player.press(F6, SCAN)
    assert chat.until(lambda: chat.where == "game"), (game, chat.last)
    for _ in range(5):  # 一直按着，键盘会不停重复
        player.press(F6, SCAN)
        chat.until(lambda: False, 0.03)
    chat.point(1)
    assert game.said == []  # 没松开就不发
    player.release(F6, SCAN)
    assert chat.until(lambda: game.said == [CHAT_LINES[1]]), (game, chat.last)
    assert chat.until(lambda: "打进去了" in chat.last) and chat.where == ""
    assert set(game.keys) <= {F6, typist.VK_RETURN}, game.keys  # 除了按住的那个键和打字用的回车，没有别的键进游戏
    player.press(F6, SCAN)
    assert chat.until(lambda: chat.where == "game")
    player.release(F6, SCAN)  # 没挑哪一句
    chat.until(lambda: False, 0.5)
    assert game.said == [CHAT_LINES[1]] and chat.where == ""


def test_one_line_right_after_another(game, player, chat):
    """手很快，一句接一句：每句都进聊天框，没有字漏到游戏里（那样会放出技能）。"""
    for row in (0, 3, 1):
        player.press(F6, SCAN)
        assert chat.until(lambda: chat.where == "game"), (game, chat.last)
        chat.point(row)
        player.release(F6, SCAN)
        assert chat.until(lambda: chat.where == ""), (game, chat.last)  # 不等这一句打完，马上选下一句
    assert chat.until(lambda: len(game.said) == 3, 5.0), (game, chat.last)
    assert game.said == [CHAT_LINES[k] for k in (0, 3, 1)] and game.spilled == "" and game.box is None, game


def test_nothing_happens_when_it_is_not_needed(game, player, chat):
    chat.game.apply(ClientSnapshot(lcu_connected=True, phase="EndOfGame"))
    chat.until(lambda: False, 0.3)
    player.press(F6, SCAN)
    assert chat.until(lambda: F6 in game.keys) and not chat.until(lambda: chat.where, 0.4)


def test_the_whole_thing_with_real_windows(game):
    """连界面一起走一遍，单独开一个进程：测试用的是无窗口模式，这里要真的窗口、真的鼠标。"""
    game.__exit__()  # 那边会自己开一个假游戏
    try:
        done = subprocess.run([sys.executable, str(HERE / "real_chat.py")], capture_output=True, text=True, timeout=60,
                              encoding="utf-8", env={**os.environ, "QT_QPA_PLATFORM": "windows", "PYTHONIOENCODING": "utf-8"})
    finally:
        game.__enter__()
    lines = done.stdout.strip().splitlines()
    assert done.returncode == 0 and lines, done.stdout + done.stderr
    got = json.loads(lines[-1])
    assert got["opened"] and got["game_still_in_front"], got
    assert got["starts_on"] == -1 and got["pointed"] == [0, 4, 2], got
    assert got["said"] == [CHAT_LINES[2]], got
    assert not got["visible_after"], got


PLAIN = r'''
import sys, time

sys.path.insert(0, sys.argv[1])
from grandmaster.system import typist
from grandmaster.system.hotkey import Keys

keys = Keys()
def say(*words):
    print(*words, flush=True)
say("ready")
end, seen = time.time() + 4, False
while time.time() < end and not seen:
    seen = keys.is_down(0x75)
    time.sleep(0.01)
say("pressed", seen)
say("front", keys.front_class())
say("sent", typist.Keyboard().send([(0x41, 0x1E, 0), (0x41, 0x1E, 2)]))
say("done")
'''


def test_a_plain_program_and_an_admin_window(game, player, tmp_path):
    """普通身份的程序遇上管理员身份的窗口：问按键一直是「没按」，打的字也被悄悄丢掉。

    国服的游戏就是管理员身份的，所以设置里要写明：助手也要用管理员身份打开。
    """
    if not is_admin():
        pytest.skip("测试本身要用管理员身份运行，才分得出两种身份")
    script, lines = tmp_path / "plain.py", []
    script.write_text(PLAIN, encoding="utf-8")
    program = subprocess.Popen([sys.executable, str(HERE / "windows_rights.py"), str(script), str(HERE.parents[1] / "src")],
                               stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
                               creationflags=subprocess.CREATE_NO_WINDOW)
    threading.Thread(target=lambda: lines.extend(iter(program.stdout.readline, "")), daemon=True).start()
    try:
        assert game.pump(30.0, lambda: "ready\n" in lines), lines
        assert game.come_to_front()
        game.keys.clear()
        player.press(F6, SCAN)
        assert game.pump(20.0, lambda: "done\n" in lines), lines
        game.pump(0.3)
    finally:
        subprocess.run(["taskkill", "/T", "/F", "/PID", str(program.pid)], capture_output=True)
    report = dict(x.strip().partition(" ")[::2] for x in lines)
    assert report["front"] == GAME_WINDOW_CLASS and report["pressed"] == "False", report
    assert game.keys == [F6], (report, game)  # 按的键游戏收到了，程序打的 A 没有进去


def test_a_plain_second_copy_finds_the_admin_one(qapp):
    """助手用管理员身份开着时，平常双击再开一次，要能叫到它，不能又开出一个。"""
    import uuid

    from PySide6.QtNetwork import QLocalServer

    from grandmaster.system.single_instance import SingleInstance

    if not is_admin():
        pytest.skip("测试本身要用管理员身份运行，才分得出两种身份")
    name, called = f"grandmaster-test-{uuid.uuid4().hex[:8]}", []
    first = SingleInstance(name)
    assert first.already_running() is False
    first.on_activate(lambda: called.append(1))
    with plain_user():
        assert not is_admin()
        found = SingleInstance(name).already_running(2000)
    assert found and wait_for(lambda: bool(called))
    first.release()

    careless = QLocalServer()  # 对照：不说明同一个人都能连的话，普通身份连不上，会以为没开着
    assert careless.listen(name + "-careless")
    with plain_user():
        assert not SingleInstance(name + "-careless").already_running(2000)
