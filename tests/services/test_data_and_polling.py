"""启动时用哪份数据、联网更新、联网不耽误读客户端。"""

import threading
import time

import pytest

pytest.importorskip("PySide6")

from grandmaster.data.aram import DataSource  # noqa: E402
from tests.helpers import M1, FakeHttp, make_repo, serve, wait_for  # noqa: E402


@pytest.fixture()
def data_status(controller) -> list[str]:
    """数据那一行先后显示过什么。"""
    said: list[str] = []
    controller.statusChanged.connect(lambda key, message: said.append(message) if key == "data" else None)
    return said


def bundle(folder, monkeypatch, seq: int):
    """安装包里带着一份数据。"""
    root, manifest, files = make_repo(folder, seq=seq)
    monkeypatch.setenv("GRANDMASTER_BUNDLED_DATA", str(root))
    return root, manifest, files


def test_uses_bundled_data_first(controller, data_status, tmp_path, monkeypatch):
    c = controller
    root, _, _ = bundle(tmp_path, monkeypatch, seq=9)
    c.settings.auto_update_data = True
    calls = []
    monkeypatch.setattr(c.data, "update", lambda: calls.append(1))
    c.start()
    assert c.dataset is not None and c.dataset.meta.seq == 9
    assert str(c.dataset.directory).startswith(str(root))  # 直接读取，不复制
    assert c.data.source.current() is None
    assert calls == [1]  # 不知道是什么时候打包的（源码运行），先用自带的，再查一次
    assert any("安装包自带" in m for m in data_status)
    c.data.set_band("high")
    assert c.dataset.band == "high" and c.dataset.meta.seq == 9


def test_prefers_newer_manual_update(controller, tmp_path, monkeypatch):
    bundle(tmp_path / "b", monkeypatch, seq=9)
    newer, _, _ = make_repo(tmp_path / "n", seq=11)
    DataSource(controller.settings.resolved_data_dir()).import_local(newer)  # 模拟手动联网更新过
    controller.start()
    assert controller.dataset.meta.seq == 11


def test_online_check_does_not_redownload_bundled_data(controller, data_status, tmp_path, monkeypatch):
    """自带数据已是最新：联网只读清单，状态显示「已是最新」，缓存目录保持为空。"""
    c = controller
    root, manifest, files = bundle(tmp_path, monkeypatch, seq=9)
    c.settings.auto_update_data = True
    http = FakeHttp(serve(manifest, files, M1, "data-v9"))
    c.data.source = DataSource(c.settings.resolved_data_dir(), mirrors=[M1], session=http)
    monkeypatch.setattr(c.game, "poll", lambda: None)
    c.start()
    assert wait_for(lambda: any("已是最新" in m for m in data_status))
    assert http.calls == [M1.format(ref="main", path="latest.json")]
    assert c.data.source.current() is None
    assert str(c.dataset.directory).startswith(str(root))


def test_network_jobs_do_not_block_client_polling(controller, monkeypatch):
    """联网卡住（国内连 GitHub 常见）时，读客户端仍然马上执行。"""
    c, release, polled = controller, threading.Event(), threading.Event()
    for _ in range(4):
        c.workers.net.submit(release.wait, 10)  # 把联网线程全部占满
    monkeypatch.setattr(c.game, "_read", lambda: (polled.set(), c.game._polled.emit(c.snapshot)))
    try:
        t0 = time.monotonic()
        c.game.poll()
        assert polled.wait(2)
        assert time.monotonic() - t0 < 1
    finally:
        release.set()
