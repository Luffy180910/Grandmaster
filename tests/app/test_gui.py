"""换成管理员身份重新打开。"""

import sys

import pytest

pytest.importorskip("PySide6")

from hexaram.app.gui import reopen_as_admin  # noqa: E402
from hexaram.system import elevation  # noqa: E402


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
    assert elevation.launch_command() == (sys.executable, "-m hexaram")
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    assert elevation.launch_command() == (sys.executable, "")


@pytest.mark.skipif(sys.platform == "win32", reason="Windows 上真的会弹确认框")
def test_not_on_windows():
    assert elevation.is_admin() is False and elevation.open_as_admin() is False
