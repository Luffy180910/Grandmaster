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
    assert w.avatar.image_path.endswith("avatar.jpg")  # 默认用程序自带头像
    assert overlay._avatar.endswith("avatar.jpg")

    # 选人阶段：当前弱英雄，替补席有强英雄（冷门英雄留在池子里，用来算掷骰子期望）
    cs = ChampSelectState(0, 2, (), (1,), True, 1)
    c._on_client(ClientSnapshot(lcu_connected=True, phase="ChampSelect", queue_id=2400, champ_select=cs))
    assert "强英雄" in w.cs_verdict.text()
    assert len(w.cs_bars.options) == 2
    assert "E[max(当前, X)]" in w.cs_reroll.text()
    assert c.champion_id == 2
    assert "选人中" in w.st_lcu.text.text()

    # 进入游戏，识别到三张卡
    c._on_client(ClientSnapshot(lcu_connected=True, phase="InProgress", queue_id=2400))
    cards = [DetectedCard(a, "", 100, Box(100 + i * 400, 300, 150, 30), "") for i, a in enumerate((102, 101, 103))]
    c.handle_cards(cards, Rect(0, 0, 1600, 900))
    assert "金色甲" in w.aug_verdict.text()
    assert len(w.visible_cards()) == 3
    assert w.history_list.count() == 1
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
    w._set_profile("avatar_path", "monogram")
    assert w.avatar.image_path == ""
    w._set_profile("avatar_path", "")
    assert w.avatar.image_path.endswith("avatar.jpg")
    w._set_accent("#D4A35E")
    assert theme.palette.accent == "#D4A35E"
    assert theme.color("brass").name().lower() != "#d4a35e"  # 推荐色避开强调色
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


def test_controller_imports_bundled_data(qapp, tmp_path, monkeypatch):
    from hexaram.config import Settings
    from hexaram.ui.controller import Controller
    from tests.test_source import make_repo

    root, _, _ = make_repo(tmp_path, seq=9)
    monkeypatch.setenv("HEXARAM_BUNDLED_DATA", str(root))
    settings = Settings(data_dir=str(tmp_path / "cache"), auto_update_data=False, ocr_backend="none")
    settings.save = lambda *a, **k: None
    c = Controller(settings)
    c.start()
    try:
        assert c.dataset is not None and c.dataset.meta.seq == 9
        assert c.source.current().seq == 9
    finally:
        c.shutdown()
