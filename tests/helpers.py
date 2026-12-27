"""几个测试目录共用的工具：假的数据仓库和 HTTP、假的英雄联盟客户端、等待界面事件、用鼠标点一行。"""

import hashlib
import json
import os
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from tests.conftest import write_dataset

M1 = "https://m1.example/{ref}/{path}"
M2 = "https://m2.example/{ref}/{path}"


class Resp:
    def __init__(self, status, content=b""):
        self.status_code, self.content = status, content


class FakeHttp:
    def __init__(self, files: dict[str, bytes]):
        self.files = files  # url -> bytes
        self.calls: list[str] = []

    def get(self, url, timeout=None):
        self.calls.append(url)
        if url in self.files:
            return Resp(200, self.files[url])
        return Resp(404)


def make_repo(tmp_path, seq=7):
    """在磁盘上造一个 aramhex-data 仓库，并返回 (根目录, 相对路径 → 字节)。"""
    root = tmp_path / "repo"
    data_dir = write_dataset(root / "patches/16.99/normal")
    files = {}
    for p in data_dir.rglob("*.json"):
        rel = p.relative_to(data_dir).as_posix()
        files[rel] = p.read_bytes()
    manifest = {
        "patch": "16.99",
        "mode": "normal",
        "path": "patches/16.99/normal",
        "seq": seq,
        "files": {rel: {"sha256": hashlib.sha256(b).hexdigest(), "size": len(b)} for rel, b in files.items()},
    }
    (root / "latest.json").write_text(json.dumps(manifest), encoding="utf-8")
    return root, manifest, files


def serve(manifest, files, mirror, ref):
    out = {mirror.format(ref="main", path="latest.json"): json.dumps(manifest).encode()}
    for rel, b in files.items():
        out[mirror.format(ref=ref, path=f"{manifest['path']}/{rel}")] = b
    return out


def wait_for(cond, timeout=5.0):
    """处理界面事件，直到条件成立或超时。"""
    from PySide6.QtWidgets import QApplication

    end = time.time() + timeout
    while time.time() < end:
        QApplication.processEvents()
        if cond():
            return True
        time.sleep(0.005)
    return False


def start_server(handler: type[BaseHTTPRequestHandler]) -> ThreadingHTTPServer:
    """在本机开一个假服务器，用完 ``shutdown()``。默认每半秒才看一次要不要停，每个测试收尾都会白等，这里改成 10 毫秒。"""
    server = ThreadingHTTPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=server.serve_forever, args=(0.01,), daemon=True).start()
    return server


def _mouse(bars, row: int, press: bool) -> None:
    from PySide6.QtCore import QCoreApplication, QEvent, QPointF, Qt
    from PySide6.QtGui import QMouseEvent

    pos = QPointF(40, row * bars.ROW_H + bars.ROW_H / 2)
    kind, button = (QEvent.Type.MouseButtonPress, Qt.LeftButton) if press else (QEvent.Type.MouseMove, Qt.NoButton)
    QCoreApplication.sendEvent(bars, QMouseEvent(kind, pos, bars.mapToGlobal(pos), button, button, Qt.NoModifier))


def click_row(bars, row: int) -> None:
    """在一行一行画出来的控件上点第几行，从 0 数。"""
    _mouse(bars, row, press=True)


def point_at_row(bars, row: int) -> None:
    """鼠标移到第几行上，不按。"""
    _mouse(bars, row, press=False)


class FakeClient:
    """本机上的假客户端：真的开端口、收请求。``routes`` 里没有的地址都回 404。"""

    def __init__(self, folder) -> None:
        self.routes: dict = {}  # 地址 → 返回的内容；内容是函数时把问号后面的参数传给它
        self.calls: list[tuple[str, str, str | None]] = []  # 方法、地址、验证信息
        self.posted: list[tuple[str, object]] = []  # POST 过来的地址和内容
        self.on_post = lambda path: 204
        outer = self

        class Handler(BaseHTTPRequestHandler):
            def answer(self, status: int, body=None) -> None:
                outer.calls.append((self.command, self.path, self.headers.get("Authorization")))
                data = b"" if body is None else json.dumps(body).encode()
                self.send_response(status)
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

            def do_GET(self) -> None:
                path, _, query = self.path.partition("?")
                body = outer.routes.get(path)
                body = body(query) if callable(body) else body
                self.answer(404 if body is None else 200, body)

            def do_POST(self) -> None:
                body = self.rfile.read(int(self.headers.get("Content-Length") or 0))
                outer.posted.append((self.path, json.loads(body) if body else None))
                self.answer(outer.on_post(self.path))

            def log_message(self, *args) -> None:
                pass

        self.server = start_server(Handler)
        (folder / "lockfile").write_text(f"LeagueClient:{os.getpid()}:{self.server.server_port}:secret:http",
                                         encoding="utf-8")

    def sent(self, method: str = "GET", part: str = "") -> list[str]:
        """收到过的地址。"""
        return [path for m, path, _auth in self.calls if m == method and part in path]
