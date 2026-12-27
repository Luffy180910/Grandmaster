"""设置页的每一组。"""

from __future__ import annotations

import time
from pathlib import Path

from grandmaster.data.reports import Report, Reports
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
    """自动存的两份和按热键存的一份。"""
    store = Reports(folder)
    for i, (where, what) in enumerate((
            ("大乱斗游戏中", "有 1 张海克斯没认出来，读到的是：尖瑞发朋家 / 尖端发"), ("大乱斗选人中", "按热键记的"),
            ("开着云顶", "看云顶的画面时出错：ValueError: not enough values to unpack"))):
        name = f"20261226-19{30 - i * 7}00"
        store.add(Report(name, time.mktime(time.strptime(name, "%Y%m%d-%H%M%S")), where, what))
