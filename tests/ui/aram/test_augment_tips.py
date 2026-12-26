"""鼠标停在海克斯上显示效果说明：正在选的卡、排行、本局已拿、自己的战绩。"""

import pytest

pytest.importorskip("PySide6")

EFFECT = "获得20%攻击力。"


def test_every_place_explains_the_augment(qapp, mini_dir, tmp_path, monkeypatch):
    from grandmaster.config import Settings
    from grandmaster.data.aram.my_games import MyGame, MyGames
    from grandmaster.geometry import Box, Rect
    from grandmaster.services.aram import data_service
    from grandmaster.services.controller import Controller
    from grandmaster.ui import window as mw
    from grandmaster.vision.matcher import DetectedCard

    monkeypatch.setattr(mw, "app_data_dir", lambda: tmp_path / "app")
    monkeypatch.setattr(data_service, "bundled_augment_texts", lambda: {"patch": "16.99", "texts": {"101": EFFECT}})
    settings = Settings(data_dir=str(tmp_path / "data"), auto_update_data=False, auto_update_app=False, ocr_backend="none")
    settings.save = lambda *a, **k: None
    c = Controller(settings)
    c.record.store = MyGames(tmp_path / "record.json")
    c.record.store.add([MyGame("1", 1.0, 1, (101, 102), True)], 1.0)
    w = mw.MainWindow(c)
    try:
        c.data.load(mini_dir)
        c.set_champion(1)
        c.handle_cards([DetectedCard(a, "", 100, Box(100 + i * 400, 300, 150, 30), "") for i, a in enumerate((101, 102))],
                       Rect(0, 0, 1600, 900))
        known, unknown = (v.toolTip() for v in w.augments.visible_cards())
        assert known.startswith(f"{EFFECT}\n\n本英雄持有时胜率") and unknown.startswith("本英雄持有时胜率")  # 没有说明的只写数字

        w.augments.rarity_seg.buttons["gold"].click()
        ranks = w.augments.rank_list
        tips = {s.augment.id: ranks.tip(i) for i, (s, _) in enumerate(ranks.rows)}
        assert tips[101].startswith(f"金色甲\n{EFFECT}\n\n胜率") and tips[102].startswith("金色乙\n胜率")

        c.mark_owned(101)
        w.augments.refresh_owned()
        assert w.augments.owned_box.itemAt(1).widget().toolTip() == EFFECT

        c.record.changed.emit()
        assert w.record.augments.list.lines[0].tip.startswith(f"金色甲\n{EFFECT}\n\n1 胜 0 负")
    finally:
        c.shutdown()
        w.close()
