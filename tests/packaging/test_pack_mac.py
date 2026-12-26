"""在 Mac 上打包（tools/pack_mac.py）。真的打包要下载几百 MB 的工具，这里只测下载、挑文件和自己写的判断。"""

import hashlib
import json
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from tests.packaging.fakes import ROOT


@pytest.fixture
def tools(monkeypatch):
    monkeypatch.syspath_prepend(str(ROOT / "tools"))
    import mac_toolbox
    import pack_mac

    monkeypatch.setattr(mac_toolbox.time, "sleep", lambda _s: None)
    return mac_toolbox, pack_mac


def test_download_continues_and_never_keeps_a_wrong_file(tools, tmp_path, monkeypatch):
    """国内连这些站点经常断。断了从断的地方接着下；镜像给的东西不对就不要它的，换一个地址从头来。"""
    box, _ = tools
    good, asked = bytes(range(256)) * 40, []

    class Flaky(BaseHTTPRequestHandler):
        def do_GET(self):
            start = int((self.headers.get("Range") or "bytes=0-").removeprefix("bytes=").rstrip("-"))
            asked.append((self.path, start))
            content = b"x" * len(good) if self.path == "/bad" else good
            self.send_response(206 if start else 200)
            self.send_header("Content-Length", str(len(good) - start))
            self.send_header("Content-Range", f"bytes {start}-{len(good) - 1}/{len(good)}")
            self.end_headers()
            self.wfile.write(content[start:] if self.path == "/bad" else content[start:start + 4000])  # 好的那个每次给 4000 字节就断

        def log_message(self, *args):
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Flaky)
    threading.Thread(target=server.serve_forever, args=(0.02,), daemon=True).start()
    monkeypatch.setenv("no_proxy", "127.0.0.1")
    base, sha = f"http://127.0.0.1:{server.server_port}", hashlib.sha256(good).hexdigest()
    try:
        assert box.fetch(box.Download("wine.tar.xz", (f"{base}/bad", f"{base}/good"), sha), tmp_path).read_bytes() == good
        assert ("/good", 4000) in asked and [p.name for p in tmp_path.iterdir()] == ["wine.tar.xz"]
        with pytest.raises(box.PackError, match="对不上"):
            box.fetch(box.Download("bad", (f"{base}/bad",), sha), tmp_path, tries=2)
        assert not (tmp_path / "bad").exists()
    finally:
        server.shutdown()


@pytest.mark.parametrize("names, best", [
    (["a-1-py3-none-any.whl", "a-1-cp312-cp312-win_amd64.whl", "a-1-cp313-cp313-win_amd64.whl"], "a-1-cp312-cp312-win_amd64.whl"),
    (["a-1-cp310-abi3-win_amd64.whl", "a-1-cp310-abi3-macosx_13_0_arm64.whl"], "a-1-cp310-abi3-win_amd64.whl"),
    (["a-1-cp313-abi3-win_amd64.whl", "a-1-cp312-cp312-win_arm64.whl", "a-1.tar.gz"], None),  # 都用不了
])
def test_picks_the_wheel_for_windows(tools, monkeypatch, tmp_path, names, best):
    box, _ = tools
    urls = [{"filename": n, "url": f"https://files.pythonhosted.org/packages/{n}", "digests": {"sha256": "0" * 64}} for n in names]
    monkeypatch.setattr(box, "read", lambda url: json.dumps({"urls": urls}).encode())
    if best is None:
        with pytest.raises(box.PackError):
            box.wheel("a==1", tmp_path)
    else:
        found = box.wheel("a==1", tmp_path)
        assert found.name == best and found.urls[-1].startswith("https://files.pythonhosted.org/")


@pytest.mark.skipif(sys.platform == "win32", reason="在 Windows 上建链接要管理员")
def test_wine_cannot_reach_my_own_files(tools, tmp_path):
    """Wine 里的桌面原来就是 Mac 的桌面：在里面试装安装包，快捷方式建到了真的桌面上。断开时也不能动到真的文件。"""
    box, _ = tools
    mine, inside = tmp_path / "Desktop", tmp_path / "prefix" / "drive_c" / "users" / "me"
    mine.mkdir()
    (mine / "照片.jpg").touch()
    (inside / "AppData").mkdir(parents=True)
    (inside / "Desktop").symlink_to(mine)
    box.cut_off(tmp_path / "prefix")
    (inside / "Desktop" / "Grandmaster.lnk").touch()
    assert [p.name for p in mine.iterdir()] == ["照片.jpg"] and (inside / "AppData").is_dir()


def test_version_is_between_the_released_one_and_the_next(tools):
    """装了自己打的包，以后发了正式版还要能自动更新过去。"""
    from grandmaster.version import version_key

    _, mac = tools
    mine = mac.next_version("0.30.29")
    assert version_key("0.30.29") < version_key("0.30.99") < version_key(mine) < version_key("0.31.1")


@pytest.mark.parametrize("checks, passed", [
    ({"dataset": True, "winocr": False, "winocr_error": "没有这个类"}, True),  # Wine 里没有文字识别
    ({"dataset": True, "page3": False}, False),
    ({"dataset": True, "error": "Traceback"}, False),
    (None, False),  # 程序没有运行起来
])
def test_selftest_only_forgives_the_missing_ocr(tools, monkeypatch, tmp_path, checks, passed):
    box, mac = tools
    monkeypatch.setattr(mac, "DIST", tmp_path)
    monkeypatch.setattr(mac, "run", lambda *a, **k: checks is None or (tmp_path / "selftest.json").write_text(json.dumps(checks)))
    if passed:
        mac.selftest({})
    else:
        with pytest.raises(box.PackError):
            mac.selftest({})


def test_can_build_offline_with_the_last_download(tools, monkeypatch, tmp_path, capsys):
    box, mac = tools

    def offline(url, tries=1):
        raise box.PackError("连不上")

    monkeypatch.setattr(mac, "read", offline)
    with pytest.raises(box.PackError):
        mac.last_release(tmp_path)
    for version in ("0.9.29", "0.30.29"):
        (tmp_path / f"Grandmaster-{version}-windows-full.nupkg").touch()
    assert mac.last_release(tmp_path).name == "Grandmaster-0.30.29-windows-full.nupkg" and "以前下好的" in capsys.readouterr().out
