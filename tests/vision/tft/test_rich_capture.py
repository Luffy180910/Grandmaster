"""云顶 5 项增强数据采集与识别单元测试：伤害条拆分、8 家等级/连胜、商店 5 卡、备战席、卡池追踪与侦查快照。"""

from __future__ import annotations

import json
from dataclasses import dataclass

from PIL import Image, ImageDraw

from grandmaster.data.tft.battle_capture import BattleCaptureStore
from grandmaster.data.tft.model import Catalog, Trait, Unit, UnitStats
from grandmaster.engine.tft.battle_sim import SimBoard, SimUnit
from grandmaster.engine.tft.double_two_star import DoubleTwoStarTracker, detect_double_two_star_on_board
from grandmaster.engine.tft.pool_tracker import LivePoolTracker
from grandmaster.vision.tft import hud
from grandmaster.vision.tft.bench_shop import BENCH_CENTERS_1080, scan_bench, scan_shop
from grandmaster.vision.tft.board import PanelUnit
from grandmaster.vision.tft.damage_panel import is_damage_panel_open, read_damage_entries
from grandmaster.vision.tft.lobby import read_lobby_snapshot
from grandmaster.vision.tft.traits import TraitTemplates


def _make_trait_icon(path, shape: str) -> None:
    im = Image.new("RGBA", (32, 32), (255, 255, 255, 0))
    d = ImageDraw.Draw(im)
    if shape == "cross":
        d.rectangle((12, 4, 19, 27), fill=(255, 255, 255, 255))
        d.rectangle((4, 12, 27, 19), fill=(255, 255, 255, 255))
    elif shape == "ring":
        d.ellipse((4, 4, 27, 27), outline=(255, 255, 255, 255), width=5)
    elif shape == "triangle":
        d.polygon([(16, 4), (28, 27), (4, 27)], fill=(255, 255, 255, 255))
    im.save(path)


def _paste_glyph(canvas: Image.Image, text: str, x: int, y: int, w: int = 8, h: int = 10, step: int = 7) -> None:
    shapes = hud._shapes()
    cx = x
    for ch in text:
        g = Image.frombytes("L", (hud.CELL_W, hud.CELL_H), shapes[int(ch)]).resize((w, h), Image.BICUBIC)
        for gy in range(g.height):
            for gx in range(g.width):
                v = g.getpixel((gx, gy))
                if v > 40:
                    val = min(235, 35 + v)
                    canvas.putpixel((cx + gx, y + gy), (val, val, val))
        cx += step


def _mini_catalog() -> Catalog:
    st = UnitStats((600.0, 1080.0, 1944.0), (50.0, 75.0, 112.0), 30.0, 30.0, 0.7, 1, 0.0, 60.0)
    return Catalog(
        season="S19",
        patch="19.2",
        updated="2026-12-31",
        units={
            "U_A": Unit("U_A", "甲", 4, ("T1", "T2"), "战士", "", "", st),
            "U_B": Unit("U_B", "乙", 4, ("T2", "T3"), "坦克", "", "", st),
            "U_C": Unit("U_C", "丙", 2, ("T1", "T3"), "法师", "", "", st),
        },
        traits={
            "T1": Trait("T1", "一", "race", "", ()),
            "T2": Trait("T2", "二", "job", "", ()),
            "T3": Trait("T3", "三", "job", "", ()),
        },
        items={},
        augments={},
    )


def test_damage_panel_measures_relative_share_and_damage_type_split():
    frame = Image.new("RGB", (1280, 720), (18, 22, 26))
    d = ImageDraw.Draw(frame)
    assert is_damage_panel_open(frame)
    # Row 0 (y=224): 60px 满橙红物理条
    d.rectangle((1196, 236, 1256, 243), fill=(220, 110, 30))
    # Row 1 (y=257): 30px 魔法条（蓝）+ 15px 真伤条（白），占第 1 名的 75%
    d.rectangle((1196, 269, 1226, 276), fill=(40, 145, 235))
    d.rectangle((1226, 269, 1241, 276), fill=(230, 230, 230))

    entries = read_damage_entries(frame, (PanelUnit("U_A", 2, 0.9), PanelUnit("U_B", 2, 0.85)))
    assert len(entries) == 2
    assert entries[0].share == 1.0 and entries[0].phys_pct > 0.9
    assert 0.65 <= entries[1].share <= 0.85 and entries[1].magic_pct > 0.55 and entries[1].true_pct > 0.25

    # 右侧为玩家榜单（右边缘有亮色小小英雄圆框/头像）或弈子详情卡（y=240..270 有亮绿血条）时，必须判为未展开
    scoreboard = frame.copy()
    ds = ImageDraw.Draw(scoreboard)
    ds.rectangle((1262, 185, 1278, 400), fill=(195, 145, 70))
    assert not is_damage_panel_open(scoreboard)

    inspector = frame.copy()
    di = ImageDraw.Draw(inspector)
    di.rectangle((1162, 248, 1268, 260), fill=(30, 195, 65))
    assert not is_damage_panel_open(inspector)


def test_lobby_snapshot_reads_self_row_levels_and_win_streak():
    frame = Image.new("RGB", (1920, 1080), (24, 28, 34))
    d = ImageDraw.Draw(frame)
    # 把第 2 行标为本人（x=1830..1848 画厚亮金环）
    d.rectangle((1832, round(176 + 2 * 80.2) + 12, 1844, round(176 + 2 * 80.2) + 60), fill=(225, 175, 55))
    # Row 0 (8级), Row 2 self (9级), Row 5 below-self (7级)
    _paste_glyph(frame, "8", 1899, 223, w=8, h=8)
    _paste_glyph(frame, "9", 1899, 233 + 2 * 80, w=9, h=10)
    _paste_glyph(frame, "7", 1899, 234 + 5 * 80, w=8, h=8)
    # 商店顶部暖橙连胜火焰 + 数字 12（含 2 顶弧高过 y=886，验证未裁顶、不会把 2 误认成 8）
    d.rectangle((1036, 892, 1056, 910), fill=(235, 115, 30))
    _paste_glyph(frame, "12", 1070, 882, w=12, h=16, step=13)

    snap = read_lobby_snapshot(frame, native=frame)
    assert snap.self_row == 2
    assert snap.level_at(0) == 8 and snap.level_at(2) == 9 and snap.level_at(5) == 7
    assert snap.streak == 12 and snap.streak_kind == "win"


def test_shop_zero_ocr_and_bench_occupancy(tmp_path):
    cat = _mini_catalog()
    icons = {}
    for tid, sh in (("T1", "cross"), ("T2", "ring"), ("T3", "triangle")):
        p = tmp_path / f"{tid}.png"
        _make_trait_icon(p, sh)
        icons[tid] = p
    ttpl = TraitTemplates(icons)

    frame = Image.new("RGB", (1920, 1080), (26, 30, 36))
    d = ImageDraw.Draw(frame)
    # 在商店第 0 格画 U_A（4 费紫色底条 + 左侧 T1/T2 两个白色剪影图标）
    d.rectangle((481, 1044, 670, 1072), fill=(115, 45, 125))
    for y_pos, tid in ((990, "T1"), (1016, "T2")):
        ic = Image.open(icons[tid]).convert("RGBA").resize((16, 16), Image.BICUBIC)
        for py in range(16):
            for px in range(16):
                a = ic.getpixel((px, py))[3]
                if a > 80:
                    frame.putpixel((493 + px, y_pos + py), (225, 225, 225))
    # 在备战席第 6 格画有明显纹理的弈子，其余格子留平色空石板
    cx, cy = BENCH_CENTERS_1080[6]
    for k in range(-20, 20, 4):
        d.rectangle((round(cx + k), round(cy - 20), round(cx + k + 2), round(cy + 20)), fill=(220, 90, 60) if k % 8 == 0 else (30, 180, 210))

    shop = scan_shop(frame, ttpl, cat, native=frame)
    assert len(shop) == 1 and shop[0].unit_id == "U_A" and shop[0].cost == 4
    bench = scan_bench(frame, native=frame)
    assert [b.slot for b in bench] == [6]


def test_pool_tracker_bench_double_two_star_and_scout_capture(tmp_path):
    cat = _mini_catalog()
    pool = LivePoolTracker()
    pool.update_own_board([SimUnit("U_A", star=2, row=0, col=0)])  # 3 张
    pool.update_own_bench([("U_A", 1)])  # +1 张 -> 已有 4 张
    pool.update_scout(0, [SimUnit("U_A", star=2, row=0, col=1), SimUnit("U_B", star=2, row=0, col=2)])  # 同行 3 张 + 其他 3 张
    pool.update_shop(["U_B"])  # 商店同费其他 +1 张 -> 其他共 4 张
    s = pool.summarize_cost(cat, 4)
    assert s.own_top_unit == "U_A" and s.own_top_copies == 4 and s.contested_copies == 3 and s.other_same_cost == 4

    # 对手场上 1 个两星 + 备战席藏 1 个两星 → 立刻触发追三预警并带上等级
    alerts = detect_double_two_star_on_board(
        cat,
        SimBoard((SimUnit("U_A", star=2, row=0, col=0),)),
        bench_units=[("U_A", 2)],
        player_level=9,
    )
    assert len(alerts) == 1 and alerts[0].count == 2 and alerts[0].player_level == 9 and "9级" in alerts[0].player_tag

    # 右侧播报双两星附带行对应人口等级
    @dataclass
    class _FakeToast:
        row_idx: int
        unit_id: str
        star: int
        player_vec: tuple[float, ...]

    tr = DoubleTwoStarTracker(dedup_s=1.0)
    assert tr.observe([_FakeToast(1, "U_A", 2, (1.0, 0.0))], cat, 10.0, game_id=1.0, row_levels={1: 8}) == ()
    got = tr.observe([_FakeToast(1, "U_A", 2, (1.0, 0.0))], cat, 20.0, game_id=1.0, row_levels={1: 8})
    assert len(got) == 1 and got[0].player_level == 8 and "8级" in got[0].player_tag

    # 采集状态机：备战侦查停留 >= 0.55s 自动留快照 + 海克斯/8家等级/商店/伤害面板写入 meta.json
    store = BattleCaptureStore(tmp_path / "tft-battles")
    img = Image.new("RGB", (64, 36), (20, 30, 40))
    scout_bars = [("b", 400, 260, 42), ("b", 520, 300, 42)]
    assert store.observe(img, game_id=100.0, stage="4-2", bars=scout_bars, traits=[("T1", 4)], now=10.0) is None
    assert store.observe(img, game_id=100.0, stage="4-2", bars=scout_bars, traits=[("T1", 4)], lobby_levels=[8] * 8, now=10.7) == "scout"
    open_bars = [("a", 450, 250, 42), ("b", 460, 120, 42)]
    assert store.observe(
        img, game_id=100.0, stage="4-2", bars=open_bars, hp=75, gold=30, level=8,
        augments=("AUG_1", "AUG_2"), lobby_levels=[8, 8, 7, 9, 8, 7, 8, 7],
        streak=4, streak_kind="win", shop=("U_A", "U_B"), bench_count=3,
        damage_panel=[{"unit_id": "U_A", "star": 2, "share": 1.0}], now=12.0,
    ) == "open"
    gd = next(d for d in (tmp_path / "tft-battles").iterdir() if d.is_dir())
    assert (gd / "4-2_scout_1.png").is_file()
    meta = json.loads((gd / "meta.json").read_text(encoding="utf-8"))
    assert meta["augments"] == ["AUG_1", "AUG_2"]
    r42 = meta["rounds"]["4-2"]
    assert r42["streak"] == 4 and r42["streak_kind"] == "win" and r42["shop"] == ["U_A", "U_B"]
    assert r42["bench_count"] == 3 and r42["scouts"][0]["file"] == "4-2_scout_1.png" and r42["damage_panel"][0]["unit_id"] == "U_A"
