"""路飞桌宠的显示窗口与气泡：平时半透明，说话时清晰，按住菜单键呼出互动时完全实色，鼠标指着时更淡。"""

from __future__ import annotations

from dataclasses import dataclass
from math import ceil

from PySide6.QtCore import QPointF, QRectF
from PySide6.QtGui import QColor, QFontMetrics, QImage, QPainter

from grandmaster.ui.ingame.passthrough import PassthroughWindow
from grandmaster.ui.ingame.pet_art import Art
from grandmaster.ui.theme import Theme
from grandmaster.ui.theme.shapes import block, frame
from grandmaster.ui.widgets.prose import line_height

ROOM, JUMP, FOOT = 3, 2, 2  # 窗口比它左右各宽几格、上面高几格、脚下多几格
IDLE_OPACITY = 0.38  # 大部分时候半透明，既看得到陪伴又不挡画面
TALK_OPACITY = 0.88  # 说话或执行动作反馈时更清楚
ACTIVE_OPACITY = 1.0  # 按住菜单键互动时完全实色
FAINT = 0.18  # 非互动态鼠标指着时更淡
SHADOW, HOLE = QColor(0, 0, 0, 80), QColor(16, 16, 15, 225)
PAD_X, PAD_Y, GAP = 11, 7, 6  # 气泡里面留的空，和它离头顶多远


@dataclass(frozen=True)
class Pose:
    """这一刻的样子。"""

    picture: str = "stand"
    gold: int = 0
    hp: int = 100
    left: bool = False
    dx: int = 0  # 往右、往上挪几格
    up: int = 0
    sunk: float = 0.0  # 沉进地里多少
    faint: bool = False
    talking: bool = False  # 正开口说话或刚响应动作
    active: bool = False  # 按住菜单键呼出互动中

    @property
    def opacity(self) -> float:
        if self.active:
            return ACTIVE_OPACITY
        if self.faint:
            return FAINT
        return TALK_OPACITY if self.talking else IDLE_OPACITY


class PetWindow(PassthroughWindow):
    """桌宠自己。窗口刚好包住它，跟着它走。"""

    def __init__(self, art: Art) -> None:
        super().__init__()
        self.art, self.pose = art, Pose()
        self.set_cell(3.0)

    def set_cell(self, cell: float) -> None:
        """一格有多大（界面坐标，屏幕缩放不是整数时带小数）。"""
        self.cell = cell
        self.feet = QPointF((ROOM + self.art.w / 2) * cell, (JUMP + self.art.h) * cell)  # 脚底中间在窗口里的哪里
        self.setFixedSize(ceil((self.art.w + 2 * ROOM) * cell), ceil((JUMP + self.art.h + FOOT) * cell))

    def set_pose(self, pose: Pose) -> None:
        if pose != self.pose:
            self.pose = pose
            self.update()

    def paintEvent(self, event) -> None:
        art, pose, k, floor = self.art, self.pose, self.cell, self.feet.y()
        p = QPainter(self)
        p.setOpacity(pose.opacity)

        def row(y: int, cells: int, color: QColor) -> None:
            cells += (cells - art.w) % 2  # 和身子一样是单数或双数，两边才对称、正好压在格子上
            block(p, self.feet.x() - cells / 2 * k, floor + y * k, cells * k, k, color)

        if pose.sunk:
            for y, cells in ((-1, art.w * 3 // 4), (0, art.w + 2), (1, art.w * 3 // 4)):
                row(y, cells, HOLE)
            p.setClipRect(QRectF(0, 0, self.width(), floor))
        else:
            row(0, art.w * 2 // 3 - 2 * pose.up, SHADOW)
        down = round(pose.sunk * art.h) - pose.up
        p.setRenderHint(QPainter.SmoothPixmapTransform, False)
        p.drawImage(QRectF((ROOM + pose.dx) * k, (JUMP + down) * k, art.w * k, art.h * k),
                    art.draw(pose.picture, pose.gold, pose.hp, pose.left))
        p.end()


def in_two(text: str, most: int = 13) -> list[str]:
    """长一点的在逗号后面折成两行，两行尽量一样长。"""
    cuts = [i + 1 for i, c in enumerate(text) if c == "，"]
    if len(text) <= most or not cuts:
        return [text]
    cut = min(cuts, key=lambda i: abs(i - len(text) / 2))
    return [text[:cut], text[cut:]]


class Bubble(PassthroughWindow):
    """它说的话，一两行。"""

    def __init__(self, theme: Theme) -> None:
        super().__init__()
        self.theme = theme  # 叠在画面上用的那份，始终是深色
        self.lines: list[str] = []
        self.faint = False
        self._font = theme.font("note")

    def say(self, text: str, px: int) -> None:
        self.lines, self._font = in_two(text), self.theme.font("note", px)
        fm = QFontMetrics(self._font)
        self.setFixedSize(max(fm.horizontalAdvance(line) for line in self.lines) + 2 * PAD_X + 1,
                          len(self.lines) * line_height(self._font) + 2 * PAD_Y)
        self.update()

    def set_faint(self, faint: bool) -> None:
        if faint != self.faint:
            self.faint = faint
            self.update()

    def paintEvent(self, event) -> None:
        p = QPainter(self)
        p.setOpacity(FAINT if self.faint else 1.0)
        box = QRectF(self.rect())
        p.fillRect(box, self.theme.color("bg", 242))
        frame(p, box, self.theme.color("line"))
        p.setFont(self._font)
        p.setPen(self.theme.color("ink"))
        high = (self.height() - 2 * PAD_Y) / max(1, len(self.lines))
        for i, line in enumerate(self.lines):
            p.drawText(QRectF(PAD_X, PAD_Y + i * high, self.width() - PAD_X, high), line)
        p.end()


def pil_to_qimage(img) -> QImage | None:
    """把 PIL 图片转成 Qt 图像以便写入剪贴板。"""
    if img is None:
        return None
    rgb = img.convert("RGBA")
    data = rgb.tobytes("raw", "RGBA")
    return QImage(data, rgb.width, rgb.height, rgb.width * 4, QImage.Format_RGBA8888).copy()
