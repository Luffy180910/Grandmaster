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


def test_battle_capture_saves_prep_frame_half_second_before_combat(tmp_path):
    store = BattleCaptureStore(tmp_path / "tft-battles", max_games=2)
    gid = 1700001000.0
    ally_bars = [("a", 450, 250, 42), ("a", 520, 300, 42)]
    open_bars = ally_bars + [("b", 460, 120, 42)]

    # 备战期连续喂入多帧（分别对应开打前 2.5s、1.2s、0.5s、0.1s），不提前写盘
    assert not store.wants_fast_poll
    assert store.observe(_img((10, 10, 10)), game_id=gid, stage="3-2", bars=ally_bars, hp=92, gold=24, level=6, now=97.5) is None
    assert store.wants_fast_poll
    assert store.observe(_img((20, 20, 20)), game_id=gid, stage="3-2", bars=ally_bars, hp=92, gold=24, level=6, now=98.8) is None
    assert store.observe(_img((77, 88, 99)), game_id=gid, stage="3-2", bars=ally_bars, hp=92, gold=22, level=6, now=99.5) is None
    assert store.observe(_img((90, 90, 90)), game_id=gid, stage="3-2", bars=ally_bars, hp=92, gold=22, level=6, now=99.9) is None

    # t=100.0 开打瞬间：自动挑出最接近开打前 0.5 秒（99.5s，颜色 77/88/99）的干净备战帧并回填血量/金币
    assert store.observe(_img((1, 2, 3)), game_id=gid, stage="3-2", bars=open_bars, hp=None, gold=None, level=None, now=100.0) == "open"
    gd = next(d for d in (tmp_path / "tft-battles").iterdir() if d.is_dir())
    prep_path = gd / "3-2_prep.png"
    assert prep_path.is_file() and (gd / "3-2_open.png").is_file()
    with Image.open(prep_path) as im:
        assert im.getpixel((0, 0)) == (77, 88, 99)
    meta = json.loads((gd / "meta.json").read_text(encoding="utf-8"))
    r32 = meta["rounds"]["3-2"]
    assert r32["prep_saved"] is True and r32["prep_ally"] == 2 and r32["prep_offset_s"] == 0.5
    assert r32["hp_before"] == 92 and r32["gold"] == 22 and r32["level"] == 6


def test_battle_capture_backfills_stale_loss_hp_after_projectiles_land(tmp_path):
    store = BattleCaptureStore(tmp_path / "tft-battles", max_games=2)
    gid = 1700002000.0
    open_bars = [("a", 450, 250, 42), ("b", 460, 120, 42)]
    enemy_only = [("b", 460, 120, 42), ("b", 520, 140, 42)]

    # 败局：end 触发时伤害弹道尚未落地，hp_after 暂与 hp_before 相同（85）
    assert store.observe(_img(), game_id=gid, stage="3-2", bars=open_bars, hp=85, now=100.0) == "open"
    assert store.observe(_img(), game_id=gid, stage="3-2", bars=enemy_only, hp=85, now=105.0) is None
    assert store.observe(_img(), game_id=gid, stage="3-2", bars=enemy_only, hp=85, now=105.5) == "end"

    # 切入下一回合 3-3 时血量已跌到 76，应自动回填修正 3-2 的 hp_after
    assert store.observe(_img(), game_id=gid, stage="3-3", bars=[("a", 450, 250, 42)], hp=76, now=112.0) is None
    gd = next(d for d in (tmp_path / "tft-battles").iterdir() if d.is_dir())
    meta = json.loads((gd / "meta.json").read_text(encoding="utf-8"))
    assert meta["rounds"]["3-2"]["hp_before"] == 85
    assert meta["rounds"]["3-2"]["hp_after"] == 76


def test_cli_prioritize_scanned_frames_puts_pre_combat_prep_first(tmp_path):
    from grandmaster.app.cli_tft_vision import prioritize_scanned_frames
    from grandmaster.vision.tft.board import BoardScan, DetectedSlot

    a = (DetectedSlot("a", 0, 2, 2, (), 450, 250),)
    b = (DetectedSlot("b", 0, 2, 2, (), 460, 120),)
    scans = [
        (tmp_path / "f_001.png", BoardScan("4-2", a, ())),  # 普通备战帧 -> pri 1
        (tmp_path / "f_002.png", BoardScan("4-2", a, ())),  # 开打前最后一帧 -> pri 0
        (tmp_path / "f_003.png", BoardScan("4-2", a, b)),   # 刚开打首帧 -> pri 2
        (tmp_path / "f_004.png", BoardScan("4-2", a, b)),   # 战斗中混战帧 -> pri 3
    ]
    ordered = prioritize_scanned_frames(scans)
    assert [(pri, p.name) for pri, p, _ in ordered] == [
        (0, "f_002.png"),
        (1, "f_001.png"),
        (2, "f_003.png"),
        (3, "f_004.png"),
    ]
