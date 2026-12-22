"""界面冒烟测试（无窗口模式）。没有安装 PySide6 时跳过。"""

import pytest

pytest.importorskip("PySide6")


@pytest.fixture(scope="module")
def qapp():
    from PySide6.QtWidgets import QApplication

    return QApplication.instance() or QApplication([])


def test_main_window_flow(qapp, mini_dir, tmp_path, monkeypatch):
    from hexaram.config import Settings
    from hexaram.lcu.champ_select import ChampSelectState
    from hexaram.ui import main_window as mw
    from hexaram.ui.controller import ClientSnapshot, Controller
    from hexaram.ui.main_window import MainWindow
    from hexaram.ui.overlay import AugmentOverlay
    from hexaram.ui.theme import Theme
    from hexaram.vision.capture import Rect
    from hexaram.vision.matcher import Box, DetectedCard

    monkeypatch.setattr(mw, "app_data_dir", lambda: tmp_path / "app")
    settings = Settings(data_dir=str(tmp_path / "data"), auto_update_data=False, ocr_backend="none")
    settings.save = lambda *a, **k: None  # 不写用户目录
    theme = Theme.create(settings.accent)
    c = Controller(settings)
    overlay = AugmentOverlay(theme=theme)
    w = MainWindow(c, overlay, theme)
    c._load_dataset(mini_dir)
    assert w.champ_combo.count() == 3
    assert w.windowTitle() == "Luffy 的海斗助手"
    assert w.nick_label.text() == "Luffy"
    assert w.motto_label.text() == "lpl救世主-✌️神"
    assert w.avatar.image_path == ""  # 默认字母徽记（不再自带头像图片）
    assert overlay._avatar == ""

    # 选人阶段：当前弱英雄，替补席有强英雄（冷门英雄留在池子里，用来算掷骰子期望）
    cs = ChampSelectState(0, 2, (), (1,), True, 1)
    c._on_client(ClientSnapshot(lcu_connected=True, phase="ChampSelect", queue_id=2400, champ_select=cs))
    assert "强英雄" in w.cs_verdict.text()
    assert len(w.cs_bars.options) == 2
    assert "掷一次骰子" in w.cs_reroll.text() and "E[" not in w.cs_reroll.text()
    assert not w.cs_box.isHidden()
    assert c.champion_id == 2
    assert "选人中" in w.st_lcu.text.text()

    # 进入游戏，识别到三张卡
    c._on_client(ClientSnapshot(lcu_connected=True, phase="InProgress", queue_id=2400))
    cards = [DetectedCard(a, "", 100, Box(100 + i * 400, 300, 150, 30), "") for i, a in enumerate((102, 101, 103))]
    c.handle_cards(cards, Rect(0, 0, 1600, 900))
    assert "金色甲" in w.aug_verdict.text()
    assert len(w.visible_cards()) == 3
    assert w.history_box.count() == 1
    assert overlay.isVisible()
    w.grab()  # 触发一次绘制，确保自绘控件不报错
    overlay.grab()

    # 在卡片上标记已拿、出装联动
    w.card_views[1].btn_owned.click()
    assert c.owned_augments == [101]
    assert w.owned_box.count() == 2  # 提示文字 + 一个已拿标签

    # 手动模拟
    w.sim_input.setText("金色乙，金色丙")
    w._simulate()
    assert len(w.visible_cards()) == 2

    # 出装页
    c.set_champion(1)
    assert w.route_count == 2

    # QQ 粉丝群
    assert w.fan_group_label.text() == "1012710508"
    w.btn_copy_group.click()
    assert qapp.clipboard().text() == "1012710508"
    assert w.btn_copy_group.text() == "已复制"

    # 个人设置：昵称、主题色
    w.ed_nick.setText("测试玩家")
    w._set_profile("nickname", w.ed_nick.text())
    assert w.windowTitle() == "测试玩家 的海斗助手"
    from PySide6.QtGui import QImage
    pic = tmp_path / "me.jpg"
    img = QImage(32, 32, QImage.Format_RGB32)
    img.fill(0xFF8800)
    img.save(str(pic))
    w._set_profile("avatar_path", str(pic))
    assert w.avatar.image_path == str(pic) and overlay._avatar == str(pic)
    w._set_profile("avatar_path", "monogram")
    assert w.avatar.image_path == ""
    w._set_accent("#D4A35E")
    assert theme.accent_setting == "#D4A35E" and theme.palette.accent == theme.accent_for("#D4A35E")
    for t in (theme, overlay.theme):  # 推荐色避开强调色：色相要差得明显
        assert abs(t.color("brass").hue() - t.color("accent").hue()) > 60
    for i in range(4):
        w.show_page(i)
        w.grab()

    # 游戏结束清除悬浮窗
    c._on_client(ClientSnapshot(lcu_connected=True, phase="EndOfGame"))
    assert not overlay.isVisible()
    c.shutdown()


def test_avatar_from_image(qapp, tmp_path):
    from PySide6.QtGui import QColor, QImage

    from hexaram.ui.theme import Theme, avatar_pixmap

    img = QImage(64, 40, QImage.Format_RGB32)
    img.fill(QColor("#ff0000"))
    path = tmp_path / "a.png"
    img.save(str(path))
    theme = Theme.create()
    pm = avatar_pixmap(theme, 76, "L", str(path))
    center = pm.toImage().pixelColor(38, 38)
    assert center.red() > 200 and center.green() < 60
    corner = pm.toImage().pixelColor(1, 1)
    assert corner.alpha() == 0  # 六边形之外透明
    assert not avatar_pixmap(theme, 76, "L", "").isNull()


def test_hotkey_parse():
    from hexaram.ui.hotkey import parse_hotkey

    assert parse_hotkey("ctrl+alt+h") == (0x0002 | 0x0001, ord("H"))
    assert parse_hotkey("Shift+F9") == (0x0004, 0x78)
    with pytest.raises(ValueError):
        parse_hotkey("ctrl+alt")


def test_controller_uses_bundled_data_then_checks_online(qapp, tmp_path, monkeypatch):
    from hexaram.config import Settings
    from hexaram.ui.controller import Controller
    from tests.test_source import make_repo

    root, _, _ = make_repo(tmp_path, seq=9)
    monkeypatch.setenv("HEXARAM_BUNDLED_DATA", str(root))
    settings = Settings(data_dir=str(tmp_path / "cache"), ocr_backend="none")
    assert settings.auto_update_data is True  # 默认后台联网更新
    settings.save = lambda *a, **k: None
    c = Controller(settings)
    calls = []
    monkeypatch.setattr(c, "update_data", lambda: calls.append(1))
    statuses = []
    c.statusChanged.connect(lambda k, m: statuses.append((k, m)))
    c.start()
    try:
        assert c.dataset is not None and c.dataset.meta.seq == 9
        assert str(c.dataset.directory).startswith(str(root))  # 直接读取，不复制
        assert c.source.current() is None
        assert calls == [1]  # 先用自带数据，再在后台检查更新
        assert any("安装包自带" in m for k, m in statuses if k == "data")
        c.set_band("high")
        assert c.dataset.band == "high" and c.dataset.meta.seq == 9
    finally:
        c.shutdown()


def test_controller_prefers_newer_manual_update(qapp, tmp_path, monkeypatch):
    from hexaram.config import Settings
    from hexaram.data import DataSource
    from hexaram.ui.controller import Controller
    from tests.test_source import make_repo

    bundled, _, _ = make_repo(tmp_path / "b", seq=9)
    newer, _, _ = make_repo(tmp_path / "n", seq=11)
    DataSource(tmp_path / "cache").import_local(newer)  # 模拟手动联网更新过
    monkeypatch.setenv("HEXARAM_BUNDLED_DATA", str(bundled))
    settings = Settings(data_dir=str(tmp_path / "cache"), ocr_backend="none",
                        auto_update_data=False, auto_update_app=False)
    settings.save = lambda *a, **k: None
    c = Controller(settings)
    c.start()
    try:
        assert c.dataset.meta.seq == 11
    finally:
        c.shutdown()


def test_icon_cache_reads_bundled_icons(qapp, tmp_path):
    import hashlib

    from PySide6.QtGui import QColor, QImage

    from hexaram.ui.icons import IconCache

    url = "https://example.invalid/item/3157.png"
    bundled = tmp_path / "icons"
    bundled.mkdir()
    img = QImage(8, 8, QImage.Format_RGB32)
    img.fill(QColor("#00ff00"))
    img.save(str(bundled / (hashlib.sha1(url.encode()).hexdigest() + ".png")))
    cache = IconCache(tmp_path / "cache", bundled_dir=bundled)
    pm = cache.get(url)
    assert pm is not None and not pm.isNull()
    assert cache._nam is None  # 没有发网络请求


def test_selftest_passes_offscreen(qapp, tmp_path, monkeypatch):
    import json

    from hexaram import app as app_mod
    from tests.test_source import make_repo

    root, _, _ = make_repo(tmp_path, seq=5)
    monkeypatch.setenv("HEXARAM_BUNDLED_DATA", str(root))
    log = tmp_path / "selftest.json"
    code = app_mod.selftest(str(log))
    checks = json.loads(log.read_text(encoding="utf-8"))
    assert "error" not in checks, checks.get("error")
    assert checks["font_kai"] and checks["jpeg_plugin"] and checks["svg"]
    assert all(checks[f"page{i}"] for i in range(4))
    assert checks["dataset"] is False and code == 1  # 夹具英雄不足 100 个，按设计判为失败


def test_controller_online_check_does_not_redownload_bundled_data(qapp, tmp_path, monkeypatch):
    """自带数据已是最新：联网只读清单，状态显示「已是最新」，缓存目录保持为空。"""
    import time

    from hexaram.config import Settings
    from hexaram.data import DataSource
    from hexaram.ui.controller import Controller
    from tests.test_source import M1, FakeHttp, make_repo, serve

    root, manifest, files = make_repo(tmp_path, seq=9)
    monkeypatch.setenv("HEXARAM_BUNDLED_DATA", str(root))
    settings = Settings(data_dir=str(tmp_path / "cache"), ocr_backend="none", auto_update_app=False)
    settings.save = lambda *a, **k: None
    c = Controller(settings)
    http = FakeHttp(serve(manifest, files, M1, "data-v9"))
    c.source = DataSource(tmp_path / "cache", mirrors=[M1], session=http)
    statuses = []
    c.statusChanged.connect(lambda k, m: statuses.append((k, m)))
    monkeypatch.setattr(c, "_poll_clients", lambda: None)
    c.start()
    try:
        deadline = time.time() + 5
        while time.time() < deadline and not any("已是最新" in m for k, m in statuses if k == "data"):
            qapp.processEvents()
            time.sleep(0.02)
        assert any("已是最新" in m for k, m in statuses if k == "data")
        assert http.calls == [M1.format(ref="main", path="latest.json")]
        assert c.source.current() is None
        assert str(c.dataset.directory).startswith(str(root))
    finally:
        c.shutdown()


def test_network_jobs_do_not_block_client_polling(qapp, tmp_path, monkeypatch):
    """联网卡住（国内连 GitHub 常见）时，读客户端仍然马上执行。"""
    import threading
    import time

    from hexaram.config import Settings
    from hexaram.ui.controller import Controller

    settings = Settings(data_dir=str(tmp_path / "cache"), ocr_backend="none",
                        auto_update_data=False, auto_update_app=False)
    settings.save = lambda *a, **k: None
    c = Controller(settings)
    release = threading.Event()
    for _ in range(4):
        c._net.submit(release.wait, 10)  # 把联网线程全部占满
    polled = threading.Event()
    monkeypatch.setattr(c, "_poll_job", lambda: (polled.set(), c._clientResult.emit(c.snapshot)))
    try:
        t0 = time.monotonic()
        c._poll_clients()
        assert polled.wait(2)
        assert time.monotonic() - t0 < 1
    finally:
        release.set()
        c.shutdown()


def test_band_gap_shown_on_cards_table_and_overlay(qapp, mini_dir, tmp_path, monkeypatch):
    """分段对比后台算好后，卡片、排行表和游戏内提示都显示「娱乐局用得更好」。"""
    import time

    from hexaram.config import Settings
    from hexaram.ui import main_window as mw
    from hexaram.ui.controller import ClientSnapshot, Controller
    from hexaram.ui.main_window import MainWindow
    from hexaram.ui.overlay import AugmentOverlay
    from hexaram.ui.theme import Theme
    from hexaram.vision.capture import Rect
    from hexaram.vision.matcher import Box, DetectedCard

    monkeypatch.setattr(mw, "app_data_dir", lambda: tmp_path / "app")
    settings = Settings(data_dir=str(tmp_path / "data"), auto_update_data=False, auto_update_app=False,
                        ocr_backend="none")
    settings.save = lambda *a, **k: None
    theme = Theme.create(settings.accent)
    c = Controller(settings)
    overlay = AugmentOverlay(theme=theme)
    w = MainWindow(c, overlay, theme)
    try:
        c._load_dataset(mini_dir)
        deadline = time.time() + 5
        while c.band_gaps is None and time.time() < deadline:
            qapp.processEvents()
            time.sleep(0.01)
        assert c.band_gaps is not None

        c._on_client(ClientSnapshot(lcu_connected=True, phase="InProgress", queue_id=2400))
        c.set_champion(2)
        cards = [DetectedCard(a, "", 100, Box(100 + i * 400, 300, 150, 30), "") for i, a in enumerate((102, 101, 103))]
        c.handle_cards(cards, Rect(0, 0, 1600, 900))
        views = {v.augment_id: v for v in w.visible_cards()}
        assert not views[102].band.isHidden() and "娱乐局用得更好" in views[102].band.text()
        assert views[101].band.isHidden() and views[103].band.isHidden()
        assert [b.band for b in overlay._badges] == ["娱乐局 +10.0", "", ""]
        overlay.grab()

        w._select_champion(2)
        rows = {}
        for key in ("silver", "gold", "prismatic"):
            w.rarity_seg.current = key
            w._refresh_ranking()
            rows.update({score.augment.id: gap.short if gap else "" for score, gap in w.rank_list.rows})
        assert rows[102] == "娱乐局 +10.0" and rows[101] == "" and rows[103] == ""
        w.rarity_seg.current = "gold"
        w._refresh_ranking()
        for width in (430, 560, 900):  # 窄的时候省掉「局数」一列，各种宽度都要能画出来
            w.rank_list.resize(width, w.rank_list.height())
            assert ("games" in w.rank_list._columns()) == (width > 600)
            assert not w.rank_list.grab().isNull()
    finally:
        c.shutdown()


def test_hero_wall_opens_champion_and_theme_switch(qapp, mini_dir, tmp_path, monkeypatch):
    """首页蜂窝墙：按胜率排序、搜索、点一下切到该英雄的海克斯；深浅切换马上生效，游戏内提示保持深色。"""
    from hexaram.config import Settings
    from hexaram.ui import main_window as mw
    from hexaram.ui.controller import ClientSnapshot, Controller
    from hexaram.ui.main_window import MainWindow
    from hexaram.ui.overlay import AugmentOverlay
    from hexaram.ui.theme import Theme

    monkeypatch.setattr(mw, "app_data_dir", lambda: tmp_path / "app")
    settings = Settings(data_dir=str(tmp_path / "data"), auto_update_data=False, auto_update_app=False,
                        ocr_backend="none", appearance="dark")
    saved = []
    settings.save = lambda *a, **k: saved.append(settings.appearance)
    theme = Theme.create(settings.accent, settings.appearance)
    c = Controller(settings)
    overlay = AugmentOverlay(theme=theme)
    w = MainWindow(c, overlay, theme)
    try:
        c._load_dataset(mini_dir)
        w.resize(1000, 700)
        w.show()
        qapp.processEvents()
        rates = [x.win_rate for x in w.wall.champions]
        assert len(rates) == 3 and rates == sorted(rates, reverse=True)
        assert len(w.wall._cells) == 3 and w.cs_box.isHidden()
        assert w.header_bar.isHidden()  # 首页不显示英雄页头

        w.wall_search.setText("强")
        assert w.wall.first_match().name == "强英雄"
        w._open_first_match()
        assert c.champion_id == w.wall.first_match().id == w.wall.selected
        assert w.stack.currentIndex() == 1 and not w.header_bar.isHidden()
        assert w.champ_header.name.text() == "强英雄"

        # 选人结束后恢复首页标题
        w._on_champ_select(None)
        assert "3 个英雄" in w.cs_verdict.text()

        def fonts():
            labels = (w.nick_label, w.cs_verdict.main, w.aug_verdict.main, w.champ_header.name, w.card_views[0].delta)
            return [(x.font().family(), x.font().pixelSize()) for x in labels]

        dark = theme.color("ink").lightness()
        before = fonts()
        assert before[2] == (theme.fonts.kai, 20)
        w.btn_mode.click()
        qapp.processEvents()
        assert fonts() == before  # 换主题会重新应用样式表，字体不能被还原
        assert settings.appearance == "light" and saved[-1] == "light"
        assert theme.color("ink").lightness() > 200 > dark
        assert w.mode_seg.current == "light" and w.mode_seg.buttons["light"].isChecked()
        assert overlay.theme.mode == "dark" and overlay.theme.color("deck").lightness() < 60
        for i in range(4):
            w.show_page(i)
            w.grab()
        w._set_appearance("dark")
        assert theme.color("ink").lightness() == dark
        c._on_client(ClientSnapshot())
    finally:
        c.shutdown()
        w.close()


def test_delta_axis_uses_full_width_when_all_positive(qapp):
    from PySide6.QtCore import QRectF

    from hexaram.ui.widgets import BAR_NUM_W, delta_axis

    r = QRectF(10, 0, 300, 40)
    zero, per = delta_axis(r, [6.0, 2.0])
    assert zero == 11 and zero + 6.0 * per + 7 + BAR_NUM_W <= r.right() + 1
    zero, per = delta_axis(r, [6.0, -3.0])
    assert zero - 3.0 * per - 7 - BAR_NUM_W >= r.left() - 1 and zero + 6.0 * per + 7 + BAR_NUM_W <= r.right() + 1


def test_text_contrast_in_both_themes():
    """两套配色里，正文和次要文字在页面、侧栏、卡片上的对比度都要够（WCAG AA：4.5）。"""
    from hexaram.ui.theme import ACCENTS, Theme

    def lum(c):
        v = [x / 12.92 if x <= 0.03928 else ((x + 0.055) / 1.055) ** 2.4 for x in (c.redF(), c.greenF(), c.blueF())]
        return 0.2126 * v[0] + 0.7152 * v[1] + 0.0722 * v[2]

    def ratio(a, b):
        hi, lo = sorted((lum(a), lum(b)), reverse=True)
        return (hi + 0.05) / (lo + 0.05)

    low = []
    for mode in ("dark", "light"):
        for name, accent in ACCENTS.items():
            t = Theme.create(accent, mode)
            for bg in ("ink", "deck", "panel"):
                for fg in ("chalk", "fog", "dim", "brass", "up", "down", "accent"):
                    r = ratio(t.color(fg), t.color(bg))
                    if r < 4.5:
                        low.append((mode, name, fg, bg, round(r, 2)))
    assert not low


def test_app_icon_does_not_follow_ui_palette(qapp):
    """程序图标固定：它一变，增量更新包就生成不了（见 theme.ICON_PALETTE）。"""
    from hexaram.ui.theme import Theme, app_icon

    dark, light = (app_icon(Theme.create(mode=m)).pixmap(256, 256).toImage() for m in ("dark", "light"))
    assert dark == light
    assert dark.pixelColor(40, 128).name() == "#131c27"  # 底色
    ring = dark.pixelColor(128, 8)  # 顶端的描边
    assert abs(ring.red() - 0xD4) < 12 and abs(ring.green() - 0xA3) < 12
