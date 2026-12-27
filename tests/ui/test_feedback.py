"""设置里的「反馈」：记、补说明、删、传。"""

import pytest

pytest.importorskip("PySide6")

from grandmaster.config import Settings  # noqa: E402
from grandmaster.geometry import Rect  # noqa: E402
from tests.helpers import wait_for  # noqa: E402


@pytest.fixture()
def page(qapp, mini_dir, tmp_path, monkeypatch):
    from grandmaster.services import feedback
    from grandmaster.services.controller import Controller
    from grandmaster.ui import window as mw
    from grandmaster.ui.theme import Theme

    monkeypatch.setattr(mw, "app_data_dir", lambda: tmp_path / "app")
    monkeypatch.setattr(feedback, "app_data_dir", lambda: tmp_path / "app")
    monkeypatch.setattr(feedback, "app_config_dir", lambda: tmp_path / "config")
    s = Settings(data_dir=str(tmp_path / "data"), auto_update_data=False, auto_update_app=False, ocr_backend="none")
    s.save = lambda *a, **k: None
    c = Controller(s)
    w = mw.MainWindow(c, None, Theme.create())
    w.show()
    w.settings_page.show_group("feedback")
    part = w.settings_page.feedback
    part.window = w
    yield part
    c.shutdown()


def record(page, note: str = "") -> str:
    n = len(page.feedback.reports.items)
    page.note.setText(note)
    page.btn_capture.click()
    assert wait_for(lambda: len(page.feedback.reports.items) > n)
    return page.feedback.reports.items[0].id


def test_recording_saves_its_own_windows(page):
    assert not page.rows and not page.btn_upload.isEnabled()
    i = record(page, "列表没有刷新")
    assert page.note.text() == "" and list(page.rows) == [i] and page.rows[i].note.text() == "列表没有刷新"
    pictures = list(page.feedback.reports.path(i).glob("window-*-MainWindow.png"))
    assert len(pictures) == 1 and pictures[0].stat().st_size > 1000
    assert "没上传" in page.rows[i].about.text() and not page.btn_upload.isEnabled()  # 还没填令牌


def test_adding_a_note_later_and_deleting(page):
    first = record(page)
    row = page.rows[first]
    row.note.setText("卡名认错了")
    row.note.editingFinished.emit()
    assert page.feedback.reports.get(first).note == "卡名认错了" and page.rows[first] is row  # 正在写的那行不能被换掉
    second = record(page)
    page.rows[first].btn_delete.click()
    assert list(page.rows) == [second, first]  # 点两下才删
    page.rows[first].btn_delete.click()
    assert list(page.rows) == [second] and not page.feedback.reports.path(first).exists()


def test_the_token_is_not_shown_or_kept_in_settings(page):
    record(page)
    page.token.setText(" abc ")
    page.token.editingFinished.emit()
    assert page.feedback.token == "abc" and page.token.text() == "" and page.btn_upload.isEnabled()
    assert "abc" not in repr(page.s)


def test_says_so_over_the_game(page):
    from grandmaster.ui.ingame.feedback import FeedbackHud
    from grandmaster.ui.theme import Theme

    hud = FeedbackHud(page.feedback, Theme.create())
    page.feedback.message = "记下来了"
    page.feedback.captured.emit(Rect(0, 0, 800, 600))
    assert hud.isVisible() and hud.said.text() == "记下来了" and hud.rect().contains(hud.later.geometry())
    hud._timer.timeout.emit()
    assert not hud.isVisible()
