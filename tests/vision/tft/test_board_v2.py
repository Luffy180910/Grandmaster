"""云顶棋盘 1080p 真机标定回归测试：50px 敌方红条、千血刻度、暖色地板过滤、原生冰银 2★/金 3★ 与翻转底库检索。"""

from __future__ import annotations

import numpy as np
from PIL import Image, ImageDraw

from grandmaster.data.bundled import bundled_tft_gallery
from grandmaster.vision.tft.board import _detect_bars, _detect_star
from grandmaster.vision.tft.embedder import EMBED_DIM, FG_PATCHES, UnitFeature
from grandmaster.vision.tft.gallery import UnitGallery
from grandmaster.vision.tft.hud import HudReader


def test_detect_bars_handles_50px_enemy_1000hp_ticks_and_rejects_warm_floor():
    frame = Image.new("RGB", (1280, 720), (30, 34, 42))
    d = ImageDraw.Draw(frame)

    # 1. 敌方 50px 宽红条（带上下黑边框与蓝条槽）
    ex, ey, ew = 400, 120, 50
    d.rectangle((ex - 1, ey - 2, ex + ew + 1, ey + 7), fill=(15, 18, 22))
    d.rectangle((ex, ey, ex + ew - 1, ey + 2), fill=(190, 24, 16))

    # 2. 己方 43px 高血量绿条（中间带 2px 粗的 1000 血黑刻度）
    ax, ay, aw = 520, 260, 43
    d.rectangle((ax - 1, ay - 2, ax + aw + 1, ay + 7), fill=(15, 18, 22))
    d.rectangle((ax, ay, ax + aw - 1, ay + 2), fill=(12, 200, 14))
    d.rectangle((ax + 20, ay, ax + 21, ay + 2), fill=(40, 45, 50))

    # 3. 暖橙红棋盘地板伪造条（无顶部黑边框、低饱和棕红）→ 必须过滤掉！
    fx, fy, fw = 600, 200, 42
    d.rectangle((fx, fy - 4, fx + fw, fy + 8), fill=(134, 70, 64))

    bars = _detect_bars(frame)
    by_team = {t: (x, y, w) for t, x, y, w in bars}
    assert "b" in by_team and abs(by_team["b"][0] - ex) <= 2 and by_team["b"][2] >= 48
    assert "a" in by_team and abs(by_team["a"][0] - ax) <= 2 and by_team["a"][2] >= 40
    assert len(bars) == 2


def test_detect_star_distinguishes_native_1080p_silver_2star_and_gold_3star():
    frame = Image.new("RGB", (1280, 720), (30, 34, 42))
    native = Image.new("RGB", (1920, 1080), (30, 34, 42))
    dn = ImageDraw.Draw(native)

    # 2★ 冰银蓝大菱形（b - r >= 35）
    bx2, by2 = 500, 240
    dn.rectangle((round((bx2 - 12) * 1.5), round((by2 - 3) * 1.5), round((bx2 - 3) * 1.5), round((by2 + 8) * 1.5)), fill=(155, 195, 225))
    # 3★ 金色大菱形
    bx3, by3 = 650, 240
    dn.rectangle((round((bx3 - 12) * 1.5), round((by3 - 3) * 1.5), round((bx3 - 3) * 1.5), round((by3 + 8) * 1.5)), fill=(235, 185, 45))
    # 1★ 铜色小三角
    bx1, by1 = 800, 240
    dn.rectangle((round((bx1 - 9) * 1.5), round((by1) * 1.5), round((bx1 - 3) * 1.5), round((by1 + 5) * 1.5)), fill=(175, 110, 65))

    assert _detect_star(frame, bx2, by2, native=native) == 2
    assert _detect_star(frame, bx3, by3, native=native) == 3
    assert _detect_star(frame, bx1, by1, native=native) == 1


def test_bundled_s19_gallery_and_match_pairs():
    path = bundled_tft_gallery(19)
    assert path is not None and path.is_file()
    gal = UnitGallery.load(base_path=path)
    units, samples = gal.stats()
    assert units >= 80 and samples >= 250
    counts = gal.unit_counts()
    for uid in (
        "DA_Yunara19",
        "DA_Ashe19",
        "DA_Zoe19",
        "DA_Ziggs19",
        "DA_Karthus19",
        "DA_Ezreal19",
        "DA_Amumu19",
        "DA_Janna19",
        "DA_Wukong19",
        "DA_Gnar19",
        "DA_Lux19",
        "DA_Draven19",
        "DA_Thresh19",
        "DA_Jhin19",
        "DA_Samira19",
        "DA_Vladimir19",
        "DA_TwistedFate19",
        "DA_Rell19",
        "DA_Gwen19",
        "DA_Shyvana19",
        "DA_Tibbers19",
        "DA_Lulu19",
    ):
        assert counts.get(uid, 0) >= 1, uid

    # 验证 match_pairs 会合并原图与水平翻转图的最大分
    rng = np.random.default_rng(7)
    g2 = UnitGallery()
    feats = {}
    for uid in ("u_a", "u_b", "u_c", "u_d"):
        c = rng.standard_normal(EMBED_DIM).astype(np.float16)
        f = rng.standard_normal(EMBED_DIM).astype(np.float16)
        p = rng.standard_normal((FG_PATCHES, EMBED_DIM)).astype(np.float16)
        feats[uid] = UnitFeature(c, f, p)
        g2.add(uid, feats[uid], source="manual")

    noise = UnitFeature(
        rng.standard_normal(EMBED_DIM).astype(np.float16),
        rng.standard_normal(EMBED_DIM).astype(np.float16),
        rng.standard_normal((FG_PATCHES, EMBED_DIM)).astype(np.float16),
    )
    res = g2.match_pairs([noise], [feats["u_c"]], top_k=3)
    assert res[0].candidates[0][0] == "u_c" and res[0].confident


def test_hud_reads_self_hp_on_lower_rank_row_with_gold_ring():
    from tests.vision.tft.test_hud import FULL, Screen

    s = Screen(FULL).show("4-2", 25, 8, None)
    # 在第 4 行（row=3，1080p y≈432）画本人大号白字血量 44 与右侧亮金色头像框
    row = 3
    s.write("44", 1808.8 - 13.5, round(195 + row * 80.2), "right")
    s.block(1836, round(176 + row * 80.2), 70, 56, "right", (225, 180, 55))
    got = HudReader(s.grab).look(FULL)
    assert got is not None and got.stage == "4-2" and got.hp == 44
