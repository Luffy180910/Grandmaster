"""打完的一局在客户端里的两种样子：结算画面和战绩详情。字段照真实的样本写，内容是编的。"""

from __future__ import annotations

from tests.data.aram.match_raw import ME

DEALER, FRONT = (3031, 3036, 3006), (3065, 3075, 3047)  # tests/conftest.py 里有的装备：输出装、防御装，各带一双鞋


def person(champion: int, ally: bool, kda=(10, 10, 23), damage=40_000, taken=40_000, blocked=40_000, heal=8_000, control=25,
           items=DEALER, multi=2, me=False, **more) -> dict:
    return dict(champion=champion, ally=ally, kda=kda, damage=damage, taken=taken, blocked=blocked, heal=heal, control=control,
                items=items, multi=multi, me=me, **more)


def ten(**changes) -> list[dict]:
    """十个打得一模一样的人，用的是没量过平时水平的英雄，第一个是自己。changes：``p3=dict(...)`` 改第三个人（从 0 数，前五个是我方）。"""
    people = [person(9001 + i, i < 5, me=i == 0) for i in range(10)]
    for key, change in changes.items():
        people[int(key[1:])].update(change)
    return people


def puuid(i: int, who: dict) -> str:
    return ME if who["me"] else f"player-{i}"


def screen(people: list[dict], won: bool = True, game_id: int = 77, mode: str = "KIWI", seconds: int = 1200, **more) -> dict:
    """``/lol-end-of-game/v1/eog-stats-block``"""
    teams = []
    for ally in (True, False):
        players = []
        for i, w in enumerate(people):
            if w["ally"] != ally:
                continue
            players.append({
                "championId": w["champion"], "isLocalPlayer": w["me"], "puuid": puuid(i, w), "riotIdGameName": f"玩家{i}",
                "summonerName": f"玩家{i}", "botPlayer": False, "leaver": w.get("leaver", False), "wasAfk": None,
                "items": [*w["items"], *[0] * (6 - len(w["items"])), 3340], "teamId": 100 if ally else 200,
                "stats": {"CHAMPIONS_KILLED": w["kda"][0], "NUM_DEATHS": w["kda"][1], "ASSISTS": w["kda"][2],
                          "TOTAL_DAMAGE_DEALT_TO_CHAMPIONS": w["damage"], "TOTAL_DAMAGE_TAKEN": w["taken"],
                          "TOTAL_DAMAGE_SELF_MITIGATED": w["blocked"], "TOTAL_HEAL": w["heal"],
                          "TIME_CCING_OTHERS": w["control"], "LARGEST_MULTI_KILL": w["multi"], "WAS_AFK": 0}})
        teams.append({"teamId": 100 if ally else 200, "isPlayerTeam": ally, "isWinningTeam": won == ally, "players": players})
    return {"gameId": game_id, "gameLength": seconds, "gameMode": mode, "queueType": mode, "gameEndedInEarlySurrender": False,
            "teams": teams, **more}


def history(people: list[dict], won: bool = True, game_id: int = 77, seconds: int = 1200, early: bool = False, **more) -> dict:
    """``/lol-match-history/v1/games/{gameId}``"""
    rows, names = [], []
    for i, w in enumerate(people):
        held = [*w["items"], *[0] * (6 - len(w["items"])), 3340]
        rows.append({"participantId": i + 1, "championId": w["champion"], "teamId": 100 if w["ally"] else 200, "stats": {
            "win": won == w["ally"], "gameEndedInEarlySurrender": early, "kills": w["kda"][0], "deaths": w["kda"][1],
            "assists": w["kda"][2], "totalDamageDealtToChampions": w["damage"], "totalDamageTaken": w["taken"],
            "damageSelfMitigated": w["blocked"], "totalHeal": w["heal"], "timeCCingOthers": w["control"],
            "largestMultiKill": w["multi"], **{f"item{n}": number for n, number in enumerate(held)}}})
        names.append({"participantId": i + 1, "player": {"puuid": puuid(i, w), "gameName": f"玩家{i}", "tagLine": "1"}})
    return {"gameId": game_id, "gameDuration": seconds, "gameMode": "KIWI", "queueId": 2400, "endOfGameResult": "GameComplete",
            "participants": rows, "participantIdentities": names, **more}
