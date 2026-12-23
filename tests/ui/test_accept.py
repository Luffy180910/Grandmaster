"""自动接受的倒数小窗：能点、不抢焦点、总在屏幕上；设置里的开关默认关闭。"""

import pytest

pytest.importorskip("PySide6")

from hexaram.game.lcu import ReadyCheck  # noqa: E402
from hexaram.geometry import Rect  # noqa: E402
from hexaram.services.auto_accept import AcceptState  # noqa: E402
from hexaram.services.models import ClientSnapshot  # noqa: E402
from hexaram.system.windows import WindowInfo  # noqa: E402


@pytest.fixture()
def app(qapp, tmp_path):
    from hexaram.config import Settings
    from hexaram.services.controller import Controller
    from hexaram.ui.ingame.hud import HudManager
    from hexaram.ui.theme import Theme

    settings = Settings(data_dir=str(tmp_path / "data"), auto_update_data=False, auto_update_app=False,
                        ocr_backend="none", auto_accept=True)
    settings.save = lambda *a, **k: None
    c = Controller(settings)
    windows = {}
    hud = HudManager(c, Theme.create(), None, window_finder=windows.get)
    yield c, hud, windows
    hud.close()
    c.shutdown()


def found(c) -> None:
    c.game.apply(ClientSnapshot(lcu_connected=True, phase="ReadyCheck", queue_id=2400,
                                ready_check=ReadyCheck("InProgress", "None")))


def test_countdown_window_can_be_cancelled(app, monkeypatch):
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest

    c, hud, windows = app
    sent = []
    monkeypatch.setattr(c.game, "accept_ready_check", lambda: sent.append(1))
    windows["RCLIENT"] = WindowInfo(Rect(100, 50, 600, 400), False)  # 客户端被别的程序挡住时也要显示
    assert not hud.accept.isVisible()
    found(c)
    w = hud.accept
    assert w.isVisible() and "自动接受" in w.title.text() and w.state == AcceptState(left=5)
    assert w.geometry().center().x() in range(398, 402) and w.y() == 70  # 客户端上方正中
    flags = w.windowFlags()
    assert flags & Qt.WindowStaysOnTopHint and flags & Qt.WindowDoesNotAcceptFocus
    assert not flags & Qt.WindowTransparentForInput and not w.testAttribute(Qt.WA_TransparentForMouseEvents)
    assert not w.grab().isNull()

    QTest.mouseClick(w.btn_cancel, Qt.LeftButton)
    assert not w.isVisible() and not c.auto_accept._timer.isActive()
    found(c)
    assert not w.isVisible() and sent == []


def test_window_says_when_accepting_failed(app, monkeypatch):
    c, hud, _windows = app
    monkeypatch.setattr(c.game, "accept_ready_check", lambda: c.game.accepted.emit(False))
    found(c)
    for _ in range(5):
        c.auto_accept._tick()
    w = hud.accept
    assert w.isVisible() and "没能" in w.title.text() and "自己点" in w.sub.text() and w.btn_cancel.isHidden()
    assert not w.grab().isNull()
    c.game.apply(ClientSnapshot(lcu_connected=True, phase="Matchmaking", queue_id=2400))
    assert not w.isVisible()
    found(c)
    assert w.isVisible() and not w.btn_cancel.isHidden()  # 下一次又能取消


def test_window_is_always_on_screen(app):
    from PySide6.QtCore import QRect, QSize
    from PySide6.QtGui import QGuiApplication

    from hexaram.ui.ingame.accept import prompt_position

    screen, size = QRect(0, 0, 1920, 1040), QSize(372, 70)
    assert prompt_position(QRect(320, 180, 1280, 720), screen, size).toTuple() == (774, 200)
    for area in (QRect(-900, -300, 1280, 720), QRect(1700, 1000, 1280, 720)):  # 客户端拖到了屏幕边上
        assert screen.contains(QRect(prompt_position(area, screen, size), size))

    _c, hud, _windows = app
    bounds = QGuiApplication.primaryScreen().availableGeometry()
    for client in (None, Rect(90000, 90000, 1280, 720)):  # 最小化了，或者位置算到了屏幕外面
        hud.accept.show_state(AcceptState(left=3), client)
        assert bounds.contains(hud.accept.geometry())


def test_other_panels_still_let_clicks_through(app):
    from PySide6.QtCore import Qt

    _c, hud, _windows = app
    for w in (hud.champ, hud.build):
        assert w.windowFlags() & Qt.WindowTransparentForInput and w.testAttribute(Qt.WA_TransparentForMouseEvents)
        assert w.windowFlags() & Qt.WindowStaysOnTopHint and w.windowFlags() & Qt.FramelessWindowHint


def test_switch_is_off_and_says_the_risk(qapp, tmp_path, monkeypatch):
    from PySide6.QtWidgets import QLabel

    from hexaram.config import Settings
    from hexaram.services.controller import Controller
    from hexaram.ui import window as mw
    from hexaram.ui.widgets.basic import Toggle

    monkeypatch.setattr(mw, "app_data_dir", lambda: tmp_path / "app")
    settings = Settings(data_dir=str(tmp_path / "data"), auto_update_data=False, auto_update_app=False, ocr_backend="none")
    saved = []
    settings.save = lambda *a, **k: saved.append(settings.auto_accept)
    c = Controller(settings)
    w = mw.MainWindow(c)
    try:
        common = w.settings_page.groups["common"]
        switch = next(t for t in common.findChildren(Toggle) if "自动接受" in t.text())
        assert not switch.isChecked() and "取消" in switch.text()
        assert any("账号风险" in x.text() and "没有说过允许" in x.text() for x in common.findChildren(QLabel))
        switch.click()
        assert settings.auto_accept is True and saved == [True]
        switch.click()
        assert settings.auto_accept is False and saved == [True, False]
    finally:
        c.shutdown()
        w.close()
