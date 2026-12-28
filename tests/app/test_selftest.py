"""打包后自检的流程。"""

import pytest

pytest.importorskip("PySide6")


def test_selftest_passes_offscreen(qapp, tmp_path, monkeypatch):
    import json

    from grandmaster.app.selftest import selftest
    from grandmaster.data.icon_urls import icon_file_name
    from tests.data.tft import stats_raw
    from tests.helpers import make_repo

    root, _, _ = make_repo(tmp_path, seq=5)
    catalog = stats_raw.write_tft(root / "tft")
    (root / "icons").mkdir()
    for unit in catalog.units.values():  # 只有弈子的图标，装备和海克斯的都缺
        (root / "icons" / icon_file_name(unit.icon)).write_bytes(b"x")
    (root / "augment_texts.json").write_text(json.dumps({"patch": "16.99", "texts": {"101": "说明"}}), encoding="utf-8")
    monkeypatch.setenv("GRANDMASTER_BUNDLED_DATA", str(root))
    log = tmp_path / "selftest.json"
    code = selftest(str(log))
    checks = json.loads(log.read_text(encoding="utf-8"))
    assert "error" not in checks, checks.get("error")
    assert checks["fonts"] and checks["jpeg_plugin"] and checks["svg"] and checks["luffy"] and checks["pet"]
    pages = [ok for name, ok in checks.items() if name.startswith("page")]
    assert len(pages) == 15 and all(pages)  # 每一页都打开画过
    assert checks["tft_catalog"] and checks["tft_stats"] and checks["tft_icons"] is False
    assert checks["augment_texts"]
    assert checks["dataset"] is False and code == 1  # 夹具英雄不足 100 个，按设计判为失败
