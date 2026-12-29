"""云顶棋盘离线读屏测试：用合成血条、星级徽章与装备图标验证检测、六角格投影与排除小小英雄/备战席。"""

from __future__ import annotations

from PIL import Image, ImageDraw

from grandmaster.vision.tft.board import IconTemplates, scan_board, snap_hex


def _draw_unit(
    im: Image.Image,
    bx: int,
    by: int,
    team: str,
    star: int = 1,
    bar_w: int = 41,
    item_img: Image.Image | None = None,
) -> None:
    d = ImageDraw.Draw(im)
    # 外框 + 血条 + 蓝条暗框
    d.rectangle((bx - 1, by - 1, bx + bar_w, by + 8), fill=(12, 20, 24))
    hp_color = (40, 195, 45) if team == "a" else (190, 35, 25)
    d.rectangle((bx, by, bx + bar_w - 1, by + 3), fill=hp_color)
    d.rectangle((bx, by + 5, bx + bar_w - 1, by + 7), fill=(15, 25, 35))
    # 左侧星级徽章
    if star == 2:
        d.rectangle((bx - 11, by - 3, bx - 2, by - 2), fill=(25, 25, 25))
        d.rectangle((bx - 10, by - 1, bx - 2, by + 6), fill=(195, 200, 205))
    elif star == 3:
        d.rectangle((bx - 11, by - 3, bx - 2, by - 2), fill=(25, 25, 25))
        d.rectangle((bx - 10, by - 1, bx - 2, by + 6), fill=(235, 190, 40))
    else:
        d.rectangle((bx - 8, by + 1, bx - 2, by + 5), fill=(155, 105, 70))
    if item_img is not None:
        # 血条下方装备槽
        x0, y0 = bx - 6, by + 8
        d.rectangle((x0 - 1, y0 - 1, x0 + 15, y0 + 15), fill=(15, 15, 15))
        im.paste(item_img.resize((15, 15)), (x0, y0))


def test_detects_both_teams_stars_items_and_ignores_little_legend_and_bench(tmp_path):
    # 生成两张区分度明显的假装备图标
    icon_a = Image.new("RGB", (32, 32), (20, 40, 200))
    ImageDraw.Draw(icon_a).rectangle((4, 4, 18, 28), fill=(240, 220, 40))
    p_a = tmp_path / "item_a.png"
    icon_a.save(p_a)

    icon_b = Image.new("RGB", (32, 32), (200, 30, 30))
    ImageDraw.Draw(icon_b).ellipse((4, 4, 28, 28), fill=(30, 230, 120))
    p_b = tmp_path / "item_b.png"
    icon_b.save(p_b)

    tpl = IconTemplates({"ITEM_A": p_a, "ITEM_B": p_b})
    frame = Image.new("RGB", (1280, 720), (60, 165, 155))  # 模拟青绿色棋盘地板
    _draw_unit(frame, 664, 238, "a", star=2, item_img=icon_a)   # 己方前排 2★ 带装备 A
    _draw_unit(frame, 446, 392, "a", star=3)                    # 己方后排 3★
    _draw_unit(frame, 700, 200, "b", star=1, item_img=icon_b)   # 敌方前排 1★ 带装备 B
    _draw_unit(frame, 500, 210, "a", star=1, bar_w=64)          # 小小英雄宽血条 → 应排除
    _draw_unit(frame, 570, 468, "a", star=2)                    # 备战席 y>=445 → 应排除

    scan = scan_board(frame, tpl)
    assert len(scan.team_a) == 2 and len(scan.team_b) == 1
    front_a = min(scan.team_a, key=lambda s: s.row)
    back_a = max(scan.team_a, key=lambda s: s.row)
    assert front_a.row == 0 and front_a.star == 2 and front_a.items == ("ITEM_A",)
    assert back_a.row == 3 and back_a.star == 3 and back_a.items == ()
    assert scan.team_b[0].row == 0 and scan.team_b[0].star == 1 and scan.team_b[0].items == ("ITEM_B",)


def test_snap_hex_avoids_duplicate_cells():
    used = set()
    p1 = snap_hex("a", 644.0, 392.0, used)
    used.add(p1)
    p2 = snap_hex("a", 645.0, 392.0, used)
    assert p1 != p2 and 0 <= p2[0] <= 3 and 0 <= p2[1] <= 6


def test_scouting_enemy_in_bottom_half_maps_rows_without_squashing():
    """备战切去侦查对手棋盘时，敌方红条在屏幕下半盘，不应被硬压到前排第 0 行。"""
    tpl = IconTemplates({})
    frame = Image.new("RGB", (1280, 720), (60, 165, 155))
    _draw_unit(frame, 664, 240, "b", star=2)  # 对手前排 row=0
    _draw_unit(frame, 644, 392, "b", star=1)  # 对手后排 row=3
    scan = scan_board(frame, tpl)
    assert len(scan.team_a) == 0 and len(scan.team_b) == 2
    assert {s.row for s in scan.team_b} == {0, 3}


def test_detects_shielded_bar_and_crops_hi_res_native_body():
    """刚开打带白色护盾的血条不漏检；高分屏（1080p）下身体裁图保持原生高分辨尺寸。"""
    tpl = IconTemplates({})
    frame = Image.new("RGB", (1280, 720), (60, 165, 155))
    d = ImageDraw.Draw(frame)
    bx, by = 664, 238
    d.rectangle((bx - 1, by - 1, bx + 42, by + 8), fill=(12, 20, 24))
    d.rectangle((bx, by, bx + 23, by + 3), fill=(40, 195, 45))      # 24px 绿血
    d.rectangle((bx + 24, by, bx + 41, by + 3), fill=(225, 225, 225))  # 18px 白色护盾
    d.rectangle((bx, by + 5, bx + 41, by + 7), fill=(15, 25, 35))
    hi = frame.resize((1920, 1080), Image.NEAREST)
    scan = scan_board(hi, tpl)
    assert len(scan.team_a) == 1
    body = scan.team_a[0].body
    assert body is not None and body.size == (96, 108)  # 64*1.5 x 72*1.5 原生裁图
