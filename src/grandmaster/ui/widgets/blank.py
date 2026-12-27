"""还没有内容可看时：像素路飞站在一片点阵里，待机时随机做些灵动的小动作，旁边一句话说明这里会出现什么。"""

from __future__ import annotations

import random
from dataclasses import dataclass

from PySide6.QtCore import QRectF, Qt, QTimer
from PySide6.QtGui import QColor, QPainter
from PySide6.QtWidgets import QVBoxLayout, QWidget

from grandmaster.ui.theme import Theme, motion
from grandmaster.ui.theme.pixels import LUFFY_H, LUFFY_W, paint_dots, paint_luffy, paint_prop
from grandmaster.ui.theme.shapes import block, fill
from grandmaster.ui.widgets.basic import label

PIXEL = 2  # 路飞一格画多大（32×46 → 64×92）
X, H = 44, 168
IDLE_MIN_MS, IDLE_MAX_MS = 1800, 4200  # 两次待机小动作之间的随机间隔

PROP_COLORS = {
    "sparkle": "#f2b705",
    "note": "#4d74a8",
    "heart": "#e05a6d",
}


@dataclass(frozen=True)
class Frame:
    """待机动作的一帧：持续毫秒、水平/垂直位移（像素）、表情、附带小道具及漂浮高度。"""

    ms: int
    dx: int = 0
    dy: int = 0
    face: str = "normal"
    prop: str = ""
    prop_dy: int = 0


REST = Frame(0)

# 8 种待机小动作：眨眼、连眨、东张西望、开心起跳、兴奋连跳、俏皮眨单眼、哼歌摇摆、小步溜达
ACTIONS: dict[str, tuple[Frame, ...]] = {
    "blink": (
        Frame(130, face="blink"),
    ),
    "double_blink": (
        Frame(100, face="blink"),
        Frame(100, face="normal"),
        Frame(110, face="blink"),
    ),
    "look_around": (
        Frame(420, face="look_left"),
        Frame(140, face="normal"),
        Frame(420, face="look_right"),
        Frame(160, face="normal"),
    ),
    "hop": (
        Frame(80, dy=2, face="happy"),
        Frame(70, dy=-6, face="happy"),
        Frame(110, dy=-13, face="happy", prop="sparkle", prop_dy=-2),
        Frame(80, dy=-9, face="happy", prop="sparkle", prop_dy=-6),
        Frame(70, dy=-2, face="happy"),
        Frame(80, dy=1, face="happy"),
    ),
    "double_hop": (
        Frame(70, dy=2, face="starry"),
        Frame(80, dy=-9, face="starry", prop="sparkle", prop_dy=0),
        Frame(70, dy=0, face="happy"),
        Frame(90, dy=-12, face="starry", prop="sparkle", prop_dy=-5),
        Frame(70, dy=-5, face="happy", prop="sparkle", prop_dy=-8),
        Frame(80, dy=1, face="happy"),
    ),
    "wink": (
        Frame(120, dx=-2, face="wink", prop="heart", prop_dy=0),
        Frame(280, dx=-2, face="wink", prop="heart", prop_dy=-4),
        Frame(240, dx=-1, face="wink", prop="heart", prop_dy=-8),
        Frame(120, dx=0, face="normal"),
    ),
    "hum": (
        Frame(180, dx=-2, dy=-2, face="happy", prop="note", prop_dy=0),
        Frame(160, dx=0, dy=0, face="happy", prop="note", prop_dy=-3),
        Frame(180, dx=2, dy=-2, face="happy", prop="note", prop_dy=-6),
        Frame(160, dx=0, dy=0, face="happy", prop="note", prop_dy=-9),
        Frame(180, dx=-2, dy=-2, face="happy"),
        Frame(140, dx=0, dy=0, face="normal"),
    ),
    "stroll": (
        Frame(120, dx=3, dy=-2, face="look_right"),
        Frame(120, dx=6, dy=0, face="look_right"),
        Frame(120, dx=9, dy=-2, face="look_right"),
        Frame(220, dx=10, dy=0, face="wink", prop="sparkle", prop_dy=-2),
        Frame(120, dx=7, dy=-2, face="look_left"),
        Frame(120, dx=4, dy=0, face="look_left"),
        Frame(120, dx=2, dy=-2, face="look_left"),
    ),
}

ACTION_WEIGHTS: tuple[tuple[str, int], ...] = (
    ("blink", 28),
    ("double_blink", 14),
    ("look_around", 18),
    ("hop", 16),
    ("double_hop", 10),
    ("wink", 14),
    ("hum", 12),
    ("stroll", 10),
)


class Blank(QWidget):
    def __init__(self, theme: Theme, text: str = "", lines: str = "上下") -> None:
        """lines：哪边画线。紧挨着别的分隔线的那边不画。"""
        super().__init__()
        self.theme, self.lines = theme, lines
        self.frame: Frame = REST
        self._action_name = ""
        self._queue: list[Frame] = []
        self._last_action = ""
        self.setMinimumHeight(H)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(X + LUFFY_W * PIXEL + 36, 10, 24, 10)
        self.text = label(text, "muted", wrap=True)
        self.text.setMaximumWidth(420)
        lay.addWidget(self.text)

        self._idle = QTimer(self)
        self._idle.setSingleShot(True)
        self._idle.timeout.connect(self._pick_action)
        self._step = QTimer(self)
        self._step.setSingleShot(True)
        self._step.timeout.connect(self._next_frame)

    def _schedule_idle(self) -> None:
        if motion.allowed() and self.isVisible():
            self._idle.start(random.randint(IDLE_MIN_MS, IDLE_MAX_MS))

    def _pick_action(self) -> None:
        """按权重随机挑一个动作，避免连续两次重复同一个非眨眼动作。"""
        pool = [(k, w) for k, w in ACTION_WEIGHTS if k == "blink" or k != self._last_action]
        names, weights = zip(*pool)
        self.play(random.choices(names, weights=weights, k=1)[0])

    def play(self, name: str) -> None:
        """立即播放指定名称的待机动作。"""
        frames = ACTIONS.get(name)
        if not frames:
            return
        self._idle.stop()
        self._step.stop()
        self._action_name = name
        self._last_action = name
        self._queue = list(frames)
        self._next_frame()

    def _next_frame(self) -> None:
        if not self._queue:
            self.frame = REST
            self._action_name = ""
            self.update()
            self._schedule_idle()
            return
        self.frame = self._queue.pop(0)
        self.update()
        if motion.allowed():
            self._step.start(self.frame.ms)

    def _reset(self) -> None:
        self._idle.stop()
        self._step.stop()
        self._queue.clear()
        self._action_name = ""
        self.frame = REST
        self.update()

    def _luffy_box(self) -> QRectF:
        w, h = LUFFY_W * PIXEL, LUFFY_H * PIXEL
        return QRectF(X + self.frame.dx, (self.height() - h) // 2 + self.frame.dy, w, h)

    def mousePressEvent(self, event) -> None:  # noqa: N802
        if event.button() == Qt.LeftButton and motion.allowed() and self._luffy_box().contains(event.position()):
            self.play("double_hop")
            event.accept()
            return
        super().mousePressEvent(event)

    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        if motion.allowed():
            self._schedule_idle()

    def hideEvent(self, event) -> None:  # noqa: N802
        super().hideEvent(event)
        self._reset()

    def paintEvent(self, event) -> None:  # noqa: N802
        t, w, h = self.theme, self.width(), self.height()
        p = QPainter(self)
        paint_dots(p, t, QRectF(0, 0, w, h))
        for side, y in (("上", 0), ("下", h - 1)):
            if side in self.lines:
                fill(p, 0, y, w, 1, t.color("line-soft"))

        sprite_w, sprite_h = LUFFY_W * PIXEL, LUFFY_H * PIXEL
        base_x = X + self.frame.dx
        base_y = (h - sprite_h) // 2
        # 脚底的细影：起跳时自动缩窄，落地时更贴地
        lift = max(0, -self.frame.dy)
        shadow_w = max(18, 42 - lift * 2)
        shadow_x = base_x + (sprite_w - shadow_w) // 2
        block(p, shadow_x, base_y + sprite_h - 1, shadow_w, 2, t.color("line-soft"))

        outline = t.color("ink-3") if t.mode == "dark" else None  # 头发是黑的，深色外观下不描边就和底色混在一起
        paint_luffy(p, base_x, base_y + self.frame.dy, PIXEL, self.frame.face, outline)

        if self.frame.prop:
            color = QColor(PROP_COLORS.get(self.frame.prop, t.color("accent").name()))
            paint_prop(p, base_x + sprite_w - 4, base_y + self.frame.dy + 6 + self.frame.prop_dy, PIXEL, self.frame.prop, color)
        p.end()
