"""造几局客户端战绩接口格式的对局，名字和编号都是编的。"""


def player(puuid, place, units=(("DA_19_Ahri", 2, ["DA_InfinityEdge"]), ("DA_Seraphine19_Indie", 3, []))):
    return {"puuid": puuid, "riotIdGameName": f"名字{puuid}", "placement": place, "level": 8,
            "units": [{"character_id": u, "tier": star, "itemNames": items} for u, star, items in units]}


def game(gid, end, place=3, queue=1100, length=2000, set_no=19, me="me"):
    return {"metadata": {"match_id": gid}, "json": {
        "game_datetime": end * 1000, "gameCreation": (end - length - 50) * 1000, "game_length": length, "queue_id": queue,
        "tft_set_number": set_no, "participants": [player("别人", 1 if place != 1 else 2), player(me, place)]}}


def payload(*games):
    return {"games": list(games)}
