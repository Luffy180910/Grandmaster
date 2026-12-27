"""设置页的「卸载」一组。"""

import pytest

pytest.importorskip("PySide6")


@pytest.fixture
def section(qapp, tmp_path, monkeypatch):
    """按安装方式开一个设置页，返回「卸载」那一组。"""
    from grandmaster.config import Settings
    from grandmaster.services.controller import Controller
    from grandmaster.ui import window as mw
    from grandmaster.ui.pages import settings_uninstall
    from grandmaster.ui.theme import Theme

    monkeypatch.setattr(mw, "app_data_dir", lambda: tmp_path / "app")

    def build(kind):
        monkeypatch.setattr(settings_uninstall, "how_installed", lambda: kind)
        s = Settings(data_dir=str(tmp_path / "data"), auto_update_data=False, auto_update_app=False, ocr_backend="none")
        s.save = lambda *a, **k: None
        window = mw.MainWindow(Controller(s), None, Theme.create())
        part = window.settings_page.uninstall
        part.window = window  # 留着，不然窗口马上被回收
        return part

    return build


def test_asks_before_uninstalling(section):
    part, asked = section("setup"), []
    part.requested.connect(asked.append)
    assert not part.btn_start.isHidden() and part.btn_yes.isHidden()
    part.btn_start.click()
    assert asked == [] and part.btn_start.isHidden() and not part.btn_yes.isHidden()
    part.btn_no.click()
    assert asked == [] and not part.btn_start.isHidden() and part.btn_yes.isHidden()
    part.btn_start.click()
    part.btn_yes.click()
    assert asked == [False]  # 默认留着设置和记录


def test_choosing_to_remove_records_asks_again(section):
    part, asked = section("setup"), []
    part.requested.connect(asked.append)
    part.btn_start.click()
    part.remove_data.setChecked(True)
    assert part.btn_yes.isHidden()  # 上一句问的是另一回事，要重新点
    part.btn_start.click()
    assert "找不回来" in part.sure.text()
    part.btn_yes.click()
    assert asked == [True]


def test_no_uninstall_button_without_an_installer(section):
    assert section("portable").form is not None and not hasattr(section("portable"), "btn_start")
    assert section("").form is None  # 从源码运行，整组不显示
