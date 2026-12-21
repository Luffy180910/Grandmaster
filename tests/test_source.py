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


def test_sync_skips_download_when_already_have_latest(tmp_path):
    """安装包自带的数据已是最新一期：只读 latest.json，不下载、不写缓存。"""
    _, manifest, files = make_repo(tmp_path, seq=7)
    http = FakeHttp(serve(manifest, files, M1, "data-v7"))
    src = DataSource(tmp_path / "cache", mirrors=[M1, M2], session=http)
    assert src.sync(newer_than=7) is None
    assert all(u.endswith("latest.json") for u in http.calls)
    assert src.current() is None
    # 线上有更新的一期时照常下载
    local = src.sync(newer_than=6)
    assert local is not None and local.seq == 7


class SlowHttp(FakeHttp):
    """按域名加延迟，模拟连得慢的镜像。"""

    def __init__(self, files, delays):
        super().__init__(files)
        self.delays = delays

    def get(self, url, timeout=None):
        import time

        for host, delay in self.delays.items():
            if host in url:
                time.sleep(delay)
        return super().get(url, timeout)


def test_manifest_races_mirrors_and_prefers_fastest(tmp_path):
    import time

    _, manifest, files = make_repo(tmp_path, seq=7)
    content = {**serve(manifest, files, M1, "data-v7"), **serve(manifest, files, M2, "data-v7")}
    # 第一个镜像的清单很慢（像国内的 raw.githubusercontent.com）
    http = SlowHttp(content, {"m1.example/main/latest.json": 3.0})
    src = DataSource(tmp_path / "cache", mirrors=[M1, M2], session=http)
    t0 = time.monotonic()
    got = src.fetch_manifest()
    assert got["seq"] == 7
    assert time.monotonic() - t0 < 2.5  # 不用等慢镜像
    assert src._order[0] == M2
    http.calls.clear()
    src.sync()
    data_calls = [u for u in http.calls if not u.endswith("latest.json")]
    assert data_calls and all("m2.example" in u for u in data_calls)  # 文件也从快的镜像下


def test_manifest_picks_newest_seq_within_grace(tmp_path):
    _, old, files = make_repo(tmp_path / "a", seq=7)
    _, new, _ = make_repo(tmp_path / "b", seq=8)
    http = SlowHttp(
        {M1.format(ref="main", path="latest.json"): json.dumps(old).encode(),  # 有缓存的旧清单，返回得快
         M2.format(ref="main", path="latest.json"): json.dumps(new).encode()},
        {"m2.example": 0.3},
    )
    src = DataSource(tmp_path / "cache", mirrors=[M1, M2], session=http)
    assert src.fetch_manifest()["seq"] == 8
    assert src._order[0] == M2


def test_manifest_all_mirrors_fail_reports_each(tmp_path):
    src = DataSource(tmp_path / "cache", mirrors=[M1, M2], session=FakeHttp({}))
    with pytest.raises(DataSourceError) as info:
        src.fetch_manifest()
    assert "m1.example" in str(info.value) and "m2.example" in str(info.value)
