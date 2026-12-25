"""启动时用哪份数据、联网更新、联网不耽误读客户端。"""

import pytest

pytest.importorskip("PySide6")


def test_controller_uses_bundled_data_first(qapp, tmp_path, monkeypatch):
    from grandmaster.config import Settings
    from grandmaster.services.controller import Controller
    from tests.helpers import make_repo

    root, _, _ = make_repo(tmp_path, seq=9)
    monkeypatch.setenv("GRANDMASTER_BUNDLED_DATA", str(root))
    settings = Settings(data_dir=str(tmp_path / "cache"), ocr_backend="none", auto_update_app=False)
    assert settings.auto_update_data is True
    settings.save = lambda *a, **k: None
    c = Controller(settings)
    calls = []
    monkeypatch.setattr(c.data, "update", lambda: calls.append(1))
    statuses = []
    c.statusChanged.connect(lambda k, m: statuses.append((k, m)))
    c.start()
    try:
        assert c.dataset is not None and c.dataset.meta.seq == 9
        assert str(c.dataset.directory).startswith(str(root))  # 直接读取，不复制
        assert c.data.source.current() is None
        assert calls == [1]  # 不知道是什么时候打包的（源码运行），先用自带的，再查一次
        assert any("安装包自带" in m for k, m in statuses if k == "data")
        c.data.set_band("high")
        assert c.dataset.band == "high" and c.dataset.meta.seq == 9
    finally:
        c.shutdown()


def test_controller_prefers_newer_manual_update(qapp, tmp_path, monkeypatch):
    from grandmaster.config import Settings
    from grandmaster.data.aram import DataSource
    from grandmaster.services.controller import Controller
    from tests.helpers import make_repo

    bundled, _, _ = make_repo(tmp_path / "b", seq=9)
    newer, _, _ = make_repo(tmp_path / "n", seq=11)
    DataSource(tmp_path / "cache").import_local(newer)  # 模拟手动联网更新过
    monkeypatch.setenv("GRANDMASTER_BUNDLED_DATA", str(bundled))
    settings = Settings(data_dir=str(tmp_path / "cache"), ocr_backend="none",
                        auto_update_data=False, auto_update_app=False)
    settings.save = lambda *a, **k: None
    c = Controller(settings)
    c.start()
    try:
        assert c.dataset.meta.seq == 11
    finally:
        c.shutdown()


def test_controller_online_check_does_not_redownload_bundled_data(qapp, tmp_path, monkeypatch):
    """自带数据已是最新：联网只读清单，状态显示「已是最新」，缓存目录保持为空。"""
    import time

    from grandmaster.config import Settings
    from grandmaster.data.aram import DataSource
    from grandmaster.services.controller import Controller
    from tests.helpers import M1, FakeHttp, make_repo, serve

    root, manifest, files = make_repo(tmp_path, seq=9)
    monkeypatch.setenv("GRANDMASTER_BUNDLED_DATA", str(root))
    settings = Settings(data_dir=str(tmp_path / "cache"), ocr_backend="none", auto_update_app=False)
    settings.save = lambda *a, **k: None
    c = Controller(settings)
    http = FakeHttp(serve(manifest, files, M1, "data-v9"))
    c.data.source = DataSource(tmp_path / "cache", mirrors=[M1], session=http)
    statuses = []
    c.statusChanged.connect(lambda k, m: statuses.append((k, m)))
    monkeypatch.setattr(c.game, "poll", lambda: None)
    c.start()
    try:
        deadline = time.time() + 5
        while time.time() < deadline and not any("已是最新" in m for k, m in statuses if k == "data"):
            qapp.processEvents()
            time.sleep(0.02)
        assert any("已是最新" in m for k, m in statuses if k == "data")
        assert http.calls == [M1.format(ref="main", path="latest.json")]
        assert c.data.source.current() is None
        assert str(c.dataset.directory).startswith(str(root))
    finally:
        c.shutdown()


def test_network_jobs_do_not_block_client_polling(qapp, tmp_path, monkeypatch):
    """联网卡住（国内连 GitHub 常见）时，读客户端仍然马上执行。"""
    import threading
    import time

    from grandmaster.config import Settings
    from grandmaster.services.controller import Controller

    settings = Settings(data_dir=str(tmp_path / "cache"), ocr_backend="none",
                        auto_update_data=False, auto_update_app=False)
    settings.save = lambda *a, **k: None
    c = Controller(settings)
    release = threading.Event()
    for _ in range(4):
        c.workers.net.submit(release.wait, 10)  # 把联网线程全部占满
    polled = threading.Event()
    monkeypatch.setattr(c.game, "_read", lambda: (polled.set(), c.game._polled.emit(c.snapshot)))
    try:
        t0 = time.monotonic()
        c.game.poll()
        assert polled.wait(2)
        assert time.monotonic() - t0 < 1
    finally:
        release.set()
        c.shutdown()
