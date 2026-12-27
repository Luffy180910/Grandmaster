"""云顶界面测试共用：切到云顶、看页面上列了什么。"""

from tests.helpers import wait_for


def open_tft(w) -> None:
    """点侧栏切到云顶，等资料和统计读进来。"""
    w.sidebar.game_mode.buttons["tft"].click()
    assert wait_for(lambda: w.c.tft.stats is not None)


def tags(page) -> list[tuple[str, ...]]:
    """每一组左边的标签：档位或组名，加下面几行小字。"""
    from grandmaster.ui.widgets.tft.table import GroupLabel

    boxes = [page.groups.itemAt(i).widget() for i in range(page.groups.count())]
    return [(tag.tier or tag.title, *tag.lines) for box in boxes for tag in box.findChildren(GroupLabel)]


def texts(page) -> list[str]:
    from PySide6.QtWidgets import QLabel

    return [x.text() for x in page.findChildren(QLabel)]
