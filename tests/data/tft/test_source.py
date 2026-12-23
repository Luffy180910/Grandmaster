"""下载和缓存：官网坏掉时不能把手上的好资料弄丢。"""

import pytest

from hexaram.app.cli import main
from hexaram.data.tft import TftDataError, TftSource
from hexaram.data.tft.source import CATALOG_URL
from hexaram.data.tft.stats_source import StatsSource
from tests.data.tft import raw, stats_raw
from tests.helpers import FakeHttp


def test_sync_then_load_offline(tmp_path):
    result = TftSource(tmp_path, FakeHttp(raw.serve(comps=raw.lineups()))).sync()
    assert result.changed and result.directory.name == "2026.S19-16.24"
    offline = TftSource(tmp_path, FakeHttp({})).load()
    assert offline == result.catalog and len(offline.lineups) == 1


def test_sync_again_reports_no_change(tmp_path):
    source = TftSource(tmp_path, FakeHttp(raw.serve(comps=raw.lineups())))
    assert source.sync().changed
    assert not source.sync().changed


def test_load_without_cache(tmp_path):
    assert TftSource(tmp_path, FakeHttp({})).load() is None


@pytest.mark.parametrize("bad", [None, b"<html>busy</html>"])
def test_failed_sync_keeps_old_data(tmp_path, bad):
    good = raw.serve(comps=raw.lineups())
    TftSource(tmp_path, FakeHttp(good)).sync()
    broken = {k: v for k, v in good.items() if k != CATALOG_URL.format(name="hex")}
    if bad is not None:
        broken[CATALOG_URL.format(name="hex")] = bad
    source = TftSource(tmp_path, FakeHttp(broken))
    with pytest.raises(TftDataError):
        source.sync()
    assert source.load().augments


def test_lineups_missing_falls_back_to_cached(tmp_path):
    TftSource(tmp_path, FakeHttp(raw.serve(comps=raw.lineups()))).sync()
    result = TftSource(tmp_path, FakeHttp(raw.serve())).sync()  # 阵容文件 404
    assert len(result.catalog.lineups) == 1
    fresh = TftSource(tmp_path / "other", FakeHttp(raw.serve())).sync()
    assert fresh.catalog.lineups == () and fresh.catalog.units


def test_network_error_is_wrapped(tmp_path):
    class Down:
        def get(self, url, timeout=None):
            raise OSError("连不上")

    with pytest.raises(TftDataError, match="连不上"):
        TftSource(tmp_path, Down()).sync()


def test_cli(tmp_path, capsys):
    TftSource(tmp_path, FakeHttp(raw.serve(comps=raw.lineups()))).sync()
    base = ["tft", "--dir", str(tmp_path)]
    assert main([*base, "units", "--cost", "4"]) == 0
    assert "阿狸" in capsys.readouterr().out
    assert main([*base, "show", "无尽之刃"]) == 0
    assert "暴风大剑 + 拳套" in capsys.readouterr().out
    assert main([*base, "show", "法师"]) == 0
    assert "2 人：12% 法术强度" in capsys.readouterr().out
    assert main([*base, "lineups", "--unit", "阿狸"]) == 0
    out = capsys.readouterr().out
    assert "★阿狸" in out and "某作者" in out and "不是胜率" in out
    with pytest.raises(SystemExit):
        main([*base, "show", "没有这个"])


def test_cli_stats(tmp_path, capsys):
    catalog = TftSource(tmp_path, FakeHttp(raw.serve(comps=raw.lineups()))).sync().catalog
    StatsSource(tmp_path / "stats", FakeHttp(stats_raw.serve())).sync_tftstats(catalog)
    base = ["tft", "--dir", str(tmp_path)]
    assert main([*base, "comps"]) == 0
    out = capsys.readouterr().out
    assert "[S] 4.20" in out and "K/DA 阿狸" in out and "tftstats" in out
    assert main([*base, "items", "阿狸"]) == 0
    assert "+0.20 名" in capsys.readouterr().out
