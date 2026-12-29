"""系统托盘：默认点关闭藏进隐藏栏，关掉开关后直接退出，托盘右键可彻底退出。"""

import pytest

pytest.importorskip("PySide6")


def test_close_hides_to_tray_by_default(qapp, monkeypatch):
    from PySide6.QtWidgets import QWidget

    from grandmaster.config import Settings
    from grandmaster.ui.shell.tray import Tray

    s = Settings()
    assert s.close_to_tray is True
    quit_calls = []
    win = QWidget()
    tray = Tray(win, s, lambda: quit_calls.append(1), available=True)
    monkeypatch.setattr(tray.icon, "showMessage", lambda *a, **k: None)

    win.show()
    assert not win.close()  # 关闭事件被拦截，不退出程序
    assert win.isHidden() and not quit_calls

    tray.show_window()
    assert win.isVisible()

    tray.quit_app()
    assert quit_calls == [1]


def test_close_exits_when_tray_setting_is_off(qapp):
    from PySide6.QtWidgets import QWidget

    from grandmaster.config import Settings
    from grandmaster.ui.shell.tray import Tray

    s = Settings(close_to_tray=False)
    quit_calls = []
    win = QWidget()
    Tray(win, s, lambda: quit_calls.append(1), available=True)

    win.show()
    assert win.close()
    assert quit_calls == [1]
