"""赛后小结显示在哪、写些什么：单独一页，和结算时客户端旁边的面板。"""

import pytest

pytest.importorskip("PySide6")

from grandmaster.config import Settings  # noqa: E402
from grandmaster.data.aram.post_game import from_screen  # noqa: E402
from grandmaster.engine.aram.post_game import review  # noqa: E402
from grandmaster.geometry import Rect  # noqa: E402
from grandmaster.services.aram import post_game as service  # noqa: E402
from grandmaster.services.models import ClientSnapshot  # noqa: E402
from grandmaster.system.windows import WindowInfo  # noqa: E402
from grandmaster.ui.wording import average_text, reasons_text, review_text, standing_text  # noqa: E402
from tests.data.aram.post_game_raw import screen, ten  # noqa: E402

STAR, POOR = dict(damage=95_000, kda=(28, 6, 20)), dict(damage=9_000, kda=(2, 18, 8))
CLIENT = WindowInfo(Rect(0, 0, 400, 600), True)


@pytest.fixture()
def app(qapp, mini_dir, tmp_path):
    """主窗口加悬浮面板；``finish`` 直接放上评好的一局，``go`` 换客户端的阶段。"""
    from grandmaster.services.controller import Controller
    from grandmaster.ui.ingame.hud import HudManager
    from grandmaster.ui.theme import Theme
    from grandmaster.ui.window import MainWindow

    settings = Settings(data_dir=str(tmp_path / "data"), auto_update_data=False, auto_update_app=False, ocr_backend="none")
    settings.save = lambda *a, **k: None
    theme = Theme.create()
    c = Controller(settings)
    w = MainWindow(c, theme=theme)
    windows = {"RCLIENT": CLIENT}
    hud = HudManager(c, theme, None, window_finder=windows.get)
    c.data.load(mini_dir)

    def finish(won: bool = True, **changes) -> None:
        people = ten(**{"p0": dict(champion=1), "p1": dict(champion=2), "p6": dict(champion=3), **changes})
        c.post_game._battle = from_screen(screen(people, won=won))
        c.post_game.state = service.DONE
        c.post_game._evaluate()
        c.post_game.changed.emit()

    def go(phase) -> None:
        """只换阶段，不让服务去读。"""
        c.game.snapshot = ClientSnapshot(lcu_connected=True, phase=phase)
        c.clientChanged.emit(c.game.snapshot)

    c.window, c.hud, c.windows, c.finish, c.go = w, hud, windows, finish, go
    yield c
    hud.close()
    c.shutdown()
    w.close()


def name(champion: int) -> str:
    return {9002: "金克丝", 9003: "亚索", 9007: "薇恩"}.get(champion, f"路人{champion}")


def judged(won: bool = True, **changes):
    return review(from_screen(screen(ten(**changes), won=won)), {})


# ---------------------------------------------------------------------- 写给玩家看的话
def test_headline_names_who():
    assert review_text(judged(p1=STAR, p6=POOR), name) == "C 的是金克丝，坑的是薇恩"
    assert review_text(judged(p1=STAR), name) == "C 的是金克丝，没人特别坑"
    assert review_text(judged(False, p1=dict(damage=12_000, kda=(4, 17, 10))), name) == "没人特别 C，坑的是金克丝"
    assert review_text(judged(), name) == "十个人打得差不多"
    assert review_text(judged(p0=STAR, p6=POOR), name) == "C 的是你，坑的是薇恩"
    assert review_text(judged(p1=STAR, p2=STAR), name).startswith("C 的是") and "、" in review_text(judged(p1=STAR, p2=STAR), name)


def test_the_winning_sides_last_is_not_called_out_in_the_headline():
    result = judged(p1=STAR, p2=POOR)
    assert [g.mark for g in result.grades if g.mark] == ["carry", "lucky"]
    assert review_text(result, name) == "C 的是金克丝，没人特别坑"


def test_my_own_place():
    result = judged(False, p1=STAR)
    mine = next(g for g in result.grades if g.fighter.me)
    assert standing_text(result) == f"输了，你 {mine.score:.1f} 分，全场第 {result.grades.index(mine) + 1}"
    assert average_text(result.side(True)) == f"平均 {sum(g.score for g in result.side(True)) / 5:.1f} 分"


def test_reasons_read_well():
    result = judged(p1=STAR, p6=POOR, p3=dict(multi=5))
    said = {g.fighter.champion: reasons_text(g, name(g.fighter.champion)) for g in result.grades}
    assert said[9002] == "伤害占全队 37%，全场最高；只死了 6 次"
    assert said[9007] == "伤害只占全队 5%；死了 18 次，全场最多"
    assert said[9004] == "拿过五杀；只参与了 49% 的击杀"
    assert {reasons_text(g, "安妮") for g in judged().grades} == {"和别的安妮差不多"}


def test_long_reasons_drop_the_extras():
    from grandmaster.engine.aram.post_game import DAMAGE, SOAK, Reason

    grade = judged(p1=STAR).grades[0]
    top = (Reason(DAMAGE, True, 0.39, True, True), Reason(SOAK, True, 0.66, True, True))
    both = type(grade)(grade.fighter, 10, "carry", 0.39, 0.66, 0.8, top)
    assert reasons_text(both, "努努和威朗普") == "伤害占全队 39%；承伤占全队 66%"
    vague = type(grade)(grade.fighter, 3, "", 0.2, 0.2, 0.6, (Reason(DAMAGE, False, 0.2, False, False),))
    assert reasons_text(vague, "烈娜塔 · 戈拉斯克") == "伤害比别的烈娜塔低"


# ---------------------------------------------------------------------- 单独一页
def test_page_is_in_the_sidebar_before_my_own_record():
    from grandmaster.ui.modes import ARAM, MODE_PAGES, POST_GAME, RECORD, SETTINGS

    pages = MODE_PAGES[ARAM]
    assert pages.index(POST_GAME) == pages.index(RECORD) - 1 and SETTINGS > POST_GAME


def test_page_says_what_is_going_on(app):
    from grandmaster.ui.pages.aram import post_game as mod

    page = app.window.post_game
    assert page.verdict.text() == mod.WAITING and page.columns.isHidden() and page.note.isHidden()
    assert not page.blank.isHidden()
    for state in (service.READING, service.SKIPPED, service.FAILED):
        app.post_game.state = state
        app.post_game.changed.emit()
        assert page.verdict.text() == mod.PLACEHOLDERS[state][0] and page.columns.isHidden()
    app.post_game.problem = "结算画面没有数据（404）"  # 没读到时写清楚原因，好告诉作者
    app.post_game.changed.emit()
    assert page.verdict.sub.text().startswith("结算画面没有数据（404）。")


def test_page_shows_both_sides(app):
    page = app.window.post_game
    app.finish(p1=dict(STAR, champion=2), p6=dict(POOR, champion=3))
    assert page.verdict.text() == "C 的是弱英雄，坑的是冷门" and page.verdict.sub.text().startswith("赢了，你 ")
    assert not page.columns.isHidden() and not page.note.isHidden() and page.blank.isHidden()
    assert [x.hero for x in page.ours.lines][0] == "弱英雄" and [x.hero for x in page.theirs.lines][-1] == "冷门"
    assert (page.ours.title, page.theirs.title) == ("我方", "对面") and len(page.ours.lines) == len(page.theirs.lines) == 5
    assert page.ours.fight_text(page.ours.lines[0]) == "28/6/20　参团 71%"
    page.grab()  # 画一遍不出错
    app.post_game._forget()
    assert page.columns.isHidden()


def test_no_names_anywhere(app):
    from PySide6.QtWidgets import QLabel

    app.finish()
    for root in (app.window.post_game, app.hud.post_game):
        assert not any("玩家" in lb.text() for lb in root.findChildren(QLabel))
    assert "玩家" not in repr(app.window.post_game.ours.lines)


def test_hover_gives_the_exact_numbers(app, monkeypatch):
    from PySide6.QtCore import QEvent, QPointF, Qt
    from PySide6.QtGui import QMouseEvent
    from PySide6.QtWidgets import QToolTip

    app.finish(p1=dict(STAR, champion=2))
    table, seen = app.window.post_game.ours, []
    monkeypatch.setattr(QToolTip, "showText", staticmethod(lambda _pos, text, _w: seen.append(text)))
    spot = QPointF(80, table.TOP + 10)
    table.mouseMoveEvent(QMouseEvent(QEvent.MouseMove, spot, spot, Qt.NoButton, Qt.NoButton, Qt.NoModifier))
    assert "弱英雄" in seen[0] and "95,000" in seen[0]


# ---------------------------------------------------------------------- 客户端旁边的面板
def test_panel_only_on_the_end_screen(app):
    app.finish(p1=STAR)
    panel = app.hud.post_game
    for phase, visible in (("InProgress", False), ("WaitingForStats", False), ("PreEndOfGame", True), ("EndOfGame", True),
                           ("Lobby", False), ("None", False), ("ChampSelect", False), (None, False)):
        app.go(phase)
        assert panel.isVisible() == visible, phase


def test_panel_needs_a_result_the_switch_and_the_client_in_front(app):
    app.go("EndOfGame")
    assert not app.hud.post_game.isVisible()  # 还没评好
    app.finish()
    assert app.hud.post_game.isVisible()
    app.windows["RCLIENT"] = WindowInfo(CLIENT.rect, False)  # 切到别的程序
    app.hud.refresh()
    assert not app.hud.post_game.isVisible()
    app.windows["RCLIENT"] = CLIENT
    app.settings.hud_post_game = False
    app.window.settings_page.hudChanged.emit()
    app.hud.refresh()
    assert not app.hud.post_game.isVisible()
    app.settings.hud_post_game = True
    app.hud.refresh()
    assert app.hud.post_game.isVisible()


def test_panel_content(app):
    app.finish(False, p1=dict(POOR, champion=2), p6=dict(STAR, champion=3))
    panel = app.hud.post_game
    assert panel.verdict.text() == "C 的是冷门，坑的是弱英雄" and panel.standing.text().startswith("输了，你 ")
    (ours, mine), (theirs, foes) = panel.sides
    assert ours.text().startswith("我方　平均 ") and theirs.text().startswith("对面　平均 ")
    assert [x.hero for x in foes.lines][0] == "冷门" and [x.hero for x in mine.lines][-1] == "弱英雄"
    marked = sum(bool(x.grade.mark) for x in mine.lines)
    assert marked == 1 and mine.height() == 5 * mine.ROW_H + mine.WHY_H
    panel.grab()


def test_panel_does_not_cover_a_usual_client(app):
    """1920×1080 的屏幕、1280×720 的客户端居中：放在旁边，不挡客户端，也不超出屏幕。"""
    from PySide6.QtCore import QRect

    from grandmaster.ui.ingame.panel import GAP, clear_rect

    app.finish(p1=STAR, p2=STAR, p3=POOR, p4=POOR, p5=STAR, p6=STAR, p8=POOR, p9=POOR)  # 每边都写满理由，最高的样子
    desk, size = QRect(0, 0, 1920, 1040), app.hud.post_game.fitted()
    for client in (QRect(320, 180, 1280, 720), QRect(20, 100, 1280, 720), QRect(630, 100, 1280, 720)):  # 居中、靠左、靠右
        for side in ("right", "left"):
            panel = clear_rect(client, desk, size, side, 0.08, GAP)
            assert desk.contains(panel) and not panel.intersects(client), (client, side)
    assert clear_rect(QRect(320, 180, 1280, 720), desk, size, "left", 0.08, GAP).right() < 320  # 放得下时听设置的
    full = clear_rect(desk, desk, size, "right", 0.08, GAP)  # 最大化：两侧都没有地方，贴着设置的那一侧
    assert desk.contains(full) and full.right() == desk.right()
    app.go("EndOfGame")
    assert app.hud.post_game.isVisible()


def test_switch_is_on_by_default_and_in_the_settings(app):
    from grandmaster.ui.widgets.basic import Toggle

    assert Settings().hud_post_game is True
    page = app.window.settings_page
    toggle = next(t for t in page.groups["aram"].findChildren(Toggle) if "谁 C" in t.text())
    app.go("EndOfGame")
    app.finish()
    assert toggle.isChecked() and app.hud.post_game.isVisible()
    app.window.hud = app.hud  # 平时由 app/gui.py 挂上
    toggle.click()
    assert app.settings.hud_post_game is False and not app.hud.post_game.isVisible()
