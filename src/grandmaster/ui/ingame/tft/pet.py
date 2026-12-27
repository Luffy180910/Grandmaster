"""云顶对局里的桌宠：在游戏画面上走来走去，说几句刚发生的事。

- 跟着读屏走：读到第一个回合号就钻出来；自己出局了，或者好一会儿读不到回合号，就钻回去。它自己不截屏，关掉记录时不出来。
- 云顶不在最前面、正在选海克斯时藏起来。
- 鼠标点不到它；指着它时变淡，看得见后面的东西。截图和录屏里没有它，所以不会挡住要读的数字。

走路在 ``pet_walk``，图在 ``pet_art``，什么时候开口、说哪一句在 ``engine/tft/pet.py``。
"""

from __future__ import annotations

import random
import time
from collections.abc import Callable
from dataclasses import dataclass
from math import ceil

from PySide6.QtCore import QObject, QPoint, QPointF, QRect, QRectF, QTimer
from PySide6.QtGui import QColor, QCursor, QFontMetrics, QGuiApplication, QPainter

from grandmaster.engine.tft.pet import Chatter, Say, last_place
from grandmaster.geometry import Rect
from grandmaster.services.tft.recorder import Look
from grandmaster.ui.ingame.passthrough import PassthroughWindow, locate
from grandmaster.ui.ingame.tft.pet_art import Art
from grandmaster.ui.ingame.tft.pet_walk import Walker, ground
from grandmaster.ui.theme import Theme, motion
from grandmaster.ui.theme.shapes import block, frame
from grandmaster.ui.widgets.prose import line_height

TICK_MS = 70
LOST_S = 3.0  # 读屏停了这么久就藏起来：关掉了记录，或者关掉了云顶
GONE_S = 25.0  # 这么久没读到回合号，就当这一局打完了
FAREWELL_S = 6.0  # 出局以后说完那句再走
MOOD_S = 1.6  # 只换表情、不说话时摆多久
BLINK_S, BLINK_GAP_S = 0.14, (2.5, 6.0)
ROOM, JUMP, FOOT = 3, 2, 2  # 窗口比它左右各宽几格、上面高几格、脚下多几格
# 换表情时怎么动，一下一下的：往右、往上几格。跳得不高，不碰到头顶上的气泡
JIGS = {"happy": ((0, 1), (0, 2), (0, 1), (0, 0)) * 2, "wow": ((0, 1), (0, 2), (0, 2), (0, 1)), "hurt": ((-1, 0), (1, 0)) * 3}
FAINT = 0.25  # 鼠标指着时有多淡
SHADOW, HOLE = QColor(0, 0, 0, 80), QColor(16, 16, 15, 225)
PAD_X, PAD_Y, GAP = 11, 7, 6  # 气泡里面留的空，和它离头顶多远

DEMO_MS = 7000  # 「放出来看看」隔多久说下一句
DEMO: tuple[tuple[str, dict[str, int | str], int, int], ...] = (  # 说哪种话、用到的数字，这时有多少金币、多少血
    ("start", {}, 3, 100), ("rich", {"gold": 52}, 52, 100), ("spent", {"spent": 48, "peak": 52, "gold": 4}, 4, 100),
    ("level", {"level": 7}, 14, 100), ("streak", {"n": 3, "hp": 100}, 34, 100), ("hit", {"lost": 14, "was": 72, "hp": 58}, 21, 58),
    ("below_40", {"hp": 36}, 12, 36), ("below_20", {"hp": 18}, 8, 18), ("out", {"stage": "5-3"}, 0, 0))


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

    def paintEvent(self, event) -> None:  # noqa: N802
        art, pose, k, floor = self.art, self.pose, self.cell, self.feet.y()
        p = QPainter(self)
        p.setOpacity(FAINT if pose.faint else 1.0)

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

    def paintEvent(self, event) -> None:  # noqa: N802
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


class PetHud(QObject):
    """什么时候出来、站在哪、说什么，都在这里接起来。"""

    def __init__(self, controller, theme: Theme, clock: Callable[[], float] = time.time,
                 mouse: Callable[[], QPoint] = QCursor.pos) -> None:
        super().__init__()
        self.s, self.recorder = controller.settings, controller.journal
        self.clock, self.mouse = clock, mouse
        self.pet, self.bubble = PetWindow(Art()), Bubble(theme)
        self.walker, self.chatter = Walker(), Chatter(self.s.tft_pet_talk)
        self._window = QRect()  # 游戏窗口在哪，界面坐标
        self._scale = 1.0  # 1920×1080 里的 1 像素，在界面坐标里多长
        self._placed: tuple | None = None
        self._began = 0.0  # 正陪着哪一局
        self._gold, self._hp = 0, 100
        self._looked = self._numbered = self._ticked = 0.0  # 上次看画面、读到回合号、走一步是什么时候
        self._leave_at = 0.0
        self._mood, self._mood_until, self._talk_until, self._blink_at = "normal", 0.0, 0.0, 0.0
        self._jig: list[tuple[int, int]] = []
        self._show_off: list | None = None  # 「放出来看看」还剩哪几句；没在演示时是 None
        self._timer = QTimer(self)
        self._timer.setInterval(TICK_MS)
        self._timer.timeout.connect(self.tick)
        self._demo = QTimer(self)
        self._demo.setInterval(DEMO_MS)
        self._demo.timeout.connect(self._demo_step)
        self.recorder.seen.connect(self.see)

    # ------------------------------------------------------------------ 看到了什么
    def see(self, look: Look | None) -> None:
        """读屏每看一眼来一次。"""
        if self._show_off is not None:
            if look is None or look.now is None:
                return  # 正在桌面上演示，云顶还开着
            self._end_demo()
        at = self._looked = self.clock()
        if look is None or look.choosing or not self.s.tft_pet:
            self._hide()
            return
        if look.now is not None:
            self._numbered = at
        elif not self._here or at - self._numbered > GONE_S:
            return
        self._locate(look.window)
        if look.now is None:
            say = self.chatter.speak(at)
        elif self._join(look, at):
            say = self.chatter.see(look.began, look.now, at, last_place(self.recorder.journal.games, look.began))
        else:
            return
        self._react(say, at)
        self._show(at)

    def _join(self, look: Look, at: float) -> bool:
        """这一局要不要待着。自己已经出局的不来。"""
        out = look.now.hp == 0
        if look.began != self._began and not out:
            self._began, self._gold, self._hp, self._leave_at = look.began, 0, 100, 0.0
            self.walker.enter()
        elif not self._here:
            if out:
                return False
            self._leave_at = 0.0
            self.walker.enter()
        elif out and not self._leave_at:
            self._leave_at = at + FAREWELL_S
        self._gold = self._gold if look.now.gold is None else look.now.gold
        self._hp = self._hp if look.now.hp is None else look.now.hp
        return True

    @property
    def _here(self) -> bool:
        return self.walker.mode != "away"

    def _react(self, say: Say | None, at: float) -> None:
        """说一句，或者只换个表情。都要站住。"""
        if say is None:
            return
        stay = 2.2 + 0.11 * len(say.text) if say.text else MOOD_S
        if say.text:
            self.bubble.say(say.text, min(30, max(13, round(15 * self._scale))))
            self._talk_until = at + stay
        self._mood, self._mood_until = say.mood, max(at + stay, self._talk_until)
        self._jig = list(JIGS.get(say.mood, ()))
        self.walker.hold(stay + 0.4)

    def apply(self) -> None:
        """设置改了。走哪里下一眼就会换。"""
        self.chatter.talk = self.s.tft_pet_talk
        if not self.s.tft_pet and self._show_off is None:
            self._hide()

    # ------------------------------------------------------------------ 站在哪
    def _locate(self, window: Rect) -> None:
        key = (window, self.s.tft_pet_place)
        if key == self._placed:
            return
        self._placed = key
        self._window, _screen = locate(window)
        dpr = window.width / max(1, self._window.width())
        real = min(window.width / 1920, window.height / 1080)
        cell = self.pet.art.cell(real)
        self._scale = real / dpr
        self.pet.set_cell(cell / dpr)
        body = self.pet.art.w * cell / real, self.pet.art.h * cell / real
        self.walker.set_ground(ground(self.s.tft_pet_place, window.width / real, window.height / real, body))

    def tick(self) -> None:
        at = self.clock()
        passed, self._ticked = min(0.3, max(0.0, at - self._ticked)), at
        if self._show_off is not None:
            self._looked = self._numbered = at
        if at - self._looked > LOST_S:
            self._hide()
            return
        if self._leave_at and at >= self._leave_at or at - self._numbered > GONE_S:
            self.walker.leave()
        if motion.allowed():
            self.walker.tick(passed)
        else:
            self.walker.settle()
            self._jig.clear()
        if not self._here:
            self._hide()
            return
        self._place(at)

    def _place(self, at: float) -> None:
        """把两个窗口摆到现在的位置，换成现在的样子。"""
        w, mouse = self.walker, self.mouse()
        feet = QPointF(self._window.topLeft()) + QPointF(w.x, w.y) * self._scale
        self.pet.move(round(feet.x() - self.pet.feet.x()), round(feet.y() - self.pet.feet.y()))
        dx, up = self._jig.pop(0) if self._jig else (0, 0)
        picture, walk = "stand", self.pet.art.walk
        if w.mode == "walk":
            picture, up = (walk[w.step % len(walk)], 0) if walk else ("stand", w.step % 2)
        elif at < self._mood_until and self._mood != "normal":
            picture = self._mood
        elif motion.allowed() and self._blinks(at):
            picture = "blink"
        self.pet.set_pose(Pose(picture, self._gold, self._hp, w.turn < 0, dx, up, w.sunk, self.pet.geometry().contains(mouse)))
        if at >= self._talk_until or w.sunk > 0.5:  # 钻出来了再开口
            self.bubble.hide()
            return
        head = feet.y() - self.pet.art.h * self.pet.cell - GAP
        left, right = (self._window.left() + x * self._scale for x in w.room)
        x = min(max(feet.x() - self.bubble.width() / 2, left + GAP), right - GAP - self.bubble.width())
        self.bubble.move(round(max(x, self._window.left())), round(max(self._window.top() + GAP, head - self.bubble.height())))
        self.bubble.set_faint(self.bubble.geometry().contains(mouse))
        self.bubble.show()

    def _blinks(self, at: float) -> bool:
        if at >= self._blink_at + BLINK_S:
            self._blink_at = at + random.uniform(*BLINK_GAP_S)
        return at >= self._blink_at

    def _show(self, at: float) -> None:
        if not self._timer.isActive():
            self._ticked = at
            self._timer.start()
            self._place(at)
            self.pet.show()

    def _hide(self) -> None:
        self._timer.stop()
        self.pet.hide()
        self.bubble.hide()
        if self._show_off is not None and not self._here:
            self._end_demo()

    # ------------------------------------------------------------------ 放出来看看
    def demo(self) -> None:
        """不用开云顶，在桌面上走一圈，常说的几种话各说一句。演示时再点一次就从头来。"""
        screen = QGuiApplication.screenAt(self.mouse()) or QGuiApplication.primaryScreen()
        origin, free, k = screen.geometry().topLeft(), screen.availableGeometry(), screen.devicePixelRatio()  # 不走到任务栏上
        self._show_off, self._leave_at = list(DEMO), 0.0
        self._locate(Rect(round(origin.x() + (free.x() - origin.x()) * k), round(origin.y() + (free.y() - origin.y()) * k),
                          round(free.width() * k), round(free.height() * k)))
        self.walker.enter()
        self._demo.start()
        self._demo_step()

    def _demo_step(self) -> None:
        if not self._show_off:
            return
        at = self.clock()
        topic, facts, self._gold, self._hp = self._show_off.pop(0)
        self._react(self.chatter.tell(topic, facts), at)
        if not self._show_off:
            self._leave_at = at + FAREWELL_S
        self._show(at)

    def _end_demo(self) -> None:
        self._show_off, self._leave_at = None, 0.0
        self._began = 0.0  # 演示完再看到对局，重新出来
        self._demo.stop()

    def windows(self) -> tuple[PassthroughWindow, ...]:
        return (self.pet, self.bubble)

    def close(self) -> None:
        self._timer.stop()
        self._demo.stop()
        for w in self.windows():
            w.close()
