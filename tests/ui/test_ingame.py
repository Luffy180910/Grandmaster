"""叠在客户端和游戏上的那一层：面板放在哪、始终是深色、鼠标点得穿。各块什么时候出来在 ``aram/test_hud.py`` 等里面。"""

import pytest

pytest.importorskip("PySide6")

from PySide6.QtCore import QRect, QSize, Qt  # noqa: E402

from grandmaster.geometry import Rect  # noqa: E402
from grandmaster.ui.ingame.panel import beside_rect, inside_rect  # noqa: E402


def test_inside_panel_stays_inside_the_game():
    game = QRect(100, 50, 1280, 720)
    assert inside_rect(game, QSize(300, 200), 0.2, 16) == QRect(116, 50 + 144, 300, 200)
    r = inside_rect(game, QSize(300, 700), 0.5, 16)  # 面板太高时不超出窗口底部
    assert r.top() + r.height() <= 50 + 720


def test_beside_panel_sits_beside_the_client():
    """放在客户端外面，不挡客户端；旁边放不下时往里挪，刚好不超出屏幕。"""
    screen, size = QRect(0, 0, 1920, 1040), QSize(350, 400)
    client = QRect(200, 100, 1280, 720)
    right = beside_rect(client, screen, size, "right", 0.16, 8)
    assert right == QRect(200 + 1280 + 8, 100 + 115, 350, 400) and not right.intersects(client)
    tight = beside_rect(client, screen, size, "left", 0.16, 8)  # 左边只有 200，放不下
    assert tight.left() == 0 and screen.contains(tight)
    assert beside_rect(QRect(400, 100, 1280, 720), screen, size, "left", 0.16, 8).left() == 42
    full = beside_rect(QRect(0, 0, 1920, 1080), screen, size, "right", 0.16, 8)  # 最大化：贴着屏幕右边
    assert full.left() == 1920 - 350
    low = beside_rect(QRect(200, 700, 1280, 720), screen, size, "right", 0.16, 8)  # 下面有一截在屏幕外
    assert screen.contains(low)
    second = QRect(1920, 0, 1920, 1040)  # 客户端在第二个屏幕上，面板不能跑回第一个
    assert second.contains(beside_rect(QRect(1930, 100, 1280, 720), second, size, "left", 0.16, 8))


def test_windows_are_located_on_their_own_screen(qapp, monkeypatch):
    """每个屏幕缩放可以不一样，都以自己的左上角为原点。"""
    from PySide6.QtGui import QGuiApplication

    from grandmaster.ui.ingame.passthrough import locate

    class Screen:
        def __init__(self, x, y, w, h, scale):
            self.rect, self.scale = QRect(x, y, w, h), scale

        def geometry(self):
            return self.rect

        def availableGeometry(self):  # noqa: N802
            return self.rect.adjusted(0, 0, 0, -40)

        def devicePixelRatio(self):  # noqa: N802
            return self.scale

    laptop, monitor = Screen(0, 0, 1280, 720, 1.5), Screen(1920, 0, 2048, 1152, 1.25)  # 1920×1080 和 2560×1440
    monkeypatch.setattr(QGuiApplication, "screens", staticmethod(lambda: [laptop, monitor]))
    monkeypatch.setattr(QGuiApplication, "primaryScreen", staticmethod(lambda: laptop))
    assert locate(Rect(300, 150, 1200, 750)) == (QRect(200, 100, 800, 500), laptop.availableGeometry())
    assert locate(Rect(1920 + 250, 125, 1600, 900)) == (QRect(1920 + 200, 100, 1280, 720), monitor.availableGeometry())
    assert locate(Rect(9000, 0, 100, 100))[1] == laptop.availableGeometry()  # 哪个屏幕都不在


def test_panels_stay_dark_in_light_mode(qapp, window, ingame):
    """面板始终是深色的，字不能跟着浅色外观变成深色。"""
    window.settings_page.look.set_appearance("light")
    champ, build = ingame.aram.champ, ingame.aram.build
    for panel, text in ((champ, champ.verdict), (build, build.extra)):
        text.setText("HHHHHH")  # 测试机上可能没有中文字体
        panel.adjustSize()
        image = panel.grab().toImage()
        assert image.pixelColor(8, 8).lightness() < 40, type(panel).__name__
        area = text.geometry()
        brightest = max(image.pixelColor(x, y).lightness() for x in range(area.left(), area.left() + 60)
                        for y in range(area.top(), area.bottom()))
        assert brightest > 120, type(panel).__name__


def test_panels_let_clicks_through(ingame):
    """都不抢焦点、不挡鼠标。只有选人面板能点：点替补席上的英雄直接换。"""
    panels = [w for part in ingame.parts for w in part.windows()]
    champ = ingame.aram.champ
    assert champ in panels and len(panels) >= 8
    for w in panels:
        flags, name = w.windowFlags(), type(w).__name__
        assert flags & Qt.WindowDoesNotAcceptFocus and w.testAttribute(Qt.WA_ShowWithoutActivating), name
        assert flags & Qt.WindowStaysOnTopHint and flags & Qt.FramelessWindowHint, name
        through = bool(flags & Qt.WindowTransparentForInput)
        assert through == w.testAttribute(Qt.WA_TransparentForMouseEvents) == (w is not champ), name
    assert champ.bars.focusPolicy() == Qt.NoFocus
