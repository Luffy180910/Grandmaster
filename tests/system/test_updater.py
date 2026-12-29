"""Velopack 更新器：整理信息、超时和备用地址。不联网，部分用真正的 Velopack 库配本机服务器。"""

import re
import time
import zipfile
from dataclasses import replace
from types import SimpleNamespace

import pytest

from grandmaster.system import updater
from grandmaster.system.update_ask import Answer, NoAnswer, pick
from grandmaster.system.update_sources import UpdateSource
from grandmaster.system.updater import AppUpdater, AvailableUpdate, UpdateCheckFailed, UpdaterUnavailable, summarize
from grandmaster.version import version_key
from tests.helpers import start_server


def source(url, name="GitHub", mirror=False):
    return UpdateSource(name, url, lambda v: v.HttpSource(url), mirror)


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
FEED = {"Assets": [{"PackageId": "Grandmaster", "Version": "0.10.28", "Type": "Full",
                    "FileName": "Grandmaster-0.10.28-windows-full.nupkg", "SHA1": "A" * 40, "SHA256": "B" * 64,
                    "Size": 53587309, "NotesMarkdown": "", "NotesHTML": ""}]}


MANIFEST = ('<?xml version="1.0" encoding="utf-8"?>'
            '<package xmlns="http://schemas.microsoft.com/packaging/2010/07/nuspec.xsd"><metadata>'
            "<id>Grandmaster</id><title>t</title><version>{version}</version><channel>windows</channel>"
            "<mainExe>Grandmaster.exe</mainExe><os>win</os><rid>win</rid></metadata></package>")


def installed_app(tmp_path, version):
    """在临时目录里摆出一个「已安装某个版本」的样子。"""
    velopack = pytest.importorskip("velopack")
    root = tmp_path / f"app-{version}"
    (root / "current").mkdir(parents=True)
    (root / "packages").mkdir()
    (root / "Update.exe").write_bytes(b"x")
    manifest = root / "current" / "sq.version"
    manifest.write_text(MANIFEST.format(version=version), encoding="utf-8")
    return velopack.VelopackLocatorConfig(root, root / "Update.exe", root / "packages", manifest, root / "current", False)


@pytest.fixture
def serve():
    """本机服务器：serve(内容) → 地址。delay 是过几秒才回应。"""
    import json
    from http.server import BaseHTTPRequestHandler

    servers = []

    def start(content=FEED, status=200, delay=0.0):
        class Handler(BaseHTTPRequestHandler):
            def do_GET(self):
                time.sleep(delay)
                body = content.encode() if isinstance(content, str) else json.dumps(content).encode()
                self.send_response(status)
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, *args):
                pass

        servers.append(start_server(Handler))
        return f"http://127.0.0.1:{servers[-1].server_port}"

    yield start
    for server in servers:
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


def test_0_9_recognises_0_10(tmp_path, serve):
    """版本号按数字比较：0.10 比 0.9 新，不是按字母顺序。"""
    sources = [source(serve())]
    upd = AppUpdater(sources, installed_app(tmp_path, "0.9.28")).check()
    assert upd is not None and upd.version == "0.10.28"
    for version in ("0.10.28", "0.11.28"):
        assert AppUpdater(sources, installed_app(tmp_path, version)).check() is None


def test_stalled_connection_falls_back_then_fails_loudly(tmp_path, serve, silent_url):
    locator = installed_app(tmp_path, "0.9.28")
    t0 = time.monotonic()
    u = AppUpdater([source(silent_url), source(serve())], locator, check_timeout=1.0)
    assert u.check().version == "0.10.28"  # 第一个地址卡住，换第二个
    assert u._active == 1 and time.monotonic() - t0 < 5
    with pytest.raises(UpdateCheckFailed, match="国内.*GitHub"):  # 全都卡住：报失败，不能说「已是最新」
        AppUpdater([source(silent_url, "国内", True), source(silent_url)], locator, check_timeout=0.5).check()


def test_mirror_first(tmp_path, serve, silent_url):
    """先听国内的：它有新版本就用它，不等 GitHub；它是空的、出错了或者给了个网页，都换 GitHub。"""
    locator = installed_app(tmp_path, "0.9.28")
    t0 = time.monotonic()
    u = AppUpdater([source(serve(), "国内", True), source(silent_url), source(silent_url)], locator)
    assert u.check().version == "0.10.28" and u._active == 0 and time.monotonic() - t0 < 2
    assert "有新版本 0.10.28" in u.trace[0] and "没再等它" in u.trace[1]
    for broken in (serve("not found", 404), serve("<html>请先登录</html>"), serve({"Assets": []}), silent_url):
        u = AppUpdater([source(broken, "国内", True), source(serve())], locator, check_timeout=1.0)
        assert u.check().version == "0.10.28" and u._active == 1, u.trace


def test_mirror_without_a_new_version_is_checked_against_github(tmp_path, serve, silent_url):
    """国内那份可能没同步成：它说没有新版本时要听 GitHub 的。GitHub 连不上就信国内的，很快有结果，也不算失败。"""
    locator = installed_app(tmp_path, "0.9.28")
    old = {"Assets": [{**FEED["Assets"][0], "Version": "0.9.28"}]}
    u = AppUpdater([source(serve(old), "国内", True), source(serve())], locator)
    assert u.check().version == "0.10.28" and u._active == 1
    assert AppUpdater([source(serve(old), "国内", True), source(serve(old))], locator).check() is None
    t0 = time.monotonic()
    u = AppUpdater([source(serve(old), "国内", True), source(silent_url), source(silent_url)], locator, confirm_timeout=0.5)
    assert u.check() is None and time.monotonic() - t0 < 1.5  # 两个地址一起等，不是一个一个等
    assert len(u.trace) == 3 and "没有新版本" in u.trace[0]
    assert re.search(r"0\.[5-9] 秒还没有回应", u.trace[2])  # 每 0.1 秒看一次，慢一点的机器会写成 0.6


def test_background_check_waits_longer_for_github(tmp_path, serve):
    """玩家点的检查，GitHub 答得慢就不等了；后台自己查的没有人在等，等到它答为止，国内没同步成时才发现得了。"""
    locator = installed_app(tmp_path, "0.9.28")
    old = {"Assets": [{**FEED["Assets"][0], "Version": "0.9.28"}]}
    slow = serve(FEED, delay=0.8)
    u = AppUpdater([source(serve(old), "国内", True), source(slow)], locator, confirm_timeout=0.3)
    assert u.check() is None
    assert u.check(patient=True).version == "0.10.28" and u._active == 1


def test_all_addresses_are_asked_at_once(tmp_path, serve):
    """打开了试用版的开关要问五个地址，每个都慢半秒：一共还是半秒多。"""
    locator = installed_app(tmp_path, "0.20.29")
    slow = serve(feed("0.20.29"), delay=0.5)
    sources = [replace(trial_source(slow, "试用版，国内"), mirror=True), trial_source(slow), source(slow, "国内", True), source(slow), source(slow)]
    u = AppUpdater(sources, locator)
    t0 = time.monotonic()
    assert u.check() is None and 0.5 <= time.monotonic() - t0 < 1.5
    assert len(u.trace) == 5 and all("没有新版本，0." in line or "没再等它" in line for line in u.trace)


# ---------------------------------------------------------------------- 听谁的（update_ask.pick），时间都是假的
SMALL, BIG = SimpleNamespace(version="2", is_delta=True), SimpleNamespace(version="2", is_delta=False)


def answers(*states):
    """国内、GitHub 接口、GitHub 三个地址现在的样子：None 是还没回应，"" 是没有新版本，"x" 是没连上，其他是新版本。"""
    out = [Answer(source("", str(i), i == 0)) for i in range(3)]
    for a, state in zip(out, states):
        a.done = state is not None
        a.found = state if state and state != "x" else None
        a.error = "x" if state == "x" else ""
    return out


@pytest.mark.parametrize("states, waited, verdict", [
    ((SMALL, None, None), 0.1, 0),  # 国内有：马上用
    ((SMALL, SMALL, SMALL), 0.1, 0),
    ((None, SMALL, SMALL), 1, "wait"),  # GitHub 先答了：给国内留几秒，它下载快
    ((None, SMALL, SMALL), 3, 1),
    (("x", SMALL, None), 0.1, 1),  # 国内没连上就不用留了
    (("", None, None), 1, "wait"),  # 国内说没有：等 GitHub 确认
    (("", None, None), 3, None),
    (("", "x", "x"), 0.1, None),  # GitHub 都连不上：信国内的
    (("", None, ""), 0.1, None),  # GitHub 有一条说没有就够了
    ((None, "", None), 0.1, None),  # 国内是从 GitHub 同步过去的，不会比它新
    (("", None, SMALL), 0.1, 2),  # 没同步成
    (("", None, BIG), 3, "wait"),  # 隔了几版：只有完整包，等接口那条，它有增量包
    (("", SMALL, BIG), 4, 1),
    (("", "x", BIG), 4, 2),
    (("", None, BIG), 20, 2),
    (("x", None, None), 19, "wait"),
])
def test_whose_answer_counts(states, waited, verdict):
    group = answers(*states)
    got = pick(group, waited, prefer=3, confirm=3, give_up=20)
    assert got == verdict if verdict in ("wait", None) else got is group[verdict]


@pytest.mark.parametrize("states, waited", [(("x", "x", "x"), 0.1), ((None, None, None), 20), (("x", None, "x"), 20)])
def test_nobody_answered(states, waited):
    with pytest.raises(NoAnswer):
        pick(answers(*states), waited, prefer=3, confirm=3, give_up=20)


def test_download_stall_is_reported():
    class Manager:
        def download_updates(self, info, progress):
            for pct in (10, 20, 30):
                time.sleep(0.15)
                progress(pct)
            time.sleep(30)

    u = AppUpdater([source("")], stall_timeout=0.4)
    u._managers[0] = Manager()
    seen = []
    with pytest.raises(TimeoutError):  # 有进展就一直等，没进展才算卡住
        u.download(AvailableUpdate("0.10.28", 1, True, "", object()), seen.append)
    assert seen == [10, 20, 30]


def test_broken_delta_falls_back_to_resumable_full_download(monkeypatch):
    """中间有一版没有增量包：装不上，Velopack 自己下完整包又断了，改成断点续传地下，下好再交给它。"""
    class Manager:
        calls, ready = 0, False

        def download_updates(self, info, progress):
            self.calls += 1
            if not self.ready:
                raise RuntimeError("network error")

    def prefetch(update, progress, folders, directory):
        manager.ready = True
        assert folders == ["https://github/download/v0.16.30", "https://cnb/download/v0.16.30"]  # 先用查到新版本的那个地址
        return "Grandmaster-0.16.30-windows-full.nupkg"

    manager = Manager()
    u = AppUpdater([source("https://cnb", "国内", True), source("https://github"), source("https://github")])
    u._active = 1
    u._managers[1] = manager
    monkeypatch.setattr(updater, "prefetch_full_package", prefetch)
    delta = AvailableUpdate("0.16.30", 1, True, "", object())
    u.download(delta)
    assert manager.calls == 2
    u.download(delta)
    assert manager.calls == 3  # 正常的增量更新不碰完整包


def test_stalled_delta_asks_for_a_restart(monkeypatch):
    """卡住的线程还占着更新包目录：完整包下好以后，要重新打开程序才能装。"""
    class Manager:
        def download_updates(self, info, progress):
            time.sleep(30)

    u = AppUpdater([source("")], stall_timeout=0.3)
    u._managers[0] = Manager()
    monkeypatch.setattr(updater, "prefetch_full_package", lambda update, progress, folders, directory: "full.nupkg")
    with pytest.raises(OSError, match="再打开"):
        u.download(AvailableUpdate("0.16.30", 1, True, "", object()))


# ---------------------------------------------------------------------- 试用版
def feed(*versions):
    """清单里有这几个版本的完整包，最新的那个还有增量包。"""
    full = FEED["Assets"][0]
    entries = [{**full, "Version": v, "FileName": f"Grandmaster-{v}-windows-full.nupkg"} for v in versions]
    return {"Assets": [*entries, {**entries[0], "Type": "Delta", "Size": 9, "FileName": f"Grandmaster-{versions[0]}-windows-delta.nupkg"}]}


def trial_source(url, name="试用版"):
    return UpdateSource(name, url, lambda v: v.HttpSource(url), trial=True)


def test_version_order():
    order = ["0.9.30", "0.20.29", "0.21.29-trial.9", "0.21.29-trial.131", "0.21.29", "0.21.30-trial.140", "0.21.30"]
    assert sorted(reversed(order), key=version_key) == order


def test_trial_is_only_offered_with_the_switch_on(tmp_path, serve):
    """打开了开关：先查试用版，没有再查正式版。没打开的：只看正式版，正式版的地址里就算混进了试用版也不装。"""
    locator = installed_app(tmp_path, "0.20.29")
    stable, trial = source(serve(feed("0.20.30"))), trial_source(serve(feed("0.21.30-trial.131")))
    assert AppUpdater([trial, stable], locator).check().version == "0.21.30-trial.131"
    assert AppUpdater([stable], locator).check().version == "0.20.30"
    u = AppUpdater([trial_source(serve("not found", 404)), stable], locator)  # 还没有发过试用版
    assert u.check().version == "0.20.30" and "没有新版本" in u.trace[0]
    u = AppUpdater([source(serve(feed("0.21.30-trial.131")))], locator)
    assert u.check() is None and "是试用版" in u.trace[0]


def test_unreachable_trial_is_not_reported_as_up_to_date(tmp_path, serve, silent_url):
    locator = installed_app(tmp_path, "0.20.29")
    broken = trial_source(silent_url)
    with pytest.raises(UpdateCheckFailed, match="试用版：没查成"):
        AppUpdater([broken, source(serve(feed("0.20.29")))], locator, check_timeout=0.5).check()
    assert AppUpdater([broken, source(serve(feed("0.20.30")))], locator, check_timeout=0.5).check().version == "0.20.30"


@pytest.mark.parametrize("stable, downgrade", [("0.20.29", True), ("0.21.30", False)])
def test_back_to_the_stable_version(tmp_path, serve, monkeypatch, stable, downgrade):
    """装着试用版、关掉了开关：装回正式版。只用完整包，增量包是和上一个正式版比着做的，装在试用版上会拼错。"""
    trial = "0.21.29-trial.131"
    locator = installed_app(tmp_path, trial)
    packages = tmp_path / f"app-{trial}" / "packages"
    with zipfile.ZipFile(packages / f"Grandmaster-{trial}-windows-full.nupkg", "w") as z:
        z.write(tmp_path / f"app-{trial}" / "current" / "sq.version", "Grandmaster.nuspec")
    url = serve(feed(stable))
    if downgrade:
        assert AppUpdater([source(url)], locator).check() is None  # 平时不会装比现在旧的
    u = AppUpdater([source(url)], locator, back_to_stable=True)
    found = u.check()
    assert found.version == stable and found.is_downgrade is downgrade
    assert not found.is_delta and not found.info.DeltasToTarget and found.download_bytes == 53587309

    def prefetch(update, progress, folders, directory):
        assert folders == [f"{url}/download/v{stable}"] and directory == packages
        (directory / f"Grandmaster-{stable}-windows-full.nupkg").write_bytes(b"full package")

    monkeypatch.setattr(updater, "prefetch_full_package", prefetch)
    u.download(found)
    # 比正式版新的试用版不能留着，不然下次打开软件时 Velopack 会自己把它装回去；旧的它会自己清理
    left = {p.name for p in packages.glob("*.nupkg")}
    assert left == {f"Grandmaster-{stable}-windows-full.nupkg"} | (set() if downgrade else {f"Grandmaster-{trial}-windows-full.nupkg"})


def test_trial_downloads_come_from_the_trial_release(monkeypatch):
    class Manager:
        def download_updates(self, info, progress):
            pass

    stable, trial = source("https://github"), trial_source("https://cnb")
    asked = []
    monkeypatch.setattr(updater, "prefetch_full_package", lambda update, progress, folders, directory: asked.append(folders))
    for index in (0, 1):
        u = AppUpdater([trial, stable])
        u._active, u._managers[index] = index, Manager()
        u.download(AvailableUpdate("0.21.30", 1, False, "", object()))
    assert asked == [["https://cnb/download/trial-build"], ["https://github/download/v0.21.30"]]


def test_apply_waits_for_exit_instead_of_forcing_c_exit():
    """「立即重启更新」和退出时安装都只让 Update.exe 等待本进程退出，不由 Velopack 强行调 exit(0)。"""
    calls = []

    class Manager:
        def wait_exit_then_apply_updates(self, info, silent, restart, args):
            calls.append((info, silent, restart, args))

    u = AppUpdater([source("https://github")])
    u._managers[0] = Manager()
    info = object()
    upd = AvailableUpdate("0.31.30", 1, True, "", info)
    u.apply_and_restart(upd)
    u.apply_on_exit(upd)
    assert calls == [(info, True, True, None), (info, True, False, None)]
