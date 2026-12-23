"""解析官网文件：编号写法不统一、文字里的占位符、个别坏条目、整个文件坏掉。"""

import pytest

from hexaram.data.tft import FormatError, match_key
from hexaram.data.tft.tencent import clean_text, parse_catalog, parse_file
from tests.data.tft import raw


def test_catalog_basics():
    c = parse_catalog(raw.files(), raw.lineups())
    assert (c.season, c.patch, c.set_no) == ("2026.S19", "16.24", 19)
    ahri = c.units["DA_Ahri19"]
    assert (ahri.name, ahri.cost, ahri.traits) == ("阿狸", 4, ("DA_KDA19", "DA_Arcanist19"))
    assert ahri.stats.health == (850, 1530, 2754) and ahri.stats.mana_max == 30
    assert ahri.icon.endswith("/tft/champions/da_ahri19.png")
    assert not {"DA_Dummy19", "DA_Clone19"} & set(c.units)  # 假人和召唤物不是能玩的弈子
    assert c.items["DA_InfinityEdge"].recipe == ("DA_Component_BFSword", "DA_Component_SparringGloves")
    emblems = [i for i in c.items.values() if i.kind_label == "纹章"]  # 能合成的在官网归在成装里，也要算进来
    assert [(i.trait, bool(i.recipe)) for i in emblems] == [("DA_KDA19", False), ("DA_Arcanist19", True)]
    assert c.augments["DA_LevelUp"].tier_label == "棱彩"
    assert not c.warnings


def test_trait_levels_sorted_by_number_and_cleaned():
    arcanist = parse_catalog(raw.files()).traits["DA_Arcanist19"]
    assert [(lv.count, lv.style) for lv in arcanist.levels] == [(2, 1), (10, 4)]  # 按人数排，不是按文字排
    assert arcanist.levels[0].text == "12% 法术强度"
    assert arcanist.text == "法师的说明。\n第二句。"


def test_unit_ids_match_across_sources():
    c = parse_catalog(raw.files())
    assert c.unit("DA_19_Ahri").id == "DA_Ahri19"
    assert c.unit("DA_Seraphine19_Indie").id == "DA_SeraphineIndie19"  # 和普通的萨勒芬妮不能混
    assert c.unit("DA_Seraphine19").id == "DA_Seraphine19"
    assert c.unit("DA_Nobody19") is None
    assert match_key("DA_Item190", 19) == "daitem190"  # 只去掉单独的赛季编号
    assert c.augment("DA_19_AllThatShimmers+").name == "闪若金鳞+"  # 加号不能丢
    assert c.augment("DA_19_AllThatShimmers").name == "闪若金鳞"


def test_lineups():
    c = parse_catalog(raw.files(), raw.lineups(raw.lineup("1", "普通", "A"), raw.lineup("2", "最强", "SS", season="s19"),
                                               raw.lineup("3", "上赛季", "SS", season="2026.S18")))
    assert [l.name for l in c.lineups] == ["最强", "普通"]  # 按评级排，别的赛季不要
    best = c.lineups[0]
    assert [(s.unit, s.row, s.col) for s in best.final] == [("DA_Ahri19", 4, 1), ("DA_SeraphineIndie19", 1, 4)]
    assert best.carries[0].items == ("DA_InfinityEdge",)
    assert best.augments == ("DA_AdvancedLoan", "DA_LevelUp") and best.author == "某作者"
    assert dict(best.tips)["前期过渡"] == "第一行\n第二行"


def test_unknown_ids_are_reported_not_fatal():
    entry = raw.lineup(hero_location=[raw.hero("DA_Ahri19", "1,1", "DA_New"), raw.hero("DA_Ghost19", "1,2")])
    c = parse_catalog(raw.files(), raw.lineups(entry))
    assert len(c.lineups[0].final) == 1
    assert "DA_Ghost19" in c.warnings[0] and "DA_New" in c.warnings[0]


def test_one_bad_row_is_skipped():
    rows = raw.catalog_rows()["chess"]
    rows[0] = {**rows[0], "price": "四"}
    c = parse_catalog(raw.files(chess=rows))
    assert "DA_Ahri19" not in c.units and "DA_Seraphine19" in c.units
    assert "阿狸" in c.warnings[0]


def test_many_bad_rows_mean_format_changed():
    rows = [{k: v for k, v in r.items() if k != "price"} for r in raw.catalog_rows()["chess"]]
    with pytest.raises(FormatError, match="格式可能变了"):
        parse_catalog(raw.files(chess=rows))


@pytest.mark.parametrize("text", ["", "<html>404</html>", "{}", '{"version":"16.24","season":"S?","data":[]}', "[1,2]"])
def test_garbage_file(text):
    with pytest.raises(FormatError):
        parse_file(text, "chess")


def test_truncated_and_mismatched_files():
    with pytest.raises(FormatError, match="不完整"):
        parse_catalog(raw.files(equip=raw.catalog_rows()["equip"][:5]))
    mixed = raw.files()
    mixed["hex"] = raw.as_js(raw.catalog_rows()["hex"], {**raw.HEADER, "season": "2027.S20"})
    with pytest.raises(FormatError, match="正在更新"):
        parse_catalog(mixed)


def test_js_wrapper_is_tolerated():
    header, rows = parse_file("var TFT_CHESS = " + raw.files()["chess"] + ";\n", "chess")
    assert header.version == "16.24" and rows


def test_bad_lineups_do_not_lose_the_catalog():
    c = parse_catalog(raw.files(), '{"lineup_list": [{"id": "1", "detail": "坏的"}]}')
    assert c.lineups == () and c.units and c.warnings


def test_clean_text():
    assert clean_text("获得<b>10</b> %i:scaleArmor%%i:scaleMR%&amp;%i:whatever%<br>下一行") == "获得10 护甲魔抗&\n下一行"
    assert clean_text(None) == ""
