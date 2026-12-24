"""英雄联盟客户端战绩接口的样子：字段照 LCU 的接口说明写，内容是编的。"""

ME, OTHER = "me-puuid", "someone-else"


def match(gid: int, day: float, champion: int = 1, augments=(101,), win: bool = True, queue: int = 2400,
          mode: str = "KIWI", early: bool = False, result: str = "GameComplete", others: int = 0,
          kda: tuple[int, int, int] = (5, 3, 9)) -> dict:
    """day：第几天打的。others：除了自己还有几个人（列表里是 0，单独查一局时是 9），他们排在自己前面。"""

    def stats(held, won) -> dict:
        slots = {f"playerAugment{i + 1}": (held[i] if i < len(held) else 0) for i in range(6)}
        return {**slots, "win": won, "gameEndedInEarlySurrender": early, "item0": 3157,
                "kills": kda[0], "deaths": kda[1], "assists": kda[2]}

    people = [{"participantId": i + 1, "championId": 900 + i, "teamId": 100, "stats": stats((999,), not win)}
              for i in range(others)]
    names = [{"participantId": i + 1, "player": {"puuid": f"{OTHER}-{i}", "gameName": f"路人{i}", "tagLine": "1"}}
             for i in range(others)]
    number = others + 1
    people.append({"participantId": number, "championId": champion, "teamId": 200, "stats": stats(tuple(augments), win)})
    names.append({"participantId": number, "player": {"puuid": ME, "gameName": "我", "tagLine": "1"}})
    return {"gameId": gid, "gameCreation": int(day * 86_400_000), "gameDuration": 900, "gameMode": mode, "queueId": queue,
            "endOfGameResult": result, "gameVersion": "16.24", "mapId": 12, "participants": people,
            "participantIdentities": names}


def payload(*matches: dict) -> dict:
    """新的在前，和客户端给的一样。"""
    rows = sorted(matches, key=lambda m: -m["gameCreation"])
    return {"accountId": 0, "platformId": "HN1",
            "games": {"gameCount": len(rows), "gameIndexBegin": 0, "gameIndexEnd": len(rows), "games": rows}}
