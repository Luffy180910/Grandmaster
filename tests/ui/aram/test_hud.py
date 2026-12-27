"""大乱斗叠在客户端和游戏上的面板：什么时候出来、写什么。"""

import pytest

pytest.importorskip("PySide6")

from grandmaster.game.lcu import ChampSelectState  # noqa: E402
from grandmaster.game.live import LiveState  # noqa: E402
from grandmaster.geometry import Box, Rect  # noqa: E402
from grandmaster.services.aram.bench import CANCELLED, LANDED  # noqa: E402
from grandmaster.services.models import ClientSnapshot  # noqa: E402
from grandmaster.system.windows import CLIENT_WINDOW_CLASS, GAME_WINDOW_CLASS, WindowInfo  # noqa: E402
from grandmaster.ui.ingame.aram.hud import HudState, build_hud_visible, champ_hud_visible  # noqa: E402
from grandmaster.vision.matcher import DetectedCard  # noqa: E402
from tests.helpers import click_row  # noqa: E402

SMALL_CLIENT = WindowInfo(Rect(0, 0, 400, 600), True)  # 右边有地方：不挡客户端


@pytest.fixture()
def hud(ingame, mini_dir):
    """正在打海斗，游戏在最前面。``play`` 改一下游戏里的状态，``select`` 换成选人。"""
    aram = ingame.aram
    aram.c.data.load(mini_dir)
    aram.c.coach.set_champion(1)
    ingame.found[GAME_WINDOW_CLASS] = WindowInfo(Rect(0, 0, 1600, 900), True)
    aram.found = ingame.found

    def play(time: float, gold: float = 0.0, dead: bool = False, items: tuple = (), mode: str = "KIWI", queue=2400) -> None:
        live = LiveState(mode, time, "强英雄", "", 3, items, dead, gold=gold)
        aram.c.game.apply(ClientSnapshot(lcu_connected=True, phase="InProgress", queue_id=queue, live=live))

    def select(cs: ChampSelectState, queue: int = 2400) -> None:
        aram.c.game.apply(ClientSnapshot(lcu_connected=True, phase="ChampSelect", queue_id=queue, champ_select=cs))

    aram.play, aram.select = play, select
    return aram


def test_champ_panel_does_not_touch_a_usual_client():
    """1920 宽的屏幕，1280 宽的客户端居中：右边那一条正好放得下。"""
    from PySide6.QtCore import QRect, QSize

    from grandmaster.ui.ingame.aram.champ_select import ChampSelectPanel
    from grandmaster.ui.ingame.panel import GAP, beside_rect

    client, screen = QRect(320, 180, 1280, 720), QRect(0, 0, 1920, 1040)
    for side in ("left", "right"):
        panel = beside_rect(client, screen, QSize(ChampSelectPanel.WIDTH, 400), side, 0.16, GAP)
        assert screen.contains(panel) and not panel.intersects(client)


def test_visibility_rules():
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


def test_from_champ_select_into_the_game(hud):
    hud.found[CLIENT_WINDOW_CLASS] = WindowInfo(Rect(0, 0, 1280, 720), True)
    hud.select(ChampSelectState(0, 2, (), (1,), True, 1))
    assert hud.champ.isVisible() and "强英雄" in hud.champ.verdict.text()
    assert hud.champ.screen().availableGeometry().contains(hud.champ.geometry())
    hud.found[CLIENT_WINDOW_CLASS] = SMALL_CLIENT
    hud.refresh()
    assert hud.champ.geometry().left() == 408
    assert not hud.build.isVisible()
    hud.champ.grab()
    hud.found[CLIENT_WINDOW_CLASS] = WindowInfo(Rect(0, 0, 1280, 720), False)
    hud.refresh()
    assert not hud.champ.isVisible()

    # 进入游戏：活着时不显示，阵亡时显示，热键可以常驻
    hud.play(100.0)
    hud.c.coach.set_champion(1)
    assert not hud.champ.isVisible() and not hud.build.isVisible()
    hud.toggle_build()
    assert hud.build.isVisible() and "强英雄出装" in hud.build.title.text()
    hud.build.grab()
    hud.toggle_build()
    assert not hud.build.isVisible()
    hud.play(120.0, dead=True)
    assert hud.build.isVisible()
    hud.s.hud_build = "off"
    hud.apply()  # 设置页里改了
    assert not hud.build.isVisible()


def test_build_panel_opens_at_the_start_with_first_buys(hud):
    hud.play(5.0, gold=1400)
    assert hud.build.isVisible() and hud.build.first.text() == "开局先买 无用大棒"
    hud.play(12.0, gold=900)
    assert hud.build.first.text() == "开局先买 爆裂魔杖"  # 钱不够买贵的那个，就先买便宜的
    hud.build.grab()
    hud.play(20.0, gold=200, items=(1058,))
    assert not hud.build.isVisible()  # 买完了就收起来，不挡画面
    hud.play(70.0, gold=1400)
    assert hud.build.isVisible()
    hud.play(95.0, gold=1400)
    assert not hud.build.isVisible()
    hud.play(200.0, gold=1400, dead=True)
    assert hud.build.isVisible() and hud.build.first.isHidden()  # 阵亡时还是老样子


def test_build_panel_stays_away_in_other_modes(hud):
    hud.play(5.0, gold=500, mode="CLASSIC", queue=420)
    assert not hud.build.isVisible()
    hud.play(300.0, gold=500, dead=True, mode="CLASSIC", queue=420)
    assert not hud.build.isVisible()


def test_champ_panel_needs_a_mode_it_knows(hud):
    hud.found[CLIENT_WINDOW_CLASS] = SMALL_CLIENT

    def shown(queue: int, bench: bool) -> bool:
        hud.select(ChampSelectState(0, 1, (2,), (), bench, None), queue)
        return hud.champ.isVisible()

    assert shown(2400, False)
    assert not shown(420, False)  # 排位
    assert shown(9999, True)  # 编号没见过，但有替补席，是大乱斗一类的


def test_build_panel_makes_room_for_the_cards(hud):
    hud.play(5.0, gold=1400)
    assert hud.build.isVisible()
    cards = [DetectedCard(a, "", 100, Box(0, 0, 1, 1), "") for a in (101, 102, 103)]
    hud.c.coach.handle_cards(cards, Rect(0, 0, 1600, 900))
    assert not hud.build.isVisible()
    hud.c.scan.cardsGone.emit()
    assert hud.build.isVisible()


def test_hotkey_closes_a_panel_that_opened_by_itself(hud):
    hud.play(100.0, dead=True)
    hud.toggle_build()
    assert not hud.build.isVisible()
    hud.play(105.0, dead=True)
    assert not hud.build.isVisible()  # 这一次阵亡都收着
    hud.play(120.0)
    hud.play(200.0, dead=True)
    assert hud.build.isVisible()  # 下一次照常出现
    hud.s.hud_build = "always"
    hud.toggle_build()
    hud.play(210.0)
    hud.refresh()
    assert not hud.build.isVisible()  # 一直显示的，收起来以后要自己再叫出来
    hud.toggle_build()
    assert hud.build.isVisible()


def test_bench_rows_swap_and_cancel(hud):
    """选人面板可以直接点替补席的一行换人、再点取消，并显示换得怎么样了，面板一直开着。"""
    c, champ = hud.c, hud.champ
    hud.found[CLIENT_WINDOW_CLASS] = SMALL_CLIENT
    hud.select(ChampSelectState(0, 2, (3,), (1,), True, 1, "BAN_PICK"))
    bars = champ.bars
    assert champ.isVisible()
    assert not champ.swap_note.isHidden() and "点替补席英雄直接换" in champ.swap_note.text()

    click_row(bars, 0)  # 当前英雄行
    click_row(bars, 2)  # 队友行
    assert c.bench.want is None

    click_row(bars, 1)  # 替补席：排上换人
    assert c.bench.want is not None and c.bench.want.champion == 1
    assert bars.row_caption(bars.options[1])[0] == "正在换"
    assert bars.row_caption(bars.options[1], hovered=True)[0] == "取消"
    assert "正在换「强英雄」" in champ.swap_note.text() and champ.isVisible()
    champ.grab()

    click_row(bars, 1)  # 再点一次：取消
    assert c.bench.want is None and c.bench.latest.end == CANCELLED
    assert bars.row_caption(bars.options[1])[0] == "已取消"
    assert "已取消换「强英雄」" in champ.swap_note.text()

    click_row(bars, 1)  # 又点一次，这回换到了
    hud.select(ChampSelectState(0, 1, (3,), (2,), True, 1, "BAN_PICK"))
    assert c.bench.want is None and c.bench.latest.end == LANDED
    assert bars.row_caption(bars.options[0])[0] == "已换到"
    assert "已换到「强英雄」" in champ.swap_note.text() and champ.isVisible()
    champ.grab()
