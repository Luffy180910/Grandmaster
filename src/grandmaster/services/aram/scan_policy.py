"""什么时候看屏幕。只有规则，不碰 Qt、线程和屏幕，方便单独测试和调整。

看一眼只截卡名那一条、比较亮暗，几毫秒，所以整局都可以看着，不用猜三选一什么时候出现：

- ``close``  开局 150 秒内、阵亡时、卡片正显示时、手动识别后的 20 秒：每 0.1 秒看一眼
- ``watch``  其余时间：每 0.3 秒看一眼
- ``off``    不在对局中、不是海克斯大乱斗、关掉了自动识别

标准位置上没有卡时，``close`` 状态下每 1.5 秒在更大的区域里找一次（窗口比例或界面缩放不同时用得上）。
"""

from __future__ import annotations

from dataclasses import dataclass

TICK_MS = 50  # 多久检查一次该不该看
CLOSE_GAP_S = 0.1
WATCH_GAP_S = 0.3
DEEP_GAP_S = 1.5
START_WINDOW_S = 150  # 开局第一次三选一
MANUAL_BOOST_S = 20  # 手动识别之后多看一会儿


@dataclass(frozen=True)
class ScanContext:
    enabled: bool  # 打开了自动识别，并且 OCR 可用
    playing: bool  # 正在打海克斯大乱斗
    cards_shown: bool  # 当前有识别到的卡片
    boosted: bool  # 刚手动识别过
    has_live: bool  # 拿得到游戏内数据
    is_dead: bool = False
    game_time: float = 0.0


def scan_mode(ctx: ScanContext) -> str:
    if not ctx.enabled or not ctx.playing:
        return "off"
    if ctx.cards_shown or ctx.boosted or not ctx.has_live:
        return "close"
    return "close" if ctx.is_dead or ctx.game_time < START_WINDOW_S else "watch"


def is_due(mode: str, now: float, last_start: float, last_ms: float) -> bool:
    """到了该看的时候没有。机器慢、上一次花得久时多歇一会儿，不把一个核占满。"""
    if mode == "off":
        return False
    gap = CLOSE_GAP_S if mode == "close" else WATCH_GAP_S
    return now - last_start >= max(gap, last_ms / 1000 * 2) - 0.005  # 定时器会差几毫秒，别因此多等一格


def wants_deep(mode: str, cards_shown: bool, now: float, last_deep: float) -> bool:
    return mode == "close" and not cards_shown and now - last_deep >= DEEP_GAP_S
