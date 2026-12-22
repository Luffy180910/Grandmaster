"""程序更新的流程：检查、下载、重试、定时重查，以及界面上的显示。用假的更新器，不联网。"""

import pytest

pytest.importorskip("PySide6")

from hexaram.system.updater import AvailableUpdate  # noqa: E402
from tests.helpers import wait_for  # noqa: E402


class FakeUpdater:
    def __init__(self, update):
        self.update = update
        self.calls = []

    def check(self):
        self.calls.append("check")
        return self.update

    def download(self, upd, progress=None):
        self.calls.append("download")
        if progress:
            progress(50)

    def apply_and_restart(self, upd):
        self.calls.append("restart")

    def apply_on_exit(self, upd):
        self.calls.append("exit")


def test_update_flow_in_ui(qapp, tmp_path, monkeypatch):
    from hexaram.config import Settings
    from hexaram.services.controller import Controller
    from hexaram.ui import window as mw
    from hexaram.ui.theme import Theme
    from hexaram.ui.window import MainWindow

    monkeypatch.setattr(mw, "app_data_dir", lambda: tmp_path / "app")
    settings = Settings(data_dir=str(tmp_path / "data"), auto_update_data=False, ocr_backend="none")
    settings.save = lambda *a, **k: None
    c = Controller(settings)
    w = MainWindow(c, None, Theme.create())
    upd = AvailableUpdate("0.5.29", 300_000, True, "", object())
    fake = FakeUpdater(upd)
    c.updates.updater = fake

    c.updates.check(auto=True)  # 自动模式：发现就下载
    assert wait_for(lambda: c.updates.state["state"] == "ready")
    assert fake.calls == ["check", "download"]
    assert w.sidebar.btn_update.isVisibleTo(w) and "0.5.29" in w.sidebar.btn_update.text()
    assert not w.settings_page.btn_apply_update.isHidden()

    c.updates.apply()
    assert fake.calls[-1] == "restart"
    c.shutdown()  # 已下载未安装：退出时静默安装
    assert fake.calls[-1] == "exit"

    # 手动检查：只提示，不自动下载
    c2 = Controller(settings)
    w2 = MainWindow(c2, None, Theme.create())
    fake2 = FakeUpdater(upd)
    c2.updates.updater = fake2
    c2.updates.check(auto=False)
    assert wait_for(lambda: c2.updates.state["state"] == "available")
    assert "增量更新 293 KB" in w2.settings_page.update_text.text()
    assert not w2.settings_page.btn_download_update.isHidden()
    c2.updates.download()
    assert wait_for(lambda: c2.updates.state["state"] == "ready")

    # 已是最新
    c3 = Controller(settings)
    c3.updates.updater = FakeUpdater(None)
    c3.updates.check()
    assert wait_for(lambda: c3.updates.state["state"] == "none")
    for x in (c2, c3):
        x.shutdown()


def test_check_repeats_while_running(qapp, tmp_path, monkeypatch):
    """启动时已是最新也会定时再查；失败时几分钟后重试；对局中先不查。"""
    from hexaram.config import Settings
    from hexaram.services.controller import Controller
    from hexaram.services.models import ClientSnapshot
    from hexaram.ui import window as mw
    from hexaram.ui.theme import Theme
    from hexaram.ui.window import MainWindow

    monkeypatch.setattr(mw, "app_data_dir", lambda: tmp_path / "app")
    settings = Settings(data_dir=str(tmp_path / "data"), auto_update_data=False, ocr_backend="none")
    settings.save = lambda *a, **k: None
    c = Controller(settings)
    w = MainWindow(c, None, Theme.create())
    fake = FakeUpdater(None)
    c.updates.updater = fake
    try:
        c.updates.check(auto=True)
        assert wait_for(lambda: c.updates.state["state"] == "none")
        assert "已是最新" in w.sidebar.version_btn.text() and "检查" in w.settings_page.update_text.text()
        assert c.updates._timer.isActive() and c.updates._timer.interval() == 120 * 60_000

        def boom():
            raise RuntimeError("连不上")

        fake.check = boom
        waits = []
        for _ in range(4):
            c.updates.auto_check()
            assert wait_for(lambda: c.updates.state["state"] == "error")
            waits.append(c.updates._timer.interval() // 60_000)
            c.updates.state = {"state": "idle"}
        assert waits == [2, 10, 30, 30]
        assert "没成功" in w.sidebar.version_btn.text()

        c.game.snapshot = ClientSnapshot(phase="InProgress")
        c.updates.state = {"state": "idle"}
        c.updates.auto_check()
        assert c.updates.state["state"] == "idle" and c.updates._timer.interval() == 5 * 60_000

        c.game.snapshot = ClientSnapshot()
        fake.check = lambda: AvailableUpdate("9.9.9", 1000, True, "", object())
        w.sidebar.version_btn.click()  # 点版本号：检查并下载
        assert wait_for(lambda: c.updates.state["state"] == "ready")
        n = len(fake.calls)
        c.updates.check(auto=True)  # 已经下载好，不重复下载
        assert len(fake.calls) == n and c.updates.state["state"] == "ready"
    finally:
        c.shutdown()
        w.close()
