"""查进程。真正的查询只有 Windows 上能测。"""

import os
import subprocess
import sys

import pytest

from grandmaster.system.process import command_line, process_ids
from grandmaster.system.windows import cursor_position, foreground_window


@pytest.mark.skipif(sys.platform == "win32", reason="别的系统上应当安静地返回空")
def test_other_systems():
    assert process_ids("x.exe") == [] and command_line(os.getpid()) is None
    assert foreground_window() is None and cursor_position() is None


@pytest.mark.skipif(sys.platform != "win32", reason="只有 Windows 上有")
def test_windows():
    from grandmaster.game.tft_client import parse_command_line

    child = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)", "-LeagueClientPort=51234", "-LeagueClientAuthToken=测试_ab-1"])
    try:
        pids = process_ids(os.path.basename(sys.executable).upper())  # 不分大小写
        assert os.getpid() in pids
        text = command_line(child.pid)
        assert "-LeagueClientPort=51234" in text and text.rstrip('"').endswith("测试_ab-1")
        assert parse_command_line(text.replace("测试_", "")).token == "ab-1"
    finally:
        child.kill()
        child.wait()
    assert process_ids("没有这个程序.exe") == [] and command_line(4) in (None, "")  # 4 是系统进程，没有权限也不能出错
    foreground_window(), cursor_position()  # 无人登录的机器上可能没有窗口，只要求不出错
