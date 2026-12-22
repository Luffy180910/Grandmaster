"""各页面共用的东西：控制器、主题、图标，以及保存设置。"""

from __future__ import annotations

from dataclasses import dataclass

from hexaram.config import Settings
from hexaram.services.controller import Controller
from hexaram.ui.icons import IconCache
from hexaram.ui.theme import Theme


@dataclass(frozen=True)
class UiContext:
    controller: Controller
    theme: Theme
    icons: IconCache

    @property
    def settings(self) -> Settings:
        return self.controller.settings

    def save(self, key: str, value) -> None:
        """改一项设置并写到文件。"""
        setattr(self.settings, key, value)
        self.settings.save()
