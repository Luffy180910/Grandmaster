"""几个测试目录共用的工具：假的数据仓库和 HTTP、等待界面事件。"""

import hashlib
import json
import time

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
        time.sleep(0.02)
    return False
