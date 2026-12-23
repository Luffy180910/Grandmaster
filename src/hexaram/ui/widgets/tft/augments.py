"""一个海克斯：图标、名字和效果。"""

from __future__ import annotations

from typing import Sequence

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QHBoxLayout, QVBoxLayout, QWidget

from hexaram.data.tft import Augment
from hexaram.ui.icons import IconCache
from hexaram.ui.theme import Theme
from hexaram.ui.widgets.basic import label
from hexaram.ui.widgets.icons import HexIcon

RARITY = {1: "silver", 2: "gold", 3: "prismatic"}


class AugmentCell(QWidget):
    """图标和大乱斗的海克斯一个画法：深色底、稀有度颜色的边框。官方图标是浅色线条，放在浅色底上看不清。"""

    def __init__(self, theme: Theme, icons: IconCache | None, augments: Sequence[Augment]) -> None:
        """augments：效果一模一样的几个，写在一格里；通常只有一个。"""
        super().__init__()
        self.augments = tuple(augments)
        names, first = [a.name for a in augments], self.augments[0]
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(10)
        icon = HexIcon(theme, icons, 46, zoom=1.0)
        icon.set_icon(first.icon, first.name, f"rarity:{RARITY.get(first.tier, 'silver')}")
        lay.addWidget(icon, 0, Qt.AlignTop)
        text = QVBoxLayout()
        text.setContentsMargins(0, 3, 0, 0)
        text.setSpacing(2)
        text.addWidget(label("、".join(names) if len(names) <= 2 else f"{names[0]} 等 {len(names)} 个"))
        text.addWidget(label(first.text, "muted", wrap=True))
        text.addStretch(1)
        lay.addLayout(text, 1)
