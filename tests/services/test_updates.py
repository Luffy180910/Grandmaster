"""程序更新的流程：检查、下载、重试、定时重查，以及界面上的显示。用假的更新器，不联网。"""

import pytest

pytest.importorskip("PySide6")

from PySide6.QtCore import Qt  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402

from grandmaster.system.updater import AvailableUpdate, UpdateCheckFailed  # noqa: E402
from tests.helpers import wait_for  # noqa: E402


class FakeUpdater:
    def __init__(self, update):
        self.update = update
        self.calls = []

    def check(self, patient=False):
        self.calls.append("check")
        self.patient = patient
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
    from grandmaster.config import Settings
    from grandmaster.services.controller import Controller
    from grandmaster.ui import window as mw
    from grandmaster.ui.theme import Theme
    from grandmaster.ui.window import MainWindow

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
    """已是最新也会每天再查；失败时几分钟后重试；对局中先不查。"""
    from grandmaster.config import Settings
    from grandmaster.services.controller import Controller
    from grandmaster.services.models import ClientSnapshot
    from grandmaster.ui import window as mw
    from grandmaster.ui.theme import Theme
    from grandmaster.ui.window import MainWindow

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
        assert c.updates._timer.isActive() and c.updates._timer.interval() == 20 * 60 * 60_000  # 一天查一次

        def boom(patient):
            raise UpdateCheckFailed("国内（CNB）：没查成（os error 111）")

        fake.check = boom
        waits = []
        for _ in range(4):
            c.updates.auto_check()
            assert wait_for(lambda: c.updates.state["state"] == "error")
            waits.append(c.updates._timer.interval() // 60_000)
            c.updates.state = {"state": "idle"}
        assert waits == [2, 10, 30, 20 * 60]  # 连着三次不行就等明天，不一直去连
        assert "没成功" in w.sidebar.version_btn.text()
        shown = w.settings_page.update_text.text()  # 具体原因只放在更新日志里
        assert "国内和 GitHub 的下载地址都没连上" in shown and "os error" not in shown

        c.game.snapshot = ClientSnapshot(phase="InProgress")
        c.updates.state = {"state": "idle"}
        c.updates.auto_check()
        assert c.updates.state["state"] == "idle" and c.updates._timer.interval() == 5 * 60_000

        c.game.snapshot = ClientSnapshot()
        fake.check = lambda patient: AvailableUpdate("9.9.9", 1000, True, "", object())
        w.sidebar.version_btn.click()  # 点版本号：检查并下载
        assert wait_for(lambda: c.updates.state["state"] == "ready")
        n = len(fake.calls)
        c.updates.check(auto=True)  # 已经下载好，不重复下载
        assert len(fake.calls) == n and c.updates.state["state"] == "ready"
    finally:
        c.shutdown()
        w.close()


def make_controller(tmp_path, updater, **settings):
    from grandmaster.config import Settings
    from grandmaster.services.controller import Controller

    s = Settings(data_dir=str(tmp_path / "data"), ocr_backend="none", **settings)
    s.save = lambda *a, **k: None
    c = Controller(s)
    c.updates.updater = updater
    c.game.start = lambda: None
    return c


def test_checked_once_a_day(qapp, tmp_path):
    """今天查过就不再查；没查成功不算；重新打开程序也记得。"""
    fake = FakeUpdater(None)
    first = make_controller(tmp_path, fake, auto_update_data=False)
    first.updates.start()
    assert wait_for(lambda: first.updates.state["state"] == "none") and fake.patient  # 自己查的，多等一会儿
    first.shutdown()

    again = make_controller(tmp_path, fake, auto_update_data=False)
    again.updates.start()
    assert again.updates.state["state"] == "idle" and "已是最新版本（刚刚" in again.updates.state["text"]
    assert fake.calls == ["check"]
    assert 19 * 3600_000 < again.updates._timer.interval() <= 20 * 3600_000  # 一直开着的话，到时间再查
    again.updates.check()  # 手动检查随时可以
    assert wait_for(lambda: fake.calls == ["check", "check"]) and not fake.patient  # 玩家点的，要快
    again.shutdown()


def test_downloaded_but_not_installed_is_found_again(qapp, tmp_path):
    """下好了新版本，退出时却没装上：下次打开还是旧版本，不能说「已是最新」。"""
    fake = FakeUpdater(AvailableUpdate("9.9.9", 1000, True, "", object()))
    for _ in range(2):
        c = make_controller(tmp_path, fake, auto_update_data=False)
        c.updates.start()
        assert wait_for(lambda: c.updates.state["state"] == "ready")
        c.shutdown()
    assert fake.calls.count("check") == 2


@pytest.mark.parametrize("found, asked", [(None, True), (AvailableUpdate("9.9.9", 1000, True, "", object()), False)])
def test_new_version_brings_the_data(qapp, tmp_path, monkeypatch, found, asked):
    """有新版本时数据跟着它来，不单独下；没有新版本、数据又太久没更新才单独查。"""
    c = make_controller(tmp_path, FakeUpdater(found))
    calls = []
    monkeypatch.setattr(c.data, "start", lambda: None)
    monkeypatch.setattr(c.data, "update", lambda: calls.append("aram"))
    c.start()
    assert calls == []  # 正在查新版本，先等结果
    assert wait_for(lambda: c.updates.state["state"] in ("none", "ready"))
    assert bool(calls) is asked
    c.shutdown()


def test_trial_switch(qapp, tmp_path, monkeypatch):
    """试用版的开关平时不显示，连点五下版本号才出来；打开、关掉都马上换一套地址重新查，下好没装的不要了。"""
    from grandmaster.services import update_service
    from grandmaster.system.update_sources import SOURCES, TRIAL_SOURCES
    from grandmaster.ui.theme import Theme
    from grandmaster.ui.window import MainWindow

    made, version, waiting = [], ["0.20.29"], tmp_path / "packages" / "Grandmaster-0.21.30-trial.7-windows-full.nupkg"
    waiting.parent.mkdir()

    class Updater(update_service.AppUpdater):
        def __init__(self, sources, back_to_stable=False):
            super().__init__(sources, back_to_stable=back_to_stable)
            made.append((sources, back_to_stable))

        def _packages(self):
            return waiting.parent

        def check(self, patient=False):
            if self.back_to_stable:
                return AvailableUpdate("0.20.29", 50 << 20, False, "", object(), is_downgrade=True)
            return AvailableUpdate("0.21.30-trial.7", 1000, True, "", object()) if self._sources != SOURCES else None

    monkeypatch.setattr(update_service, "AppUpdater", Updater)
    for name in ("is_trial", "app_version"):
        real = getattr(update_service, name)
        monkeypatch.setattr(update_service, name, lambda v=None, real=real, name=name: (
            version[0] if name == "app_version" else real(v or version[0])))
    c = make_controller(tmp_path, None, auto_update_data=False)
    w = MainWindow(c, None, Theme.create())
    page = w.settings_page
    text = page.update_text.text
    assert page.trial_toggle.isHidden() and page.trial_note.isHidden()
    for _ in range(5):
        QTest.mouseClick(page.version_label, Qt.LeftButton)
    assert not page.trial_toggle.isHidden() and not page.trial_toggle.isChecked() and made == []

    page.trial_toggle.click()
    assert wait_for(lambda: c.updates.state["state"] == "available") and c.settings.trial_builds
    assert made[-1] == (TRIAL_SOURCES + SOURCES, False) and "发现试用版 v0.21.30-trial.7（增量更新" in text()

    c.updates._set_state({"state": "ready", "text": "", "update": c.updates.state["update"]})  # 下好了还没装，又关掉
    waiting.write_bytes(b"x")
    page.trial_toggle.click()
    assert wait_for(lambda: c.updates.state["state"] == "none") and made[-1] == (SOURCES, False) and not waiting.exists()

    version[0] = "0.21.30-trial.7"  # 装上了试用版
    page.trial_toggle.click()
    assert wait_for(lambda: c.updates.state["state"] == "available") and made[-1] == (TRIAL_SOURCES, False)
    page.trial_toggle.click()
    assert wait_for(lambda: "可以装回正式版 v0.20.29（完整更新 50.0 MB）" in text()) and made[-1] == (SOURCES, True)
    c.shutdown()

    c = make_controller(tmp_path, FakeUpdater(None), trial_builds=True)  # 打开过的一直显示
    assert not MainWindow(c, None, Theme.create()).settings_page.trial_toggle.isHidden()
    c.shutdown()


def test_recent_data_is_not_checked(qapp, tmp_path, monkeypatch):
    """刚装好的版本：数据是打包那天的，一周之内完全不用为数据联网。"""
    import time

    c = make_controller(tmp_path, FakeUpdater(None), auto_update_app=False)
    calls = []
    monkeypatch.setattr(c.data, "start", lambda: None)
    monkeypatch.setattr(c.data, "update", lambda: calls.append(1))
    c.checks.packaged_at = time.time() - 6 * 24 * 3600
    c.start()
    assert calls == []
    c.checks.packaged_at -= 2 * 24 * 3600
    c._refresh_data()
    assert calls == [1]
    c.shutdown()


def test_reopening_as_admin_leaves_the_update_for_later(qapp, tmp_path):
    """换成管理员身份重新打开时，新开的那个马上就在用这些文件，退出时不能装。"""
    from grandmaster.config import Settings
    from grandmaster.services.controller import Controller

    for install, calls in ((False, []), (True, ["exit"])):
        settings = Settings(data_dir=str(tmp_path / "data"), auto_update_data=False, ocr_backend="none")
        c = Controller(settings)
        c.updates.updater = FakeUpdater(None)
        c.updates._set_state({"state": "ready", "text": "", "update": object()})
        c.shutdown(install)
        assert c.updates.updater.calls == calls
