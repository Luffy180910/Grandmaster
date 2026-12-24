"""这一局里有谁：选人时的队友，进游戏以后两边的人。

只留查战绩要用的：在哪边、用什么英雄、编号。游戏把谁的名字藏起来了，就不给他的编号：
接口里另有一个打乱过的编号，不要拿它去还原（AGENTS.md 第 3 节第 2 条）。
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any

HIDDEN = "HIDDEN"


@dataclass(frozen=True)
class Seat:
    puuid: str  # 空的不查：名字被藏起来了，或者是电脑玩家
    champion: int  # 还没定下来时是 0
    ally: bool
    hidden: bool = False  # 名字被游戏藏起来了


def _people(value: Any) -> list[dict]:
    return [v for v in value if isinstance(v, dict)] if isinstance(value, list) else []


def _puuid(value: Any) -> str:
    """能拿来查的编号；没有、全是 0、样子不对的都返回空的。"""
    ok = isinstance(value, str) and re.fullmatch(r"[\w-]{1,128}", value, re.ASCII) and value.strip("0-")
    return value if ok else ""


def _champion(person: dict) -> int:
    for key in ("championId", "championPickIntent"):
        value = person.get(key)
        if isinstance(value, int) and value > 0:
            return value
    return 0


def teammates(session: Any) -> tuple[Seat, ...]:
    """选人会话 → 队友，不含自己。选人时看不到对面是谁。"""
    if not isinstance(session, dict):
        return ()
    out = []
    for person in _people(session.get("myTeam")):
        if person.get("cellId") == session.get("localPlayerCellId"):
            continue
        hidden = person.get("nameVisibilityType") == HIDDEN
        out.append(Seat("" if hidden else _puuid(person.get("puuid")), _champion(person), True, hidden))
    return tuple(out)


def both_teams(session: Any, me: str | None) -> tuple[Seat, ...]:
    """对局会话 → 两边的人，不含自己。自己不在里面（观战、还没准备好）时返回空的。"""
    data = session.get("gameData") if isinstance(session, dict) else None
    teams = [_people(data.get(key)) for key in ("teamOne", "teamTwo")] if isinstance(data, dict) else []
    mine = next((t for t in teams if me and any(p.get("puuid") == me for p in t)), None)
    if mine is None:
        return ()
    return tuple(Seat(_puuid(p.get("puuid")), _champion(p), team is mine)
                 for team in sorted(teams, key=lambda t: t is not mine) for p in team if p.get("puuid") != me)
