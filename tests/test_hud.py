"""悬浮面板：位置计算、显示条件和调度。"""

import pytest

pytest.importorskip("PySide6")

from hexaram.vision.capture import Rect, WindowInfo  # noqa: E402


@pytest.fixture(scope="module")
def qapp():
    from PySide6.QtWidgets import QApplication

    return QApplication.instance() or QApplication([])


def test_anchor_rect(qapp):
    from hexaram.ui.hud import anchor_rect

    target = Rect(100, 50, 1280, 720)
    r = anchor_rect(target, (300, 200), "right", 0.2, 16, 1.0)
    assert (r.x(), r.y(), r.width(), r.height()) == (100 + 1280 - 300 - 16, 50 + 144, 300, 200)
    r = anchor_rect(target, (300, 200), "left", 0.2, 16, 1.0)
    assert r.x() == 116
    # 高缩放：物理像素换算成逻辑像素
    r = anchor_rect(Rect(0, 0, 2560, 1440), (300, 200), "right", 0.0, 16, 2.0)
    assert r.x() == 1280 - 316 and r.y() == 0
    # 面板太高时不超出窗口底部
    r = anchor_rect(target, (300, 700), "right", 0.5, 16, 1.0)
    assert r.y() + r.height() <= 50 + 720


def test_visibility_rules():
    from hexaram.ui.hud import HudState, build_hud_visible, champ_hud_visible

    fg = WindowInfo(Rect(0, 0, 100, 100), True)
    bg = WindowInfo(Rect(0, 0, 100, 100), False)
    base = dict(phase="ChampSelect", has_champ_advice=True, has_build_advice=True, client=fg, game=fg, is_dead=False, pinned=False)
    assert champ_hud_visible(True, HudState(**base))
    assert not champ_hud_visible(False, HudState(**base))
    assert not champ_hud_visible(True, HudState(**{**base, "client": bg}))  # 切到别的程序就隐藏
    assert not champ_hud_visible(True, HudState(**{**base, "client": None}))
    assert not champ_hud_visible(True, HudState(**{**base, "phase": "InProgress"}))

    game = {**base, "phase": "InProgress"}
    assert not build_hud_visible("dead", HudState(**game))
    assert build_hud_visible("dead", HudState(**{**game, "is_dead": True}))
    assert build_hud_visible("dead", HudState(**{**game, "pinned": True}))
    assert build_hud_visible("always", HudState(**game))
    assert not build_hud_visible("off", HudState(**{**game, "is_dead": True}))
    assert not build_hud_visible("always", HudState(**{**game, "game": bg}))
    assert not build_hud_visible("always", HudState(**{**game, "phase": "ChampSelect"}))


def test_hud_manager_flow(qapp, mini_dir, tmp_path):
    from hexaram.config import Settings
    from hexaram.lcu.champ_select import ChampSelectState
    from hexaram.live.client import LiveState
    from hexaram.ui.controller import ClientSnapshot, Controller
    from hexaram.ui.hud import HudManager
    from hexaram.ui.theme import Theme

    settings = Settings(data_dir=str(tmp_path / "data"), auto_update_data=False, ocr_backend="none")
    settings.save = lambda *a, **k: None
    theme = Theme.create()
    c = Controller(settings)
    windows = {"RCLIENT": WindowInfo(Rect(0, 0, 1280, 720), True), "RiotWindowClass": WindowInfo(Rect(0, 0, 1600, 900), True)}
    hud = HudManager(c, theme, None, window_finder=lambda cls: windows.get(cls))
    c._load_dataset(mini_dir)

    cs = ChampSelectState(0, 2, (), (1,), True, 1)
    c._on_client(ClientSnapshot(lcu_connected=True, phase="ChampSelect", queue_id=2400, champ_select=cs))
    assert hud.champ.isVisible()
    assert "强英雄" in hud.champ.verdict.text()
    assert hud.champ.geometry().right() <= 1280
    assert not hud.build.isVisible()
    hud.champ.grab()

    windows["RCLIENT"] = WindowInfo(Rect(0, 0, 1280, 720), False)
    hud.refresh()
    assert not hud.champ.isVisible()

    # 进入游戏：活着时不显示，阵亡时显示，热键可以常驻
    c._on_client(ClientSnapshot(lcu_connected=True, phase="InProgress", queue_id=2400,
                                live=LiveState("KIWI", 100.0, "强英雄", "", 7, (), False)))
    c.set_champion(1)
    assert not hud.champ.isVisible()
    assert not hud.build.isVisible()
    hud.toggle_build()
    assert hud.build.isVisible()
    assert "强英雄出装" in hud.build.title.text()
    hud.build.grab()
    hud.toggle_build()
    assert not hud.build.isVisible()
    c._on_client(ClientSnapshot(lcu_connected=True, phase="InProgress", queue_id=2400,
                                live=LiveState("KIWI", 120.0, "强英雄", "", 7, (), True)))
    assert hud.build.isVisible()
    settings.hud_build = "off"
    hud.refresh()
    assert not hud.build.isVisible()
    hud.close()
    c.shutdown()
