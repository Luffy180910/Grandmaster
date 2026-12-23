"""云顶界面：切换模式、阵容列表、弈子详情。"""

import pytest

pytest.importorskip("PySide6")

from tests.data.tft import raw, stats_raw  # noqa: E402
from tests.helpers import FakeHttp, wait_for  # noqa: E402


@pytest.fixture
def window(qapp, tmp_path, monkeypatch):
    from hexaram.config import Settings
    from hexaram.data.tft import TftSource
    from hexaram.data.tft.stats_source import StatsSource
    from hexaram.services.controller import Controller
    from hexaram.ui import window as mw

    monkeypatch.setattr(mw, "app_data_dir", lambda: tmp_path / "app")
    monkeypatch.setattr("hexaram.ui.icons.IconCache._request", lambda self, url: None)
    root = tmp_path / "data" / "tft"
    catalog = TftSource(root, FakeHttp(raw.serve())).sync().catalog
    StatsSource(root / "stats", FakeHttp(stats_raw.serve())).sync(catalog)
    settings = Settings(data_dir=str(tmp_path / "data"), auto_update_data=False, ocr_backend="none")
    saved = []
    settings.save = lambda *a, **k: saved.append(settings.mode)
    controller = Controller(settings)
    w = mw.MainWindow(controller)
    w.saved = saved
    yield w
    controller.shutdown()
    w.close()


def texts(page):
    from PySide6.QtWidgets import QLabel

    return [x.text() for x in page.findChildren(QLabel)]


def open_tft(w):
    w.sidebar.game_mode.buttons["tft"].click()
    assert wait_for(lambda: w.c.tft.stats is not None)


def test_modes_show_their_own_pages(window):
    w = window
    names = lambda: [b.text() for b in w.sidebar.nav_buttons if not b.isHidden()]  # noqa: E731
    assert names() == ["英雄", "海克斯", "出装", "设置"]
    assert w.c.tft.catalog is None  # 没切过去就不读云顶数据
    open_tft(w)
    assert names() == ["阵容", "弈子", "装备", "海克斯", "设置"] and w.stack.currentIndex() == 3
    assert w.saved == ["tft"] and not w.champion_bar.isVisible()
    assert w.sidebar.st_data.isHidden() and "19.2" in w.sidebar.st_tft.text.text()
    w.sidebar.game_mode.buttons["aram"].click()
    assert names() == ["英雄", "海克斯", "出装", "设置"] and w.stack.currentIndex() == 0


def test_follow_client_only_on_change(window):
    from hexaram.services.models import ClientSnapshot

    w = window
    lobby = lambda q: ClientSnapshot(lcu_connected=True, phase="Lobby", queue_id=q)  # noqa: E731
    w.c.game.apply(lobby(1100))
    assert w.game_mode == "tft" and w.saved == []  # 跟着切过去的不改设置
    w.set_game_mode("aram")
    w.c.game.apply(lobby(1100))
    assert w.game_mode == "aram"  # 自己切回来以后，不会又被拉走
    w.c.game.apply(lobby(420))
    assert w.game_mode == "aram"
    w.s.follow_client = False
    w.c.game.apply(lobby(1100))
    assert w.game_mode == "aram"


def test_comps_page(window):
    w = window
    open_tft(w)
    page = w.tft_comps
    assert "K/DA 阿狸" in page.verdict.text() and "4.20" in page.verdict.text()
    assert [(r.badge, r.title) for r in page.rows] == [("S", "K/DA 阿狸"), ("D", "K/DA 萨勒芬妮")]
    page.rows[0].clicked.emit()
    assert page.rows[0].opened and any("阿狸：无尽之刃" in t for t in texts(page))
    assert not any("官方" in t or "推荐" in t for t in texts(page))  # 国服推荐已经去掉
    page.rows[0].clicked.emit()
    assert not page.rows[0].opened
    page.refresh()
    assert page.list_box.count() == 3  # 重新读数据时旧的全部清掉：两行加一条分隔线
    assert any("tftstats" in t and "Riot Games" in t for t in texts(page))
    w.grab()


def test_pick_rank(window):
    w = window
    assert w.sidebar.rank_wrap.isHidden()
    open_tft(w)
    box = w.sidebar.rank_box
    assert not w.sidebar.rank_wrap.isHidden() and [box.itemText(i) for i in range(box.count())] == ["大师以上", "宗师以上", "王者"]
    assert "大师以上" in " ".join(texts(w.tft_comps)) and "4.20" in w.tft_comps.verdict.text()
    box.setCurrentIndex(1)
    box.activated.emit(1)
    assert w.c.tft.stats.rank == "gm" and w.s.tft_rank == "gm" and w.saved
    assert "3.90" in w.tft_comps.verdict.text() and "平均第 4.2" in w.tft_comps.note.text()
    assert "14,725" in w.sidebar.st_tft.text.text()
    assert box.currentText() == "宗师以上"
    w.sidebar.game_mode.buttons["aram"].click()
    assert w.sidebar.rank_wrap.isHidden()
    w.c.settings.tft_rank = "chal"  # 选过的段位这次没有数据：用最低的一档，不能空白
    w.c.tft._loaded.emit(w.c.tft.catalog, {"master": w.c.tft.by_rank["master"]}, "")
    assert w.c.tft.stats.rank == "master"


def test_units_page(window):
    w = window
    open_tft(w)
    w.show_page(4)
    page = w.tft_units
    assert [g[0] for g in page.wall.groups()][:2] == ["1 费", "2 费"]
    page.search.setText("阿狸")
    page.search.returnPressed.emit()
    from hexaram.ui.widgets.tft import RatingRow

    rows = [r.items[0].name for r in page.findChildren(RatingRow) if len(r.items) == 1]
    assert rows == ["成装1", "无尽之刃", "装备3"] and page.wall_box.isHidden()
    w.grab()
    page.open_unit("DA_Leona19")  # 没有统计数据的弈子
    w.grab()
    page.show_wall()
    assert not page.wall_box.isHidden()


def test_items_page(window):
    w = window
    open_tft(w)
    w.show_page(5)
    page = w.tft_items
    assert [(r.item.name, r.strength.tier) for r in page.rows] == [("成装1", "S"), ("无尽之刃", "D")]
    assert "成装1" in page.verdict.text()
    w.grab()
    page.tabs.buttons["radiant"].click()  # 没有数据的一类不报错
    assert page.rows == [] and "太少" in page.verdict.text()


def test_augments_page(window, monkeypatch):
    from hexaram.ui.pages import tft_augments

    w = window
    open_tft(w)
    w.show_page(6)
    page = w.tft_augments
    assert len(page.shown) == 80 and all(a.tier == 1 for a in page.shown)
    page.search.setText("高级")
    assert [a.name for a in page.shown] == ["高级贷款"]  # 不管现在选的是哪一类
    page.tabs.buttons["3"].click()
    assert page.search.text() == "" and [a.name for a in page.shown] == ["升级咯！"]
    opened = []
    monkeypatch.setattr(tft_augments.QDesktopServices, "openUrl", lambda url: opened.append(url.toString()))
    page.btn_strength.click()
    assert opened == ["https://metabot.gg/en/TFT/19/augments"]
    w.grab()


def test_without_stats(window):
    w = window
    open_tft(w)
    w.c.tft._loaded.emit(w.c.tft.catalog, {}, "统计数据下载失败")
    assert w.sidebar.rank_wrap.isHidden()
    assert w.tft_comps.rows == [] and "没有下载下来" in w.tft_comps.verdict.text()
    assert w.tft_items.rows == [] and "没有下载下来" in w.tft_items.verdict.text() and w.tft_items.tabs.isHidden()
    assert w.tft_augments.shown  # 海克斯只靠国服资料，不受影响
    assert "失败" in w.sidebar.st_tft.text.text()


def test_bundled_data_shows_without_network(qapp, tmp_path, monkeypatch):
    """刚装好、连不上网：切到云顶就有数据。"""
    from hexaram.config import Settings
    from hexaram.data.tft import TftSource
    from hexaram.data.tft.stats_source import StatsSource
    from hexaram.services.controller import Controller

    bundled = tmp_path / "app-data"
    catalog = TftSource(bundled / "tft", FakeHttp(raw.serve())).sync().catalog
    StatsSource(bundled / "tft" / "stats", FakeHttp(stats_raw.serve())).sync(catalog)
    (bundled / "latest.json").write_text("{}", encoding="utf-8")
    monkeypatch.setenv("HEXARAM_BUNDLED_DATA", str(bundled))
    controller = Controller(Settings(data_dir=str(tmp_path / "data"), auto_update_data=True, ocr_backend="none"))
    http = FakeHttp({})
    controller.tft.source.session = controller.tft.stats_source.session = http
    controller.tft.start()
    assert wait_for(lambda: controller.tft.stats is not None)
    assert wait_for(lambda: any(u.endswith("meta.json") for u in http.calls))  # 后台试着更新，失败了也不影响
    qapp.processEvents()
    assert controller.tft.stats.games == 28153
    controller.shutdown()
