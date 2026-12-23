"""安装包自带的云顶数据：什么时候换上、打包脚本。"""

import importlib.util
import json
from pathlib import Path

import pytest

from hexaram.data.icon_urls import icon_file_name
from hexaram.data.tft import TftSource
from hexaram.data.tft.bundled import bundled_tft_dir, install_bundled
from hexaram.data.tft.stats_source import StatsSource
from tests.data.tft import raw, stats_raw
from tests.helpers import FakeHttp

OLD, NEW = "2026-12-20 02:00 UTC", "2026-12-24 02:00 UTC"


def make(folder, updated=OLD, catalog=None):
    c = TftSource(folder, FakeHttp(raw.serve(catalog))).sync().catalog
    StatsSource(folder / "stats", FakeHttp(stats_raw.serve(stats_raw.meta(updated=updated)))).sync(c)
    return folder


def updated(folder):
    return StatsSource(folder / "stats", FakeHttp({})).load(TftSource(folder, FakeHttp({})).load())["master"].updated


def test_first_start_works_offline(tmp_path):
    bundled = make(tmp_path / "app")
    assert install_bundled(tmp_path / "cache", bundled)
    assert updated(tmp_path / "cache") == OLD
    assert not install_bundled(tmp_path / "cache", bundled)  # 第二次启动什么都不用做


def test_newer_side_wins(tmp_path):
    cache, bundled = make(tmp_path / "cache", NEW), make(tmp_path / "app", OLD)
    assert not install_bundled(cache, bundled) and updated(cache) == NEW  # 联网更新到的比安装包新，不能换回去
    assert install_bundled(bundled, cache) and updated(bundled) == NEW


def test_catalog_only_moves_forward(tmp_path):
    newer = {n: t.replace("16.24", "16.25") for n, t in raw.files().items()}
    old, new = make(tmp_path / "old"), make(tmp_path / "new", catalog=newer)
    assert not install_bundled(new, old) and TftSource(new).load().patch == "16.25"
    assert install_bundled(old, new) and TftSource(old).load().patch == "16.25"


def test_broken_or_missing_bundle_is_ignored(tmp_path):
    cache, bundled = make(tmp_path / "cache"), make(tmp_path / "app", NEW)
    (bundled / "stats" / "units_master.json").unlink()
    (bundled / "current.txt").write_text("../../etc", encoding="utf-8")
    assert not install_bundled(cache, bundled) and updated(cache) == OLD
    assert not install_bundled(cache, tmp_path / "nothing")


def test_old_cache_layout_is_replaced(tmp_path):
    """v0.15 的缓存只有大师以上一份，文件名也不同：换成自带的，旧文件清掉。"""
    cache, bundled = make(tmp_path / "cache", NEW), make(tmp_path / "app", OLD)
    old = cache / "stats"
    for kind in ("stats", "units"):
        (old / f"{kind}_master.json").rename(old / f"{kind}.json")
    assert install_bundled(cache, bundled) and updated(cache) == OLD
    assert not (old / "stats.json").exists()


# ---------------------------------------------------------------------- 打包脚本
@pytest.fixture(scope="module")
def script():
    path = Path(__file__).resolve().parents[3] / "packaging" / "bundle_tft.py"
    spec = importlib.util.spec_from_file_location("bundle_tft", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.fixture
def repo(tmp_path):
    from PIL import Image

    root = tmp_path / "tftstats-site"
    (root / "data").mkdir(parents=True)
    for url, data in stats_raw.serve().items():
        (root / "data" / url.rsplit("/", 1)[1]).write_bytes(data)
    for folder, names in {"champions": ["DA_19_Ahri", "DA_Unknown19"], "items": ["DA_InfinityEdge"], "frames": ["Radiant", "Artifact"]}.items():
        (root / "icons" / folder).mkdir(parents=True)
        for name in names:
            Image.new("RGBA", (64, 64), (200, 80, 40, 255)).save(root / "icons" / folder / f"{name}.png")
    return root


def test_bundle_script(tmp_path, repo, script, monkeypatch):
    dest = tmp_path / "data"
    catalog, stats = script.bundle(repo, dest, FakeHttp(raw.serve()), waits=())
    assert [s.games for s in stats.values()] == [28153, 14725, 20000]
    ahri = catalog.unit("DA_19_Ahri")
    if ahri.icon:
        assert (dest / "icons" / icon_file_name(ahri.icon)).exists()
    note = (dest / "tft" / "数据说明.txt").read_text(encoding="utf-8")
    assert "carsonhu/tftstats-site" in note and "Riot Games" in note and "王者，20,000 局" in note
    (dest / "latest.json").write_text("{}", encoding="utf-8")
    monkeypatch.setenv("HEXARAM_BUNDLED_DATA", str(dest))
    assert bundled_tft_dir() == dest / "tft"
    assert install_bundled(tmp_path / "cache") and updated(tmp_path / "cache") == "2026-12-22 14:05 UTC"


def test_bundle_without_matching_stats(tmp_path, repo, script, capsys):
    """国服先换了赛季：只带资料，不能让整个打包失败。"""
    meta = stats_raw.meta()
    meta["patches"] = ["18.9"]
    meta["combos"] = [{"id": "18.9_master_all", "boards": 90000, "games": 11250}]
    (repo / "data" / "meta.json").write_text(json.dumps(meta), encoding="utf-8")
    catalog, stats = script.bundle(repo, tmp_path / "data", FakeHttp(raw.serve()), waits=())
    assert catalog.units and stats == {} and "::warning::" in capsys.readouterr().out


def test_bundle_stops_when_catalog_is_unreachable(tmp_path, repo, script):
    http = FakeHttp({})
    with pytest.raises(SystemExit, match="先不打包"):
        script.bundle(repo, tmp_path / "data", http, waits=(0, 0))
    assert len(http.calls) >= 3
