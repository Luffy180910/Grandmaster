"""造几局客户端战绩接口格式的对局，名字和编号都是编的。字段名照 Riot 公开的 TFT-MATCH-V1。"""

import json

# 同一局里别人的东西，每一样都和自己的不一样：存下来的、导出的文件里都不能有
OTHER_ITEM, OTHER_UNIT, OTHER_TRAIT = "DA_Craft5", "DA_Leona19", "DA_J1_19"
OTHER_NUMBER = 98765


def trait(tid, units, tier):
    return {"name": tid, "num_units": units, "style": tier, "tier_current": tier, "tier_total": 3}


def player(puuid, place, units=(("DA_19_Ahri", 2, ["DA_InfinityEdge"]), ("DA_Seraphine19_Indie", 3, [])), **more):
    return {"puuid": puuid, "riotIdGameName": f"名字{puuid}", "placement": place, "level": 8, "gold_left": 4, "last_round": 36,
            "players_eliminated": 2, "time_eliminated": 1987.6, "total_damage_to_players": 120,
            "traits": [trait("DA_19_KDA", 3, 1), trait("DA_19_Arcanist", 1, 0)],
            "units": [{"character_id": u, "tier": star, "itemNames": items} for u, star, items in units], **more}


def other(place):
    return player("别人", place, ((OTHER_UNIT, 3, [OTHER_ITEM]),), traits=[trait(OTHER_TRAIT, 2, 1)], gold_left=OTHER_NUMBER,
                  total_damage_to_players=OTHER_NUMBER, time_eliminated=OTHER_NUMBER)


def game(gid, end, place=3, queue=1100, length=2000, set_no=19, me="me", **mine):
    """mine：自己的那一份里要换掉的项。"""
    return {"metadata": {"match_id": gid, "participants": ["别人", me]}, "json": {
        "game_datetime": end * 1000, "gameCreation": (end - length - 50) * 1000, "game_length": length, "queue_id": queue,
        "game_version": "Linux Version 16.24.7321.1234 (Dec 16 2026/11:02:33) [PUBLIC]",
        "tft_set_number": set_no, "participants": [other(1 if place != 1 else 2), player(me, place, **mine)]}}


def payload(*games):
    return {"games": list(games)}


def leaks(text: str) -> list[str]:
    """这段文字里有哪些是别人的，或者是自己的身份。"""
    marks = ("别人", "名字", '"me"', OTHER_UNIT, OTHER_ITEM, OTHER_TRAIT, str(OTHER_NUMBER), "蕾欧娜", "成装5", "职业1")
    return [m for m in marks if m in text or json.dumps(m)[1:-1] in text]
