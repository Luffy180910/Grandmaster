"""同一局里的队友和对手最近打过的对局：每局只留用了什么英雄、输赢和杀人数。

只在内存里用，离开这一局就丢掉，不写进文件（AGENTS.md 第 3 节第 2 条）。
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Iterable

from grandmaster import MAYHEM_QUEUE_IDS
from grandmaster.data.aram.match_history import finished, history_rows, is_mayhem, started, whole


@dataclass(frozen=True)
class Played:
    champion: int
    win: bool
    kills: int
    deaths: int
    assists: int
    mayhem: bool  # 是海斗，还是别的模式


def recent_games(payload: Any, puuid: str, queues: Iterable[int] = MAYHEM_QUEUE_IDS) -> tuple[Played, ...]:
    """战绩接口的原文 → 他打过的对局，新的在前。"""
    out = []
    for row in sorted(history_rows(payload), key=started, reverse=True):
        who = finished(row, puuid)
        if who is not None:
            stats = who["stats"]
            out.append(Played(whole(who["championId"]), stats["win"], whole(stats.get("kills")),
                              whole(stats.get("deaths")), whole(stats.get("assists")), is_mayhem(row, queues)))
    return tuple(out)
