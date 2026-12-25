"""换成管理员身份重新打开。"""

import os
import subprocess
import sys
import time

import pytest

pytest.importorskip("PySide6")

from grandmaster.app.gui import reopen_as_admin  # noqa: E402
from grandmaster.system import elevation  # noqa: E402


class Single:
    def __init__(self) -> None:
        self.log: list[str] = []

    def release(self) -> None:
        self.log.append("让出")

    def listen(self) -> None:
        self.log.append("占回来")


def test_makes_room_first(monkeypatch):
    """先让出位置再打开：不然新开的那个以为已经有一个，自己就退出了。"""
    single = Single()
    monkeypatch.setattr(elevation, "open_as_admin", lambda: single.log.append("打开") or True)
    assert reopen_as_admin(single) is True and single.log == ["让出", "打开"]


def test_stays_when_the_player_says_no(monkeypatch):
    single = Single()
    monkeypatch.setattr(elevation, "open_as_admin", lambda: False)
    assert reopen_as_admin(single) is False and single.log == ["让出", "占回来"]


def test_opens_itself_again(monkeypatch):
    monkeypatch.setattr(sys, "executable", r"C:\海斗 助手\HaidouAssistant.exe")
    assert elevation.launch_command() == (sys.executable, "-m grandmaster")
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    assert elevation.launch_command() == (sys.executable, "")


@pytest.mark.skipif(sys.platform == "win32", reason="Windows 上真的会弹确认框")
def test_not_on_windows():
    assert elevation.is_admin() is False and elevation.open_as_admin() is False


@pytest.mark.skipif(sys.platform != "win32" or not os.environ.get("CI"), reason="会真的再打开一个程序，只在 Windows 测试机上跑")
def test_really_opens_with_admin_rights(monkeypatch, tmp_path):
    """真的调一次系统的「以管理员身份运行」。测试机本来就是管理员，不会弹确认框。"""
    script, out = tmp_path / "再开 一个.py", tmp_path / "结果.txt"
    script.write_text("import ctypes, pathlib, sys\n"
                      "pathlib.Path(sys.argv[1]).write_text(str(bool(ctypes.windll.shell32.IsUserAnAdmin())))\n", encoding="utf-8")
    monkeypatch.setattr(elevation, "launch_command", lambda: (sys.executable, subprocess.list2cmdline([str(script), str(out)])))
    single = Single()
    assert reopen_as_admin(single) is True and single.log == ["让出"]
    end = time.monotonic() + 20
    while not (out.exists() and out.read_text()) and time.monotonic() < end:
        time.sleep(0.1)
    assert out.read_text() == "True"
