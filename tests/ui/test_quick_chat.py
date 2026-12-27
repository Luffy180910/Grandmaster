"""快捷发话的界面：按住时短语出现在鼠标旁边，指着哪句松开就发哪句；设置里改短语和按键。"""

import pytest

pytest.importorskip("PySide6")

from grandmaster.config import CHAT_LINES, Settings  # noqa: E402
from grandmaster.geometry import Rect  # noqa: E402
from grandmaster.system.chat_keys import GAME, SELECT  # noqa: E402
from grandmaster.system.windows import WindowInfo  # noqa: E402
from tests.helpers import wait_for  # noqa: E402


@pytest.fixture()
def app(qapp, mini_dir, tmp_path, monkeypatch):
    from grandmaster.services import quick_chat
    from grandmaster.services.controller import Controller
    from grandmaster.ui.ingame.hud import HudManager
    from grandmaster.ui.theme import Theme
    from grandmaster.ui.window import MainWindow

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
@pytest.fixture()
def mouse(app):
    """假的鼠标：``mouse.to(x, y)`` 移过去，界面跟着看一眼。"""
    from PySide6.QtCore import QPoint

    panel = app.hud.chat

    class Mouse:
        at = QPoint(500, 300)

        def to(self, x: int, y: int) -> None:
            Mouse.at = QPoint(x, y)
            panel.follow()

        def over(self, row: int, dx: int = 60) -> None:
            """移到第几行上，从 0 数。"""
            self.to(panel.x() + dx, panel.y() + panel.phrases.y() + int((row + 0.5) * panel.phrases.ROW_H))

    panel.mouse = lambda: Mouse.at
    return Mouse()


def sent(app, monkeypatch) -> list[str]:
    from grandmaster.services import quick_chat

    out: list[str] = []
    monkeypatch.setattr(quick_chat, "type_line", lambda text, _front: out.append(text) or "")
    return out


def test_point_at_a_line_and_release(app, mouse, monkeypatch):
    out, panel = sent(app, monkeypatch), app.hud.chat
    assert not panel.isVisible()
    app.chat._opened.emit(GAME)
    assert panel.isVisible() and panel.choosing and panel.phrases.phrases == list(CHAT_LINES)
    assert panel.geometry().contains(mouse.at) and app.chat.pointed == -1
    for row in (0, 8, 3):
        mouse.over(row)
        assert app.chat.pointed == panel.phrases.marked == row
        panel.grab()
    app.chat._released.emit()
    assert not panel.isVisible() and not panel.choosing
    assert wait_for(lambda: out == [CHAT_LINES[3]])
    app.chat._opened.emit(GAME)  # 再打开：上次指着的不留着，指回同一句也算
    assert panel.phrases.marked == app.chat.pointed == -1
    mouse.over(3)
    assert app.chat.pointed == 3


def test_a_tap_or_moving_away_sends_nothing(app, mouse, monkeypatch):
    out, panel = sent(app, monkeypatch), app.hud.chat
    app.chat._opened.emit(GAME)
    mouse.to(mouse.at.x() + 2, mouse.at.y() + 3)  # 手抖了一下
    assert app.chat.pointed == -1
    app.chat._released.emit()
    app.chat._opened.emit(GAME)
    mouse.over(2)
    mouse.to(panel.x() - 5, mouse.at.y())  # 移到外面就是不发了
    assert app.chat.pointed == panel.phrases.marked == -1
    app.chat._released.emit()
    app.chat._opened.emit(GAME)
    mouse.over(2)
    app.chat._cancelled.emit()  # 按着的时候切走了
    assert not panel.isVisible() and not wait_for(lambda: out, timeout=0.2)


def test_starts_on_nothing_wherever_the_mouse_is(app, mouse):
    """屏幕四角都放得下，刚打开时也都没有指着哪一句。"""
    from PySide6.QtCore import QPoint
    from PySide6.QtGui import QGuiApplication

    panel, screen = app.hud.chat, QGuiApplication.primaryScreen().availableGeometry()
    for x in (screen.left(), screen.center().x(), screen.right()):
        for y in (screen.top(), screen.center().y(), screen.bottom() - 100, screen.bottom()):
            type(mouse).at = QPoint(x, y)
            app.chat._opened.emit(GAME)
            assert screen.contains(panel.geometry()), (x, y)
            row = panel.phrases.row_at(y - panel.y() - panel.phrases.y())
            assert row == -1, (x, y, row)
            app.chat._released.emit()


def test_a_small_screen(app, mouse):
    """放大到 200% 的 1080p 屏幕：上下都放不下，刚打开时鼠标只能压在某一句上，动过才算在挑。"""
    from PySide6.QtCore import QPoint, QRect

    panel = app.hud.chat
    type(mouse).at = QPoint(400, 270)
    panel.open_menu(list(CHAT_LINES), QRect(0, 0, 960, 540))
    assert QRect(0, 0, 960, 540).contains(panel.geometry()) and panel.geometry().contains(mouse.at)
    mouse.to(401, 272)
    assert app.chat.pointed == panel.phrases.marked == -1
    mouse.to(404, 280)
    assert app.chat.pointed == panel.phrases.marked >= 0


def test_notes_stay_out_of_the_way(app, mouse):
    """没发出去的原因写在聊天框上面，不在鼠标旁边，也不列短语。"""
    from PySide6.QtCore import QRect

    panel, build = app.hud.chat, app.hud.build
    app.chat._say(SELECT, "没发出去：客户端里没有找到选人的聊天")
    assert QRect(100, 100, 600, 500).contains(panel.geometry()) and not panel.choosing
    app.chat._say(GAME, "说明很长的时候会换好几行，" * 5)
    assert QRect(0, 0, 1600, 900).contains(panel.geometry()) and panel.x() == 16
    assert panel.phrases.isHidden() and panel.rect().contains(panel.note.geometry())
    build.setGeometry(16, 200, 330, 420)
    build.show()
    app.chat._say(GAME, "游戏不在最前面，没有发")
    assert not panel.geometry().intersects(build.geometry())  # 出装面板开着，放到它旁边
    app.chat._opened.emit(GAME)  # 话还没收起又按住了：换成短语
    assert panel.choosing and panel.phrases.isVisible() and "松开就发" in panel.note.text()
    app.windows.clear()
    app.chat.changed.emit()
    assert not panel.isVisible()  # 窗口没了


def test_notes_hide_with_the_game(app, mouse):
    """切到别的窗口时不留在上面，切回来没到时间还在；出装面板这时打开了就让到旁边。"""
    panel, build, shape = app.hud.chat, app.hud.build, Rect(0, 0, 1600, 900)
    app.chat._say(GAME, "快捷发话现在用不了")
    assert panel.isVisible() and panel.x() == 16
    app.windows["RiotWindowClass"] = WindowInfo(shape, False)
    app.hud.refresh()
    assert not panel.isVisible()
    app.windows["RiotWindowClass"] = WindowInfo(shape, True)
    app.hud.refresh()
    assert panel.isVisible()
    app.hud.refresh = lambda: None  # 下面自己摆出装面板
    build.setGeometry(16, 200, 330, 420)
    build.show()
    app.hud._on_chat()
    assert not panel.geometry().intersects(build.geometry())
    app.chat._timer.timeout.emit()
    assert not panel.isVisible()


def test_a_held_key_shows_the_list_at_once(app, mouse):
    """按住时不再看游戏在不在最前面：那是听按键的地方管的，这里再看一次可能慢半拍。"""
    app.windows["RiotWindowClass"] = WindowInfo(Rect(0, 0, 1600, 900), False)
    app.chat._opened.emit(GAME)
    assert app.hud.chat.isVisible() and app.hud.chat.choosing


def test_an_open_list_stays_where_it_is(app, mouse):
    panel = app.hud.chat
    app.chat._opened.emit(GAME)
    mouse.over(4)
    where = panel.geometry()
    app.chat._sent.emit(GAME, "上一句没发出去")  # 上一句的结果这时才回来
    assert panel.geometry() == where and app.chat.pointed == panel.phrases.marked == 4


def test_no_phrases(app, mouse):
    app.chat.set_lines([])
    app.chat._opened.emit(GAME)
    assert "还没有短语" in app.hud.chat.note.text()


# ---------------------------------------------------------------------- 设置
def rows(app) -> list[bool]:
    form = app.group.form
    return [form.isRowVisible(field) for field in app.group.fields]


def test_settings_start_enabled_and_hide_details_when_off(app, monkeypatch):
    from grandmaster.ui.pages import settings_chat

    monkeypatch.setattr(settings_chat, "is_admin", lambda: False)
    app.group.refresh()  # 页面建好时已经按真的身份排过一次，GitHub 的 Windows 机器是管理员
    assert app.settings.quick_chat is True and rows(app) == [True] * 6
    app.group.toggle.setChecked(False)
    assert app.settings.quick_chat is False and app.chat._keys is None and rows(app) == [False] * 6
    app.group.toggle.setChecked(True)
    assert app.settings.quick_chat is True and app.chat._keys is not None
    assert rows(app) == [True] * 6
    assert app.group.admin.text() == settings_chat.NOT_ADMIN and app.group.last.text() == settings_chat.NEVER
    monkeypatch.setattr(settings_chat, "is_admin", lambda: True)
    app.chat._opened.emit(GAME)  # 用过一次，「最近一次」跟着变
    app.chat._released.emit()
    assert rows(app) == [True, False, True, True, True, True] and app.group.admin.text() == settings_chat.IS_ADMIN
    assert "收到了按键" in app.group.last.text()
    app.group.toggle.setChecked(False)
    assert app.chat._keys is None and rows(app) == [False] * 6
    app.group.always.setChecked(True)  # 选过「以后都用管理员身份」：关掉发话以后，也要找得到地方关它
    assert rows(app) == [True, False, True, False, False, False]


def test_editing_phrases(app):
    group = app.group
    assert group.lines.toPlainText().splitlines() == list(CHAT_LINES)
    group.lines.setPlainText("  上  \n\n撤")
    assert wait_for(lambda: app.settings.chat_lines == ["上", "撤"])
    group.lines.setPlainText("\n".join(str(i) for i in range(12)))
    assert wait_for(lambda: len(app.settings.chat_lines) == 9) and group.hint.text() == "只能用前 9 句，后面的不会列出来"
    group.btn_reset.click()
    assert wait_for(lambda: app.settings.chat_lines == list(CHAT_LINES)) and "一行一句" in group.hint.text()


def test_choosing_another_key(app):
    group = app.group
    group.toggle.setChecked(True)
    group.key.setCurrentIndex(group.key.findData("mouse4"))
    assert app.settings.chat_key == "mouse4" and app.chat._keys.key == "mouse4"


def test_asking_for_admin(app):
    asked = []
    app.window.settings_page.adminRequested.connect(lambda: asked.append(1))
    app.group.btn_admin.click()
    assert asked == [1]
    app.group.always.setChecked(True)
    assert app.settings.run_as_admin is True


def test_keys_can_be_read_by_the_listener():
    """设置里能选的键都要认得，一个键一个编号；默认的那个要在里面。"""
    from grandmaster.system.chat_keys import key_code
    from grandmaster.ui.pages.settings_chat import KEYS
    from tests.system.fake_keys import FakeKeys

    assert Settings().chat_key in KEYS
    assert len({key_code(FakeKeys(), key) for key in KEYS}) == len(KEYS)
