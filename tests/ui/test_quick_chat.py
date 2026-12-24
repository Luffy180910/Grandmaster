"""快捷发话的界面：短语面板按住才出来，设置里改短语和按键。"""

import pytest

pytest.importorskip("PySide6")

from hexaram.config import CHAT_LINES, Settings  # noqa: E402
from hexaram.geometry import Rect  # noqa: E402
from hexaram.system.chat_keys import GAME, SELECT  # noqa: E402
from hexaram.system.windows import WindowInfo  # noqa: E402
from tests.helpers import wait_for  # noqa: E402


@pytest.fixture()
def app(qapp, mini_dir, tmp_path, monkeypatch):
    from hexaram.services import quick_chat
    from hexaram.services.controller import Controller
    from hexaram.ui.ingame.hud import HudManager
    from hexaram.ui.theme import Theme
    from hexaram.ui.window import MainWindow

    monkeypatch.setattr(quick_chat, "is_admin", lambda: True)
    monkeypatch.setattr(quick_chat.ChatKeys, "start", lambda self: False)  # 不真的占用键盘
    settings = Settings(data_dir=str(tmp_path / "data"), auto_update_data=False, auto_update_app=False, ocr_backend="none")
    settings.save = lambda *a, **k: None
    theme = Theme.create()
    c = Controller(settings)
    w = MainWindow(c, theme=theme)
    windows = {"RCLIENT": WindowInfo(Rect(100, 100, 600, 500), True), "RiotWindowClass": WindowInfo(Rect(0, 0, 1600, 900), True)}
    hud = HudManager(c, theme, None, window_finder=windows.get)
    c.data.load(mini_dir)
    c.window, c.hud, c.windows, c.group = w, hud, windows, w.settings_page.quick_chat
    yield c
    hud.close()
    c.shutdown()
    w.close()


# ---------------------------------------------------------------------- 面板
def test_panel_is_there_only_while_the_key_is_held(app):
    panel = app.hud.chat
    assert not panel.isVisible()
    app.chat._opened.emit(GAME, True)
    assert panel.isVisible() and panel.phrases.phrases == list(CHAT_LINES)
    assert panel.note.text() == "按数字发出去，松开收起"
    panel.grab()
    app.chat._closed.emit()
    assert not panel.isVisible()


def test_panel_sits_in_the_window_it_is_for(app):
    from PySide6.QtCore import QRect

    panel, build = app.hud.chat, app.hud.build
    app.chat._opened.emit(SELECT, True)
    assert QRect(100, 100, 600, 500).contains(panel.geometry())
    app.chat._closed.emit()
    app.chat._opened.emit(GAME, True)
    assert QRect(0, 0, 1600, 900).contains(panel.geometry()) and panel.x() == 16
    app.chat._closed.emit()
    build.setGeometry(16, 200, 330, 300)
    build.show()
    app.chat._opened.emit(GAME, True)
    assert not panel.geometry().intersects(build.geometry())  # 出装面板开着，放到它旁边
    app.windows.clear()
    app.chat.changed.emit()
    assert not panel.isVisible()  # 窗口没了


def test_reason_is_shown_instead_of_phrases(app):
    from hexaram.services.quick_chat import NEED_ADMIN

    panel = app.hud.chat
    app.chat._opened.emit(GAME, False)
    assert panel.isVisible() and panel.phrases.phrases == [] and panel.note.text() == NEED_ADMIN


def test_long_notes_do_not_cover_the_phrases(app, qapp):
    panel = app.hud.chat
    app.chat._opened.emit(GAME, True)
    app.chat._say("说明很长的时候会换好几行，" * 5)
    qapp.processEvents()
    assert not panel.note.geometry().intersects(panel.phrases.geometry())
    assert panel.rect().contains(panel.note.geometry())


def test_no_phrases(app):
    app.chat.set_lines([])
    app.chat._opened.emit(GAME, True)
    assert "还没有短语" in app.hud.chat.note.text()


# ---------------------------------------------------------------------- 设置
def rows(app) -> list[bool]:
    form = app.group.form
    return [form.isRowVisible(field) for field in app.group.fields]


def test_settings_start_with_only_the_switch(app, monkeypatch):
    from hexaram.ui.pages import settings_chat

    monkeypatch.setattr(settings_chat, "is_admin", lambda: False)
    assert app.settings.quick_chat is False and rows(app) == [False] * 6
    app.group.toggle.setChecked(True)
    assert app.settings.quick_chat is True and app.chat._keys is not None
    assert rows(app) == [True, False, True, True, True, True]  # 键没被占用时不显示那一行
    assert app.group.admin.text() == settings_chat.NOT_ADMIN
    monkeypatch.setattr(settings_chat, "is_admin", lambda: True)
    app.chat._took.emit(True)
    assert rows(app) == [True, True, True, True, False, True] and app.group.admin.text() == settings_chat.IS_ADMIN
    app.group.toggle.setChecked(False)
    assert app.chat._keys is None and rows(app) == [False] * 6


def test_editing_phrases(app):
    group = app.group
    assert group.lines.toPlainText().splitlines() == list(CHAT_LINES)
    group.lines.setPlainText("  上  \n\n撤")
    assert wait_for(lambda: app.settings.chat_lines == ["上", "撤"])
    group.lines.setPlainText("\n".join(str(i) for i in range(12)))
    assert wait_for(lambda: len(app.settings.chat_lines) == 9) and group.hint.text() == "只能用前 9 句，后面的按不到"
    group.btn_reset.click()
    assert wait_for(lambda: app.settings.chat_lines == list(CHAT_LINES)) and "一行一句" in group.hint.text()


def test_choosing_another_key(app):
    group = app.group
    group.toggle.setChecked(True)
    group.key.setCurrentIndex(group.key.findData("f6"))
    assert app.settings.chat_key == "f6" and app.chat._keys.key == "f6"


def test_asking_for_admin(app):
    asked = []
    app.window.settings_page.adminRequested.connect(lambda: asked.append(1))
    app.group.btn_admin.click()
    assert asked == [1]
    app.group.always.setChecked(True)
    assert app.settings.run_as_admin is True


def test_keys_can_be_read_by_the_listener():
    """设置里能选的键都要认得。"""
    from hexaram.system.chat_keys import TILDE
    from hexaram.system.hotkey import parse_hotkey
    from hexaram.ui.pages.settings_chat import KEYS

    assert Settings().chat_key == TILDE and TILDE in KEYS
    assert all(parse_hotkey(key)[0] == 0 for key in KEYS if key != TILDE)
