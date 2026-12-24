"""把新版本同步到国内（packaging/mirror_cnb.py）。用本机的假 GitHub 和假 CNB，规则照 CNB 接口文档。"""

import hashlib
import json
import re
import subprocess
import threading
import zipfile
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import pytest

from hexaram.system.update_sources import UpdateSource
from hexaram.system.updater import AppUpdater
from tests.system.test_updater import installed_app

ROOT = Path(__file__).resolve().parents[1]
TOKEN = "cnb-secret-token"
FEED = "releases.win.json"


def full(v):
    return f"App-{v}-full.nupkg"


def delta(v):
    return f"App-{v}-delta.nupkg"


def github_release(v, has_delta=True, **more):
    """GitHub 上的一个版本：{文件名: 内容}。"""
    names = [full(v), *([delta(v)] if has_delta else [])]
    files = {n: (n * 50).encode() for n in names}
    entries = [{"PackageId": "App", "Version": v, "Type": "Full" if n == full(v) else "Delta", "FileName": n, "SHA1": "A" * 40,
                "SHA256": hashlib.sha256(files[n]).hexdigest().upper(), "Size": len(files[n]), "NotesMarkdown": f"{v} 的说明", "NotesHTML": "x"}
               for n in names]
    files[FEED] = b"\xef\xbb\xbf" + json.dumps({"Assets": entries}).encode()
    files.update({"App-win-Setup.exe": f"setup {v}".encode() * 9, "App-win-Portable.zip": f"zip {v}".encode() * 9, "RELEASES": b"old"})
    return {"tag_name": f"v{v}", "name": f"海斗助手 v{v}", "body": "更新说明", "draft": False, "prerelease": False, "files": files, **more}


class World:
    """两边现在的样子。``log`` 是对 CNB 做过的改动，按顺序。"""

    def __init__(self):
        self.github, self.cnb, self.uploads, self.log = [], {}, {}, []
        self.fail = lambda method, path: None  # 返回一个状态码就按它出错

    def latest(self):
        return next((r for r in self.cnb.values() if r["is_latest"]), None)


def serve(world, answer):
    class Handler(BaseHTTPRequestHandler):
        def handle_any(self):
            body = self.rfile.read(int(self.headers.get("Content-Length") or 0))
            code, content, headers = answer(self, self.command, urlsplit(self.path), body)
            content = content if isinstance(content, bytes) else json.dumps(content).encode()
            self.send_response(code)
            for k, v in headers.items():
                self.send_header(k, v)
            self.send_header("Content-Length", str(len(content)))
            self.end_headers()
            self.wfile.write(content)

        do_GET = do_POST = do_PUT = do_PATCH = do_DELETE = handle_any

        def log_message(self, *args):
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, args=(0.02,), daemon=True).start()
    return server, f"http://127.0.0.1:{server.server_port}"


@pytest.fixture
def world(tmp_path, monkeypatch):
    monkeypatch.syspath_prepend(str(ROOT / "packaging"))
    import mirror_cnb as m

    w, base = World(), {}

    def github(h, method, url, body):
        if url.path.endswith("/releases"):
            return 200, [{**{k: v for k, v in r.items() if k != "files"}, "assets": [
                {"name": n, "size": len(c), "digest": "sha256:" + hashlib.sha256(c).hexdigest(),
                 "browser_download_url": f"{base['github']}/{r['tag_name']}/{n}"} for n, c in r["files"].items()]} for r in w.github], {}
        tag, name = url.path[1:].split("/")
        return 200, next(r for r in w.github if r["tag_name"] == tag)["files"][name], {}

    def api(h, method, url, body):
        code = w.fail(method, url.path)
        if code:
            return code, {"errmsg": "出错"}, {}
        if h.headers.get("Authorization") != f"Bearer {TOKEN}":
            return 401, {"errmsg": "unauthorized"}, {}
        path, data = url.path.split("/-/", 1)[1], json.loads(body or b"{}")
        if method != "GET":
            w.log.append((method, re.sub(r"^releases/\d+/?", "", path) or path, data))
        if path == "releases" and method == "GET":
            return 200, list(w.cnb.values()), {}
        if path == "releases":
            assert data["target_commitish"] == "main" and data["make_latest"] == "false"
            r = {"id": str(len(w.log) + 100), "tag_name": data["tag_name"], "name": data["name"], "is_latest": False, "assets": []}
            w.cnb[r["id"]] = r
            return 201, r, {}
        if path.startswith("releases/tags/"):
            r = next((r for r in w.cnb.values() if r["tag_name"] == path.rsplit("/", 1)[1]), None)
            return (200, r, {}) if r else (404, {"errmsg": "not found"}, {})
        _, rid, *rest = path.split("/")
        r = w.cnb[rid]
        if method == "GET":
            return 200, r, {}
        if method == "PATCH":
            for other in w.cnb.values():
                other["is_latest"] = other is r if data["make_latest"] == "true" else other["is_latest"]
            return 200, b"", {}
        if method == "DELETE" and rest:
            r["assets"] = [a for a in r["assets"] if a["id"] != rest[1]]
            return 204, b"", {}
        if method == "DELETE":
            del w.cnb[rid]
            return 204, b"", {}
        if rest == ["asset-upload-url"]:
            return 201, {"upload_url": f"{base['cos']}/{rid}/{data['asset_name']}?sign=1", "expires_in_sec": 43200,
                         "verify_url": f"{base['api']}/{url.path.split('/-/')[0][1:]}/-/releases/{rid}/asset-upload-confirmation/tok/{data['asset_name']}"}, {}
        assert rest[0] == "asset-upload-confirmation" and parse_qs(url.query) == {"ttl": ["0"]}  # 不写 0 会过期
        content = w.uploads[rid, rest[2]]
        r["assets"] = [a for a in r["assets"] if a["name"] != rest[2]] + [{"id": f"a{len(w.log)}", "name": rest[2], "size": len(content)}]
        return 200, b"", {}

    def cos(h, method, url, body):  # 对象存储
        rid, name = url.path[1:].split("/")
        if method == "PUT":
            assert "Authorization" not in h.headers  # 令牌不能发到这里
            w.uploads[rid, name] = body
            return 200, b"", {}
        content = w.uploads[rid, name]
        if h.headers.get("Range"):
            start, end = h.headers["Range"].removeprefix("bytes=").split("-")
            part = content[int(start):int(end) + 1 if end else None]
            return 206, part, {"Content-Range": f"bytes {start}-{int(start) + len(part) - 1}/{len(content)}"}
        return 200, content, {}

    def web(h, method, url, body):  # 使用者看到的，不用登录
        assert "Authorization" not in h.headers
        r, name = w.latest(), url.path.rsplit("/", 1)[1]
        if r is None or name not in {a["name"] for a in r["assets"]}:
            return 404, b"not found", {}
        return 302, b"", {"Location": f"{base['cos']}/{r['id']}/{name}?sign=2"}

    servers = []
    for key, answer in (("github", github), ("api", api), ("cos", cos), ("web", web)):
        server, base[key] = serve(w, answer)
        servers.append(server)
    w.web = f"{base['web']}/{m.CNB_REPO}/-/releases"
    git = tmp_path / "cnb.git"
    subprocess.run(["git", "init", "-q", "--bare", "-b", "main", str(git)], check=True)
    for name, value in (("GITHUB_API", base["github"]), ("CNB_API", base["api"]), ("CNB_RELEASES", w.web), ("CNB_GIT", str(git)),
                        ("WAITS", (0, 0)), ("SETTLE", (0, 0))):
        monkeypatch.setattr(m, name, value)
    monkeypatch.setenv("CNB_TOKEN", TOKEN)
    w.git = git
    yield w
    for server in servers:
        server.shutdown()


def run(capsys, *args):
    import mirror_cnb

    code = mirror_cnb.main(list(args))
    out = capsys.readouterr().out
    assert TOKEN not in out
    return code, out


def names(release):
    return sorted(a["name"] for a in release["assets"])


def test_first_sync(world, capsys):
    world.github = [github_release(v) for v in ("0.18.31", "0.18.30", "0.18.29")]
    code, out = run(capsys)
    assert code == 0 and "v0.18.31 已经同步到 CNB" in out
    latest = world.latest()
    assert latest["tag_name"] == "v0.18.31"
    assert names(latest) == sorted([FEED, "App-win-Setup.exe", "App-win-Portable.zip", full("0.18.31"),
                                    delta("0.18.31"), delta("0.18.30"), delta("0.18.29")])  # 旧版本只带增量包
    assert world.uploads[latest["id"], "App-win-Setup.exe"] == world.github[0]["files"]["App-win-Setup.exe"]
    assert world.log[-1][0] == "PATCH" and world.log[-1][2]["make_latest"] == "true"  # 都传好了才设为最新
    readme = subprocess.run(["git", "--git-dir", str(world.git), "show", "main:README.md"],
                            capture_output=True, encoding="utf-8").stdout
    assert "国内下载" in readme and "aramhex-data" in readme

    done = len(world.log)
    code, out = run(capsys)  # 再跑一次：什么都不做
    assert code == 0 and "不用同步" in out and len(world.log) == done


def test_software_sees_every_delta(world, capsys, tmp_path):
    """用真正的 Velopack 库从同步好的地址查：隔了两个版本，也是增量更新。"""
    world.github = [github_release(v) for v in ("0.18.31", "0.18.30", "0.18.29")]
    assert run(capsys)[0] == 0
    locator, app = installed_app(tmp_path, "0.18.29"), tmp_path / "app-0.18.29"
    with zipfile.ZipFile(app / "packages" / full("0.18.29"), "w") as z:  # 上次更新留下的完整包
        z.write(app / "current" / "sq.version", "App.nuspec")
    u = AppUpdater([UpdateSource("国内", world.web, lambda v: v.HttpSource(world.web + "/latest/download"), True)], locator)
    found = u.check()
    assert found.version == "0.18.31" and found.is_delta and found.notes == "0.18.31 的说明"
    assert [d.FileName for d in found.info.DeltasToTarget] == [delta("0.18.30"), delta("0.18.31")]


def test_versions_without_a_delta(world, capsys):
    """中间有一版没有增量包：再早的增量包接不上，不用带。版本号按数字比。"""
    world.github = [github_release("0.9.31"), github_release("0.10.33"), github_release("0.10.32", has_delta=False),
                    github_release("0.11.0", prerelease=True), {**github_release("0.12.0"), "tag_name": "test"}]
    assert run(capsys)[0] == 0
    assert world.latest()["tag_name"] == "v0.10.33"
    assert [n for n in names(world.latest()) if "nupkg" in n] == [delta("0.10.33"), full("0.10.33")]


def test_interrupted_sync_continues(world, capsys):
    """传到一半断了：使用者看到的还是上一个版本；下次运行接着传，传好的不重传。"""
    world.github = [github_release("0.18.30")]
    assert run(capsys)[0] == 0
    world.github.insert(0, github_release("0.18.31"))
    world.fail = lambda method, path: 500 if path.endswith("/tok/" + delta("0.18.31")) else None
    code, out = run(capsys)
    assert code == 1 and "::error::" in out and world.latest()["tag_name"] == "v0.18.30"
    world.fail = lambda method, path: None
    code, out = run(capsys)
    assert code == 0 and "App-win-Setup.exe 上次已经传好" in out and world.latest()["tag_name"] == "v0.18.31"


def test_short_outage_is_retried(world, capsys):
    world.github = [github_release("0.18.31")]
    left = [2]

    def flaky(method, path):
        if method == "PATCH" and left[0]:
            left[0] -= 1
            return 502

    world.fail = flaky
    code, out = run(capsys)
    assert code == 0 and "HTTP 502" in out and world.latest() is not None


def test_token_problems(world, capsys, monkeypatch):
    world.github = [github_release("0.18.31")]
    monkeypatch.setenv("CNB_TOKEN", "")
    code, out = run(capsys)
    assert code == 0 and "没有设置 CNB_TOKEN" in out  # 还没配置：提醒一下，不算失败
    code, out = run(capsys, "--dry-run")
    assert code == 0 and "要同步 v0.18.31：4 个文件" in out and not world.cnb
    monkeypatch.setenv("CNB_TOKEN", "expired")
    code, out = run(capsys)
    assert code == 1 and "过期" in out and not world.cnb


def test_missing_repository(world, capsys, monkeypatch, tmp_path):
    import mirror_cnb

    world.github = [github_release("0.18.31")]
    monkeypatch.setattr(mirror_cnb, "CNB_GIT", str(tmp_path / "nothing.git"))
    code, out = run(capsys)
    assert code == 1 and "还没建" in out and not world.cnb


def test_old_versions_are_removed_from_cnb(world, capsys):
    for seq in range(20, 30):
        world.github = [github_release(f"0.18.{n}") for n in range(seq, 19, -1)]
        assert run(capsys)[0] == 0
    assert sorted(r["tag_name"] for r in world.cnb.values()) == [f"v0.18.{n}" for n in range(25, 30)]
    assert world.latest()["tag_name"] == "v0.18.29"
    world.github = [github_release("0.18.30"), *world.github]
    world.fail = lambda method, path: 500 if method == "DELETE" else None
    code, out = run(capsys)
    assert code == 0 and "::warning::" in out  # 旧版本没删掉不影响同步


def test_token_is_only_sent_to_cnb(world):
    import mirror_cnb

    with pytest.raises(mirror_cnb.MirrorError):
        mirror_cnb.Cnb(TOKEN).call("POST", "https://example.com/steal")
