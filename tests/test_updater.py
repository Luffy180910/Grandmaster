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


# ---------------------------------------------------------------------- 用真正的 Velopack 库 + 本机服务器
FEED = {"Assets": [{"PackageId": "HaidouAssistant", "Version": "0.10.28", "Type": "Full",
                    "FileName": "HaidouAssistant-0.10.28-full.nupkg", "SHA1": "A" * 40, "SHA256": "B" * 64,
                    "Size": 53587309, "NotesMarkdown": "", "NotesHTML": ""}]}


def installed_app(tmp_path, version):
    """在临时目录里摆出一个「已安装某个版本」的样子。"""
    velopack = pytest.importorskip("velopack")
    root = tmp_path / f"app-{version}"
    (root / "current").mkdir(parents=True)
    (root / "packages").mkdir()
    (root / "Update.exe").write_bytes(b"x")
    manifest = root / "current" / "sq.version"
    manifest.write_text(
        '<?xml version="1.0" encoding="utf-8"?>'
        '<package xmlns="http://schemas.microsoft.com/packaging/2010/07/nuspec.xsd"><metadata>'
        f"<id>HaidouAssistant</id><title>t</title><version>{version}</version><channel>win</channel>"
        "<mainExe>HexAram.exe</mainExe><os>win</os><rid>win</rid></metadata></package>", encoding="utf-8")
    return velopack.VelopackLocatorConfig(root, root / "Update.exe", root / "packages", manifest, root / "current", False)


@pytest.fixture
def feed_url():
    import json
    import threading
    from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):  # noqa: N802
            body = json.dumps(FEED).encode()
            self.send_response(200)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *args):
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{server.server_port}"
    server.shutdown()


@pytest.fixture
def silent_url():
    """能连上、但永远不回数据的服务器：国内连 GitHub 常见的样子。"""
    import socket
    import threading

    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    s.listen(8)
    held = []

    def accept():
        try:
            while True:
                held.append(s.accept())
        except OSError:
            pass

    threading.Thread(target=accept, daemon=True).start()
    yield f"http://127.0.0.1:{s.getsockname()[1]}"
    for conn, _ in held:
        conn.close()
    s.close()


def test_0_9_recognises_0_10(tmp_path, feed_url):
    """版本号按数字比较：0.10 比 0.9 新，不是按字母顺序。"""
    source = [lambda v: v.HttpSource(feed_url)]
    upd = AppUpdater(sources=source, locator=installed_app(tmp_path, "0.9.28")).check()
    assert upd is not None and upd.version == "0.10.28"
    for version in ("0.10.28", "0.11.28"):
        assert AppUpdater(sources=source, locator=installed_app(tmp_path, version)).check() is None


def test_stalled_connection_falls_back_then_fails_loudly(tmp_path, feed_url, silent_url):
    from hexaram.updater import UpdateCheckFailed

    locator = installed_app(tmp_path, "0.9.28")
    stalled, good = (lambda v: v.HttpSource(silent_url)), (lambda v: v.HttpSource(feed_url))
    t0 = time.monotonic()
    u = AppUpdater(sources=[stalled, good], locator=locator, check_timeout=1.0)
    assert u.check().version == "0.10.28"  # 第一个地址卡住，换第二个
    assert u._active == 1 and time.monotonic() - t0 < 5
    with pytest.raises(UpdateCheckFailed):  # 全都卡住：报失败，不能说「已是最新」
        AppUpdater(sources=[stalled, stalled], locator=locator, check_timeout=0.5).check()


def test_download_stall_is_reported():
    class Manager:
        def download_updates(self, info, progress):
            for pct in (10, 20, 30):
                time.sleep(0.4)
                progress(pct)
            time.sleep(30)

    u = AppUpdater(sources=[None], stall_timeout=0.8)
    u._managers[0] = Manager()
    seen = []
    with pytest.raises(TimeoutError):  # 有进展就一直等，没进展才算卡住
        u.download(AvailableUpdate("0.10.28", 1, True, "", object()), seen.append)
    assert seen == [10, 20, 30]


def test_check_repeats_while_running(tmp_path, monkeypatch):
    """启动时已是最新也会定时再查；失败时几分钟后重试；对局中先不查。"""
    pytest.importorskip("PySide6")
    from PySide6.QtWidgets import QApplication

    from hexaram.config import Settings
    from hexaram.ui import main_window as mw
    from hexaram.ui.controller import ClientSnapshot, Controller
    from hexaram.ui.main_window import MainWindow
    from hexaram.ui.theme import Theme

    app = QApplication.instance() or QApplication([])  # noqa: F841
    monkeypatch.setattr(mw, "app_data_dir", lambda: tmp_path / "app")
    settings = Settings(data_dir=str(tmp_path / "data"), auto_update_data=False, ocr_backend="none")
    settings.save = lambda *a, **k: None
    c = Controller(settings)
    w = MainWindow(c, None, Theme.create())
    fake = FakeUpdater(None)
    c.updater = fake
    try:
        c.check_app_update(auto=True)
        assert wait_for(lambda: c.update_state["state"] == "none")
        assert "已是最新" in w.version_btn.text() and "检查" in w.update_text.text()
        assert c._update_timer.isActive() and c._update_timer.interval() == 120 * 60_000

        def boom():
            raise RuntimeError("连不上")

        fake.check = boom
        waits = []
        for _ in range(4):
            c._auto_check_update()
            assert wait_for(lambda: c.update_state["state"] == "error")
            waits.append(c._update_timer.interval() // 60_000)
            c.update_state = {"state": "idle"}
        assert waits == [2, 10, 30, 30]
        assert "没成功" in w.version_btn.text()

        c.snapshot = ClientSnapshot(phase="InProgress")
        c.update_state = {"state": "idle"}
        c._auto_check_update()
        assert c.update_state["state"] == "idle" and c._update_timer.interval() == 5 * 60_000

        c.snapshot = ClientSnapshot()
        fake.check = lambda: AvailableUpdate("9.9.9", 1000, True, "", object())
        w.version_btn.click()  # 点版本号：检查并下载
        assert wait_for(lambda: c.update_state["state"] == "ready")
        n = len(fake.calls)
        c.check_app_update(auto=True)  # 已经下载好，不重复下载
        assert len(fake.calls) == n and c.update_state["state"] == "ready"
    finally:
        c.shutdown()
        w.close()
