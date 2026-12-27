"""发布脚本的测试用：本机的假 GitHub 和假 CNB。CNB 的规则照它的接口文档。"""

import hashlib
import json
import re
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

ROOT = Path(__file__).resolve().parents[2]
CNB_TOKEN, GITHUB_TOKEN = "cnb-secret-token", "github-secret-token"
FEED = "releases.windows.json"
TRIAL_TAG = "trial-build"


def full(v):
    """vpk 真打出来的名字：频道不是默认的 win 时，会写在版本号后面。"""
    return f"App-{v}-windows-full.nupkg"


def delta(v):
    return f"App-{v}-windows-delta.nupkg"


def feed_entry(v, name, content):
    return {"PackageId": "App", "Version": v, "Type": "Full" if name == full(v) else "Delta", "FileName": name, "SHA1": "A" * 40,
            "SHA256": hashlib.sha256(content).hexdigest().upper(), "Size": len(content), "NotesMarkdown": f"{v} 的说明", "NotesHTML": "x"}


def github_release(v, has_delta=True, **more):
    """GitHub 上的一个版本：{文件名: 内容}。"""
    names = [full(v), *([delta(v)] if has_delta else [])]
    files = {n: (n * 50).encode() for n in names}
    files[FEED] = b"\xef\xbb\xbf" + json.dumps({"Assets": [feed_entry(v, n, files[n]) for n in names]}).encode()
    files.update({"App-windows-Setup.exe": f"setup {v}".encode() * 9, "App-windows-Portable.zip": f"zip {v}".encode() * 9, "RELEASES-windows": b"old"})
    return {"tag_name": f"v{v}", "name": f"Grandmaster v{v}", "body": "更新说明", "draft": False, "prerelease": False, "files": files, **more}


def names(release):
    return sorted(a["name"] for a in release["assets"])


class World:
    """两边现在的样子。``log`` 是对 CNB 做过的改动，``github_log`` 是对 GitHub 做过的，都按顺序。"""

    def __init__(self):
        self.github, self.cnb, self.uploads, self.log, self.github_log, self.base = [], {}, {}, [], [], {}
        self.fail = lambda method, path: None  # 返回一个状态码就按它出错
        self.trial_becomes_latest = False  # CNB 不按说好的来，把预发布的当成最新版本

    def latest(self):
        return next((r for r in self.cnb.values() if r["is_latest"]), None)

    def cnb_release(self, tag):
        return next((r for r in self.cnb.values() if r["tag_name"] == tag), None)

    def github_release(self, tag):
        return next((r for r in self.github if r["tag_name"] == tag), None)

    def trial_feed(self):
        """GitHub 上试用版清单里的（版本，类型）。"""
        entries = json.loads(self.github_release(TRIAL_TAG)["files"][FEED].decode("utf-8-sig"))["Assets"]
        return [(e["Version"], e["Type"]) for e in entries]

    # ------------------------------------------------------------------ GitHub
    @property
    def github_web(self):
        """GitHub 上的发布页，软件从这里下载。"""
        return f"{self.base['github']}/someone/app/releases"

    def github_view(self, r):
        return {**{k: v for k, v in r.items() if k != "files"}, "id": self.github.index(r) + 1, "assets": [
            {"id": f"{r['tag_name']}~{n}", "name": n, "size": len(c), "digest": "sha256:" + hashlib.sha256(c).hexdigest(),
             "browser_download_url": f"{self.github_web}/download/{r['tag_name']}/{n}"} for n, c in r["files"].items()]}

    def answer_github(self, h, method, url, body):
        if not url.path.startswith("/repos/"):
            where, name = url.path.split("/releases/")[1].rsplit("/", 1)
            r = (next((r for r in self.github if not r["prerelease"]), None) if where == "latest/download"
                 else self.github_release(where.removeprefix("download/")))
            return (200, r["files"][name], {}) if r and name in r["files"] else (404, b"Not Found", {})
        path = re.sub(r"^/repos/[^/]+/[^/]+/", "", url.path)
        if method != "GET":
            assert h.headers.get("Authorization") == f"Bearer {GITHUB_TOKEN}"
            self.github_log.append((method, path + (f"?{url.query}" if url.query else "")))
        if path == "releases" and method == "GET":
            return 200, [self.github_view(r) for r in self.github], {}
        if path == "releases":
            data = json.loads(body)
            assert data["prerelease"] is True and data["make_latest"] == "false"
            self.github.append({**data, "files": {}})
            return 201, self.github_view(self.github[-1]), {}
        if path.startswith("releases/tags/"):
            r = self.github_release(path.rsplit("/", 1)[1])
            return (200, self.github_view(r), {}) if r else (404, {"message": "Not Found"}, {})
        if path.startswith("releases/assets/"):
            tag, name = path.rsplit("/", 1)[1].split("~")
            del self.github_release(tag)["files"][name]
            return 204, b"", {}
        r = self.github[int(path.split("/")[1]) - 1]
        if method == "PATCH":
            assert json.loads(body)["prerelease"] is True
            r.update(json.loads(body))
        if method == "POST":
            name = parse_qs(url.query)["name"][0]
            code = self.fail("upload", name)
            if code or name in r["files"]:
                return code or 422, {"message": "already_exists"}, {}
            r["files"][name] = body
        return 200, self.github_view(r), {}

    # ------------------------------------------------------------------ CNB
    def answer_cnb(self, h, method, url, body):
        code = self.fail(method, url.path)
        if code:
            return code, {"errmsg": "出错"}, {}
        if h.headers.get("Authorization") != f"Bearer {CNB_TOKEN}":
            return 401, {"errmsg": "unauthorized"}, {}
        path, data = url.path.split("/-/", 1)[1], json.loads(body or b"{}")
        if method != "GET":
            self.log.append((method, re.sub(r"^releases/\d+/?", "", path) or path, data))
        if path == "releases" and method == "GET":
            return 200, list(self.cnb.values()), {}
        if path == "releases":
            assert data["target_commitish"] == "main" and data["make_latest"] == "false"
            r = {"id": str(len(self.log) + 100), "tag_name": data["tag_name"], "name": data["name"], "is_latest": False,
                 "prerelease": data["prerelease"], "assets": []}
            self.cnb[r["id"]] = r
            if data["prerelease"] and self.trial_becomes_latest:
                self.set_latest(r)
            return 201, r, {}
        if path.startswith("releases/tags/"):
            r = self.cnb_release(path.rsplit("/", 1)[1])
            return (200, r, {}) if r else (404, {"errmsg": "not found"}, {})
        _, rid, *rest = path.split("/")
        r = self.cnb[rid]
        if method == "GET":
            return 200, r, {}
        if method == "PATCH":
            r["prerelease"] = data["prerelease"]
            if data["make_latest"] == "true":
                self.set_latest(r)
            return 200, b"", {}
        if method == "DELETE" and rest:
            r["assets"] = [a for a in r["assets"] if a["id"] != rest[1]]
            return 204, b"", {}
        if method == "DELETE":
            del self.cnb[rid]
            return 204, b"", {}
        if rest == ["asset-upload-url"]:
            return 201, {"upload_url": f"{self.base['cos']}/{rid}/{data['asset_name']}?sign=1", "expires_in_sec": 43200,
                         "verify_url": f"{self.base['api']}/{url.path.split('/-/')[0][1:]}/-/releases/{rid}"
                                       f"/asset-upload-confirmation/tok/{data['asset_name']}"}, {}
        assert rest[0] == "asset-upload-confirmation" and parse_qs(url.query) == {"ttl": ["0"]}  # 不写 0 会过期
        content = self.uploads[rid, rest[2]]
        r["assets"] = [a for a in r["assets"] if a["name"] != rest[2]] + [{"id": f"a{len(self.log)}", "name": rest[2], "size": len(content)}]
        return 200, b"", {}

    def set_latest(self, release):
        for other in self.cnb.values():
            other["is_latest"] = other is release

    def answer_storage(self, h, method, url, body):  # 对象存储
        rid, name = url.path[1:].split("/")
        if method == "PUT":
            assert "Authorization" not in h.headers  # 令牌不能发到这里
            self.uploads[rid, name] = body
            return 200, b"", {}
        content = self.uploads[rid, name]
        if h.headers.get("Range"):
            start, end = h.headers["Range"].removeprefix("bytes=").split("-")
            part = content[int(start):int(end) + 1 if end else None]
            return 206, part, {"Content-Range": f"bytes {start}-{int(start) + len(part) - 1}/{len(content)}"}
        return 200, content, {}

    def answer_web(self, h, method, url, body):  # 使用者看到的，不用登录
        assert "Authorization" not in h.headers
        where, name = url.path.split("/-/releases/")[1].rsplit("/", 1)
        r = self.latest() if where == "latest/download" else self.cnb_release(where.removeprefix("download/"))
        if r is None or name not in {a["name"] for a in r["assets"]}:
            return 404, b"not found", {}
        return 302, b"", {"Location": f"{self.base['cos']}/{r['id']}/{name}?sign=2"}


def serve(answer):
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
