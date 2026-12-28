"""程序更新的流程：检查、下载、重试、定时重查，以及界面上的显示。用假的更新器，不联网。"""

import pytest

pytest.importorskip("PySide6")

from PySide6.QtCore import Qt
from PySide6.QtTest import QTest

from grandmaster.services.models import ClientSnapshot
from grandmaster.system.updater import AvailableUpdate, UpdateCheckFailed
from tests.helpers import wait_for

NEW = AvailableUpdate("9.9.9", 1000, True, "", object())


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


@pytest.fixture()
def reopen(qapp, settings):
    """``reopen(更新器)``：打开一次程序，返回控制器。可以开几次，都读同一个文件夹里的东西。"""
    from grandmaster.services.controller import Controller

    opened = []

    def build(updater):
        c = Controller(settings)
        c.updates.updater = updater
        c.game.start = lambda: None
        opened.append(c)
        return c

    settings.auto_update_app = True
    yield build
    for c in opened:
        c.shutdown()


def test_update_flow_in_ui(reopen):
    from grandmaster.ui.window import MainWindow

    upd = AvailableUpdate("0.5.29", 300_000, True, "", object())
    fake = FakeUpdater(upd)
    c = reopen(fake)
    w = MainWindow(c)
    c.updates.check(auto=True)  # 自动模式：发现就下载
    assert wait_for(lambda: c.updates.state["state"] == "ready")
    assert fake.calls == ["check", "download"]
    assert w.sidebar.btn_update.isVisibleTo(w) and "0.5.29" in w.sidebar.btn_update.text()
    assert not w.settings_page.updates.btn_apply.isHidden()

    restarted = []
    c.updates.restartRequested.connect(lambda: restarted.append(True))
    c.updates.apply()
    c.updates.apply()  # 重复点不再起第二个 Update.exe
    assert fake.calls == ["check", "download", "restart"] and restarted == [True]
    c.shutdown()  # 已经安排过重启安装，退出收尾时不再重复调 apply_on_exit
    assert fake.calls == ["check", "download", "restart"]

    # 手动检查：只提示，不自动下载
    c = reopen(FakeUpdater(upd))
    w = MainWindow(c)
    c.updates.check(auto=False)
    assert wait_for(lambda: c.updates.state["state"] == "available")
    assert "增量更新 293 KB" in w.settings_page.updates.status.text()
    assert not w.settings_page.updates.btn_download.isHidden()
    c.updates.download()
    assert wait_for(lambda: c.updates.state["state"] == "ready")

    # 已是最新
    c = reopen(FakeUpdater(None))
    c.updates.check()
    assert wait_for(lambda: c.updates.state["state"] == "none")


def test_check_repeats_while_running(window):
    """已是最新也会每天再查；失败时几分钟后重试；对局中先不查。"""
    w, c, fake = window, window.c, FakeUpdater(None)
    c.settings.auto_update_app = True
    c.updates.updater = fake
    c.updates.check(auto=True)
    assert wait_for(lambda: c.updates.state["state"] == "none")
    assert "已是最新" in w.sidebar.version_btn.text() and "检查" in w.settings_page.updates.status.text()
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
    shown = w.settings_page.updates.status.text()  # 具体原因只放在更新日志里
    assert "国内和 GitHub 的下载地址都没连上" in shown and "os error" not in shown

    c.game.snapshot = ClientSnapshot(phase="InProgress")
    c.updates.state = {"state": "idle"}
    c.updates.auto_check()
    assert c.updates.state["state"] == "idle" and c.updates._timer.interval() == 5 * 60_000

    c.game.snapshot = ClientSnapshot()
    fake.check = lambda patient: NEW
    w.sidebar.version_btn.click()  # 点版本号：检查并下载
    assert wait_for(lambda: c.updates.state["state"] == "ready")
    n = len(fake.calls)
    c.updates.check(auto=True)  # 已经下载好，不重复下载
    assert len(fake.calls) == n and c.updates.state["state"] == "ready"


def test_checked_once_a_day(reopen):
    """今天查过就不再查；没查成功不算；重新打开程序也记得。"""
    fake = FakeUpdater(None)
    first = reopen(fake)
    first.updates.start()
    assert wait_for(lambda: first.updates.state["state"] == "none") and fake.patient  # 自己查的，多等一会儿
    first.shutdown()

    again = reopen(fake)
    again.updates.start()
    assert again.updates.state["state"] == "idle" and "已是最新版本（刚刚" in again.updates.state["text"]
    assert fake.calls == ["check"]
    assert 19 * 3600_000 < again.updates._timer.interval() <= 20 * 3600_000  # 一直开着的话，到时间再查
    again.updates.check()  # 手动检查随时可以
    assert wait_for(lambda: fake.calls == ["check", "check"]) and not fake.patient  # 玩家点的，要快


def test_downloaded_but_not_installed_is_found_again(reopen):
    """下好了新版本，退出时却没装上：下次打开还是旧版本，不能说「已是最新」。"""
    fake = FakeUpdater(NEW)
    for _ in range(2):
        c = reopen(fake)
        c.updates.start()
        assert wait_for(lambda updates=c.updates: updates.state["state"] == "ready")
        c.shutdown()
    assert fake.calls.count("check") == 2


@pytest.mark.parametrize("found, asked", [(None, True), (NEW, False)])
def test_new_version_brings_the_data(reopen, monkeypatch, found, asked):
    """有新版本时数据跟着它来，不单独下；没有新版本、数据又太久没更新才单独查。"""
    c = reopen(FakeUpdater(found))
    c.settings.auto_update_data = True
    calls = []
    monkeypatch.setattr(c.data, "start", lambda: None)
    monkeypatch.setattr(c.data, "update", lambda: calls.append("aram"))
    c.start()
    assert calls == []  # 正在查新版本，先等结果
    assert wait_for(lambda: c.updates.state["state"] in ("none", "ready"))
    assert bool(calls) is asked


def test_trial_switch(reopen, tmp_path, monkeypatch):
    """试用版的开关平时不显示，连点五下版本号才出来；打开、关掉都马上换一套地址重新查，下好没装的不要了。"""
    from grandmaster.services import update_service
    from grandmaster.system.update_sources import SOURCES, TRIAL_SOURCES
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
    c = reopen(None)
    w = MainWindow(c)
    page = w.settings_page.updates
    text = page.status.text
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

    c.settings.trial_builds = True  # 打开过的一直显示
    w = MainWindow(reopen(FakeUpdater(None)))
    assert not w.settings_page.updates.trial_toggle.isHidden()


def test_recent_data_is_not_checked(reopen, monkeypatch):
    """刚装好的版本：数据是打包那天的，一周之内完全不用为数据联网。"""
    import time

    c = reopen(FakeUpdater(None))
    c.settings.auto_update_app, c.settings.auto_update_data = False, True
    calls = []
    monkeypatch.setattr(c.data, "start", lambda: None)
    monkeypatch.setattr(c.data, "update", lambda: calls.append(1))
    c.checks.packaged_at = time.time() - 6 * 24 * 3600
    c.start()
    assert calls == []
    c.checks.packaged_at -= 2 * 24 * 3600
    c._refresh_data()
    assert calls == [1]


@pytest.mark.parametrize("install, calls", [(False, []), (True, ["exit"])])
def test_reopening_as_admin_leaves_the_update_for_later(controller, install, calls):
    """换成管理员身份重新打开时，新开的那个马上就在用这些文件，退出时不能装。"""
    controller.updates.updater = FakeUpdater(None)
    controller.updates._set_state({"state": "ready", "text": "", "update": object()})
    controller.shutdown(install)
    assert controller.updates.updater.calls == calls


def test_apply_error_stays_open_and_shows_message(controller):
    """启动 Update.exe 失败时不能退出，让玩家看到报错并能重试。"""
    fake = FakeUpdater(None)
    fake.apply_and_restart = lambda _upd: (_ for _ in ()).throw(OSError("Update.exe 找不到"))
    controller.updates.updater = fake
    controller.updates._set_state({"state": "ready", "text": "", "update": NEW})
    restarted = []
    controller.updates.restartRequested.connect(lambda: restarted.append(True))
    controller.updates.apply()
    assert restarted == [] and controller.updates.state["state"] == "error"
    assert "安装更新失败" in controller.updates.state["text"]
