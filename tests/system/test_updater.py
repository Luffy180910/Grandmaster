"""Velopack 更新器：整理信息、超时和备用地址。不联网，部分用真正的 Velopack 库配本机服务器。"""

import time
from types import SimpleNamespace

import pytest

from hexaram.system.updater import AppUpdater, AvailableUpdate, UpdaterUnavailable, summarize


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
    from hexaram.system.updater import UpdateCheckFailed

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


def test_broken_delta_falls_back_to_resumable_full_download(monkeypatch):
    """中间有一版没有增量包：装不上，Velopack 自己下完整包又断了，改成断点续传地下，下好再交给它。"""
    from hexaram.system import updater

    class Manager:
        calls, ready = 0, False

        def download_updates(self, info, progress):
            self.calls += 1
            if not self.ready:
                raise RuntimeError("network error")

    def prefetch(update, progress=None):
        manager.ready = True
        return "HaidouAssistant-0.16.30-full.nupkg"

    manager = Manager()
    u = AppUpdater(sources=[None])
    u._managers[0] = manager
    monkeypatch.setattr(updater, "prefetch_full_package", prefetch)
    delta = AvailableUpdate("0.16.30", 1, True, "", object())
    u.download(delta)
    assert manager.calls == 2
    u.download(delta)
    assert manager.calls == 3  # 正常的增量更新不碰完整包


def test_stalled_delta_asks_for_a_restart(monkeypatch):
    """卡住的线程还占着更新包目录：完整包下好以后，要重新打开程序才能装。"""
    from hexaram.system import updater

    class Manager:
        def download_updates(self, info, progress):
            time.sleep(30)

    u = AppUpdater(sources=[None], stall_timeout=0.3)
    u._managers[0] = Manager()
    monkeypatch.setattr(updater, "prefetch_full_package", lambda update, progress=None: "full.nupkg")
    with pytest.raises(OSError, match="再打开"):
        u.download(AvailableUpdate("0.16.30", 1, True, "", object()))
