"""快捷发话的界面：按住时短语出现在鼠标旁边，指着哪句松开就发哪句；设置里改短语和按键。"""

import pytest

pytest.importorskip("PySide6")

from grandmaster.config import CHAT_ALL_LINES, CHAT_LINES, Settings
from grandmaster.geometry import Rect
from grandmaster.services.quick_chat import ALL, TEAM
from grandmaster.system.chat_keys import GAME, SELECT
from grandmaster.system.windows import CLIENT_WINDOW_CLASS, GAME_WINDOW_CLASS, WindowInfo
from tests.helpers import wait_for


@pytest.fixture()
def settings(settings, monkeypatch):
    from grandmaster.services import quick_chat

    monkeypatch.setattr(quick_chat.ChatKeys, "start", lambda self: False)  # 不真的占用键盘
    return settings


@pytest.fixture()
def app(window, ingame):
    """控制器；``panel`` 是鼠标旁边的那块，``build`` 是占着画面左边的出装面板，``group`` 是设置里的那一组。"""
    c = window.c
    ingame.found.update({CLIENT_WINDOW_CLASS: WindowInfo(Rect(100, 100, 600, 500), True),
                         GAME_WINDOW_CLASS: WindowInfo(Rect(0, 0, 1600, 900), True)})
    c.window, c.windows, c.ingame = window, ingame.found, ingame
    c.panel, c.build, c.group = ingame.chat.panel, ingame.aram.build, window.settings_page.chat
    return c


# ---------------------------------------------------------------------- 面板
@pytest.fixture()
def mouse(app):
    """假的鼠标：``mouse.to(x, y)`` 移过去，界面跟着看一眼。"""
    from PySide6.QtCore import QPoint

    panel = app.panel

    class Mouse:
        at = QPoint(500, 300)

        def to(self, x: int, y: int) -> None:
            Mouse.at = QPoint(x, y)
            panel.follow()

        def over(self, row: int, dx: int = 60) -> None:
            """移到左栏（发给队友）第几行上，从 0 数。"""
            self.to(panel.x() + panel.phrases.x() + dx, panel.y() + panel.phrases.y() + int((row + 0.5) * panel.phrases.ROW_H))

        def over_all(self, row: int, dx: int = 60) -> None:
            """移到右栏（发给所有人）第几行上，从 0 数。"""
            self.to(panel.x() + panel.all_phrases.x() + dx, panel.y() + panel.all_phrases.y() + int((row + 0.5) * panel.all_phrases.ROW_H))

    panel.mouse = lambda: Mouse.at
    return Mouse()


def sent(app, monkeypatch) -> list[str]:
    from grandmaster.services import quick_chat

    out: list[str] = []
    monkeypatch.setattr(quick_chat, "type_line", lambda text, _front: out.append(text) or "")
    return out


def test_point_at_a_line_and_release(app, mouse, monkeypatch):
    out, panel = sent(app, monkeypatch), app.panel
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
    out, panel = sent(app, monkeypatch), app.panel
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

    panel, screen = app.panel, QGuiApplication.primaryScreen().availableGeometry()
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

    panel = app.panel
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

    panel, build = app.panel, app.build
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
    panel, build, aram, shape = app.panel, app.build, app.ingame.aram, Rect(0, 0, 1600, 900)
    app.chat._say(GAME, "快捷发话现在用不了")
    assert panel.isVisible() and panel.x() == 16
    app.windows[GAME_WINDOW_CLASS] = WindowInfo(shape, False)
    aram.refresh()
    assert not panel.isVisible()
    app.windows[GAME_WINDOW_CLASS] = WindowInfo(shape, True)
    aram.refresh()
    assert panel.isVisible()
    build.setGeometry(16, 200, 330, 420)
    build.show()
    aram.refreshed.emit()
    assert not panel.geometry().intersects(build.geometry())
    app.chat._timer.timeout.emit()
    assert not panel.isVisible()


def test_a_held_key_shows_the_list_at_once(app, mouse):
    """按住时不再看游戏在不在最前面：那是听按键的地方管的，这里再看一次可能慢半拍。"""
    app.windows[GAME_WINDOW_CLASS] = WindowInfo(Rect(0, 0, 1600, 900), False)
    app.chat._opened.emit(GAME)
    assert app.panel.isVisible() and app.panel.choosing


def test_an_open_list_stays_where_it_is(app, mouse):
    panel = app.panel
    app.chat._opened.emit(GAME)
    mouse.over(4)
    where = panel.geometry()
    app.chat._sent.emit(GAME, "上一句没发出去")  # 上一句的结果这时才回来
    assert panel.geometry() == where and app.chat.pointed == panel.phrases.marked == 4


def test_dual_column_all_chat_in_game_and_single_column_in_champ_select(app, mouse, monkeypatch):
    out, panel = sent(app, monkeypatch), app.panel
    # 对局里默认左右双栏：左栏发给队友，右栏发给所有人
    app.chat._opened.emit(GAME)
    assert panel.isVisible() and panel.all_phrases.isVisible() and panel.width() == panel.DUAL_WIDTH
    assert panel.all_phrases.phrases == list(CHAT_ALL_LINES)
    mouse.over_all(1)
    assert app.chat.pointed == 1 and app.chat.pointed_channel == ALL
    assert panel.all_phrases.marked == 1 and panel.phrases.marked == -1
    panel.grab()
    app.chat._released.emit()
    assert wait_for(lambda: out == [f"/all {CHAT_ALL_LINES[1]}"])

    # 从右栏移回左栏：右栏高亮清除，左栏高亮
    app.chat._opened.emit(GAME)
    mouse.over_all(0)
    mouse.over(2)
    assert app.chat.pointed == 2 and app.chat.pointed_channel == TEAM
    assert panel.phrases.marked == 2 and panel.all_phrases.marked == -1
    app.chat._released.emit()
    assert wait_for(lambda: out == [f"/all {CHAT_ALL_LINES[1]}", CHAT_LINES[2]])

    # 选人阶段自动收成单栏，不显示所有人
    app.chat._opened.emit(SELECT)
    assert not panel.all_phrases.isVisible() and panel.width() == 300
    app.chat._released.emit()


def test_no_phrases(app, mouse):
    app.chat.set_lines([])
    app.chat.set_all_lines([])
    app.chat._opened.emit(GAME)
    assert "还没有短语" in app.panel.note.text()


# ---------------------------------------------------------------------- 设置
def rows(app) -> list[bool]:
    form = app.group.form
    return [form.isRowVisible(field) for field in app.group.fields]


def test_settings_start_enabled_and_hide_details_when_off(app, monkeypatch):
    from grandmaster.ui.pages.settings import chat as settings_chat

    monkeypatch.setattr(settings_chat, "is_admin", lambda: False)
    app.group.refresh()  # 页面建好时已经按真的身份排过一次，GitHub 的 Windows 机器是管理员
    assert app.settings.quick_chat is True and rows(app) == [True] * 8
    app.group.all_enabled.setChecked(False)
    assert app.settings.chat_all_enabled is False and rows(app) == [True, True, True, True, True, True, False, True]
    app.group.all_enabled.setChecked(True)
    assert app.settings.chat_all_enabled is True and rows(app) == [True] * 8
    app.group.enabled.setChecked(False)
    assert app.settings.quick_chat is False and app.chat._keys is None and rows(app) == [False] * 8
    app.group.enabled.setChecked(True)
    assert app.settings.quick_chat is True and app.chat._keys is not None
    assert rows(app) == [True] * 8
    assert app.group.admin.text() == settings_chat.NOT_ADMIN and app.group.last.text() == settings_chat.NEVER
    monkeypatch.setattr(settings_chat, "is_admin", lambda: True)
    app.chat._opened.emit(GAME)  # 用过一次，「最近一次」跟着变
    app.chat._released.emit()
    assert rows(app) == [True, False, True, True, True, True, True, True] and app.group.admin.text() == settings_chat.IS_ADMIN
    assert "收到了按键" in app.group.last.text()
    app.group.enabled.setChecked(False)
    assert app.chat._keys is None and rows(app) == [False] * 8
    app.group.always.setChecked(True)  # 选过「以后都用管理员身份」：关掉发话以后，也要找得到地方关它
    assert rows(app) == [True, False, True, False, False, False, False, False]


def test_editing_phrases(app):
    group = app.group
    group._timer.setInterval(1)  # 平时停下来不打字一会儿才存
    assert group.lines.toPlainText().splitlines() == list(CHAT_LINES)
    group.lines.setPlainText("  上  \n\n撤")
    assert wait_for(lambda: app.settings.chat_lines == ["上", "撤"])
    group.lines.setPlainText("\n".join(str(i) for i in range(12)))
    assert wait_for(lambda: len(app.settings.chat_lines) == 9) and group.hint.text() == "只能用前 9 句，后面的不会列出来"
    group.btn_reset.click()
    assert wait_for(lambda: app.settings.chat_lines == list(CHAT_LINES)) and "一行一句" in group.hint.text()


def test_choosing_another_key(app):
    group = app.group
    group.enabled.setChecked(True)
    group.key.setCurrentIndex(group.key.findData("mouse4"))
    assert app.settings.chat_key == "mouse4" and app.chat._keys.key == "mouse4"


def test_asking_for_admin(app):
    asked = []
    app.group.adminRequested.connect(lambda: asked.append(1))
    app.group.btn_admin.click()
    assert asked == [1]
    app.group.always.setChecked(True)
    assert app.settings.run_as_admin is True


def test_keys_can_be_read_by_the_listener():
    """设置里能选的键都要认得，一个键一个编号；默认的那个要在里面。"""
    from grandmaster.system.chat_keys import key_code
    from grandmaster.ui.pages.settings.chat import KEYS
    from tests.system.fake_keys import FakeKeys

    assert Settings().chat_key in KEYS
    assert len({key_code(FakeKeys(), key) for key in KEYS}) == len(KEYS)
