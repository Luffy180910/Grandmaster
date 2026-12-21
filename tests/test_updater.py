"""程序自动更新：Velopack 信息整理和界面流程（用假的更新器，不联网）。"""

import time
from types import SimpleNamespace

import pytest

from hexaram.updater import AppUpdater, AvailableUpdate, UpdaterUnavailable, summarize


def asset(version, size, kind="Full"):
    return SimpleNamespace(Version=version, Size=size, Type=kind, NotesMarkdown="更新说明")


def test_summarize_delta_and_full():
    info = SimpleNamespace(TargetFullRelease=asset("0.5.29", 45_000_000),
                           DeltasToTarget=[asset("0.5.29", 300_000, "Delta"), asset("0.5.30", 200_000, "Delta")])
    u = summarize(info)
    assert u.version == "0.5.29" and u.is_delta and u.download_bytes == 500_000
    assert u.download_text == "488 KB"
    full = summarize(SimpleNamespace(TargetFullRelease=asset("0.6.30", 45_000_000), DeltasToTarget=[]))
    assert not full.is_delta and full.download_text == "42.9 MB"


def test_not_installed_raises_friendly_error():
    pytest.importorskip("velopack")
    with pytest.raises(UpdaterUnavailable):
        AppUpdater().check()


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


def wait_for(cond, timeout=5.0):
    from PySide6.QtWidgets import QApplication

    end = time.time() + timeout
    while time.time() < end:
        QApplication.processEvents()
        if cond():
            return True
        time.sleep(0.02)
    return False


def test_update_flow_in_ui(tmp_path, monkeypatch):
    pytest.importorskip("PySide6")
    from PySide6.QtWidgets import QApplication

    from hexaram.config import Settings
    from hexaram.ui import main_window as mw
    from hexaram.ui.controller import Controller
    from hexaram.ui.main_window import MainWindow
    from hexaram.ui.theme import Theme

    app = QApplication.instance() or QApplication([])  # noqa: F841
    monkeypatch.setattr(mw, "app_data_dir", lambda: tmp_path / "app")
    settings = Settings(data_dir=str(tmp_path / "data"), auto_update_data=False, ocr_backend="none")
    settings.save = lambda *a, **k: None
    c = Controller(settings)
    w = MainWindow(c, None, Theme.create())
    upd = AvailableUpdate("0.5.29", 300_000, True, "", object())
    fake = FakeUpdater(upd)
    c.updater = fake

    c.check_app_update(auto=True)  # 自动模式：发现就下载
    assert wait_for(lambda: c.update_state["state"] == "ready")
    assert fake.calls == ["check", "download"]
    assert w.btn_update_side.isVisibleTo(w) and "0.5.29" in w.btn_update_side.text()
    assert not w.btn_apply_update.isHidden()

    c.apply_app_update()
    assert fake.calls[-1] == "restart"
    c.shutdown()  # 已下载未安装：退出时静默安装
    assert fake.calls[-1] == "exit"

    # 手动检查：只提示，不自动下载
    c2 = Controller(settings)
    w2 = MainWindow(c2, None, Theme.create())
    fake2 = FakeUpdater(upd)
    c2.updater = fake2
    c2.check_app_update(auto=False)
    assert wait_for(lambda: c2.update_state["state"] == "available")
    assert "增量更新 293 KB" in w2.update_text.text()
    assert not w2.btn_download_update.isHidden()
    c2.download_app_update()
    assert wait_for(lambda: c2.update_state["state"] == "ready")

    # 已是最新
    c3 = Controller(settings)
    c3.updater = FakeUpdater(None)
    c3.check_app_update()
    assert wait_for(lambda: c3.update_state["state"] == "none")
    for x in (c2, c3):
        x.shutdown()
