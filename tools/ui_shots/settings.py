"""设置页的每一组。"""

from __future__ import annotations

import time
from pathlib import Path

from grandmaster.data.feedback.reports import Report, Reports
from ui_shots.stage import Stage


def shoot(stage: Stage) -> None:
    page = stage.window.settings_page
    page.chat.enabled.setChecked(True)
    stage.shot("6-settings-chat", page)
    page.chat.enabled.setChecked(False)
    for key in page.groups:
        page.show_group(key)
        stage.shot(f"6-settings-{key}", page)


def made_up_reports(folder: Path) -> None:
    """记下的几个问题：写了说明的、没写的、传过的。"""
    store = Reports(folder)
    for i, (where, note, sent) in enumerate((
            ("大乱斗游戏中", "第二张卡认成了别的，画面上是尖端发明家", 0.0), ("大乱斗选人中", "", 0.0),
            ("开着云顶", "桌宠走到商店上面以后不动了", 1.0))):
        name = f"20261226-19{30 - i * 7}00"
        store.path(name).mkdir(parents=True)
        store.put(Report(name, time.mktime(time.strptime(name, "%Y%m%d-%H%M%S")), where, note, sent))
