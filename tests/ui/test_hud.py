"""悬浮面板：位置计算、显示条件和调度。"""

import pytest

pytest.importorskip("PySide6")

from grandmaster.geometry import Rect  # noqa: E402
from grandmaster.system.windows import WindowInfo  # noqa: E402


def test_build_panel_stays_inside_the_game(qapp):
    from PySide6.QtCore import QRect, QSize

    from grandmaster.ui.ingame.hud import inside_rect

    game = QRect(100, 50, 1280, 720)
    assert inside_rect(game, QSize(300, 200), 0.2, 16) == QRect(116, 50 + 144, 300, 200)
    r = inside_rect(game, QSize(300, 700), 0.5, 16)  # 面板太高时不超出窗口底部
    assert r.top() + r.height() <= 50 + 720


def test_champ_panel_sits_beside_the_client(qapp):
    """放在客户端外面，不挡客户端；旁边放不下时往里挪，刚好不超出屏幕。"""
    from PySide6.QtCore import QRect, QSize

    from grandmaster.ui.ingame.hud import beside_rect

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


def test_champ_panel_does_not_touch_a_usual_client(qapp):
    """1920 宽的屏幕，1280 宽的客户端居中：右边那一条正好放得下。"""
    from PySide6.QtCore import QRect, QSize

    from grandmaster.ui.ingame.hud import GAP, ChampSelectHud, beside_rect

    client, screen = QRect(320, 180, 1280, 720), QRect(0, 0, 1920, 1040)
    for side in ("left", "right"):
        panel = beside_rect(client, screen, QSize(ChampSelectHud.WIDTH, 400), side, 0.16, GAP)
        assert screen.contains(panel) and not panel.intersects(client)


def test_panels_stay_dark_in_light_mode(qapp):
    """面板始终是深色的，字不能跟着浅色外观变成深色。"""
    from PySide6.QtGui import QImage

    from grandmaster.ui.ingame.hud import BuildHud, ChampSelectHud
    from grandmaster.ui.theme import Theme

    style, palette, font = qapp.styleSheet(), qapp.palette(), qapp.font()
    theme = Theme.create(mode="light")
    theme.apply(qapp)
    try:
        champ, build = ChampSelectHud(theme.hud()), BuildHud(theme.hud(), None, "ctrl+alt+b")
        for panel, text in ((champ, champ.verdict), (build, build.extra)):
            text.setText("HHHHHH")  # 测试机上可能没有中文字体
            panel.adjustSize()
            image: QImage = panel.grab().toImage()
            assert image.pixelColor(8, 8).lightness() < 40, type(panel).__name__
            area = text.geometry()
            brightest = max(image.pixelColor(x, y).lightness() for x in range(area.left(), area.left() + 60)
                            for y in range(area.top(), area.bottom()))
            assert brightest > 120, type(panel).__name__
            panel.close()
    finally:
        qapp.setStyleSheet(style)
        qapp.setPalette(palette)
        qapp.setFont(font)


def test_windows_are_located_on_their_own_screen(qapp, monkeypatch):
    """每个屏幕缩放可以不一样，都以自己的左上角为原点。"""
    from PySide6.QtCore import QRect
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


def test_visibility_rules():
    from grandmaster.ui.ingame.hud import HudState, build_hud_visible, champ_hud_visible

    fg = WindowInfo(Rect(0, 0, 100, 100), True)
    bg = WindowInfo(Rect(0, 0, 100, 100), False)
    base = dict(phase="ChampSelect", has_champ_advice=True, has_build_advice=True, client=fg, game=fg, is_dead=False, pinned=False)
    assert champ_hud_visible(True, HudState(**base))
    assert not champ_hud_visible(False, HudState(**base))
    assert not champ_hud_visible(True, HudState(**{**base, "client": bg}))  # 切到别的程序就隐藏
    assert not champ_hud_visible(True, HudState(**{**base, "client": None}))
    assert not champ_hud_visible(True, HudState(**{**base, "phase": "InProgress"}))

    game = {**base, "phase": "InProgress"}
    assert not build_hud_visible("dead", HudState(**game))
    assert build_hud_visible("dead", HudState(**{**game, "is_dead": True}))
    assert build_hud_visible("dead", HudState(**{**game, "pinned": True}))
    assert build_hud_visible("always", HudState(**game))
    assert build_hud_visible("dead", HudState(**{**game, "opening": True}))  # 开局也显示
    for shopping in ("is_dead", "opening"):  # 正在选海克斯时让开，免得盖住左边那张卡
        assert not build_hud_visible("dead", HudState(**{**game, shopping: True, "choosing": True}))
        assert not build_hud_visible("dead", HudState(**{**game, shopping: True, "closed": True}))
        assert not build_hud_visible("dead", HudState(**{**game, shopping: True, "ours": False}))  # 别的模式
    assert build_hud_visible("dead", HudState(**{**game, "pinned": True, "choosing": True}))  # 自己叫出来的不收
    assert not champ_hud_visible(True, HudState(**{**base, "ours": False}))
    assert not build_hud_visible("off", HudState(**{**game, "is_dead": True}))
    assert not build_hud_visible("always", HudState(**{**game, "game": bg}))
    assert not build_hud_visible("always", HudState(**{**game, "phase": "ChampSelect"}))


def test_hud_manager_flow(qapp, mini_dir, tmp_path):
    from grandmaster.config import Settings
    from grandmaster.game.lcu.champ_select import ChampSelectState
    from grandmaster.game.live import LiveState
    from grandmaster.services.controller import Controller
    from grandmaster.services.models import ClientSnapshot
    from grandmaster.ui.ingame.hud import HudManager
    from grandmaster.ui.theme import Theme

    settings = Settings(data_dir=str(tmp_path / "data"), auto_update_data=False, ocr_backend="none")
    settings.save = lambda *a, **k: None
    theme = Theme.create()
    c = Controller(settings)
    windows = {"RCLIENT": WindowInfo(Rect(0, 0, 1280, 720), True), "RiotWindowClass": WindowInfo(Rect(0, 0, 1600, 900), True)}
    hud = HudManager(c, theme, None, window_finder=lambda cls: windows.get(cls))
    c.data.load(mini_dir)

    cs = ChampSelectState(0, 2, (), (1,), True, 1)
    c.game.apply(ClientSnapshot(lcu_connected=True, phase="ChampSelect", queue_id=2400, champ_select=cs))
    assert hud.champ.isVisible()
    assert "强英雄" in hud.champ.verdict.text()
    assert hud.champ.screen().availableGeometry().contains(hud.champ.geometry())
    windows["RCLIENT"] = WindowInfo(Rect(0, 0, 400, 600), True)  # 右边有地方：不挡客户端
    hud.refresh()
    assert hud.champ.geometry().left() == 408
    assert not hud.build.isVisible()
    hud.champ.grab()

    windows["RCLIENT"] = WindowInfo(Rect(0, 0, 1280, 720), False)
    hud.refresh()
    assert not hud.champ.isVisible()

    # 进入游戏：活着时不显示，阵亡时显示，热键可以常驻
    c.game.apply(ClientSnapshot(lcu_connected=True, phase="InProgress", queue_id=2400,
                                live=LiveState("KIWI", 100.0, "强英雄", "", 7, (), False)))
    c.set_champion(1)
    assert not hud.champ.isVisible()
    assert not hud.build.isVisible()
    hud.toggle_build()
    assert hud.build.isVisible()
    assert "强英雄出装" in hud.build.title.text()
    hud.build.grab()
    hud.toggle_build()
    assert not hud.build.isVisible()
    c.game.apply(ClientSnapshot(lcu_connected=True, phase="InProgress", queue_id=2400,
                                live=LiveState("KIWI", 120.0, "强英雄", "", 7, (), True)))
    assert hud.build.isVisible()
    settings.hud_build = "off"
    hud.refresh()
    assert not hud.build.isVisible()
    hud.close()
    c.shutdown()


@pytest.fixture()
def ingame(qapp, mini_dir, tmp_path):
    """正在打海斗，游戏在最前面；``play`` 改一下游戏里的状态。"""
    from grandmaster.config import Settings
    from grandmaster.game.live import LiveState
    from grandmaster.services.controller import Controller
    from grandmaster.services.models import ClientSnapshot
    from grandmaster.ui.ingame.hud import HudManager
    from grandmaster.ui.theme import Theme

    settings = Settings(data_dir=str(tmp_path / "data"), auto_update_data=False, ocr_backend="none")
    settings.save = lambda *a, **k: None
    c = Controller(settings)
    front = WindowInfo(Rect(0, 0, 1600, 900), True)
    hud = HudManager(c, Theme.create(), None, window_finder=lambda cls: front if cls == "RiotWindowClass" else None)
    c.data.load(mini_dir)
    c.set_champion(1)

    def play(time: float, gold: float = 0.0, dead: bool = False, items: tuple = (), mode: str = "KIWI", queue=2400) -> None:
        live = LiveState(mode, time, "强英雄", "", 3, items, dead, gold=gold)
        c.game.apply(ClientSnapshot(lcu_connected=True, phase="InProgress", queue_id=queue, live=live))

    yield c, hud, play
    hud.close()
    c.shutdown()


def test_build_panel_opens_at_the_start_with_first_buys(ingame):
    _c, hud, play = ingame
    play(5.0, gold=1400)
    assert hud.build.isVisible() and hud.build.first.text() == "开局先买 无用大棒"
    play(12.0, gold=900)
    assert hud.build.first.text() == "开局先买 爆裂魔杖"  # 钱不够买贵的那个，就先买便宜的
    hud.build.grab()
    play(20.0, gold=200, items=(1058,))
    assert not hud.build.isVisible()  # 买完了就收起来，不挡画面
    play(70.0, gold=1400)
    assert hud.build.isVisible()
    play(95.0, gold=1400)
    assert not hud.build.isVisible()
    play(200.0, gold=1400, dead=True)
    assert hud.build.isVisible() and hud.build.first.isHidden()  # 阵亡时还是老样子


def test_build_panel_stays_away_in_other_modes(ingame):
    _c, hud, play = ingame
    play(5.0, gold=500, mode="CLASSIC", queue=420)
    assert not hud.build.isVisible()
    play(300.0, gold=500, dead=True, mode="CLASSIC", queue=420)
    assert not hud.build.isVisible()


def test_champ_panel_needs_a_mode_it_knows(ingame):
    from grandmaster.game.lcu.champ_select import ChampSelectState
    from grandmaster.services.models import ClientSnapshot

    c, hud, _play = ingame
    hud.window_finder = lambda cls: WindowInfo(Rect(0, 0, 400, 600), True)

    def select(queue: int, bench: bool) -> bool:
        cs = ChampSelectState(0, 1, (2,), (), bench, None)
        c.game.apply(ClientSnapshot(lcu_connected=True, phase="ChampSelect", queue_id=queue, champ_select=cs))
        return hud.champ.isVisible()

    assert select(2400, False)
    assert not select(420, False)  # 排位
    assert select(9999, True)  # 编号没见过，但有替补席，是大乱斗一类的


def test_build_panel_makes_room_for_the_cards(ingame):
    from grandmaster.geometry import Box
    from grandmaster.vision.matcher import DetectedCard

    c, hud, play = ingame
    play(5.0, gold=1400)
    assert hud.build.isVisible()
    c.handle_cards([DetectedCard(a, "", 100, Box(0, 0, 1, 1), "") for a in (101, 102, 103)], Rect(0, 0, 1600, 900))
    assert not hud.build.isVisible()
    c.scan.cardsGone.emit()
    assert hud.build.isVisible()


def test_hotkey_closes_a_panel_that_opened_by_itself(ingame):
    _c, hud, play = ingame
    play(100.0, dead=True)
    hud.toggle_build()
    assert not hud.build.isVisible()
    play(105.0, dead=True)
    assert not hud.build.isVisible()  # 这一次阵亡都收着
    play(120.0)
    play(200.0, dead=True)
    assert hud.build.isVisible()  # 下一次照常出现
    hud.s.hud_build = "always"
    hud.toggle_build()
    play(210.0)
    hud.refresh()
    assert not hud.build.isVisible()  # 一直显示的，收起来以后要自己再叫出来
    hud.toggle_build()
    assert hud.build.isVisible()


def test_panels_let_clicks_through(ingame):
    from PySide6.QtCore import Qt

    _c, hud, _play = ingame
    # 选人面板放开鼠标点击以支持秒换，但必须保持 WindowDoesNotAcceptFocus 不抢客户端焦点
    assert not (hud.champ.windowFlags() & Qt.WindowTransparentForInput)
    assert not hud.champ.testAttribute(Qt.WA_TransparentForMouseEvents)
    assert hud.champ.windowFlags() & Qt.WindowDoesNotAcceptFocus
    assert hud.champ.testAttribute(Qt.WA_ShowWithoutActivating)
    assert hud.champ.bars.focusPolicy() == Qt.NoFocus
    assert hud.champ.windowFlags() & Qt.WindowStaysOnTopHint and hud.champ.windowFlags() & Qt.FramelessWindowHint

    # 其余所有悬浮面板保持点击穿透
    for w in (hud.build, *hud.loading, hud.post_game, hud.chat):
        assert w.windowFlags() & Qt.WindowTransparentForInput and w.testAttribute(Qt.WA_TransparentForMouseEvents)
        assert w.windowFlags() & Qt.WindowDoesNotAcceptFocus
        assert w.windowFlags() & Qt.WindowStaysOnTopHint and w.windowFlags() & Qt.FramelessWindowHint


def test_champ_hud_bench_click_to_swap_and_cancel(qapp, mini_dir, tmp_path):
    """客户端旁边的选人悬浮面板可直接点击备战席英雄行秒换、再点取消，并显示换人状态，且面板保持显示。"""
    from PySide6.QtCore import QEvent, QPointF, Qt
    from PySide6.QtGui import QMouseEvent

    from grandmaster.config import Settings
    from grandmaster.game.lcu.champ_select import ChampSelectState
    from grandmaster.services.aram.bench import CANCELLED, LANDED
    from grandmaster.services.controller import Controller
    from grandmaster.services.models import ClientSnapshot
    from grandmaster.ui.ingame.hud import HudManager
    from grandmaster.ui.theme import Theme

    settings = Settings(data_dir=str(tmp_path / "data"), auto_update_data=False, ocr_backend="none")
    settings.save = lambda *a, **k: None
    c = Controller(settings)
    windows = {"RCLIENT": WindowInfo(Rect(0, 0, 400, 600), True)}
    hud = HudManager(c, Theme.create(), None, window_finder=windows.get)
    try:
        c.data.load(mini_dir)
        cs = ChampSelectState(0, 2, (3,), (1,), True, 1, "BAN_PICK")
        c.game.apply(ClientSnapshot(lcu_connected=True, phase="ChampSelect", queue_id=2400, champ_select=cs))
        assert hud.champ.isVisible()
        assert not hud.champ.swap_note.isHidden() and "点替补席英雄直接换" in hud.champ.swap_note.text()
        bars = hud.champ.bars

        def click_row(row: int) -> None:
            pos = QPointF(40, row * bars.ROW_H + bars.ROW_H / 2)
            ev = QMouseEvent(QEvent.Type.MouseButtonPress, pos, bars.mapToGlobal(pos), Qt.LeftButton, Qt.LeftButton, Qt.NoModifier)
            qapp.sendEvent(bars, ev)

        click_row(0)  # 当前英雄行
        click_row(2)  # 队友行
        assert c.bench.want is None

        # 第一次点击备战席行：排上换人
        click_row(1)
        assert c.bench.want is not None and c.bench.want.champion == 1
        assert bars.row_caption(bars.options[1])[0] == "正在换"
        assert bars.row_caption(bars.options[1], hovered=True)[0] == "取消"
        assert "正在换「强英雄」" in hud.champ.swap_note.text()
        assert hud.champ.isVisible()
        hud.champ.grab()

        # 第二次点击同一行：取消
        click_row(1)
        assert c.bench.want is None and c.bench.latest.end == CANCELLED
        assert bars.row_caption(bars.options[1])[0] == "已取消"
        assert "已取消换「强英雄」" in hud.champ.swap_note.text()

        # 再次点击并完成交换：状态更新为已换到
        click_row(1)
        swapped = ChampSelectState(0, 1, (3,), (2,), True, 1, "BAN_PICK")
        c.game.apply(ClientSnapshot(lcu_connected=True, phase="ChampSelect", queue_id=2400, champ_select=swapped))
        assert c.bench.want is None and c.bench.latest.end == LANDED
        assert bars.row_caption(bars.options[0])[0] == "已换到"
        assert "已换到「强英雄」" in hud.champ.swap_note.text()
        assert hud.champ.isVisible()
        hud.champ.grab()
    finally:
        hud.close()
        c.shutdown()
