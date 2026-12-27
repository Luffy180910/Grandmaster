"""云顶界面：切换模式、四个页面、几页之间互相跳转、没有数据时的提示。"""

import time
from dataclasses import replace

import pytest

pytest.importorskip("PySide6")

from tests.data.tft import stats_raw  # noqa: E402
from tests.helpers import FakeHttp, wait_for  # noqa: E402
from tests.ui.tft.helpers import open_tft, tags, texts  # noqa: E402


# ---------------------------------------------------------------------- 模式
def test_modes_show_their_own_pages(window):
    w = window
    names = lambda: [b.text() for b in w.sidebar.buttons.values() if not b.isHidden()]  # noqa: E731  从上到下
    assert names() == ["英雄", "海克斯", "出装", "队友对手", "赛后小结", "战绩", "替补席", "设置"]
    assert w.c.tft.catalog is None  # 没切过去就不读云顶数据
    open_tft(w)
    assert names() == ["阵容", "弈子", "装备", "海克斯", "对局", "数据", "设置"] and w.page is w.tft_comps
    assert [x["mode"] for x in w.s.saved] == ["tft"] and not w.champion_bar.isVisible()
    assert w.sidebar.st_data.isHidden() and "19.2" in w.sidebar.st_tft.text.text()
    w.sidebar.game_mode.buttons["aram"].click()
    assert names() == ["英雄", "海克斯", "出装", "队友对手", "赛后小结", "战绩", "替补席", "设置"] and w.page is w.heroes


def test_number_keys_open_pages(window, qapp):
    """侧栏里写着的 [1] 到 [0] 真的能按；在搜索框里打数字时不会跳页。"""
    from PySide6.QtCore import QPoint, Qt
    from PySide6.QtTest import QTest

    w = window
    w.show()
    w.activateWindow()
    qapp.processEvents()

    def press(key: str, on=None):
        QTest.keyClick(on or w, key)
        qapp.processEvents()
        return w.page

    def check(mode: str) -> None:
        pages = w.pages[mode]
        assert [w.sidebar.buttons[page].key for page in pages] == [str(i) for i in range(1, len(pages) + 1)]
        assert [press(str(i)) for i in range(1, len(pages) + 1)] == list(pages)
        assert press("0") is press("9") is w.settings_page  # 没有第九页，按了没有反应

    check("aram")
    open_tft(w)
    check("tft")
    assert press("1") is w.tft_comps
    search = w.tft_comps.search
    search.setFocus()
    assert press("3", search) is w.tft_comps and search.text() == "3"
    area = w.stack.currentWidget()
    QTest.mouseClick(area.widget(), Qt.LeftButton, pos=QPoint(area.width() // 2, area.widget().height() - 4))  # 点一下空白处
    assert press("2", qapp.focusWidget()) is w.tft_units


def test_follow_client_only_on_change(window):
    from grandmaster.services.models import ClientSnapshot

    w = window
    lobby = lambda q: ClientSnapshot(lcu_connected=True, phase="Lobby", queue_id=q)  # noqa: E731
    w.c.game.apply(lobby(1100))
    assert w.game_mode == "tft" and w.s.saved == []  # 跟着切过去的不改设置
    w.set_game_mode("aram")
    w.c.game.apply(lobby(1100))
    assert w.game_mode == "aram"  # 自己切回来以后，不会又被拉走
    w.c.game.apply(lobby(420))
    assert w.game_mode == "aram"
    w.s.follow_client = False
    w.c.game.apply(lobby(1100))
    assert w.game_mode == "aram"


# ---------------------------------------------------------------------- 阵容
def test_comps_grouped_by_tier_with_low_tiers_folded(window):
    w = window
    open_tft(w)
    page = w.tft_comps
    listed = lambda: [(e.info.badge, e.info.title, e.info.sub) for e in page.entries]  # noqa: E731
    assert "K/DA 阿狸" in page.verdict.text() and "4.20" in page.verdict.text()
    assert listed() == [("S", "K/DA", "阿狸")]  # C、D 档先收起来
    assert "1 套" in page.more.text() and not page.more.isHidden()
    page.more.click()
    assert listed() == [("S", "K/DA", "阿狸"), ("D", "K/DA", "萨勒芬妮")]
    assert tags(page) == [("S", "4.34 以内", "1 套"), ("D", "4.89 以后", "1 套")]  # 和这份数据的平均 4.54 比
    page.more.click()
    assert len(page.entries) == 1 and page.groups.count() == 1
    assert not any("官方" in t or "推荐" in t for t in texts(page))  # 国服推荐已经去掉
    assert any("tftstats" in t for t in texts(page)) and not any("Riot Games" in t for t in texts(page))


def test_comps_search_and_styles(window):
    w = window
    open_tft(w)
    page = w.tft_comps
    page.search.setText("萨勒芬妮")  # 搜索时不管档位，全部列出来
    assert [e.info.badge for e in page.entries] == ["S", "D"] and page.more.isHidden()
    assert "带「萨勒芬妮」" in page.verdict.sub.text()
    page.search.setText("kda")  # 不用打出 K/DA 的斜杠
    assert len(page.entries) == 2
    page.search.setText("不存在")
    assert page.entries == [] and "没有找到" in page.verdict.text() and page.verdict.sub.text()
    page.search.setText("")
    page.styles.buttons["reroll"].click()
    assert page.entries == [] and "这一类暂时没有阵容" in page.verdict.text()
    page.styles.buttons["level"].click()
    assert len(page.entries) == 1 and "运营" in page.verdict.sub.text()


def test_comp_detail(window):
    from grandmaster.data.tft.stats import CompUnit
    from grandmaster.ui.pages.tft.detail import CompDetail
    from grandmaster.ui.widgets.tft.comps import FlexRow, HolderRow

    w = window
    open_tft(w)
    page = w.tft_comps
    entry = page.entries[0]
    assert entry.detail is None  # 点开才造
    entry.row.clicked.emit()
    assert entry.row.opened
    assert [c.unit.name for c in entry.detail.members.cells] == ["萨勒芬妮", "阿狸"]  # 便宜的在前面
    assert [(r.cell.unit.name, [i.name for i in r.items]) for r in entry.detail.findChildren(HolderRow)] == [("阿狸", ["无尽之刃"])]
    assert any("成员很固定" in t for t in texts(entry.detail)) and any("8.5 级" in t for t in texts(entry.detail))
    w.grab()
    page._fill()  # 后台更新数据时，正在看的那套还开着
    assert page.entries[0].row.opened
    page.entries[0].row.clicked.emit()
    assert not page.entries[0].row.opened and page.entries[0].detail.isHidden()

    rating = w.c.tft.ratings[0]
    units = (*rating.comp.units, CompUnit("DA_Leona19", 0.4, 2.0, 3.9))
    detail = CompDetail(page.ctx, w.c.tft.catalog, replace(rating, comp=replace(rating.comp, units=units, items={})))
    assert [(r.cell.unit.name, r.share, r.avg) for r in detail.findChildren(FlexRow)] == [("蕾欧娜", "40% 的对局上了", "3.90")]
    assert any("没有固定的带法" in t for t in texts(detail))
    detail.grab()


def test_column_names_line_up_with_rows(window):
    """列名和下面的数字要对齐，窗口窄时一起省掉同一列。"""
    from grandmaster.ui.widgets.tft.table import GroupLabel

    w = window
    open_tft(w)
    page = w.tft_comps
    w.show()
    for width, count in ((1180, 4), (1080, 3)):
        w.resize(width, 700)
        row = page.entries[0].row
        assert wait_for(lambda row=row: page.names.width() - GroupLabel.W == row.width())
        assert row.columns.place(row.width()) == page.names.columns.place(row.width())
        assert len(row.columns.place(row.width())) == count
        w.grab()


# ---------------------------------------------------------------------- 弈子
def test_units_page(window):
    from grandmaster.ui.widgets.gear import GearRow, GearSetRow

    w = window
    open_tft(w)
    page = w.tft_units
    w.show_page(page)
    groups = dict(page.wall.groups())
    assert list(groups)[:2] == ["1 费", "2 费"]
    assert groups["4 费"][0].name == "阿狸" and "名次好的在前面" in page.verdict.text()  # 有数据的排在没有的前面
    page.search.setText("kda")
    assert page.wall.matches(groups["4 费"][0])
    page.search.setText("阿狸")
    page.search.returnPressed.emit()
    assert [r.gear.name for r in page.findChildren(GearRow)] == ["成装1", "无尽之刃", "装备3"] and page.wall_box.isHidden()
    assert [len(r.gears) for r in page.findChildren(GearSetRow)] == [3]
    w.grab()
    page._scroll_goal = None
    page.refresh()  # 后台更新数据：还在看这个弈子，页面不跳回顶上
    assert page.current == "DA_Ahri19" and page._scroll_goal is None
    page.open_unit("DA_Leona19")  # 没有统计数据的弈子
    assert not page.findChildren(GearRow)
    w.grab()
    w.sidebar.buttons[page].click()  # 再点一次「弈子」回到全部
    assert not page.wall_box.isHidden() and page.current is None


# ---------------------------------------------------------------------- 装备
def test_items_page(window):
    w = window
    open_tft(w)
    page = w.tft_items
    w.show_page(page)
    listed = lambda: [(r.item.name, r.strength.tier) for r in page.rows]  # noqa: E731
    assert listed() == [("成装1", "S"), ("无尽之刃", "D")] and "成装1" in page.verdict.text()
    assert tags(page) == [("S", "+0.15 以上", "1 件"), ("D", "不到 -0.10", "1 件")]
    w.grab()
    page.search.setText("暴风大剑")  # 用它合成的也算
    assert listed() == [("成装1", "S"), ("无尽之刃", "D")] and tags(page) == [("成装", "2 件")]
    assert not any(b.isChecked() for b in page.tabs.buttons.values())  # 四类一起找，哪一类都不选中
    w.grab()
    page.search.setText("无尽")
    assert listed() == [("无尽之刃", "D")]
    page.search.setText("不存在")
    assert page.rows == [] and "没有找到" in page.verdict.text() and page.names.named is False
    page.tabs.buttons["radiant"].click()  # 点一类就清掉搜索；没有数据的一类不报错
    assert page.search.text() == "" and page.rows == [] and "太少" in page.verdict.text()
    page.tabs.buttons["crafted"].click()
    assert len(page.rows) == 2 and page.tabs.buttons["crafted"].isChecked()


# ---------------------------------------------------------------------- 海克斯
def test_augments_page(window, monkeypatch):
    from grandmaster.ui.pages.tft import augments

    w = window
    open_tft(w)
    page = w.tft_augments
    w.show_page(page)
    names = lambda: [a.name for c in page.cells for a in c.augments]  # noqa: E731
    assert names() == ["升级咯！"] and tags(page) == [("金币和经验", "1 个")]  # 和大乱斗一样，先看棱彩
    page.tabs.buttons["1"].click()
    assert len(names()) == 80 and {a.tier for c in page.cells for a in c.augments} == {1}
    assert len(page.cells) == 74 and "符文0 等 7 个" in texts(page)  # 效果一模一样的写在一格里
    page.search.setText("高级")
    assert names() == ["高级贷款"] and tags(page) == [("黄金", "1 个")]  # 不管现在选的是哪一类
    page.search.setText("金币")
    assert len(names()) == augments.MAX_FOUND and "84" in page.verdict.text()
    page.search.setText("不存在")
    assert page.cells == [] and "没有找到" in page.verdict.text()
    page.tabs.buttons["3"].click()
    assert page.search.text() == "" and names() == ["升级咯！"]
    opened = []
    monkeypatch.setattr(augments.QDesktopServices, "openUrl", lambda url: opened.append(url.toString()))
    page.btn_strength.click()
    assert opened == ["https://metabot.gg/en/TFT/19/augments"]
    w.grab()


# ---------------------------------------------------------------------- 几页之间跳转
def test_jump_between_pages(window):
    from grandmaster.ui.widgets.tft.comps import CompRow

    w = window
    open_tft(w)
    comps, units, items = w.tft_comps, w.tft_units, w.tft_items
    comps.entries[0].toggle()
    comps.entries[0].detail.members.unitClicked.emit("DA_Ahri19")
    assert w.page is units and units.current == "DA_Ahri19"
    assert [r.info.key for r in units.findChildren(CompRow)] == ["1"]
    units._go_back()
    assert w.page is comps and units.current is None  # 从哪来回哪去

    w.show_page(items)
    items.rows[0].unitClicked.emit("DA_Ahri19")
    assert w.page is units and "回到装备" in units.detail.itemAt(0).widget().text()
    units._go_back()
    assert w.page is items

    w.show_page(units)
    units.open_unit("DA_SeraphineIndie19")
    units._go_back()
    assert w.page is units  # 自己在墙上点开的，留在这一页
    comps.search.setText("别的")
    units.compPicked.emit("2")  # 收起来的 D 档，跳过去时要展开
    assert w.page is comps and comps.search.text() == ""
    assert [e.info.key for e in comps.entries if e.row.opened] == ["2"]
    units.compsSearched.emit("阿狸")
    assert comps.search.text() == "阿狸" and [e.info.key for e in comps.entries] == ["1"]


def test_item_holders_can_be_clicked(window):
    from PySide6.QtCore import QEvent, QPointF, Qt
    from PySide6.QtGui import QMouseEvent

    w = window
    open_tft(w)
    row = w.tft_items.rows[0]
    row.resize(800, row.H)
    picked = []
    row.unitClicked.connect(picked.append)
    for at in (row.center(0), QPointF(row.center(0).x() + 200, 10)):  # 头像上、空白处
        row.mousePressEvent(QMouseEvent(QEvent.MouseButtonPress, at, at, Qt.LeftButton, Qt.LeftButton, Qt.NoModifier))
    assert picked == ["DA_Ahri19"]


# ---------------------------------------------------------------------- 没有数据
def test_without_stats(window):
    w = window
    open_tft(w)
    w.c.tft._use(w.c.tft.catalog, {}, "统计数据下载失败")
    assert w.sidebar.rank_wrap.isHidden()
    for page in (w.tft_comps, w.tft_items):
        assert "外服统计没有下载下来" in page.verdict.text() and not page.retry.isHidden()
        assert page.groups.count() == 0 and page.names.isHidden() and page.note.isHidden()
    assert w.tft_augments.cells and w.tft_units.wall.champions  # 只靠国服资料的不受影响
    assert "失败" in w.sidebar.st_tft.text.text() and "失败" in w.settings_page.tft_text.text()
    w.grab()


def test_nothing_downloaded_offers_retry(window, monkeypatch):
    w = window
    pages = (w.tft_comps, w.tft_units, w.tft_items, w.tft_augments)
    tries = []
    monkeypatch.setattr(w.c.tft, "_sync", lambda *args: tries.append(1))
    for _ in range(2):  # 第二次也没下载下来，还要再说一遍
        w.c.tft._use(None, {}, "云顶资料下载失败，检查一下网络")
        for page in pages:
            assert "云顶资料没有下载下来" in page.verdict.text() and "重新下载" in page.verdict.sub.text()
            assert not page.retry.isHidden()
        w.tft_comps.retry.click()
        assert all("正在下载" in page.verdict.text() and page.retry.isHidden() for page in pages)
    assert wait_for(lambda: len(tries) == 2)


def test_replaced_rows_stop_listening_for_icons(window, capfd):
    """每次搜索都会换掉整个列表：旧的行要放掉，图标下载好时不能再去重画它们。"""
    import gc
    import weakref

    from PySide6.QtCore import QCoreApplication, QEvent

    w = window
    open_tft(w)
    page = w.tft_comps
    page.entries[0].toggle()
    old = [weakref.ref(x) for x in (page.entries[0].row, page.entries[0].detail.members, w.tft_items.rows[0], w.tft_augments.cells[0])]
    page.search.setText("没有这套")
    w.tft_items.search.setText("没有这件")
    w.tft_augments.search.setText("没有这个")
    QCoreApplication.sendPostedEvents(None, QEvent.DeferredDelete)
    gc.collect()
    assert [r() for r in old] == [None] * 4
    w.icons.loaded.emit("https://img.example/x.png")
    assert "already deleted" not in capfd.readouterr().err


def test_pick_rank(window):
    """侧栏选段位，三页一起变；档位和同段位的平均比，不会整体变成 S。"""
    w = window
    side, tft = w.sidebar, w.c.tft
    assert side.rank_wrap.isHidden()
    open_tft(w)
    assert not side.rank_wrap.isHidden() and [side.rank_box.itemText(i) for i in range(side.rank_box.count())] == ["大师以上", "宗师以上", "王者"]
    ranked = lambda text: all(text in page.verdict.sub.text() for page in (w.tft_comps, w.tft_items))  # noqa: E731
    assert ranked("大师以上，19.2 版本")
    before = tags(w.tft_comps)

    side.rank_box.setCurrentIndex(1)
    side.rank_box.activated.emit(1)
    assert tft.stats.rank == "gm" == w.s.tft_rank == w.s.saved[-1]["tft_rank"]
    assert ranked("宗师以上，19.2 版本") and "14,725" in side.st_tft.text.text()
    after = tags(w.tft_comps)
    assert [t[0] for t in after] == [t[0] for t in before] and after != before  # 档位一样，名次范围跟着段位变
    assert f"宗师以上的玩家平均第 {tft.average:.2f} 名" in w.tft_comps.note.text() and "另有 1 套不到 200 局" in w.tft_comps.note.text()
    assert side.rank_box.currentText() == "宗师以上"

    side.game_mode.buttons["aram"].click()
    assert side.rank_wrap.isHidden()
    w.c.settings.tft_rank = "chal"  # 选过的段位这次没有数据：用最低的一档，不能空白
    tft._use(tft.catalog, {"master": tft.by_rank["master"]}, "")
    assert tft.stats.rank == "master" and tft.ratings


def test_bundled_data_shows_without_network(tmp_path, settings, monkeypatch, request):
    """刚装好、连不上网：切到云顶就有数据和图标，一次网络请求都没有。"""
    from PySide6.QtGui import QImage

    from grandmaster.data.icon_urls import icon_file_name

    package = tmp_path / "package"
    catalog = stats_raw.write_tft(package / "tft")
    (package / "latest.json").write_text("{}", encoding="utf-8")
    (package / "icons").mkdir()
    picture = QImage(8, 8, QImage.Format_RGB32)
    picture.fill(0x336699)
    for unit in catalog.units.values():
        assert picture.save(str(package / "icons" / icon_file_name(unit.icon)), "PNG")
    monkeypatch.setenv("GRANDMASTER_BUNDLED_DATA", str(package))
    asked = []
    monkeypatch.setattr("grandmaster.ui.icons.IconCache._request", lambda self, url: asked.append(url))
    settings.data_dir = str(tmp_path / "nothing-downloaded")
    settings.auto_update_data = settings.auto_update_app = True  # 和装好的程序一样
    w = request.getfixturevalue("window")  # 上面都摆好了再打开程序
    tft, http = w.c.tft, FakeHttp({})
    w.c.checks.packaged_at = time.time() - 3600
    tft.source.session = tft.stats_source.session = http
    w.show()
    open_tft(w)
    for page in (w.tft_comps, w.tft_units, w.tft_items):  # 把用到的图标都画一遍
        w.show_page(page)
        w.grab()
    assert "19.2" in w.sidebar.st_tft.text.text() and tft.stats.games == 28153
    wait_for(lambda: False, timeout=0.3)
    items = {i.icon for i in catalog.items.values()}
    assert http.calls == [] and asked and set(asked) <= items  # 弈子头像都用自带的，只有没带的装备图标才去下载
