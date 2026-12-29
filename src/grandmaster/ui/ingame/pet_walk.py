"""桌宠走到哪：哪里能站、下一步去哪、什么时候钻进地里换个地方。只有规则，不碰 Qt。

位置都按 1920×1080 的画面量：游戏界面跟着窗口等比缩放。云顶窗口更宽时，两个下角跟着窗口的边走；
大乱斗时贴着右侧小地图上方走动，不压技能栏、聊天框和小地图。
"""

from __future__ import annotations

import math
import random
from dataclasses import dataclass

# 照国服 S19 的画面量的（2026-12-26）：底下的商店从哪开始，左右各离窗口的边多远。不同的画面差十几个像素，取窄的
SHOP_TOP, SHOP_LEFT, SHOP_RIGHT = 868, 262, 408
SIDE = 250  # 左边的装备和羁绊、右边的玩家列表，各占多宽
HEAD = 130  # 头顶上要留给回合条和气泡的
EDGE = 12  # 脚离窗口底边多远
ARAM_MAP_CLEAR = 360  # 大乱斗右下角小地图与计分板留空

SPEED = 55  # 一秒走多远
STRIDE = 10  # 走多远换一只脚
REST_S = (1.5, 6.0)  # 走到以后歇多久
SINK_S = 0.45  # 钻进地里、钻出来各要多久
DIG = 0.5  # 想去的地方走不过去时，有多大机会从地里钻过去，不钻就在原来那块接着走
STEP = (60, 700)  # 一次最少、最多走多远


@dataclass(frozen=True)
class Area:
    """脚底中间能站的一块地方。"""

    left: float
    top: float
    right: float
    bottom: float

    def holds(self, x: float, y: float) -> bool:
        return self.left <= x <= self.right and self.top <= y <= self.bottom

    def nearest(self, x: float, y: float) -> tuple[float, float]:
        return min(max(x, self.left), self.right), min(max(y, self.top), self.bottom)


@dataclass(frozen=True)
class Ground:
    """能站的几块地方，和走路时不能穿过去的一块（云顶商店）。"""

    areas: tuple[Area, ...]
    wall: Area
    width: float  # 窗口多宽

    def room(self, x: float, y: float) -> tuple[float, float]:
        """站在这里说话，气泡左右能伸到哪：在两个下角时不伸到商店上面。"""
        if y < self.wall.top:
            return 0.0, self.width
        return (0.0, SHOP_LEFT) if x <= self.wall.left else (self.width - SHOP_RIGHT, self.width)

    def clear(self, a: tuple[float, float], b: tuple[float, float]) -> bool:
        """从 a 直着走到 b，碰不碰得到禁区。"""
        start, end, w = 0.0, 1.0, self.wall
        if w.left >= w.right or w.top >= w.bottom:
            return True
        for p, q, low, high in ((a[0], b[0], w.left, w.right), (a[1], b[1], w.top, w.bottom)):
            if p == q:
                if not low <= p <= high:
                    return True
                continue
            t, u = sorted(((low - p) / (q - p), (high - p) / (q - p)))
            start, end = max(start, t), min(end, u)
        return start > end


def ground(place: str, width: float, height: float, body: tuple[float, float]) -> Ground:
    """place：free 自由走 | shop 沿着商店上沿 | corners 只在两个下角 | aram 大乱斗右侧小地图上方。"""
    half, tall = body[0] / 2, body[1]
    if place == "aram":
        no_wall = Area(0.0, height + 10.0, 0.0, height + 10.0)
        right = max(half, width - half - EDGE)
        left = max(half, right - 120)
        top = min(height - tall, HEAD + tall + 40)
        bottom = max(top, height - ARAM_MAP_CLEAR)
        return Ground((Area(left, top, right, bottom),), no_wall, width)
    left, right, floor = SHOP_LEFT - half, width - SHOP_RIGHT + half, height - EDGE  # 脚站到这两条线中间，身子就压到商店了
    top = height - (1080 - SHOP_TOP)
    wall = Area(left, top + 1, right, height + 1)
    if place == "shop":
        return Ground((Area(left + 2 * half, top, right - 2 * half, top),), wall, width)
    high = floor if place == "corners" else top + tall / 2  # 只在下角时贴着底边走
    corners = (Area(half, high, left - 1, floor), Area(right + 1, high, width - half, floor))
    if place == "corners":
        return Ground(corners, wall, width)
    return Ground((Area(SIDE + half, HEAD + tall, width - SIDE - half, top), *corners), wall, width)


class Walker:
    """现在站在哪、朝哪边、第几步。隔一会儿叫一次 ``tick``。"""

    def __init__(self, rng: random.Random | None = None) -> None:
        self._rng = rng or random.Random()
        self.x = self.y = 0.0
        self.turn = 1  # 1 朝右，-1 朝左
        self.step = 0  # 迈了几步
        self.sunk = 1.0  # 沉进地里多少：0 站在地上，1 整个在下面，看不见
        self.mode = "away"  # away 不在 | up 钻出来 | rest 站着 | walk 在走 | down 钻进去
        self._ground: Ground | None = None
        self._goal = (0.0, 0.0)
        self._exit: Area | None = None  # 钻进去以后从哪块地方出来
        self._wait = self._went = 0.0
        self._leaving = False

    @property
    def here(self) -> tuple[float, float]:
        return self.x, self.y

    @property
    def room(self) -> tuple[float, float]:
        return self._ground.room(*self.here)

    def set_ground(self, g: Ground) -> None:
        """窗口大小或者走哪里变了。站的地方不能待了，就挪到最近能站的。"""
        if g == self._ground:
            return
        self._ground = g
        if self.mode != "away" and not any(a.holds(*self.here) for a in g.areas):
            self.x, self.y = min((a.nearest(*self.here) for a in g.areas), key=lambda p: math.dist(p, self.here))
        if self.mode == "walk":
            self._rest()

    def enter(self) -> None:
        """从最后一块地方钻出来：有下角的话就是右下角。"""
        self._leaving = False
        self._appear(self._ground.areas[-1])

    def leave(self) -> None:
        if self.mode != "away":
            self.mode, self._leaving = "down", True

    def hold(self, seconds: float) -> None:
        """站住这么久，说话或开菜单时用。正钻着的钻完再站。"""
        if self.mode == "walk":
            self.mode = "rest"
        self._wait = max(seconds, self._wait if self.mode == "rest" else 0.0)

    def tick(self, seconds: float) -> None:
        if self.mode == "up":
            self.sunk = max(0.0, self.sunk - seconds / SINK_S)
            if not self.sunk:
                self.mode = "rest"
        elif self.mode == "down":
            self.sunk = min(1.0, self.sunk + seconds / SINK_S)
            if self.sunk >= 1:
                self._under()
        elif self.mode == "rest":
            self._wait -= seconds
            if self._wait <= 0:
                self._go()
        elif self.mode == "walk":
            far, move = math.dist(self.here, self._goal), SPEED * seconds
            if far <= move:
                self.x, self.y = self._goal
                self._rest()
                return
            self.x += (self._goal[0] - self.x) * move / far
            self.y += (self._goal[1] - self.y) * move / far
            self._went += move
            self.step = int(self._went // STRIDE)

    def settle(self) -> None:
        """不让动的时候（系统里关了动画）：直接到最后的样子，站着不走。"""
        if self.mode == "down":
            self._under()
        if self.mode != "away":
            self.mode, self.sunk = "rest", 0.0

    # ------------------------------------------------------------------ 下一步
    def _rest(self) -> None:
        self.mode, self._wait = "rest", self._rng.uniform(*REST_S)

    def _under(self) -> None:
        """整个钻进去了：该走的走，不然从另一块地方出来。"""
        self.sunk = 1.0
        if self._leaving:
            self.mode = "away"
        else:
            self._appear(self._exit if self._exit in self._ground.areas else self._ground.areas[-1])

    def _appear(self, area: Area) -> None:
        self.x, self.y = self._spot(area)
        self.mode, self.sunk, self._wait = "up", 1.0, self._rng.uniform(*REST_S)

    def _spot(self, area: Area) -> tuple[float, float]:
        return self._rng.uniform(area.left, area.right), self._rng.uniform(area.top, area.bottom)

    def _go(self) -> None:
        """挑下一个地方，大的那块去得多。"""
        areas = self._ground.areas
        area = self._rng.choices(areas, [max(1.0, a.right - a.left + a.bottom - a.top) for a in areas])[0]
        goal = self._find(area)
        if goal is None and not area.holds(*self.here):
            if self._rng.random() < DIG:
                self.mode, self._exit = "down", area
                return
            goal = next((self._find(a) for a in areas if a.holds(*self.here)), None)
        if goal is None:
            self._rest()
            return
        self._goal, self.mode = goal, "walk"
        self.turn = 1 if goal[0] >= self.x else -1

    def _find(self, area: Area) -> tuple[float, float] | None:
        """这一块里随便一个走得过去、不太近也不太远的地方。"""
        spots = (self._spot(area) for _ in range(12))
        return next((s for s in spots if STEP[0] <= math.dist(self.here, s) <= STEP[1] and self._ground.clear(self.here, s)), None)
