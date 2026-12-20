import hashlib
import json

import pytest

from hexaram.data import Dataset, DataSource, DataSourceError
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


def test_sync_with_mirror_fallback(tmp_path):
    _, manifest, files = make_repo(tmp_path)
    http = FakeHttp(serve(manifest, files, M2, "data-v7"))  # m1 全部 404
    src = DataSource(tmp_path / "cache", mirrors=[M1, M2], session=http)
    local = src.sync()
    assert local.seq == 7 and local.patch == "16.99"
    assert (local.directory / "bands/high/hero_augments.json").exists()
    ds = Dataset.load(local.directory, band="high")
    assert ds.band == "high"
    assert src.current().directory == local.directory

    # 已是最新：只请求 latest.json
    http.calls.clear()
    src.sync()
    assert all(u.endswith("latest.json") for u in http.calls)


def test_sync_rejects_bad_hash_and_uses_next_mirror(tmp_path):
    _, manifest, files = make_repo(tmp_path)
    good = serve(manifest, files, M2, "data-v7")
    bad = {k.replace("m2.example", "m1.example"): b"corrupted" for k in good if not k.endswith("latest.json")}
    http = FakeHttp({**good, **bad})
    local = DataSource(tmp_path / "cache", mirrors=[M1, M2], session=http).sync()
    heroes = json.loads((local.directory / "heroes.json").read_text(encoding="utf-8"))
    assert heroes["1"]["name"] == "强英雄"


def test_sync_falls_back_to_main_when_tag_missing(tmp_path):
    _, manifest, files = make_repo(tmp_path)
    http = FakeHttp(serve(manifest, files, M1, "main"))  # 镜像上还没有 tag
    local = DataSource(tmp_path / "cache", mirrors=[M1], session=http).sync()
    assert (local.directory / "heroes.json").exists()


def test_sync_all_fail(tmp_path):
    src = DataSource(tmp_path / "cache", mirrors=[M1], session=FakeHttp({}))
    with pytest.raises(DataSourceError):
        src.sync()
    assert src.current() is None


def test_import_local(tmp_path):
    root, _, _ = make_repo(tmp_path)
    src = DataSource(tmp_path / "cache", mirrors=[M1], session=FakeHttp({}))
    local = src.import_local(root)
    assert local.seq == 7
    assert Dataset.load(local.directory).champion_by_name("强英雄")


def test_import_local_detects_tampering(tmp_path):
    root, _, _ = make_repo(tmp_path)
    (root / "patches/16.99/normal/heroes.json").write_text("{}", encoding="utf-8")
    with pytest.raises(DataSourceError):
        DataSource(tmp_path / "cache", session=FakeHttp({})).import_local(root)
