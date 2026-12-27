"""设置里的「出错记录」、侧栏的那一行、按热键以后说的那一声。"""

import pytest

pytest.importorskip("PySide6")

from grandmaster.geometry import Rect  # noqa: E402
from grandmaster.ui.pages.settings import reports as mod  # noqa: E402
from tests.helpers import wait_for  # noqa: E402


@pytest.fixture()
def page(window, monkeypatch):
    monkeypatch.setattr(mod, "open_folder", lambda path: window.opened.append(path))
    window.opened = []
    window.show()
    window.show_page(window.settings_page)
    return window.settings_page.reports


def save(page, what: str) -> str:
    n = len(page.feedback.reports.items)
    page.feedback.capture(what)
    assert wait_for(lambda: len(page.feedback.reports.items) > n)
    return page.feedback.reports.items[0].id


def test_shows_what_was_saved_with_its_own_windows(window, page):
    assert not page.btn_pack.isEnabled() and window.sidebar.st_reports.isHidden()
    i = save(page, "出错：<ValueError>")
    assert "1 份" in page.status.text() and "<ValueError>" in page.status.text()
    assert not window.sidebar.st_reports.isHidden() and "1 份" in window.sidebar.st_reports.text.text()
    pictures = list(page.feedback.reports.path(i).glob("window-*-MainWindow.png"))
    assert len(pictures) == 1 and pictures[0].stat().st_size > 1000


def test_packing_opens_the_folder_and_clearing_asks_first(window, page):
    save(page, "甲")
    page.btn_pack.click()
    assert wait_for(lambda: not page.feedback.packing)
    folder = page.feedback.reports.folder
    assert window.opened == [folder] and len(list(folder.glob("*.zip"))) == 1
    page.btn_clear.click()
    assert page.feedback.reports.items  # 点两下才删
    page.btn_clear.click()
    assert not page.feedback.reports.items and not list(folder.iterdir()) and window.sidebar.st_reports.isHidden()


def test_a_failed_pack_does_not_open_the_folder(window, page, monkeypatch):
    save(page, "甲")
    monkeypatch.setattr(page.feedback.reports, "pack", lambda *a: 1 / 0)
    page.btn_pack.click()
    assert wait_for(lambda: not page.feedback.packing)
    assert not window.opened and "没打包成" in page.status.text() and page.btn_pack.isEnabled()


def test_says_so_over_the_game(page, ingame):
    hud = ingame.feedback
    page.feedback.captured.emit(Rect(0, 0, 800, 600))
    assert hud.isVisible() and hud.said.text() == "画面和状态存好了" and hud.rect().contains(hud.later.geometry())
    hud._timer.timeout.emit()
    assert not hud.isVisible()
