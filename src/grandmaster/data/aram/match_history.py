"""英雄联盟客户端给的战绩原文怎么读。自己的战绩、同一局里别人最近的战绩，都从这里走。"""

from __future__ import annotations

from typing import Any, Iterable

from grandmaster.config import MAYHEM_GAME_MODE, MAYHEM_QUEUE_IDS


def whole(value: Any) -> int:
    """整数；看不懂的当作 0。"""
    try:
        return int(value)
    except (TypeError, ValueError, OverflowError):
        return 0


def dicts(value: Any) -> list[dict]:
    """列表里的每一条；不是列表、不是一条一条的都丢掉。"""
    return [v for v in value if isinstance(v, dict)] if isinstance(value, list) else []


def history_rows(payload: Any) -> list[dict]:
    """战绩接口的原文 → 一局一条，什么模式都有。"""
    games = payload.get("games") if isinstance(payload, dict) else None
    return [g for g in dicts(games.get("games") if isinstance(games, dict) else games) if whole(g.get("gameId")) > 0]


def started(row: dict) -> float:
    """什么时候开始的，秒。"""
    return whole(row.get("gameCreation")) / 1000


def is_mayhem(row: dict, queues: Iterable[int] = MAYHEM_QUEUE_IDS) -> bool:
    return row.get("gameMode") == MAYHEM_GAME_MODE or row.get("queueId") in set(queues)


def person(row: dict, puuid: str) -> dict | None:
    """这一局里的某个人。战绩列表里通常只有他一个，单独查一局时十个人都在。"""
    people = dicts(row.get("participants"))
    if len(people) == 1:
        return people[0]
    number = next((i.get("participantId") for i in dicts(row.get("participantIdentities"))
                   if isinstance(i.get("player"), dict) and i["player"].get("puuid") == puuid), None)
    return next((p for p in people if number is not None and p.get("participantId") == number), None)


def finished(row: dict, puuid: str) -> dict | None:
    """他在这一局里的那一份，里面一定有英雄和输赢。重开的、中断的、看不懂的返回 None。"""
    who = person(row, puuid)
    stats = who.get("stats") if who else None
    if not isinstance(stats, dict) or not isinstance(stats.get("win"), bool) or whole(who.get("championId")) <= 0:
        return None
    if stats.get("gameEndedInEarlySurrender") or str(row.get("endOfGameResult") or "").startswith("Abort"):
        return None
    return who
