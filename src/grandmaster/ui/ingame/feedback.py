"""按热键存了一份记录以后，在当时的窗口上说一声，过几秒自己收起。没有它不知道按没按上。"""

from __future__ import annotations

from PySide6.QtCore import QTimer

from grandmaster.geometry import Rect
from grandmaster.services.feedback import Feedback
from grandmaster.ui.ingame.panel import HudPanel, inside_rect
from grandmaster.ui.ingame.passthrough import PassthroughWindow, locate
from grandmaster.ui.theme import Theme

SHOW_MS = 2500
SAVED = "画面和状态存好了"
LATER = "打完在「设置 → 出错记录」里打包"


class FeedbackHud(HudPanel):
    WIDTH = 300

    def __init__(self, feedback: Feedback, theme: Theme) -> None:
        super().__init__(theme)
        self.feedback = feedback
        self.title.setText("出错记录")
        self.said = self._label("row-title", "ink")
        self.later = self._label("note", "ink-2")
        self.later.setText(LATER)
        self.lay.addWidget(self.said)
        self.lay.addWidget(self.later)
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.setInterval(SHOW_MS)
        self._timer.timeout.connect(self.hide)
        feedback.captured.connect(self.say)

    def say(self, window: Rect) -> None:
        self.said.setText(self.feedback.message or SAVED)
        self.setGeometry(inside_rect(locate(window)[0], self.fitted(), 0.06, 16))
        self.show()
        self.update()
        self._timer.start()

    def windows(self) -> tuple[PassthroughWindow, ...]:
        return (self,)
