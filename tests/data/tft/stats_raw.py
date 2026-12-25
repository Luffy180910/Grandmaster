"""造一份 tftstats 格式的统计数据。字段照 2026-12 的真实文件，数字是编的。"""

import json
from pathlib import Path

from grandmaster.data.tft import Catalog, TftSource
from grandmaster.data.tft.stats_source import BASE_URL, StatsSource
from tests.data.tft import raw
from tests.helpers import FakeHttp


def rec(key, n, avg, **extra):
    return {"key": key, "n": n, "rate": 0.1, "avg": avg, "top4": 0.5, "win": 0.12, **extra}


def meta(updated="2026-12-22 14:05 UTC", boards=225224):
    return {"updated": updated, "patches": ["19.2", "19.1"],
            "combos": [{"id": "19.2_master_all", "boards": boards, "games": boards // 8},
                       {"id": "19.1_master_all", "boards": 900000, "games": 112500},
                       {"id": "19.2_gm_all", "boards": 46518, "games": 14725}, {"id": "19.1_gm_all", "boards": 90000, "games": 30000},
                       {"id": "19.2_chal_all", "boards": 900, "games": 400}, {"id": "19.1_chal_all", "boards": 40000, "games": 20000}]}


def comp(cid, carries, trait, n, avg, core, **extra):
    return {"id": cid, "name": "x", "carries": carries, "trait": trait, "reroll": False, "n": n, "rate": 0.05, "avg": avg,
            "top4": 0.55, "win": 0.14, "level": 8.5, "core": [[u, 0.9, 2.0, avg] for u in core], "flex": [],
            "items": {carries[0]: ["DA_InfinityEdge"]}, **extra}


def stats():
    return {
        "boards": 225224, "games": 28153,
        "units": [rec("DA_19_Ahri", 20000, 4.4, stars=[0.2, 0.8, 0]), rec("DA_Seraphine19_Indie", 9000, 4.6, stars=[1, 0, 0]),
                  rec("DA_Summon19", 5000, 4.0)],
        "items": [rec("DA_InfinityEdge", 9000, 4.5, holders=[["DA_19_Ahri", 9000]]), rec("DA_Craft1", 9000, 4.1, holders=[["DA_19_Ahri", 9000]]),
                  rec("TFT_Emblem_CHANGEME", 6000, 4.1, holders=[])],
        "traits": [rec("DA_Arcanist19", 9000, 4.2, tier=2, style="gold"), rec("DA_Gone19", 10, 4.2, tier=1, style="bronze")],
        "comps": [comp(1, ["DA_19_Ahri"], "DA_KDA19", 9000, 4.2, ["DA_19_Ahri", "DA_Seraphine19_Indie"]),
                  comp(2, ["DA_Seraphine19"], "DA_KDA19", 9000, 4.9, ["DA_Seraphine19", "DA_FillerAA19"]),
                  comp(3, ["DA_FillerAB19"], None, 60, 2.0, ["DA_FillerAB19"])],
    }


def units():
    return {"DA_19_Ahri": {
        "stars": [{"star": 1, "n": 4000, "avg": 5.2, "top4": 0.4, "win": 0.1}, {"star": 2, "n": 16000, "avg": 4.2, "top4": 0.6, "win": 0.1}],
        "items": [rec("DA_InfinityEdge", 9000, 4.5), rec("DA_Craft1", 9000, 4.1), rec("DA_Craft2", 40, 1.5),
                  rec("DA_Item3", 2000, 3.9), rec("DA_Component_BFSword", 3000, 5.5)],
        "builds": [{"items": ["DA_InfinityEdge", "DA_Craft1", "DA_Craft1"], "n": 900, "avg": 4.0, "top4": 0.6, "win": 0.1}],
    }}


def higher(games=14725, better=0.3):
    """宗师以上、王者：同样的阵容，但只算高分玩家自己的盘面，名次整体更好。"""
    s = stats()
    for c in s["comps"]:
        c["avg"] = round(c["avg"] - better, 2)
    return {**s, "games": games, "boards": games * 3}


def serve(m=None, s=None, u=None):
    m = m or meta()
    out = {BASE_URL + "meta.json": json.dumps(m).encode()}
    for combo in (c["id"] for c in m["combos"]):
        data = higher() if "_gm_" in combo else higher(20000, 0.45) if "_chal_" in combo else s or stats()
        out[f"{BASE_URL}stats_{combo}.json"] = json.dumps(data).encode()
        out[f"{BASE_URL}units_{combo}.json"] = json.dumps(u or units()).encode()
    return out


def write_tft(folder: Path, catalog=None, updated: str | None = "2026-12-22 14:05 UTC") -> Catalog:
    """在目录里放一份云顶资料和统计，和安装包、程序的缓存一个格式。updated 是统计的时间，None 就不放统计。"""
    result = TftSource(folder, FakeHttp(raw.serve(catalog))).sync().catalog
    if updated:
        StatsSource(folder / "stats", FakeHttp(serve(meta(updated=updated)))).sync(result)
    return result
