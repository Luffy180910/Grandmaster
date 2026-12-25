"""下载和缓存：官网坏掉时不能把手上的好资料弄丢。"""

import pytest

from grandmaster.app.cli import main
from grandmaster.data.tft import TftDataError, TftSource
from grandmaster.data.tft.source import CATALOG_URL
from grandmaster.data.tft.stats_source import StatsSource
from tests.data.tft import raw, stats_raw
from tests.helpers import FakeHttp


def test_sync_then_load_offline(tmp_path):
    result = TftSource(tmp_path, FakeHttp(raw.serve())).sync()
    assert result.changed and result.directory.name == "2026.S19-16.24"
    offline = TftSource(tmp_path, FakeHttp({})).load()
    assert offline == result.catalog


def test_sync_again_reports_no_change(tmp_path):
    source = TftSource(tmp_path, FakeHttp(raw.serve()))
    assert source.sync().changed
    assert not source.sync().changed


def test_load_without_cache(tmp_path):
    assert TftSource(tmp_path, FakeHttp({})).load() is None


@pytest.mark.parametrize("bad", [None, b"<html>busy</html>"])
def test_failed_sync_keeps_old_data(tmp_path, bad):
    good = raw.serve()
    TftSource(tmp_path, FakeHttp(good)).sync()
    broken = {k: v for k, v in good.items() if k != CATALOG_URL.format(name="hex")}
    if bad is not None:
        broken[CATALOG_URL.format(name="hex")] = bad
    source = TftSource(tmp_path, FakeHttp(broken))
    with pytest.raises(TftDataError):
        source.sync()
    assert source.load().augments


def test_network_error_is_wrapped(tmp_path):
    class Down:
        def get(self, url, timeout=None):
            raise OSError("连不上")

    with pytest.raises(TftDataError, match="连不上"):
        TftSource(tmp_path, Down()).sync()


def test_cli(tmp_path, capsys):
    TftSource(tmp_path, FakeHttp(raw.serve())).sync()
    base = ["tft", "--dir", str(tmp_path)]
    assert main([*base, "units", "--cost", "4"]) == 0
    assert "阿狸" in capsys.readouterr().out
    assert main([*base, "show", "无尽之刃"]) == 0
    assert "暴风大剑 + 拳套" in capsys.readouterr().out
    assert main([*base, "show", "法师"]) == 0
    assert "2 人：12% 法术强度" in capsys.readouterr().out
    with pytest.raises(SystemExit):
        main([*base, "show", "没有这个"])


def test_cli_stats(tmp_path, capsys):
    catalog = TftSource(tmp_path, FakeHttp(raw.serve())).sync().catalog
    StatsSource(tmp_path / "stats", FakeHttp(stats_raw.serve())).sync(catalog)
    base = ["tft", "--dir", str(tmp_path)]
    assert main([*base, "comps"]) == 0
    out = capsys.readouterr().out
    assert "[S] 4.20" in out and "K/DA 阿狸" in out and "tftstats" in out
    assert main([*base, "items", "阿狸"]) == 0
    assert "+0.20 名" in capsys.readouterr().out
    assert main([*base, "comps", "--rank", "gm"]) == 0
    assert "宗师以上，14,725 局" in capsys.readouterr().out
    assert main([*base, "items"]) == 0
    assert "[S] +0.38 名" in capsys.readouterr().out
