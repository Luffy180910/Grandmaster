"""配色、头像、图标和横条。"""

import pytest

pytest.importorskip("PySide6")


def test_avatar_from_image(qapp, tmp_path):
    from PySide6.QtGui import QColor, QImage

    from hexaram.ui.theme import Theme, avatar_pixmap

    img = QImage(64, 40, QImage.Format_RGB32)
    img.fill(QColor("#ff0000"))
    path = tmp_path / "a.png"
    img.save(str(path))
    theme = Theme.create()
    pm = avatar_pixmap(theme, 76, "L", str(path))
    center = pm.toImage().pixelColor(38, 38)
    assert center.red() > 200 and center.green() < 60
    corner = pm.toImage().pixelColor(1, 1)
    assert corner.alpha() == 0  # 六边形之外透明
    assert not avatar_pixmap(theme, 76, "L", "").isNull()


def test_icon_cache_reads_bundled_icons(qapp, tmp_path):
    import hashlib

    from PySide6.QtGui import QColor, QImage

    from hexaram.ui.icons import IconCache

    url = "https://example.invalid/item/3157.png"
    bundled = tmp_path / "icons"
    bundled.mkdir()
    img = QImage(8, 8, QImage.Format_RGB32)
    img.fill(QColor("#00ff00"))
    img.save(str(bundled / (hashlib.sha1(url.encode()).hexdigest() + ".png")))
    cache = IconCache(tmp_path / "cache", bundled_dir=bundled)
    pm = cache.get(url)
    assert pm is not None and not pm.isNull()
    assert cache._nam is None  # 没有发网络请求


def test_delta_axis_uses_full_width_when_all_positive(qapp):
    from PySide6.QtCore import QRectF

    from hexaram.ui.widgets.bars import BAR_NUM_W, delta_axis

    r = QRectF(10, 0, 300, 40)
    zero, per = delta_axis(r, [6.0, 2.0])
    assert zero == 11 and zero + 6.0 * per + 7 + BAR_NUM_W <= r.right() + 1
    zero, per = delta_axis(r, [6.0, -3.0])
    assert zero - 3.0 * per - 7 - BAR_NUM_W >= r.left() - 1 and zero + 6.0 * per + 7 + BAR_NUM_W <= r.right() + 1


def test_text_contrast_in_both_themes():
    """两套配色里，正文和次要文字在页面、侧栏、卡片上的对比度都要够（WCAG AA：4.5）。"""
    from hexaram.ui.theme import ACCENTS, Theme

    def lum(c):
        v = [x / 12.92 if x <= 0.03928 else ((x + 0.055) / 1.055) ** 2.4 for x in (c.redF(), c.greenF(), c.blueF())]
        return 0.2126 * v[0] + 0.7152 * v[1] + 0.0722 * v[2]

    def ratio(a, b):
        hi, lo = sorted((lum(a), lum(b)), reverse=True)
        return (hi + 0.05) / (lo + 0.05)

    low = []
    for mode in ("dark", "light"):
        for name, accent in ACCENTS.items():
            t = Theme.create(accent, mode)
            for bg in ("ink", "deck", "panel"):
                for fg in ("chalk", "fog", "dim", "brass", "up", "down", "accent"):
                    r = ratio(t.color(fg), t.color(bg))
                    if r < 4.5:
                        low.append((mode, name, fg, bg, round(r, 2)))
    assert not low


def test_packaged_icon_matches_the_drawn_one(qapp):
    """packaging/app.ico 是提交进仓库的固定文件：改了 app_icon 的样子要运行 packaging/make_icon.py 重新生成。"""
    from pathlib import Path

    from PIL import Image, ImageChops, ImageStat
    from PySide6.QtGui import QImage

    from hexaram.ui.theme import Theme, app_icon

    drawn = app_icon(Theme.create()).pixmap(256, 256).toImage().convertToFormat(QImage.Format_RGBA8888)
    ico = Image.open(Path(__file__).resolve().parents[2] / "packaging" / "app.ico")
    assert {(16, 16), (32, 32), (48, 48), (256, 256)} <= ico.info["sizes"]
    ours = Image.frombytes("RGBA", (256, 256), bytes(drawn.constBits()))
    assert max(ImageStat.Stat(ImageChops.difference(ours, ico.convert("RGBA"))).mean) < 0.5  # 不同机器画的会差一点点


def test_app_icon_does_not_follow_ui_palette(qapp):
    """程序图标固定：它一变，增量更新包就生成不了（见 theme.ICON_PALETTE）。"""
    from hexaram.ui.theme import Theme, app_icon

    dark, light = (app_icon(Theme.create(mode=m)).pixmap(256, 256).toImage() for m in ("dark", "light"))
    assert dark == light
    assert dark.pixelColor(40, 128).name() == "#131c27"  # 底色
    ring = dark.pixelColor(128, 8)  # 顶端的描边
    assert abs(ring.red() - 0xD4) < 12 and abs(ring.green() - 0xA3) < 12
