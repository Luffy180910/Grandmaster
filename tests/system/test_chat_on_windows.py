"""快捷发话在 Windows 上真的按一遍：假的游戏窗口、真的键盘接口。

这里的「玩家按键」也是模拟出来的，和真键盘走的是同一条路：先经过系统的热键登记，没被占用的才到窗口。
"""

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
    assert chat.until(lambda: chat.where == "game") and not chat.blocked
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


LEVEL = r'''
def LEVEL():
    """这个进程的权限高低：8192 是普通，12288 是管理员。"""
    import ctypes
    from ctypes import wintypes
    k, a = ctypes.WinDLL("kernel32"), ctypes.WinDLL("advapi32")
    k.GetCurrentProcess.restype = wintypes.HANDLE
    a.OpenProcessToken.argtypes = [wintypes.HANDLE, wintypes.DWORD, ctypes.POINTER(wintypes.HANDLE)]
    a.GetTokenInformation.argtypes = [wintypes.HANDLE, ctypes.c_int, wintypes.LPVOID, wintypes.DWORD, wintypes.LPVOID]
    a.GetSidSubAuthorityCount.argtypes, a.GetSidSubAuthorityCount.restype = [wintypes.LPVOID], ctypes.POINTER(ctypes.c_ubyte)
    a.GetSidSubAuthority.argtypes, a.GetSidSubAuthority.restype = [wintypes.LPVOID, wintypes.DWORD], ctypes.POINTER(wintypes.DWORD)
    token, size, buf = wintypes.HANDLE(), wintypes.DWORD(), ctypes.create_string_buffer(256)
    a.OpenProcessToken(k.GetCurrentProcess(), 8, ctypes.byref(token))
    a.GetTokenInformation(token, 25, buf, 256, ctypes.byref(size))
    sid = ctypes.cast(buf, ctypes.POINTER(ctypes.c_void_p))[0]
    return a.GetSidSubAuthority(sid, a.GetSidSubAuthorityCount(sid)[0] - 1)[0]
'''

PLAIN = LEVEL + r'''
import ctypes, sys, time
sys.path[:0] = [{src!r}, {root!r}]
out = open({out!r}, "w", encoding="utf-8")
from hexaram.system import typist
from hexaram.system.chat_keys import Win32Keys, HOLD
from hexaram.system.elevation import is_admin
keys = Win32Keys()
print("admin", is_admin(), file=out)
print("registered", keys.register(HOLD, 0xC0), file=out, flush=True)
end, got = time.time() + 8, []
while time.time() < end and not got:
    got = keys.wait(0.05)
print("pressed", got, file=out)
print("front", keys.front_class(), file=out)
print("seen", keys.is_down(0xC0), file=out)
print("sent", typist.Keyboard().send([(0x41, 0x1E, 0), (0x41, 0x1E, 2)]), file=out)
print("level", LEVEL(), file=out)
print("done", file=out, flush=True)
'''


def test_a_plain_program_and_an_admin_window(game, player, tmp_path):
    """普通身份的程序遇上管理员身份的窗口：热键收得到，看不到键有没有松开，打的字被丢掉。

    快捷发话就是靠「刚按下却看不到」发现权限不够的。
    """
    from hexaram.system.elevation import is_admin

    if not is_admin():
        pytest.skip("测试本身要用管理员身份运行")
    root = Path(__file__).resolve().parents[2]
    out, script = tmp_path / "out.txt", tmp_path / "plain.py"
    script.write_text(PLAIN.replace("{src!r}", repr(str(root / "src"))).replace("{root!r}", repr(str(root)))
                      .replace("{out!r}", repr(str(out))), encoding="utf-8")
    python = Path(sys.executable).with_name("pythonw.exe")  # 不带控制台窗口的，不然会抢到最前面
    done = subprocess.run(["runas", "/trustlevel:0x20000", f'"{python}" "{script}"'], capture_output=True, text=True)
    if done.returncode:
        pytest.skip(f"这台机器不能换成普通身份：{done.stdout}{done.stderr}")

    def said(word: str) -> bool:
        return out.exists() and word in out.read_text(encoding="utf-8")

    assert game.pump(40.0, lambda: said("registered")), "普通身份的程序没有跑起来"
    assert game.come_to_front()
    player.press(TILDE, SCAN)
    assert game.pump(10.0, lambda: said("done"))
    report = dict(line.partition(" ")[::2] for line in out.read_text(encoding="utf-8").splitlines())
    import winreg

    exec(LEVEL, scope := {})
    with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\Microsoft\Windows\CurrentVersion\Policies\System") as key:
        report.update(mine=scope["LEVEL"](), lua=winreg.QueryValueEx(key, "EnableLUA")[0], keys=game.keys)
    print(report)
    assert report["admin"] == "False" and report["front"] == GAME_WINDOW_CLASS
    assert report["registered"] == "True" and report["pressed"] == "[100]"
    assert report["seen"] == "False", report
    assert 0x41 not in game.keys, report
