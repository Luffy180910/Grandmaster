"""判断客户端里现在是哪个模式：大乱斗、云顶，还是别的。

先看游戏内接口的 ``gameMode``（海克斯大乱斗是 ``KIWI``，云顶是 ``TFT``），再看客户端的队列编号；
都拿不到时返回 ``None``，表示「不知道」。
"""

from __future__ import annotations

from typing import Iterable

from grandmaster import MAYHEM_GAME_MODE, MAYHEM_QUEUE_IDS, TFT_QUEUE_IDS

ARAM, TFT, OTHER = "aram", "tft", "other"
MODE_LABELS = {ARAM: "大乱斗", TFT: "云顶", OTHER: "其他模式"}
TFT_GAME_MODE = "TFT"


def detect_mode(game_mode: str | None, queue_id: int | None, aram_queues: Iterable[int] = MAYHEM_QUEUE_IDS,
                tft_queues: Iterable[int] = TFT_QUEUE_IDS) -> str | None:
    gm = (game_mode or "").strip().upper()
    if gm == MAYHEM_GAME_MODE:
        return ARAM
    if gm == TFT_GAME_MODE:
        return TFT
    if queue_id is not None:
        return ARAM if queue_id in set(aram_queues) else TFT if queue_id in set(tft_queues) else OTHER
    return OTHER if gm else None
