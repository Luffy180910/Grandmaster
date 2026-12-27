"""让旁边退后：鼠标指着（或者用 Tab 走到）一行时，这一行不变，其余的退到很淡。只用在能点开的行上。"""

from __future__ import annotations

from typing import Sequence

from PySide6.QtCore import QEvent, QObject
from PySide6.QtWidgets import QWidget

from grandmaster.ui.theme.motion import DIM, DIM_MS, Tween


class Fader(QObject):
    """管着一组行。行自己画的时候乘上 ``level``。"""

    def __init__(self, owner: QObject) -> None:
        super().__init__(owner)
        self.rows: list[QWidget] = []
        self._from: list[float] = []
        self._hot: QWidget | None = None
        self._tween = Tween(self, DIM_MS, self._step)

    def set_rows(self, rows: Sequence[QWidget]) -> None:
        """换了一批行。旧的要放掉，不然删不掉。"""
        self._tween.stop()
        self._hot = None
        self.rows = list(rows)
        self._from = []
        for row in self.rows:
            row.level = 1.0
            row.installEventFilter(self)

    def eventFilter(self, row: QObject, event: QEvent) -> bool:  # noqa: N802
        if event.type() in (QEvent.Type.Enter, QEvent.Type.FocusIn):
            self._point(row)
        elif event.type() in (QEvent.Type.Leave, QEvent.Type.FocusOut) and row is self._hot:
            self._point(None)
        return False

    def _point(self, row: QObject | None) -> None:
        self._hot = row
        self._from = [r.level for r in self.rows]
        self._tween.go(0.0, 1.0)

    def _step(self, k: float) -> None:
        for row, start in zip(self.rows, self._from):
            end = 1.0 if self._hot in (None, row) else DIM
            level = start + (end - start) * k
            if level != row.level:
                row.level = level
                row.update()
