"""颜色、字体、线条、文字排版、头像和图标。"""

import pytest

pytest.importorskip("PySide6")


def test_avatar_is_a_square_cut_from_the_middle(qapp, tmp_path):
    from PySide6.QtCore import QRectF
    from PySide6.QtGui import QColor, QImage, QPainter, QPixmap

    from grandmaster.ui.theme import Theme, paint_avatar

    photo = QImage(80, 40, QImage.Format_RGB32)  # 左右两边是蓝的，中间一块是红的
    photo.fill(QColor("#0000ff"))
    for x in range(20, 60):
        for y in range(40):
            photo.setPixelColor(x, y, QColor("#ff0000"))
    path = tmp_path / "a.png"
    photo.save(str(path))

    def drawn(image_path: str) -> QImage:
        pm = QPixmap(76, 76)
        p = QPainter(pm)
        paint_avatar(p, Theme.create(), QRectF(0, 0, 76, 76), "luffy", image_path)
        p.end()
        return pm.toImage()

    picture, pixel, letter = drawn(str(path)), drawn(""), drawn("monogram")
    for at in ((38, 38), (3, 3), (72, 72)):  # 铺满到四个角，两边多出来的裁掉
        c = picture.pixelColor(*at)
        assert c.red() > 200 and c.blue() < 60, at
    assert pixel.pixelColor(3, 3).name() == "#f6f4e8" and pixel.pixelColor(38, 20).name() == "#0a0a0a"
    assert drawn("没有这个文件.png") == pixel and pixel != letter
    assert letter.pixelColor(3, 3) == Theme.create().color("panel")


def test_icon_cache_reads_bundled_icons(qapp, tmp_path):
    import hashlib

    from PySide6.QtGui import QColor, QImage

    from grandmaster.ui.icons import IconCache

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

    from grandmaster.ui.widgets.bars import BAR_NUM_W, delta_axis

    r = QRectF(10, 0, 300, 40)
    zero, per = delta_axis(r, [6.0, 2.0])
    assert zero == 11 and zero + 6.0 * per + 7 + BAR_NUM_W <= r.right() + 1
    zero, per = delta_axis(r, [6.0, -3.0])
    assert zero - 3.0 * per - 7 - BAR_NUM_W >= r.left() - 1 and zero + 6.0 * per + 7 + BAR_NUM_W <= r.right() + 1


def test_text_contrast_in_both_themes():
    """两套外观、每种强调色，小字和它的底对比度都要够（WCAG AA：4.5）。"""
    from grandmaster.ui.theme import ACCENTS, Theme

    def lum(c):
        v = [x / 12.92 if x <= 0.03928 else ((x + 0.055) / 1.055) ** 2.4 for x in (c.redF(), c.greenF(), c.blueF())]
        return 0.2126 * v[0] + 0.7152 * v[1] + 0.0722 * v[2]

    def ratio(a, b):
        hi, lo = sorted((lum(a), lum(b)), reverse=True)
        return (hi + 0.05) / (lo + 0.05)

    pairs = [(ink, "bg") for ink in ("ink", "ink-2", "fig-cap-ink", "accent", "diff-add", "diff-del")]
    pairs += [("bg", "invert"), ("tile-ink", "tile"), ("ink", "panel-2"), ("ink", "bg-raised")]
    low = [(mode, name, ink, ground) for mode in ("dark", "light") for name, accent in ACCENTS.items()
           for ink, ground in pairs
           if ratio((t := Theme.create(accent, mode)).color(ink), t.color(ground)) < 4.5]
    assert not low


def test_unknown_color_names_fail_loudly(qapp):
    """写错颜色名要当场报错，不能画出一片黑。"""
    from grandmaster.ui.theme import Theme

    theme = Theme.create()
    with pytest.raises(KeyError):
        theme.color("brass")
    assert theme.color("line-soft").alpha() == 0x1C  # 网页的写法，透明度在最后
    assert "rgba(" in theme.css("line-soft") and theme.css("ink") == "#141413"


def test_own_fonts_have_the_marks_we_write(qapp):
    """自带的字体只留了用得到的字：缺了的会换成别的字体，粗细高低就对不齐。中文标点正相反，要用中文字体的。"""
    from PySide6.QtGui import QFontMetrics, QRawFont

    from grandmaster.ui.theme import ASSETS, Theme
    from grandmaster.ui.theme.fonts import FILES, MONO, SANS

    theme = Theme.create()
    assert (theme.fonts.sans, theme.fonts.mono) == (SANS, MONO)
    for name in FILES:
        raw = QRawFont(str(ASSETS / f"{name}.ttf"), 20)
        missing = [c for c in "0123456789+-−±.,%/:()[]&→←–×ABCXYZabcxyzé" if not raw.supportsCharacter(ord(c))]
        assert not missing, (name, missing)
        assert not [c for c in "“”‘’…—·，。、：；！？（）「」" if raw.supportsCharacter(ord(c))], name
    fm = QFontMetrics(theme.font("data"))
    assert fm.horizontalAdvance("1111") == fm.horizontalAdvance("8888")  # 数字一样宽，上下才对得齐


def test_long_tips_are_folded(qapp):
    """悬停提示不会自己换行，长句子不折开会横跨整个屏幕。短的一行和空行照原样。"""
    from PySide6.QtGui import QFontMetrics

    from grandmaster.ui.theme import Theme
    from grandmaster.ui.widgets.prose import TIP_WIDTH, fold

    font = Theme.create().font("note")
    sentence = "每次参与击杀都会获得一层，使你的攻击力和法术强度提升5%，持续15秒。" * 4
    short, blank, *rest = fold(f"灵巧\n\n{sentence}", font).split("\n")
    assert (short, blank) == ("灵巧", "") and len(rest) > 2 and "".join(rest) == sentence
    assert max(QFontMetrics(font).horizontalAdvance(line) for line in rest) <= TIP_WIDTH + 1


def test_thin_lines_are_even_at_fractional_scaling(qapp):
    """屏幕缩放 150% 时，一条线不管落在哪儿都是一个像素；方框四条边一样粗，角上正好接住。"""
    from PySide6.QtCore import QRectF
    from PySide6.QtGui import QColor, QImage, QPainter

    from grandmaster.ui.theme.shapes import fill, frame

    img = QImage(120, 120, QImage.Format_RGB32)
    img.setDevicePixelRatio(1.5)
    img.fill(QColor("white"))
    black = QColor("black")
    p = QPainter(img)
    for i in range(6):
        fill(p, 0, 3 + i * 5, 30, 1, black)
    frame(p, QRectF(41, 3, 30, 30), black)
    p.end()
    dark = lambda x, y: img.pixelColor(x, y).lightness() < 128  # noqa: E731
    column = [dark(10, y) for y in range(60)]
    assert sum(column) == 6 and not any(a and b for a, b in zip(column, column[1:]))
    box = [(x, y) for x in range(55, 115) for y in range(60) if dark(x, y)]
    left, right = min(x for x, _ in box), max(x for x, _ in box)
    top, bottom = min(y for _, y in box), max(y for _, y in box)
    assert len(box) == 2 * (right - left + 1) + 2 * (bottom - top + 1) - 4  # 正好一圈，一个像素粗


def test_wrapped_text_breaks_after_marks(qapp):
    """一行放不下时在句号后面换行，一串名字在顿号、箭头后面换；有一段自己就放不下，才在中间断开。"""
    from PySide6.QtGui import QFontMetrics

    from grandmaster.ui.theme import Theme
    from grandmaster.ui.widgets.basic import label

    font = Theme.create().font("cell")
    wide = QFontMetrics(font).horizontalAdvance  # 测试机上的中文字体不一样宽，所以现量

    def lines(text: str, width: int, marks: str = "。") -> list[str]:
        lb = label(text, wrap=True)
        lb.setFont(font)
        lb.break_after = marks
        lb.heightForWidth(width)
        return [part.text()[line.textStart():line.textStart() + line.textLength()]
                for part in lb._layouts for line in (part.lineAt(i) for i in range(part.lineCount()))]

    first, second = "第一句话有十个字呢。", "第二句也不短。"
    two = first + second
    assert lines(two, wide(two) + 10) == [two]
    room = wide(first + second[:2]) + 2  # 第一行还放得下后一句的两个字
    assert lines(two, room) == [first, second]
    assert lines(two, room, "")[0].startswith(first + second[0])
    narrow = lines(two, wide(first) // 2)
    assert "".join(narrow) == two and len(narrow) > 2
    names = "挺进破坏者 → 幻影之舞 → 无尽之刃"
    assert lines(names, wide("挺进破坏者 → 幻影之舞 → 无") + 2, "、→") == ["挺进破坏者 → 幻影之舞 → ", "无尽之刃"]


def test_wrapped_text_asks_for_the_height_it_really_needs(qapp):
    """限了最大宽度的文字，在更宽的一栏里也要按自己的宽度算高度，不然最后一行会被切掉。"""
    from PySide6.QtWidgets import QVBoxLayout, QWidget

    from grandmaster.ui.widgets.basic import label

    box = QWidget()
    lay = QVBoxLayout(box)
    lb = label("很长的一段说明文字" * 12, "faint", wrap=True)
    lb.setMaximumWidth(300)
    lay.addWidget(lb)
    lay.addStretch(1)
    box.resize(900, 400)
    box.show()
    qapp.processEvents()
    assert lb.width() == 300 and lb.height() >= lb.heightForWidth(300)


def test_neighbours_step_back_when_one_row_is_pointed_at(qapp):
    from PySide6.QtCore import QEvent, QObject, QPointF
    from PySide6.QtGui import QEnterEvent
    from PySide6.QtWidgets import QWidget

    from grandmaster.ui.theme.motion import DIM
    from grandmaster.ui.widgets.fade import Fader

    owner, rows = QObject(), [QWidget() for _ in range(3)]
    fader = Fader(owner)
    fader.set_rows(rows)
    here = QPointF(1, 1)
    qapp.sendEvent(rows[1], QEnterEvent(here, here, here))
    assert [r.level for r in rows] == [DIM, 1.0, DIM]
    qapp.sendEvent(rows[1], QEvent(QEvent.Type.Leave))
    assert [r.level for r in rows] == [1.0] * 3
    qapp.sendEvent(rows[0], QEnterEvent(here, here, here))
    fader.set_rows(rows[:2])  # 换了一批，上一次指着哪一行不算数了
    assert [r.level for r in rows[:2]] == [1.0, 1.0]


def test_animations_end_in_the_right_place(qapp, monkeypatch):
    """真的窗口上，旁边的行慢慢退后，换深浅时旧的样子盖在上面淡掉。都要停在最后的样子，淡完的那层要删掉。"""
    from PySide6.QtCore import QObject, QPointF
    from PySide6.QtGui import QEnterEvent
    from PySide6.QtWidgets import QWidget

    from grandmaster.ui.shell.look_fade import LookFade
    from grandmaster.ui.theme import motion
    from grandmaster.ui.widgets.fade import Fader
    from tests.helpers import wait_for

    monkeypatch.setattr(motion, "allowed", lambda: True)
    owner, rows = QObject(), [QWidget() for _ in range(2)]
    fader = Fader(owner)
    fader.set_rows(rows)
    here = QPointF(1, 1)
    qapp.sendEvent(rows[0], QEnterEvent(here, here, here))
    assert rows[1].level > motion.DIM  # 刚开始，还没退到底
    assert wait_for(lambda: rows[1].level == motion.DIM) and rows[0].level == 1.0

    window = QWidget()
    window.resize(60, 40)
    window.show()
    LookFade(window).start()
    assert len(window.findChildren(LookFade)) == 1
    assert wait_for(lambda: not window.findChildren(LookFade))


def test_reduced_motion_is_respected(monkeypatch):
    """系统里关了动画就不动；读不到这项设置的旧版 Qt 照常动。"""
    from types import SimpleNamespace as Obj

    from PySide6.QtCore import Qt

    from grandmaster.ui.theme import motion

    def system(platform: str, hints: Obj) -> None:
        app = Obj(platformName=lambda: platform, styleHints=lambda: hints)
        monkeypatch.setattr(motion, "QGuiApplication", Obj(instance=lambda: app))

    wants = lambda x: Obj(accessibility=lambda: Obj(motionPreference=lambda: x))  # noqa: E731
    system("windows", wants(Qt.MotionPreference.NoPreference))
    assert motion.allowed()
    system("windows", wants(Qt.MotionPreference.ReducedMotion))
    assert not motion.allowed()
    system("windows", Obj())
    assert motion.allowed()
    system("offscreen", wants(Qt.MotionPreference.NoPreference))
    assert not motion.allowed()


def test_packaged_icon_matches_the_drawn_one(qapp):
    """packaging/app.ico 是提交进仓库的固定文件：改了 app_icon 的样子要运行 packaging/make_icon.py 重新生成。"""
    from pathlib import Path

    from PIL import Image, ImageChops, ImageStat
    from PySide6.QtGui import QImage

    from grandmaster.ui.theme import app_icon

    drawn = app_icon().pixmap(256, 256).toImage().convertToFormat(QImage.Format_RGBA8888)
    ico = Image.open(Path(__file__).resolve().parents[2] / "packaging" / "app.ico")
    assert {(16, 16), (32, 32), (48, 48), (256, 256)} <= ico.info["sizes"]
    ours = Image.frombytes("RGBA", (256, 256), bytes(drawn.constBits()))
    assert max(ImageStat.Stat(ImageChops.difference(ours, ico.convert("RGBA"))).mean) < 0.5  # 不同机器画的会差一点点


def test_app_icon_stays_the_same(qapp):
    """程序图标不跟着界面的样子变：它一变，启动器和主程序文件都要重下（见 theme/app_icon.py）。"""
    from grandmaster.ui.theme import app_icon

    icon = app_icon().pixmap(256, 256).toImage()
    assert icon.pixelColor(1, 1).alpha() == 0  # 背景透明
    assert icon.pixelColor(128, 70).name() == "#0a0a0a"  # 头发
    assert icon.pixelColor(105, 160).name() == "#ce2c32"  # 红背心


def test_app_icon_is_sharp(qapp):
    """32、48、256 像素正好能一格一格地放大：只有原图里的颜色，没有糊出来的。"""
    from PySide6.QtGui import QImage

    from grandmaster.ui.theme import ASSETS, app_icon

    def colors(image: QImage) -> set[int]:
        return {image.pixel(x, y) for x in range(image.width()) for y in range(image.height())}

    original = colors(QImage(str(ASSETS / "luffy.png")))
    for size in (32, 48, 256):
        assert colors(app_icon().pixmap(size, size).toImage()) <= original, size


def test_luffy_sprites_have_distinct_expressions(qapp):
    """空白页路飞的每种表情都从原图 32×46 派生，背景保持透明，且彼此有像素差异。"""
    from grandmaster.ui.theme.pixels import LUFFY_FACES, LUFFY_H, LUFFY_W, luffy_sprite

    normal = luffy_sprite("normal")
    assert (normal.width(), normal.height()) == (LUFFY_W, LUFFY_H)
    assert normal.pixelColor(0, 0).alpha() == 0
    for face in LUFFY_FACES:
        img = luffy_sprite(face)
        assert (img.width(), img.height()) == (LUFFY_W, LUFFY_H)
        assert img.pixelColor(0, 0).alpha() == 0
        if face != "normal":
            assert img != normal, face


def test_blank_luffy_idle_actions_and_reset(qapp, monkeypatch):
    """空白页路飞在允许动效时会播放随机待机动作，隐藏后停止并回到静止姿态；禁止动效时不动。"""
    from grandmaster.ui.theme import Theme, motion
    from grandmaster.ui.widgets.blank import ACTIONS, REST, Blank

    blank = Blank(Theme.create(), "暂时还没有内容")
    blank.resize(520, 168)
    blank.show()
    assert not blank._idle.isActive() and blank.frame == REST  # offscreen 默认不动

    monkeypatch.setattr(motion, "allowed", lambda: True)
    blank.hide()
    blank.show()
    assert blank._idle.isActive()

    blank._pick_action()
    assert blank._action_name in ACTIONS
    assert blank.frame != REST

    blank.hide()
    assert not blank._idle.isActive() and not blank._step.isActive()
    assert blank.frame == REST


def test_blank_luffy_is_outlined_only_in_dark(qapp):
    """深色外观下黑头发外面描一格浅色的边，人本身不变；换回浅色就没有。"""
    from PySide6.QtCore import QPoint

    from grandmaster.ui.theme import Theme
    from grandmaster.ui.theme.pixels import LUFFY_H, LUFFY_W, luffy_sprite
    from grandmaster.ui.widgets.blank import PIXEL, Blank, X

    theme = Theme.create(mode="dark")
    blank = Blank(theme, "暂时还没有内容")
    blank.resize(520, 168)
    art = luffy_sprite()
    x = LUFFY_W // 2
    top = next(y for y in range(LUFFY_H) if art.pixelColor(x, y).alpha())  # 这一列头发的最高处
    hair = QPoint(X + x * PIXEL, (168 - LUFFY_H * PIXEL) // 2 + top * PIXEL)
    above = hair - QPoint(0, 1)

    dark = blank.grab().toImage()
    assert dark.pixelColor(above) == theme.color("ink-3")
    assert dark.pixelColor(hair) == art.pixelColor(x, top)

    theme.set_look(theme.accent_setting, "light")
    light = blank.grab().toImage()
    assert light.pixelColor(above) != theme.color("ink-3")
    assert light.pixelColor(hair) == art.pixelColor(x, top)
