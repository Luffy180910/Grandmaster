"""设置「通用」里的「外观」：深浅和强调色。"""

from __future__ import annotations

from PySide6.QtCore import Signal

from grandmaster.ui.context import UiContext
from grandmaster.ui.pages.settings.group import SettingsGroup, in_row
from grandmaster.ui.theme import ACCENTS, MODES
from grandmaster.ui.widgets.basic import Segmented, SwatchButton


class LookSettings(SettingsGroup):
    changed = Signal()

    def __init__(self, ctx: UiContext) -> None:
        super().__init__(ctx)
        form = self.section("外观")
        self.mode_seg = Segmented(list(MODES.items()), self.theme.mode)
        self.mode_seg.changed.connect(self.set_appearance)
        form.row("深浅", in_row(self.mode_seg))
        self.swatches: list[SwatchButton] = []
        for name, color in ACCENTS.items():
            b = SwatchButton(self.theme, color, name)
            b.setChecked(color.lower() == self.s.accent.lower())
            b.clicked.connect(lambda _=False, c=color: self.set_accent(c))
            self.swatches.append(b)
        form.row("强调色", in_row(*self.swatches), spacing=4)

    def set_appearance(self, mode: str) -> None:
        self.ctx.save("appearance", mode)
        self.mode_seg.set_current(mode)
        self.changed.emit()

    def set_accent(self, color: str) -> None:
        for b in self.swatches:
            b.setChecked(b.color == color)
        self.ctx.save("accent", color)
        self.changed.emit()
