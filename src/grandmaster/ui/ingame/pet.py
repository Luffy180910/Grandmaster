"""对局里的路飞桌宠控制器：云顶与大乱斗双模式共用。

- 平时半透明（``IDLE_OPACITY``）且完全点击穿透，不挡画面、不抢焦点；鼠标经过时更淡。
- 按住菜单键（默认 F7）呼出互动菜单：路飞立刻实色站住，鼠标滑到按钮上松开即触发，零点击。
- 截图和录屏里自动排除路飞和菜单（``exclude_from_capture``）。

画图与气泡在 ``pet_view``，走路在 ``pet_walk``，素材在 ``pet_art``，菜单在 ``pet_menu``。
"""

from __future__ import annotations

import random
import time
from collections.abc import Callable, Sequence

from PySide6.QtCore import QObject, QPoint, QPointF, QRect, QTimer
from PySide6.QtGui import QCursor, QGuiApplication

from grandmaster.config import ARAM, TFT
from grandmaster.geometry import Rect
from grandmaster.ui.ingame.passthrough import PassthroughWindow, locate
from grandmaster.ui.ingame.pet_art import Art
from grandmaster.ui.ingame.pet_menu import PetMenu
from grandmaster.ui.ingame.pet_view import (
    ACTIVE_OPACITY,
    FAINT,
    GAP,
    IDLE_OPACITY,
    TALK_OPACITY,
    Bubble,
    PetWindow,
    Pose,
    pil_to_qimage,
)
from grandmaster.ui.ingame.pet_walk import Walker, ground
from grandmaster.ui.theme import Theme, motion

__all__ = ["ACTIVE_OPACITY", "DEMO", "DEMO_MS", "FAINT", "IDLE_OPACITY", "TALK_OPACITY", "Bubble", "PetHud", "PetWindow", "Pose"]

TICK_MS = 70
LOST_S = 3.0  # 读屏停了这么久就藏起来：关掉了记录，或者切走了窗口
GONE_S = 25.0  # 这么久没读到回合号，就当这一局打完了
FAREWELL_S = 6.0  # 出局以后说完那句再走
MOOD_S = 1.6  # 只换表情、不说话时摆多久
BLINK_S, BLINK_GAP_S = 0.14, (2.5, 6.0)
JIGS = {"happy": ((0, 1), (0, 2), (0, 1), (0, 0)) * 2, "wow": ((0, 1), (0, 2), (0, 2), (0, 1)), "hurt": ((-1, 0), (1, 0)) * 3}

DEMO_MS = 7000  # 「放出来看看」隔多久说下一句
DEMO: tuple[tuple[str, dict[str, int | str], int, int], ...] = (  # 说哪种话、用到的数字，这时有多少金币、多少血
    ("start", {}, 3, 100), ("rich", {"gold": 52}, 52, 100), ("spent", {"spent": 48, "peak": 52, "gold": 4}, 4, 100),
    ("level", {"level": 7}, 14, 100), ("streak", {"n": 3, "hp": 100}, 34, 100), ("hit", {"lost": 14, "was": 72, "hp": 58}, 21, 58),
    ("below_40", {"hp": 36}, 12, 36), ("below_20", {"hp": 18}, 8, 18), ("out", {"stage": "5-3"}, 0, 0))


class PetHud(QObject):
    """什么时候出来、站在哪、说什么、按住菜单键怎么呼出功能菜单，都在这里接起来。"""

    def __init__(
        self,
        controller,
        theme: Theme,
        chatter=None,
        last_place_fn: Callable = lambda _games, _began: None,
        augment_groups_fn: Callable[[], Sequence[str]] = tuple,
        clock: Callable[[], float] = time.time,
        mouse: Callable[[], QPoint] = QCursor.pos,
    ) -> None:
        super().__init__()
        self.s = controller.settings
        self.recorder = getattr(controller, "journal", None)
        self.pet_service = getattr(controller, "pet", None)
        self.chatter = chatter
        self._last_place = last_place_fn
        self._augment_groups = augment_groups_fn
        self.clock, self.mouse = clock, mouse
        self.pet, self.bubble = PetWindow(Art()), Bubble(theme)
        self.menu = PetMenu(theme, self.pet_service.point if self.pet_service is not None else (lambda _i: None), mouse)
        self.walker = Walker()
        self._mode = ""  # tft | aram | ""
        self._stage = ""
        self._raw_window: Rect | None = None
        self._window = QRect()
        self._screen = QRect()
        self._scale = 1.0
        self._placed: tuple | None = None
        self._began = 0.0
        self._gold, self._hp = 0, 100
        self._looked = self._numbered = self._ticked = 0.0
        self._leave_at = 0.0
        self._mood, self._mood_until, self._talk_until, self._blink_at = "normal", 0.0, 0.0, 0.0
        self._jig: list[tuple[int, int]] = []
        self._show_off: list | None = None
        self.quiet_match = False
        self._aram_dead = False
        self._timer = QTimer(self)
        self._timer.setInterval(TICK_MS)
        self._timer.timeout.connect(self.tick)
        self._demo = QTimer(self)
        self._demo.setInterval(DEMO_MS)
        self._demo.timeout.connect(self._demo_step)
        if self.recorder is not None:
            self.recorder.seen.connect(self.see)
        if self.pet_service is not None:
            self.pet_service.changed.connect(self._on_menu_changed)
            self.pet_service.screenshotTaken.connect(self._on_screenshot)

    @property
    def current_window_rect(self) -> Rect | None:
        return self._raw_window

    @property
    def current_stage(self) -> str:
        return self._stage if self._mode == TFT else ""

    # ------------------------------------------------------------------ 云顶看到了什么
    def see(self, look) -> None:
        """云顶读屏每看一眼来一次。"""
        if self._show_off is not None:
            if look is None or look.now is None:
                return
            self._end_demo()
        at = self.clock()
        if look is None or look.choosing or not self.s.tft_pet:
            if self.pet_service is not None:
                self.pet_service.set_tft_active(False)
            if self._mode in ("", TFT):
                self._hide()
            return
        self._mode = TFT
        self._looked = at
        if look.now is not None:
            self._numbered = at
            self._stage = look.now.stage
        elif not self._here or at - self._numbered > GONE_S:
            return
        self._locate(look.window, self.s.tft_pet_place)
        if self.pet_service is not None:
            self.pet_service.set_tft_active(True)
        if self.chatter is None:
            say = None
        elif look.now is None:
            say = self.chatter.speak(at)
        elif self._join(look, at):
            games = self.recorder.journal.games if self.recorder is not None else ()
            say = self.chatter.see(look.began, look.now, at, self._last_place(games, look.began))
            if say is None and hasattr(self.chatter, "see_augments"):
                say = self.chatter.see_augments(self._augment_groups(), at)
        else:
            return
        if not self.quiet_match:
            self._react(say, at)
        self._show(at)

    # ------------------------------------------------------------------ 大乱斗联动
    def see_aram(self, window: Rect | None, choosing: bool, in_game: bool, is_dead: bool = False) -> None:
        """大乱斗对局中把路飞放在右侧小地图上方，选海克斯或切窗口时藏起来。"""
        at = self.clock()
        if self._show_off is not None:
            if not (in_game and window is not None):
                return
            self._end_demo()
        if self._mode == TFT and self._timer.isActive() and at - self._looked <= LOST_S:
            return
        if not self.s.aram_pet or not in_game or choosing or window is None:
            if self._mode == ARAM:
                self._hide()
            return
        self._mode = ARAM
        self._looked = self._numbered = at
        self._locate(window, "aram")
        if not self._here:
            self._gold, self._hp, self._leave_at, self.quiet_match = 0, 100, 0.0, False
            self._aram_dead = is_dead
            self.walker.enter()
        elif is_dead and not self._aram_dead:
            self._mood, self._mood_until = "hurt", at + MOOD_S
            self._jig = list(JIGS["hurt"])
        self._aram_dead = is_dead
        self._show(at)

    def _join(self, look, at: float) -> bool:
        out = look.now.hp == 0
        if look.began != self._began and not out:
            self._began, self._gold, self._hp, self._leave_at = look.began, 0, 100, 0.0
            self.quiet_match = False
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

    def _react(self, say, at: float) -> None:
        if say is None:
            return
        stay = 2.2 + 0.11 * len(say.text) if say.text else MOOD_S
        if say.text:
            self.bubble.say(say.text, min(30, max(13, round(15 * self._scale))))
            self._talk_until = at + stay
            if self.pet_service is not None:
                weight = getattr(say, "weight", 2)
                self.pet_service.speak(say.text, weight=weight, urgent=weight >= 3)
        self._mood, self._mood_until = say.mood, max(at + stay, self._talk_until)
        self._jig = list(JIGS.get(say.mood, ()))
        self.walker.hold(stay + 0.4)

    def announce(self, text: str, mood: str = "happy", *, speak: bool = False, weight: int = 2, urgent: bool = False) -> None:
        """响应玩家从路飞菜单触发的操作或高优预警，不受本局气泡静音限制。"""
        at = self.clock()
        stay = 2.0 + 0.1 * len(text)
        self.bubble.say(text, min(30, max(13, round(15 * self._scale))))
        self._talk_until = at + stay
        self._mood, self._mood_until = mood, at + stay
        self._jig = list(JIGS.get(mood, ()))
        if speak and self.pet_service is not None and not self.quiet_match:
            self.pet_service.speak(text, weight=weight, urgent=urgent)
        if self._here:
            self.walker.hold(stay + 0.3)
            self._place(at)

    def toggle_quiet(self) -> bool:
        self.quiet_match = not self.quiet_match
        if self.quiet_match and self.pet_service is not None:
            self.pet_service.voice.clear()
        self.announce("本局先安静了" if self.quiet_match else "好，我继续搭话", mood="normal" if self.quiet_match else "happy")
        return self.quiet_match

    def apply(self) -> None:
        if self.chatter is not None:
            self.chatter.talk = self.s.tft_pet_talk
        if self.pet_service is not None:
            self.pet_service.update_places()
            self.pet_service.sync_voice()
        if self._show_off is None:
            if (self._mode == TFT and not self.s.tft_pet) or (self._mode == ARAM and not self.s.aram_pet):
                self._hide()

    # ------------------------------------------------------------------ 菜单与截图回调
    def _on_menu_changed(self) -> None:
        svc = self.pet_service
        if svc is None:
            return
        if svc.holding and svc.actions:
            screen = self._screen if not self._screen.isEmpty() else (
                QGuiApplication.screenAt(self.mouse()) or QGuiApplication.primaryScreen()
            ).availableGeometry()
            self.menu.open_menu(svc.actions, screen, self.s.pet_key)
            self.menu.show()
            self.menu.update()
            self.bubble.hide()
            if self._here:
                self.walker.hold(1.5)
                self._place(self.clock())
        else:
            self.menu.hide()
            if self._here and self.pet.isVisible():
                self._place(self.clock())

    def _on_screenshot(self, _path, img, where: str, stage: str, error: str) -> None:
        if error:
            self.announce(error, mood="hurt")
            return
        qimg = pil_to_qimage(img)
        if qimg is not None:
            cb = QGuiApplication.clipboard()
            if cb is not None:
                cb.setImage(qimg)
        if where == TFT:
            tag = f"（{stage}）" if stage else ""
            self.announce(f"截好了，已存本局并复制{tag}", mood="happy")
        else:
            self.announce("截好了，已存本地并复制", mood="happy")

    # ------------------------------------------------------------------ 站在哪
    def _locate(self, window: Rect, place: str) -> None:
        key = (window, place)
        if key == self._placed:
            return
        self._placed = key
        self._raw_window = window
        self._window, self._screen = locate(window)
        dpr = window.width / max(1, self._window.width())
        real = min(window.width / 1920, window.height / 1080)
        cell = self.pet.art.cell(real)
        self._scale = real / dpr
        self.pet.set_cell(cell / dpr)
        body = self.pet.art.w * cell / real, self.pet.art.h * cell / real
        self.walker.set_ground(ground(place, window.width / real, window.height / real, body))

    def tick(self) -> None:
        at = self.clock()
        passed, self._ticked = min(0.3, max(0.0, at - self._ticked)), at
        if self._show_off is not None:
            self._looked = self._numbered = at
        if at - self._looked > LOST_S:
            self._hide()
            return
        if self._leave_at and at >= self._leave_at or (self._mode == TFT and at - self._numbered > GONE_S):
            self.walker.leave()
        if self.pet_service and self.pet_service.holding:
            self.walker.hold(0.5)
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
        w, mouse = self.walker, self.mouse()
        active = bool(self.pet_service and self.pet_service.holding)
        feet = QPointF(self._window.topLeft()) + QPointF(w.x, w.y) * self._scale
        self.pet.move(round(feet.x() - self.pet.feet.x()), round(feet.y() - self.pet.feet.y()))
        dx, up = self._jig.pop(0) if self._jig else (0, 0)
        picture, walk = "stand", self.pet.art.walk
        left = mouse.x() < feet.x() if active else w.turn < 0
        if active:
            picture = "wow"
        elif w.mode == "walk":
            picture, up = (walk[w.step % len(walk)], 0) if walk else ("stand", w.step % 2)
        elif at < self._mood_until and self._mood != "normal":
            picture = self._mood
        elif motion.allowed() and self._blinks(at):
            picture = "blink"
        talking = (at < self._talk_until or at < self._mood_until) and not active
        faint = not active and self.pet.geometry().contains(mouse)
        self.pet.set_pose(Pose(picture, self._gold, self._hp, left, dx, up, w.sunk, faint, talking, active))
        if active or at >= self._talk_until or w.sunk > 0.5:
            self.bubble.hide()
            return
        head = feet.y() - self.pet.art.h * self.pet.cell - GAP
        left_x, right_x = (self._window.left() + x * self._scale for x in w.room)
        x = min(max(feet.x() - self.bubble.width() / 2, left_x + GAP), right_x - GAP - self.bubble.width())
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
        if not (self.pet_service and self.pet_service.holding):
            self.menu.hide()
        if self._show_off is not None and not self._here:
            self._end_demo()

    # ------------------------------------------------------------------ 放出来看看
    def demo(self) -> None:
        screen = QGuiApplication.screenAt(self.mouse()) or QGuiApplication.primaryScreen()
        origin, free, k = screen.geometry().topLeft(), screen.availableGeometry(), screen.devicePixelRatio()
        self._show_off, self._leave_at, self._mode = list(DEMO), 0.0, ""
        self._locate(Rect(round(origin.x() + (free.x() - origin.x()) * k), round(origin.y() + (free.y() - origin.y()) * k),
                          round(free.width() * k), round(free.height() * k)), self.s.tft_pet_place)
        if self.pet_service is not None:
            self.pet_service.set_demo(True)
        self.walker.enter()
        self._demo.start()
        self._demo_step()

    def _demo_step(self) -> None:
        if not self._show_off:
            return
        at = self.clock()
        topic, facts, self._gold, self._hp = self._show_off.pop(0)
        if self.chatter is not None:
            self._react(self.chatter.tell(topic, facts), at)
        if not self._show_off:
            self._leave_at = at + FAREWELL_S
        self._show(at)

    def _end_demo(self) -> None:
        self._show_off, self._leave_at = None, 0.0
        self._began = 0.0
        self._demo.stop()
        if self.pet_service is not None:
            self.pet_service.set_demo(False)

    def windows(self) -> tuple[PassthroughWindow, ...]:
        return (self.pet, self.bubble, self.menu)

    def close(self) -> None:
        self._timer.stop()
        self._demo.stop()
        if self.pet_service is not None:
            self.pet_service.set_demo(False)
        for w in self.windows():
            w.close()
