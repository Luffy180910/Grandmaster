"""设置页：上面选通用、大乱斗、云顶、反馈，下面是那一边的设置。"""

from __future__ import annotations

from PySide6.QtWidgets import QVBoxLayout, QWidget

from grandmaster.config import MODE_NAMES
from grandmaster.ui.context import UiContext
from grandmaster.ui.pages.base import Page
from grandmaster.ui.pages.settings.chat import ChatSettings
from grandmaster.ui.pages.settings.feedback import FeedbackSettings
from grandmaster.ui.pages.settings.group import SettingsGroup, in_row
from grandmaster.ui.pages.settings.look import LookSettings
from grandmaster.ui.pages.settings.matches import MatchSettings
from grandmaster.ui.pages.settings.profile import ProfileSettings
from grandmaster.ui.pages.settings.uninstall import UninstallSettings
from grandmaster.ui.pages.settings.updates import UpdateSettings
from grandmaster.ui.widgets.basic import Segmented

COMMON, FEEDBACK = "common", "feedback"


class SettingsPage(Page):
    def __init__(self, ctx: UiContext, modes: dict[str, SettingsGroup]) -> None:
        """modes：每个模式自己的那一组。"""
        super().__init__(ctx, "设置")
        self.look, self.profile = LookSettings(ctx), ProfileSettings(ctx)
        self.chat, self.updates, self.uninstall = ChatSettings(ctx), UpdateSettings(ctx), UninstallSettings(ctx)
        common = (self.look, self.profile, MatchSettings(ctx), self.chat, self.updates, self.uninstall)
        self.feedback = FeedbackSettings(ctx)
        self.groups: dict[str, QWidget] = {COMMON: _stacked(common), **modes, FEEDBACK: self.feedback}

        self.body.setSpacing(0)
        self.tabs = Segmented([(COMMON, "通用"), *((mode, MODE_NAMES[mode]) for mode in modes), (FEEDBACK, "反馈")], COMMON)
        self.tabs.changed.connect(self.show_group)
        self.body.addLayout(in_row(self.tabs))
        self.body.addSpacing(12)
        for box in self.groups.values():
            self.body.addWidget(box)
        self.body.addStretch(1)
        self.show_group(COMMON)

    def show_group(self, key: str) -> None:
        self.tabs.set_current(key)
        for k, box in self.groups.items():
            box.setVisible(k == key)


def _stacked(groups: tuple[SettingsGroup, ...]) -> QWidget:
    box = QWidget()
    lay = QVBoxLayout(box)
    lay.setContentsMargins(0, 0, 0, 0)
    lay.setSpacing(0)
    for group in groups:
        lay.addWidget(group)
    return box
