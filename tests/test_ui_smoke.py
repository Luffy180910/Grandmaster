"""界面冒烟测试（无窗口模式）。没有安装 PySide6 时跳过。"""

import pytest

pytest.importorskip("PySide6")


@pytest.fixture(scope="module")
def qapp():
    from PySide6.QtWidgets import QApplication

    return QApplication.instance() or QApplication([])


def test_main_window_flow(qapp, mini_dir, tmp_path):
    from hexaram.config import Settings
    from hexaram.lcu.champ_select import ChampSelectState
    from hexaram.ui.controller import ClientSnapshot, Controller
    from hexaram.ui.main_window import MainWindow
    from hexaram.ui.overlay import AugmentOverlay
    from hexaram.vision.capture import Rect
    from hexaram.vision.matcher import Box, DetectedCard

    settings = Settings(data_dir=str(tmp_path / "data"), auto_update_data=False, ocr_backend="none")
    settings.save = lambda *a, **k: None  # 不写用户目录
    c = Controller(settings)
    overlay = AugmentOverlay()
    w = MainWindow(c, overlay)
    c._load_dataset(mini_dir)
    assert w.champ_combo.count() == 3

    # 选人阶段：当前弱英雄，替补席有强英雄
    cs = ChampSelectState(0, 2, (3,), (1,), True, 1)
    c._on_client(ClientSnapshot(lcu_connected=True, phase="ChampSelect", queue_id=2400, champ_select=cs))
    assert "强英雄" in w.cs_summary.text()
    assert w.cs_table.rowCount() == 3
    assert c.champion_id == 2

    # 进入游戏，识别到三张卡
    c._on_client(ClientSnapshot(lcu_connected=True, phase="InProgress", queue_id=2400))
    cards = [DetectedCard(a, "", 100, Box(100 + i * 400, 300, 150, 30), "") for i, a in enumerate((102, 101, 103))]
    c.handle_cards(cards, Rect(0, 0, 1600, 900))
    assert "金色甲" in w.aug_summary.text()
    assert w.cards_table.rowCount() == 3
    assert w.history_list.count() == 1
    assert overlay.isVisible()

    # 标记已拿、出装联动
    w.cards_table.selectRow(1)
    w._mark_selected()
    assert c.owned_augments == [101]
    assert w.owned_list.count() == 1

    # 手动模拟
    w.sim_input.setText("金色乙，金色丙")
    w._simulate()
    assert w.cards_table.rowCount() == 2

    # 游戏结束清除悬浮窗
    c._on_client(ClientSnapshot(lcu_connected=True, phase="EndOfGame"))
    assert not overlay.isVisible()
    c.shutdown()


def test_hotkey_parse():
    from hexaram.ui.hotkey import parse_hotkey

    assert parse_hotkey("ctrl+alt+h") == (0x0002 | 0x0001, ord("H"))
    assert parse_hotkey("Shift+F9") == (0x0004, 0x78)
    with pytest.raises(ValueError):
        parse_hotkey("ctrl+alt")
