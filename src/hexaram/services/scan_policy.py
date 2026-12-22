"""什么时候截屏识别。只有规则，不碰 Qt、线程和屏幕，方便单独测试和调整。

三选一只在开局和阵亡时出现（7/11/15 级解锁后要等阵亡才能选），所以：

- ``fast``    开局 150 秒内、阵亡时、卡片正显示时、手动识别后的 20 秒：上一次识别完马上开始下一次
- ``idle``    活着、没有卡片：每 3 秒看一眼
- ``normal``  拿不到游戏内数据：按设置里的间隔
- ``off``     不在对局中、不是海克斯大乱斗、关掉了自动识别
"""

from __future__ import annotations

from dataclasses import dataclass

TICK_MS = 100  # 多久检查一次该不该识别
FAST_GAP_S = 0.15  # 连续识别时两次之间至少隔这么久
IDLE_GAP_S = 3.0
START_WINDOW_S = 150  # 开局第一次三选一
MANUAL_BOOST_S = 20  # 手动识别之后连续看一会儿
FULL_SCAN_EVERY = 6  # 只看卡名那一条时，每隔几次做一次完整识别
MISSES_TO_CLEAR = 2  # 完整识别连续几次没有卡片，才算已经选完关掉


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
    if ctx.cards_shown or ctx.boosted:
        return "fast"
    if not ctx.has_live:
        return "normal"
    if ctx.is_dead or ctx.game_time < START_WINDOW_S:
        return "fast"
    return "idle"


def is_due(mode: str, now: float, last_start: float, last_end: float, last_ms: float, normal_gap_s: float) -> bool:
    """到了该识别的时候没有。"""
    if mode == "off":
        return False
    if mode == "fast":
        # 机器慢、识别耗时长时多歇一会儿，不把一个核占满
        return now - last_end >= max(FAST_GAP_S, last_ms / 1000 * 0.5)
    return now - last_start >= (normal_gap_s if mode == "normal" else IDLE_GAP_S)
