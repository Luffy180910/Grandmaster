"""三选一识别的节奏：按是否阵亡决定连续识别，卡片显示时只复查卡名那一条。"""

import pytest

pytest.importorskip("PySide6")

from hexaram.geometry import Box, Rect  # noqa: E402

NAMES = {101: "装甲冲击", 102: "高压锅", 103: "尖端发明家"}


# ------------------------------------------------------------------ 控制器的识别节奏
@pytest.fixture()
def controller(tmp_path):
    pytest.importorskip("PySide6")
    from PySide6.QtWidgets import QApplication

    QApplication.instance() or QApplication([])
    from hexaram.config import Settings
    from hexaram.services.controller import Controller

    s = Settings(data_dir=str(tmp_path / "d"), auto_update_data=False, auto_update_app=False,
                 ocr_backend="none", scan_debug=False)
    s.save = lambda *a, **k: None
    c = Controller(s)
    class Dummy:
        matcher = None

    c.scan.scanner = Dummy()  # 只要不是 None
    yield c
    c.shutdown()


def live(dead=False, t=600.0, mode="KIWI"):
    from hexaram.game.live import LiveState

    return LiveState(mode, t, "盖伦", "", 9, (), dead)


def snap(live_state, phase="InProgress"):
    from hexaram.services.models import ClientSnapshot

    return ClientSnapshot(lcu_connected=True, phase=phase, queue_id=2400, live=live_state)


def test_scan_mode_follows_death_and_start(controller):
    c = controller
    c.game.snapshot = snap(live(dead=False, t=600))
    assert c.scan.mode() == "idle"
    c.game.snapshot = snap(live(dead=True, t=600))
    assert c.scan.mode() == "fast"  # 阵亡时才能选海克斯
    c.game.snapshot = snap(live(dead=False, t=30))
    assert c.scan.mode() == "fast"  # 开局第一次
    c.game.snapshot = snap(None)
    assert c.scan.mode() == "normal"  # 拿不到游戏内数据
    c.game.snapshot = snap(live(mode="ARAM"), phase="InProgress")
    c.snapshot.queue_id = 450
    assert c.scan.mode() == "off"
    c.game.snapshot = snap(live(), phase="Lobby")
    assert c.scan.mode() == "off"


def _cards(xs=(400, 900, 1400), ids=(101, 102, 103)):
    from hexaram.vision.matcher import DetectedCard

    return [DetectedCard(a, NAMES[a], 100, Box(x, 420, 120, 26), NAMES[a]) for a, x in zip(ids, xs)]


def _result(cards, strip=False):
    from hexaram.vision.scanner import ScanResult

    return ScanResult(tuple(cards), Rect(0, 0, 1920, 1080), Rect(0, 0, 10, 10), (), 120.0, None, strip)


def test_strip_rescan_keeps_selection_until_full_scan_confirms(controller, mini_dir):
    c = controller
    c.data.load(mini_dir)
    c.champion_id = 1
    c.game.snapshot = snap(live(dead=True))
    ids = (101, 102, 103)
    c.scan.on_result(_result(_cards(ids=ids)), manual=False)
    assert c.selection is not None and len(c.selection.cards) == 3

    # 重随动画中，卡名那一条只读到两张：保留当前提示，下一次做完整识别
    c.scan.on_result(_result(_cards(ids=ids)[:2], strip=True), manual=False)
    assert len(c.selection.cards) == 3 and c.scan._force_full

    # 选完关掉：完整识别两次都没有卡才清掉
    c.scan.on_result(_result([]), manual=False)
    assert c.selection is not None
    c.scan.on_result(_result([]), manual=False)
    assert c.selection is None


def test_scan_now_uses_strip_while_cards_are_shown(controller, mini_dir, monkeypatch):
    c = controller
    c.data.load(mini_dir)
    c.champion_id = 1
    c.game.snapshot = snap(live(dead=True))
    c.scan.on_result(_result(_cards()), manual=False)
    calls = []

    class Sc:
        def scan(self, require_window=True, strip_boxes=None):
            calls.append(strip_boxes)
            return None

    c.scan.scanner = Sc()
    monkeypatch.setattr(c.workers.ocr, "submit", lambda fn, *a: fn(*a))
    for _ in range(8):
        c.scan.scan(manual=False)
    assert calls[0] is not None and len(calls[0]) == 3
    assert any(b is None for b in calls)  # 隔几次做一次完整识别
    c.scan.scan(manual=True)
    assert calls[-1] is None  # 手动识别总是完整识别
