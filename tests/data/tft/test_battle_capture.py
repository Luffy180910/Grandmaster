"""云顶每回合开打与结束画面本地采集状态机测试。"""

from __future__ import annotations

import json

from PIL import Image

from grandmaster.data.tft.battle_capture import BattleCaptureStore


def _img(color=(30, 40, 50)):
    return Image.new("RGB", (64, 36), color)


def test_battle_capture_lifecycle_open_refine_end_and_scout_filter(tmp_path):
    store = BattleCaptureStore(tmp_path / "tft-battles", max_games=2)
    gid = 1700000000.0

    # 备战期侦查对手（红条在下半盘 y >= 225）绝不误触发开打采集
    scout_bars = [("b", 400, 260, 42), ("b", 500, 310, 42)]
    assert store.observe(_img(), game_id=gid, stage="4-2", bars=scout_bars, hp=80, gold=30, level=8, now=100.0) is None
    assert store.summary() == (0, 0)

    # 开打瞬间：双方上场各至少 1 人（敌方在上半盘 y < 225）
    open_bars = [("a", 450, 250, 42), ("a", 520, 300, 42), ("b", 460, 120, 42)]
    assert store.observe(_img((10, 20, 30)), game_id=gid, stage="4-2", bars=open_bars, hp=80, gold=30, level=8, now=101.0) == "open"
    assert store.summary() == (1, 1)

    # 1 秒后敌方其余棋子传送完毕，自动刷新为更完整的开打帧
    full_bars = open_bars + [("b", 540, 110, 42), ("b", 620, 160, 42)]
    assert store.observe(_img((20, 30, 40)), game_id=gid, stage="4-2", bars=full_bars, hp=80, gold=30, level=8, now=102.0) == "open_refined"

    # 战斗未满 MIN_FIGHT_S（3秒）时不因单帧遮挡误判结束
    ally_only = [("a", 450, 250, 42)]
    assert store.observe(_img(), game_id=gid, stage="4-2", bars=ally_only, hp=80, now=102.5) is None

    # 开打超过 3 秒后连续 2 次敌方清零 -> 保存结束帧并写入耗时
    assert store.observe(_img(), game_id=gid, stage="4-2", bars=ally_only, hp=80, now=115.0) is None
    assert store.observe(_img((40, 50, 60)), game_id=gid, stage="4-2", bars=ally_only, hp=80, now=115.5) == "end"
    # 同一回合不会重复写结束帧
    assert store.observe(_img(), game_id=gid, stage="4-2", bars=ally_only, hp=80, now=116.0) is None

    game_dirs = [d for d in (tmp_path / "tft-battles").iterdir() if d.is_dir()]
    assert len(game_dirs) == 1
    gd = game_dirs[0]
    assert (gd / "4-2_open.png").is_file() and (gd / "4-2_end.png").is_file()
    meta = json.loads((gd / "meta.json").read_text(encoding="utf-8"))
    r42 = meta["rounds"]["4-2"]
    assert r42["open_ally"] == 2 and r42["open_enemy"] == 3
    assert r42["end_ally"] == 1 and r42["end_enemy"] == 0 and r42["duration_s"] == 14.5

    # 超过 max_games=2 时自动清理最早的对局目录
    store.observe(_img(), game_id=gid + 1000, stage="2-1", bars=open_bars, now=1000.0)
    store.observe(_img(), game_id=gid + 2000, stage="2-1", bars=open_bars, now=2000.0)
    assert store.summary() == (2, 2)

    store.clear()
    assert store.summary() == (0, 0)
