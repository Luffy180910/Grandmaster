"""队友和对手的战绩显示在哪：单独一页、选人面板、加载界面两边。"""

import pytest

pytest.importorskip("PySide6")

from grandmaster.config import Settings  # noqa: E402
from grandmaster.data.aram.players import Played  # noqa: E402
from grandmaster.game.lcu import ChampSelectState, Seat  # noqa: E402
from grandmaster.game.live import LiveState  # noqa: E402
from grandmaster.geometry import Rect  # noqa: E402
from grandmaster.services.aram.players import DONE, FAILED, PRIVATE, READING, Found  # noqa: E402
from grandmaster.services.models import ClientSnapshot  # noqa: E402
from grandmaster.system.windows import WindowInfo  # noqa: E402

LIVE = LiveState("KIWI", 5.0, "强英雄", "", 3, (), False)
SEATS = tuple(Seat(f"p{i}", 1 + i % 3, i < 4) for i in range(9))


def played(wins: int, losses: int, mayhem: bool = True) -> tuple[Played, ...]:
    return tuple(Played(1, i < wins, 10, 5, 20, mayhem) for i in range(wins + losses))


def found(state: str = DONE, name: str = "某人", wins: int = 6, losses: int = 4) -> Found:
    return Found(state, name, played(wins, losses) if state == DONE else ())


@pytest.fixture()
def app(qapp, mini_dir, tmp_path):
    """主窗口加悬浮面板；``windows`` 改客户端和游戏窗口，``sit`` 直接放上查好的结果。"""
    from grandmaster.services.controller import Controller
    from grandmaster.ui.ingame.hud import HudManager
    from grandmaster.ui.theme import Theme
    from grandmaster.ui.window import MainWindow

    settings = Settings(data_dir=str(tmp_path / "data"), auto_update_data=False, auto_update_app=False,
                        ocr_backend="none", lookup_players=True)
    settings.save = lambda *a, **k: None
    theme = Theme.create()
    c = Controller(settings)
    w = MainWindow(c, theme=theme)
    windows = {"RCLIENT": WindowInfo(Rect(0, 0, 400, 600), True), "RiotWindowClass": WindowInfo(Rect(0, 0, 1920, 1080), True)}
    hud = HudManager(c, theme, None, window_finder=windows.get)
    c.data.load(mini_dir)

    def sit(seats=SEATS, results=None) -> None:
        c.players.seats = seats
        c.players._found = results or {s.puuid: found() for s in seats if s.puuid}
        c.players.changed.emit()

    def go(phase: str, live=None, queue: int = 2400, connected: bool = True) -> None:
        cs = ChampSelectState(0, 2, (), (1,), True, 1) if phase == "ChampSelect" else None
        c.game.apply(ClientSnapshot(lcu_connected=connected, phase=phase, queue_id=queue, champ_select=cs, live=live))

    c.window, c.hud, c.windows, c.sit, c.go = w, hud, windows, sit, go
    yield c
    hud.close()
    c.shutdown()
    w.close()


def showing(app) -> list[bool]:
    return [p.isVisible() for p in app.hud.loading]


# ---------------------------------------------------------------------- 单独一页
def test_page_is_in_the_sidebar_after_the_build():
    from grandmaster.ui.modes import ARAM, BUILDS, MODE_PAGES, PLAYERS, SETTINGS

    pages = MODE_PAGES[ARAM]
    assert pages.index(PLAYERS) == pages.index(BUILDS) + 1 and SETTINGS > PLAYERS


def test_page_says_what_to_do(app):
    from grandmaster.ui.pages.aram import players as mod

    page = app.window.players
    assert page.verdict.text() == mod.OFFLINE and page.toggle.isChecked()
    assert page.columns.isHidden() and not page.blank.isHidden()  # 没有内容时放墨点
    app.go("Lobby")
    assert page.verdict.text() == mod.WAITING
    page.toggle.setChecked(False)
    assert app.settings.lookup_players is False and page.verdict.text() == mod.OFF
    page.toggle.setChecked(True)
    assert app.settings.lookup_players is True and page.verdict.text() == mod.WAITING


def test_page_lists_both_sides(app):
    page = app.window.players
    app.go("ChampSelect")
    app.sit(SEATS[:4])
    assert [x.row.name for x in page.mates.lines] == ["某人"] * 4 and page.mates.lines[0].hero == "强英雄"
    assert page.foes.isHidden() and not page.later.isHidden() and page.blank.isHidden()  # 选人时不知道对面是谁
    assert page.verdict.text() == "队友胜率 60%"
    app.sit(results={**{f"p{i}": found() for i in range(4)}, **{f"p{i}": found(wins=1, losses=3) for i in range(4, 9)}})
    assert len(page.foes.lines) == 5 and not page.foes.isHidden() and page.later.isHidden()
    assert page.verdict.text() == "队友胜率 60%，对面 25%"
    assert "20 局光靠运气就能上下差 22%" in page.verdict.sub.text()  # 按局数少的那边说
    page.grab()


def test_page_without_any_mayhem_games(app):
    page = app.window.players
    app.go("ChampSelect")
    app.sit(SEATS[:2], {"p0": found(READING, ""), "p1": Found(DONE, "某人", played(3, 3, mayhem=False))})
    assert page.verdict.text() == "正在查"
    app.sit(SEATS[:2], {"p0": found(PRIVATE), "p1": Found(DONE, "某人", played(3, 3, mayhem=False))})
    assert page.verdict.text() == "查到的人最近都没打过海斗" and page.why.isHidden()
    app.sit(SEATS[:2], {"p0": found(PRIVATE), "p1": Found(FAILED, "某人", why="客户端没有给战绩（404）")})
    assert page.verdict.text() == "这几个人的战绩都看不到"
    assert page.why.text() == "有人没查到：客户端没有给战绩（404），试了三次。" and not page.why.isHidden()
    page.grab()


# ---------------------------------------------------------------------- 选人面板
def test_champ_panel_lists_teammates(app):
    champ = app.hud.champ
    app.go("ChampSelect")
    assert champ.isVisible() and champ.mates.isHidden() and champ.mates_title.isHidden()
    small = champ.height()
    app.sit(SEATS[:4])
    assert len(champ.mates.lines) == 4 and not champ.mates.isHidden() and champ.height() > small
    champ.grab()
    app.players.forget()
    assert champ.mates.isHidden() and champ.height() == small


def test_nothing_to_show_when_everyone_is_hidden(app):
    app.go("ChampSelect")
    app.sit((Seat("", 1, True, True), Seat("", 2, True, True)))
    assert app.hud.champ.mates.isHidden() and len(app.window.players.mates.lines) == 2  # 页面里还是写明
    app.sit((Seat("", 1, True, True), Seat("p1", 2, True)))
    assert len(app.hud.champ.mates.lines) == 2  # 有一个看得到，就都列出来


# ---------------------------------------------------------------------- 加载界面
def test_loading_panels_leave_when_the_game_starts(app):
    app.sit()
    app.go("ChampSelect")
    app.sit()
    assert showing(app) == [False, False]
    app.go("GameStart")
    assert showing(app) == [True, True]
    left, right = app.hud.loading
    assert [len(p.players.lines) for p in (left, right)] == [4, 5] and (left.title.text(), right.title.text()) == ("队友", "对面")
    left.grab()
    app.go("InProgress")
    assert showing(app) == [True, True]
    app.go("InProgress", LIVE)  # 游戏里的接口有回应了，就是进去了
    assert showing(app) == [False, False]


def test_loading_panels_do_not_stay_forever(app, monkeypatch):
    """读不到游戏里的状态时，也不能一直留在画面上。"""
    from grandmaster.ui.ingame import hud as mod

    clock = [1000.0]
    monkeypatch.setattr(mod.time, "monotonic", lambda: clock[0])
    app.go("GameStart")
    app.sit()
    assert showing(app) == [True, True]
    clock[0] += mod.LOADING_MAX_S + 1
    app.hud.refresh()
    assert showing(app) == [False, False]
    app.go("EndOfGame")
    app.go("GameStart")  # 下一局照常
    assert showing(app) == [True, True]


def test_loading_panels_only_when_wanted(app):
    app.go("InProgress")
    assert showing(app) == [False, False]  # 还没查到人
    app.sit()
    assert showing(app) == [True, True]
    app.settings.hud_loading = False
    app.hud.refresh()
    assert showing(app) == [False, False]
    app.settings.hud_loading = True
    game = app.windows["RiotWindowClass"]
    app.windows["RiotWindowClass"] = WindowInfo(game.rect, False)  # 切到别的程序
    app.hud.refresh()
    assert showing(app) == [False, False]
    app.windows["RiotWindowClass"] = WindowInfo(Rect(0, 0, 1024, 768), True)  # 两边没有空地方
    app.hud.refresh()
    assert showing(app) == [False, False]


def test_loading_panels_belong_to_mayhem(qapp):
    from grandmaster.ui.ingame.hud import HudState, loading_hud_visible

    here = WindowInfo(Rect(0, 0, 1920, 1080), True)
    base = dict(phase="InProgress", has_champ_advice=False, has_build_advice=False, client=None, game=here, is_dead=False,
                pinned=False, loading=True)
    assert loading_hud_visible(True, HudState(**base))
    for change in ({"ours": False}, {"loading": False}, {"game": None}):
        assert not loading_hud_visible(True, HudState(**{**base, **change})), change
    assert not loading_hud_visible(False, HudState(**base))


def test_loading_panels_stay_beside_the_cards(qapp):
    from PySide6.QtCore import QRect, QSize

    from grandmaster.ui.ingame.loading import CARDS, NARROWEST, WIDEST, side_rect, side_width

    for w, h in ((1920, 1080), (1600, 900), (1366, 768), (1280, 720), (1680, 1050), (2560, 1080), (3440, 1440)):
        window = QRect(100, 50, w, h)
        width = side_width(window)
        assert NARROWEST <= width <= WIDEST, (w, h)
        cards = QRect(100 + round((w - CARDS * h) / 2), 50, round(CARDS * h), h)
        for right in (False, True):
            panel = side_rect(window, QSize(width, 280), right)
            assert window.contains(panel) and not panel.intersects(cards), (w, h, right)
    assert side_width(QRect(0, 0, 1024, 768)) == side_width(QRect(0, 0, 1440, 900)) == 0


# ---------------------------------------------------------------------- 文字
def test_words():
    from grandmaster.engine.aram.players import form
    from grandmaster.services.aram.players import PlayerRow
    from grandmaster.ui.wording import champion_record_text, kda_text, player_text, record_text

    mine, other = form(played(9, 5), 1), form(played(11, 9, mayhem=False), 2)
    assert record_text(PlayerRow(1, DONE, "某人", mine)) == "海斗 14 局 9 胜"
    assert record_text(PlayerRow(1, DONE, "某人", other)) == "没打海斗，其他模式 20 局 11 胜"
    assert record_text(PlayerRow(1, DONE, "某人", other), short=True) == "其他模式 20 局 11 胜"
    assert record_text(PlayerRow(1, DONE, "某人")) == "最近没有对局"
    assert record_text(PlayerRow(1, PRIVATE, "某人")) == "战绩不公开"
    assert kda_text(mine) == "场均 10.0 / 5.0 / 20.0"
    assert champion_record_text(mine, "寒冰") == "用寒冰 14 局 9 胜"
    assert champion_record_text(mine, "") == champion_record_text(other, "寒冰") == ""
    for state, name in (("reading", "正在查"), ("hidden", "隐藏了名字"), ("nobody", "电脑，或者隐藏了名字"), ("failed", "没查到")):
        row = PlayerRow(0, state)  # 名字那里写了原因，后面不再重复
        assert player_text(row) == name and record_text(row) == ""
    assert player_text(PlayerRow(1, DONE)) == "没有名字"
