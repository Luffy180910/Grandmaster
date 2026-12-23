"""造几份和官网格式一样的原文。字段名和写法照 2026-12 的真实文件，内容是编的。"""

import json

from hexaram.data.tft.source import CATALOG_URL, LINEUP_URL

HEADER = {"version": "16.24", "season": "2026.S19", "modeId": "1", "time": "2026-12-15 15:49:23"}


def unit(uid, name, cost, races="", jobs="", **extra):
    return {
        "chessId": str(100000 + abs(hash(uid)) % 9999), "displayName": name, "name": uid.lower() + ".png",
        "hero_EN_name": uid, "price": str(cost), "raceIds": races, "jobIds": jobs, "chessRole": "魔法术师",
        "skillName": "技能", "skillIntroduce": "造成120/180/285魔法伤害。", "life": "850", "magic": "30", "startMagic": "0",
        "armor": "40", "spellBlock": "40", "attack": "30", "attackSpeed": "0.8", "attackRange": "4",
        "lifeData": "850/1530/2754", "attackData": "30/45/68", **extra,
    }


def trait(kind, tid, name, levels, colors=""):
    return {"name": name, "traitId": "1", "characterid": tid, "introduce": f"{name}的说明。<br><br>第二句。",
            "level": levels, f"{kind}_color_list": colors, "imagePath": f"https://img.example/{tid.lower()}.png"}


def equip(eid, name, kind, formula="", job="0", race="0"):
    return {"equipId": "1", "englishName": eid, "name": name, "type": str(kind), "effect": "+10% %i:scaleAD%",
            "formula": formula, "jobId": job, "raceId": race, "imagePath": f"https://img.example/{eid.lower()}.png"}


def hexbuff(aid, name, tier):
    return {"id": "1", "hexId": "2", "type": str(tier), "name": name, "augments": aid, "description": "获得24金币。",
            "imgUrl": f"https://img.example/{aid.lower()}.png"}


def catalog_rows():
    chess = [
        unit("DA_Ahri19", "阿狸", 4, "DA_KDA19", "DA_Arcanist19"),
        unit("DA_Seraphine19", "萨勒芬妮", 3, "DA_KDA19", "DA_Arcanist19"),
        unit("DA_SeraphineIndie19", "萨勒芬妮", 2, "DA_SeraphineIndie19_UniqueTrait"),
        unit("DA_Dummy19", "训练假人", 1),  # 没有羁绊：不是能玩的弈子
        unit("DA_Clone19", "克隆体", 0, "DA_KDA19"),  # 0 费的召唤物
        unit("DA_Leona19", "蕾欧娜", 4, "DA_KDA19", chessRole="魔法坦克"),
        *(unit(f"DA_Filler{chr(65 + i // 26)}{chr(65 + i % 26)}19", f"路人{i}", 1 + i % 5, "DA_KDA19") for i in range(50)),
    ]
    race = [
        trait("race", "DA_KDA19", "K/DA", {"3": "<row>(3) 20% %i:scaleAP%</row>", "5": "<row>(5) 45% %i:scaleAP%</row>"}, "3:1,5:3"),
        trait("race", "DA_SeraphineIndie19_UniqueTrait", "独立流行", {"1": "<row>(1) 单人</row>"}, "1:5"),
        *(trait("race", f"DA_R{i}19", f"特质{i}", {"2": "x"}) for i in range(10)),
    ]
    job = [
        trait("job", "DA_Arcanist19", "法师", {"10": "十", "2": "<row>(2) 12% %i:scaleAP%</row>"}, "2:1,10:4"),
        *(trait("job", f"DA_J{i}19", f"职业{i}", {"2": "x"}) for i in range(6)),
    ]
    items = [
        equip("DA_Component_BFSword", "暴风大剑", 1),
        equip("DA_Component_SparringGloves", "拳套", 1),
        equip("DA_InfinityEdge", "无尽之刃", 2, "DA_Component_BFSword,DA_Component_SparringGloves"),
        equip("DA_KDA19_Emblem", "K/DA纹章", 5, race="DA_KDA19"),
        equip("DA_Arcanist19_Emblem", "法师纹章", 2, "DA_Component_BFSword,DA_Component_SparringGloves", job="DA_Arcanist19"),
        *(equip(f"DA_Craft{i}", f"成装{i}", 2, "DA_Component_BFSword,DA_Component_SparringGloves") for i in range(1, 6)),
        equip("DA_ThiefsGloves", "窃贼手套", 2, "DA_Component_SparringGloves,DA_Component_SparringGloves"),
        *(equip(f"DA_Item{i}", f"装备{i}", 6) for i in range(60)),
    ]
    hexes = [hexbuff("DA_AdvancedLoan", "高级贷款", 2), hexbuff("DA_LevelUp", "升级咯！", 3),
             hexbuff("DA_AllThatShimmers+", "闪若金鳞+", 2), hexbuff("DA_AllThatShimmers", "闪若金鳞", 2),
             *(hexbuff(f"DA_Aug{i}", f"符文{i}", 1) for i in range(80))]
    return {"chess": chess, "race": race, "job": job, "equip": items, "hex": {str(i): h for i, h in enumerate(hexes)}}


def as_js(rows, header=HEADER):
    return json.dumps({**header, "data": rows}, ensure_ascii=False)


def files(**changes):
    rows = {**catalog_rows(), **changes}
    return {name: as_js(r) for name, r in rows.items()}


def hero(uid, loc, items="", carry=False):
    return {"chess_type": "hero", "hero_id": uid, "equipment_id": items, "location": loc, "numStar": 1, "is_carry_hero": carry}


def lineup(lid="1", name="测试阵容", grade="S", season="2026.S19", **detail):
    d = {
        "line_name": name, "needLevel": 8, "hexbuff": {"recomm": "DA_AdvancedLoan,DA_LevelUp", "replace": "DA_Aug1"},
        "hero_location": [hero("DA_19_Ahri", "4,1", "DA_InfinityEdge", carry=True), hero("DA_Seraphine19_Indie", "1,4"),
                          {"chess_type": "pet", "hero_id": "", "location": "2,2"}],
        "equipment_order": "DA_Component_BFSword", "early_info": "第一行\n第二行", **detail,
    }
    text = json.dumps(d, ensure_ascii=False).replace("\\n", "\n")  # 真实文件里换行没有转义
    return {"id": lid, "quality": grade, "rel_time": "2026-12-16 11:22:37", "simulator_edition": "16.24",
            "simulator_season": season, "lineupauthor_data": {"name": "某作者"}, "detail": text}


def lineups(*entries):
    return json.dumps({"lineup_list": list(entries) or [lineup()]}, ensure_ascii=False)


def serve(catalog=None, comps=None, season="s19"):
    out = {CATALOG_URL.format(name=n): t.encode() for n, t in (catalog or files()).items()}
    if comps is not None:
        out[LINEUP_URL.format(season=season)] = comps.encode()
    return out
