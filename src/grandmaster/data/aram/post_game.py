"""刚打完的一局：十个人各打成什么样。结算画面和战绩里都有，两种原文读成同一个样子。

只留算评价要用的数字。玩家的名字和编号读到就丢，界面上只写英雄；只在内存里用，下一局开始就清掉
（AGENTS.md 第 3 节第 2 条）。
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from grandmaster.data.aram.match_history import dicts, finished, person, whole

SHORTEST_S = 300  # 比这还短的，多半是重开或者一开局就投降了


class NotPlayedOut(Exception):
    """重开的、中断的、一开局就结束的，没什么可评的。"""


@dataclass(frozen=True)
class Fighter:
    champion: int
    ally: bool  # 和我一边
    me: bool
    kills: int
    deaths: int
    assists: int
    damage: int  # 对英雄造成的伤害
    taken: int  # 承受的伤害
    blocked: int  # 被护甲、魔抗减掉的伤害
    heal: int  # 治疗量，给自己的也算
    control: int  # 控制了对面多少秒
    items: tuple[int, ...]
    penta: bool = False  # 拿过五杀
    away: bool = False  # 退出了游戏，或者被判挂机。战绩里看不出来


@dataclass(frozen=True)
class Battle:
    id: int
    won: bool
    fighters: tuple[Fighter, ...]


def _flag(value: Any) -> bool:
    return value is True or whole(value) > 0


def _too_short(seconds: Any) -> bool:
    return 0 < whole(seconds) < SHORTEST_S  # 没写多久的不算短


def _whole_battle(game_id: int, won: bool, fighters: list[Fighter]) -> Battle | None:
    """两边的人都在、几项主要的数都读到了才算数。客户端换过字段的名字，读不到的会全是 0，那样评出来是乱的。"""
    sides = [sum(f.ally == ally for f in fighters) for ally in (True, False)]
    ok = (game_id > 0 and min(sides) >= 3 and all(f.champion > 0 for f in fighters)
          and all(any(getattr(f, key) for f in fighters) for key in ("kills", "deaths", "damage", "taken")))
    return Battle(game_id, won, tuple(fighters)) if ok else None


def from_screen(payload: Any) -> Battle | None:
    """客户端结算画面的数据。看不懂的返回 None。"""
    if not isinstance(payload, dict):
        return None
    if payload.get("gameEndedInEarlySurrender") or _too_short(payload.get("gameLength")):
        raise NotPlayedOut
    teams = dicts(payload.get("teams"))
    mine = next((t for t in teams if any(_flag(p.get("isLocalPlayer")) for p in dicts(t.get("players")))), None)
    if mine is None or not isinstance(mine.get("isWinningTeam"), bool):
        return None
    fighters = []
    for team in teams:
        for one in dicts(team.get("players")):
            s = one.get("stats") if isinstance(one.get("stats"), dict) else {}
            fighters.append(Fighter(
                whole(one.get("championId")), team is mine, _flag(one.get("isLocalPlayer")),
                *(whole(s.get(key)) for key in (
                    "CHAMPIONS_KILLED", "NUM_DEATHS", "ASSISTS", "TOTAL_DAMAGE_DEALT_TO_CHAMPIONS", "TOTAL_DAMAGE_TAKEN",
                    "TOTAL_DAMAGE_SELF_MITIGATED", "TOTAL_HEAL", "TIME_CCING_OTHERS")),
                tuple(i for i in map(whole, one.get("items") or ()) if i > 0),
                whole(s.get("LARGEST_MULTI_KILL")) >= 5,
                _flag(one.get("leaver")) or _flag(one.get("wasAfk")) or _flag(s.get("WAS_AFK"))))
    return _whole_battle(whole(payload.get("gameId")), mine["isWinningTeam"], fighters)


def from_history(row: Any, puuid: str) -> Battle | None:
    """战绩里单独查的一局。puuid 是自己的，用来分清哪边是我方。看不懂的返回 None。"""
    me = person(row, puuid) if isinstance(row, dict) else None
    if me is None:
        return None
    if finished(row, puuid) is None or _too_short(row.get("gameDuration")):
        raise NotPlayedOut
    fighters = []
    for one in dicts(row.get("participants")):
        s = one.get("stats") if isinstance(one.get("stats"), dict) else {}
        fighters.append(Fighter(
            whole(one.get("championId")), one.get("teamId") == me.get("teamId"), one is me,
            *(whole(s.get(key)) for key in ("kills", "deaths", "assists", "totalDamageDealtToChampions", "totalDamageTaken",
                                            "damageSelfMitigated", "totalHeal", "timeCCingOthers")),
            tuple(i for i in (whole(s.get(f"item{n}")) for n in range(7)) if i > 0),
            whole(s.get("largestMultiKill")) >= 5))
    return _whole_battle(whole(row.get("gameId")), me["stats"]["win"], fighters)
