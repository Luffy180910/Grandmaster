"""盘面推断新规则与脱敏 S19 真机战斗基准测试。"""

from __future__ import annotations

import json
from pathlib import Path

from grandmaster.data.tft.model import Catalog, Item, Trait, Unit, UnitStats
from grandmaster.engine.tft.board_infer import RawSlot, infer_match


def _mini_catalog() -> Catalog:
    st_r = UnitStats((700.0, 1260.0, 2268.0), (50.0, 75.0, 112.0), 35.0, 35.0, 0.75, 4, 0.0, 60.0)
    st_m = UnitStats((900.0, 1620.0, 2916.0), (60.0, 90.0, 135.0), 50.0, 50.0, 0.70, 1, 0.0, 60.0)
    return Catalog(
        season="2026.S19",
        patch="16.24",
        updated="2026-12-31",
        units={
            "DA_Bard19": Unit("DA_Bard19", "巴德", 3, ("DA_Jazz19",), "射手", "", "", st_r),
            "DA_Smeech19": Unit("DA_Smeech19", "史密奇", 7, ("DA_Jazz19",), "战士", "", "", st_m),
            "DA_Sona19": Unit("DA_Sona19", "娑娜", 7, ("DA_Collab19",), "辅助", "", "", st_r),
            "DA_Ahri19": Unit("DA_Ahri19", "阿狸", 4, ("DA_KDA19",), "法师", "", "", st_r),
            "DA_Garen19": Unit("DA_Garen19", "盖伦", 4, ("DA_Synth19",), "坦克", "", "", st_m),
        },
        traits={
            "DA_Jazz19": Trait("DA_Jazz19", "爵士乐", "", (), False),
            "DA_KDA19": Trait("DA_KDA19", "K/DA", "", (), False),
            "DA_Synth19": Trait("DA_Synth19", "合成器浪潮", "", (), True),
            "DA_Collab19": Trait("DA_Collab19", "合奏", "", (), False),
        },
        items={
            "DA_BardHorn": Item("DA_BardHorn", "巴德的旅者号角", 4, "", (), ""),
            "DA_KDAEmblem": Item("DA_KDAEmblem", "K/DA纹章", 5, "", (), "DA_KDA19"),
        },
        augments={},
    )


def test_bard_horn_locks_bard_and_suppresses_low_conf_7cost_hallucination():
    cat = _mini_catalog()
    inf = infer_match(
        cat,
        None,
        stage="4-2",
        slots_a=[
            # 佩戴巴德的旅者号角即使无视觉命中也要 100% 锁定巴德
            RawSlot(3, 6, 1, ("DA_BardHorn",), visual=(("DA_Ahri19", 0.35),), visual_confident=False),
            # 4-2 低置信视觉（0.38）不应强猜 7 费史密奇或娑娜
            RawSlot(3, 0, 2, (), visual=(("DA_Smeech19", 0.38), ("DA_Ahri19", 0.31)), visual_confident=False),
            # 佩戴 K/DA 纹章不应分配给自带 K/DA 羁绊的阿狸
            RawSlot(0, 3, 2, ("DA_KDAEmblem",), visual=(("DA_Ahri19", 0.40), ("DA_Garen19", 0.32)), visual_confident=False),
        ],
        slots_b=[],
    )
    ids = [u.unit_id for u in inf.team_a.units]
    assert ids[0] == "DA_Bard19" and inf.meta_a[0].confident and inf.meta_a[0].source == "item"
    assert ids[1] not in ("DA_Smeech19", "DA_Sona19")
    assert ids[2] != "DA_Ahri19"


def test_anonymized_real_battles_fixture_integrity():
    path = Path(__file__).with_name("real_battles_s19.json")
    raw = json.loads(path.read_text(encoding="utf-8"))
    assert raw["season"] == "S19"
    rounds = raw["rounds"]
    assert len(rounds) >= 35
    for r in rounds:
        assert r["stage"] and r["team_a"] and r["team_b"]
        assert isinstance(r["actual_win"], bool) and len(r["actual_end"]) == 2
        assert "player" not in json.dumps(r, ensure_ascii=False).lower()
