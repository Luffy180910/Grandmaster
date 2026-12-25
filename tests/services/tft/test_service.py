"""云顶数据：先用安装包自带的，能不联网就不联网。"""

import time

import pytest

pytest.importorskip("PySide6")

from tests.data.tft import raw, stats_raw  # noqa: E402
from tests.helpers import FakeHttp, wait_for  # noqa: E402

DAY = 24 * 3600


@pytest.fixture
def make(qapp, tmp_path, monkeypatch):
    """造一个服务。bundled：安装包里带了什么；online：连不连得上。"""
    from grandmaster.config import Settings
    from grandmaster.data.freshness import CheckLog
    from grandmaster.services.tft import service as tft_service
    from grandmaster.services.workers import Workers

    made = []

    def build(bundled=("catalog", "stats"), online=True, age_days=0.0, **settings):
        folder = tmp_path / f"package{len(made)}" / "tft" if bundled else None
        if folder:
            stats_raw.write_tft(folder, **({} if "stats" in bundled else {"updated": None}))
        monkeypatch.setattr(tft_service, "bundled_tft_dir", lambda: folder)
        s = Settings(data_dir=str(tmp_path / f"user{len(made)}"), **settings)
        checks = CheckLog(tmp_path / f"user{len(made)}" / "checks.json", packaged_at=time.time() - age_days * DAY)
        workers = Workers()
        service = tft_service.TftService(s, workers, checks)
        service.http = FakeHttp({**raw.serve(), **stats_raw.serve()} if online else {})
        service.source.session = service.stats_source.session = service.http
        service.localRead.connect(service.refresh)  # 平时由 Controller 决定
        made.append((service, workers))
        return service

    yield build
    for _, workers in made:
        workers.shutdown()


def settle():
    """等后台线程和界面事件都处理完。"""
    wait_for(lambda: False, timeout=0.3)


def test_bundled_data_needs_no_network(make):
    s = make(online=False)
    s.start()
    assert wait_for(lambda: s.stats is not None)
    settle()
    assert s.catalog.set_no == 19 and s.ratings and s.http.calls == [] and s.problem == ""


def test_missing_stats_are_downloaded_alone(make):
    """统计没有放进安装包时，只下载统计，资料用自带的；关了自动更新也要下载这一次。"""
    s = make(bundled=("catalog",), auto_update_data=False)
    s.start()
    assert wait_for(lambda: s.stats is not None)
    assert s.http.calls and all("tftsimulator" in url for url in s.http.calls)
    assert not s.checks.due("tft", 1)


def test_stats_outside_the_package_still_get_old(make):
    """统计不在安装包里：程序更新了也带不来新统计，不能因为刚更新过就一直不查。"""
    s = make(bundled=("catalog",))
    s.start()
    assert wait_for(lambda: s.stats is not None)
    s.checks._times["tft"] -= 8 * DAY
    s._asked = False  # 相当于一周后重新打开
    before = len(s.http.calls)
    s.refresh()
    assert wait_for(lambda: len(s.http.calls) == before + 7)


def test_first_run_without_any_bundle(make):
    s = make(bundled=())
    s.start()
    assert wait_for(lambda: s.stats is not None) and s.catalog is not None


def test_old_data_is_checked_once(make):
    s = make(age_days=8)
    s.start()
    assert wait_for(lambda: len(s.http.calls) == 7)  # 五个资料文件、海克斯在游戏里的名字，加统计的 meta.json：没有更新就不再下载三个段位的
    settle()
    s.refresh()
    settle()
    assert len(s.http.calls) == 7 and not s.checks.due("tft", 1)


def test_offline_keeps_what_we_have(make):
    s = make(online=False, age_days=30)
    s.start()
    assert wait_for(lambda: s.http.calls and s.stats is not None)
    settle()
    assert s.problem == "" and s.checks.due("tft", 1)  # 没查成功不算查过，下次打开再试


def test_nothing_at_all_reports_the_problem(make):
    s = make(bundled=(), online=False)
    s.start()
    assert wait_for(lambda: s.problem != "")
    s = make(bundled=("catalog",), online=False)
    s.start()
    assert wait_for(lambda: s.problem != "") and s.catalog is not None and s.stats is None
