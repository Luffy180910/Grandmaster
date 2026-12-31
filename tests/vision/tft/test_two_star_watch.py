"""云顶右侧二星合成播报识别测试：合成命中、升级青色图标排除、三星金星区分、忽略自己第 0 行。"""

from __future__ import annotations

from pathlib import Path

from PIL import Image, ImageDraw

from grandmaster.vision.tft.two_star_watch import (
    AVATAR_DY,
    AVATAR_SZ,
    AVATAR_X0,
    ICON_DX,
    ICON_DY,
    ICON_SZ,
    ROW_YS,
    STAR_DX0,
    STAR_DY0,
    ToastTemplates,
    detect_synthesis_toasts,
)


def _make_icon(path: Path, pattern: str) -> Path:
    im = Image.new("RGB", (48, 48), (28, 32, 42))
    d = ImageDraw.Draw(im)
    if pattern == "ahri":
        d.rectangle((4, 4, 44, 24), fill=(220, 90, 140))
        d.ellipse((12, 16, 36, 42), fill=(245, 220, 195))
        d.rectangle((6, 30, 18, 44), fill=(80, 45, 130))
    elif pattern == "garen":
        d.rectangle((4, 4, 44, 44), fill=(40, 95, 180))
        d.polygon([(24, 6), (42, 42), (6, 42)], fill=(235, 195, 70))
    elif pattern == "jinx":
        d.rectangle((4, 4, 24, 44), fill=(65, 175, 220))
        d.rectangle((24, 4, 44, 44), fill=(220, 60, 120))
        d.ellipse((14, 14, 34, 34), fill=(250, 240, 120))
    im.save(path)
    return path


def _draw_toast(frame: Image.Image, y_est: int, icon: Image.Image, *, star: int = 2, avatar_color=(180, 90, 60), left_x: int = 1078) -> None:
    d = ImageDraw.Draw(frame)
    # 播报卡片底色与银白左侧竖边
    d.rectangle((left_x, y_est, left_x + 150, y_est + 37), fill=(26, 32, 42))
    d.line((left_x, y_est + 2, left_x, y_est + 35), fill=(210, 215, 220), width=1)
    frame.paste(icon.resize((ICON_SZ, ICON_SZ), Image.BICUBIC), (left_x + ICON_DX, y_est + ICON_DY))
    # 星级色块（2★ 银色，3★ 金色）
    sx, sy = left_x + STAR_DX0, y_est + STAR_DY0
    star_col = (240, 190, 50) if star == 3 else (200, 205, 212)
    d.rectangle((sx + 2, sy + 2, sx + 30, sy + 10), fill=star_col)
    # 右侧小小英雄头像（带花纹以便生成非零归一化向量）
    ax, ay = AVATAR_X0, y_est + AVATAR_DY
    d.rectangle((ax, ay, ax + AVATAR_SZ, ay + AVATAR_SZ), fill=(35, 40, 55))
    d.ellipse((ax + 3, ay + 3, ax + AVATAR_SZ - 3, ay + AVATAR_SZ - 3), fill=avatar_color)


def test_detects_two_star_and_three_star_and_rejects_level_up(tmp_path: Path):
    icons = {
        "u_ahri": _make_icon(tmp_path / "ahri.png", "ahri"),
        "u_garen": _make_icon(tmp_path / "garen.png", "garen"),
        "u_jinx": _make_icon(tmp_path / "jinx.png", "jinx"),
    }
    tpl = ToastTemplates(icons)
    frame = Image.new("RGB", (1280, 720), (20, 24, 30))

    # 第 0 行（玩家自己 y=174）不应被扫描
    _draw_toast(frame, 174, Image.open(icons["u_jinx"]), star=2)
    # 对手行 1：阿狸 2★
    _draw_toast(frame, ROW_YS[1], Image.open(icons["u_ahri"]), star=2, avatar_color=(210, 80, 70))
    # 对手行 3：盖伦 3★（金星）
    _draw_toast(frame, ROW_YS[3], Image.open(icons["u_garen"]), star=3, avatar_color=(80, 170, 210))
    # 对手行 5：升级播报（青色箭头图标），必须被排除
    lvl_icon = Image.new("RGB", (48, 48), (40, 195, 235))
    _draw_toast(frame, ROW_YS[5], lvl_icon, star=2, avatar_color=(120, 200, 90))

    got = detect_synthesis_toasts(frame, tpl)
    assert len(got) == 2
    by_row = {t.row_idx: t for t in got}
    assert by_row[1].unit_id == "u_ahri" and by_row[1].star == 2 and by_row[1].score >= 0.75
    assert by_row[3].unit_id == "u_garen" and by_row[3].star == 3
    assert 5 not in by_row
    assert any(abs(v) > 1e-4 for v in by_row[1].player_vec)
