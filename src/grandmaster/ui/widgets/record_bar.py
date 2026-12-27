"""战绩页上面那一条：现在读到哪了、重新读、清空。大乱斗和云顶的战绩都有。"""

from __future__ import annotations

from typing import Callable

from PySide6.QtWidgets import QHBoxLayout

from grandmaster.ui.widgets.basic import SureButton, label, link_button


class RecordBar(QHBoxLayout):
    def __init__(self, reload: Callable[[], object], about: str, clear: Callable[[], object]) -> None:
        """about：鼠标停在「重新读战绩」上时的说明。清空以后，客户端里翻不到的那些就找不回来了，所以要点两次。"""
        super().__init__()
        self.setSpacing(18)
        self.state = label("", "faint")
        self.btn_reload = link_button("重新读战绩", reload)
        self.btn_reload.setToolTip(about)
        self.btn_clear = SureButton("清空记录", "再点一次，清空全部记录", clear)
        self.addWidget(self.state)
        self.addStretch(1)
        self.addWidget(self.btn_reload)
        self.addWidget(self.btn_clear)
