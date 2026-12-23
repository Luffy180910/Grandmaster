"""解析找到对局后的确认框 ``/lol-matchmaking/v1/ready-check``。"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class ReadyCheck:
    state: str  # InProgress 是还在等大家确认；EveryoneReady、StrangerNotReady 这些是已经有结果了
    response: str  # 自己点了什么：None 还没点、Accepted、Declined
    elapsed: float = 0.0  # 弹出来多少秒了

    @property
    def waiting(self) -> bool:
        """还在等自己点。"""
        return self.state == "InProgress" and self.response == "None"


def parse_ready_check(data: Any) -> ReadyCheck | None:
    if not isinstance(data, dict):
        return None
    timer = data.get("timer")
    return ReadyCheck(str(data.get("state")), str(data.get("playerResponse")),
                      float(timer) if isinstance(timer, (int, float)) else 0.0)
