"""云顶局内叠加层测试：追三强提醒横幅、1:1 棋盘投影、无游戏悬浮示意卡及 SimPosBar 联动。"""

from __future__ import annotations

from grandmaster.engine.tft.battle_sim import SimBoard, SimUnit
from grandmaster.engine.tft.double_two_star import DoubleTwoStarAlert
from grandmaster.engine.tft.pos_search import PositioningCandidate, PositioningResult
from grandmaster.geometry import Rect
from grandmaster.system.windows import WindowInfo
from grandmaster.ui.ingame.tft.hud import TftHud
from grandmaster.ui.theme import Theme
from grandmaster.ui.widgets.tft.sim_pos_bar import SimPosBar


def _sample_pos_result() -> PositioningResult:
    base = SimBoard(units=(
        SimUnit("garen", star=2, row=0, col=3),
        SimUnit("ahri", star=2, row=3, col=0),
    ))
    opt = SimBoard(units=(
        SimUnit("garen", star=2, row=0, col=4),
        SimUnit("ahri", star=2, row=3, col=6),
    ))
    base_cand = PositioningCandidate("原站位", base, 0.45, -1.0, -0.3, 0.445, 0.0, 0.0, 0.0, "原站位", is_baseline=True)
    opt_cand = PositioningCandidate("方案一", opt, 0.62, 1.4, 0.6, 0.627, 1.8, 0.17, 2.4, "阿狸换右底角避开敌方主攻侧")
    return PositioningResult(
        baseline=base_cand,
        candidates=(opt_cand,),
        best=opt_cand,
        improved=True,
        archetype="ranged_carry",
        mode="vs_enemy",
        opponent_labels=("敌方当前阵容",),
        elapsed_ms=85.0,
        evaluated_layouts=24,
    )


def test_tft_hud_alert_banner_and_settings_gate(qapp, controller):
    theme = Theme.create("#7198CA", "dark")
    fake_win = WindowInfo(Rect(0, 0, 1280, 720), True)
    hud = TftHud(controller, theme, icons=None, window_finder=lambda _cls: fake_win)
    seen_alerts: list[DoubleTwoStarAlert] = []
    hud.alertShown.connect(seen_alerts.append)

    alert = DoubleTwoStarAlert("ahri", "阿狸", 4, "", 2, "toast", "对手 #2", 123.0)
    controller.journal.doubleTwoStarAlert.emit(alert)
    qapp.processEvents()
    assert hud.alert.isVisible() and len(seen_alerts) == 1
    assert hud.alert.current_alert == alert
    pm = hud.alert.grab()
    assert pm.width() > 300 and pm.height() > 60

    # 关掉开关后收起并拦截真实对局提醒，但「试看提醒」（source="demo"）仍可展示
    controller.settings.tft_double_two_star_alert = False
    hud.apply()
    assert not hud.alert.isVisible()
    controller.journal.doubleTwoStarAlert.emit(alert)
    assert not hud.alert.isVisible()
    controller.journal.preview_double_two_star_alert()
    qapp.processEvents()
    assert hud.alert.isVisible() and hud.alert.current_alert.source == "demo"
    hud.close()


def test_tft_hud_switches_between_board_overlay_and_floating_card(qapp, controller):
    theme = Theme.create("#7198CA", "dark")
    game_win: list[WindowInfo | None] = [WindowInfo(Rect(0, 0, 1280, 720), True)]
    hud = TftHud(controller, theme, icons=None, window_finder=lambda _cls: game_win[0])
    res = _sample_pos_result()
    cand = res.candidates[0]

    # 1. 有游戏窗口时：1:1 透视投影在游戏窗口上，隐藏悬浮示意卡
    controller.tft_sim.pos.show_overlay(res, cand)
    qapp.processEvents()
    assert hud.board_overlay.isVisible() and not hud.floating_card.isVisible()
    assert controller.tft_sim.pos.overlay_visible
    assert hud.board_overlay.grab().width() > 600

    # 2. 无游戏窗口时：自动切到桌面悬浮 4×7 示意卡
    game_win[0] = None
    hud._last_game_rect = None
    controller.tft_sim.pos.show_overlay(res, cand)
    qapp.processEvents()
    assert hud.floating_card.isVisible() and not hud.board_overlay.isVisible()
    assert hud.floating_card.grab().width() > 300

    # 3. 收起显示
    controller.tft_sim.pos.hide_overlay()
    qapp.processEvents()
    assert not hud.floating_card.isVisible() and not hud.board_overlay.isVisible()
    assert not controller.tft_sim.pos.overlay_visible
    hud.close()


def test_sim_pos_bar_overlay_button_toggle(qapp):
    theme = Theme.create("#7198CA", "light")
    toggled: list[str] = []
    bar = SimPosBar(
        theme,
        on_optimize=lambda: None,
        on_preview_board=lambda _b: None,
        on_pick_candidate=lambda _c: None,
        on_toggle_overlay=lambda _r, c: toggled.append(c.label),
    )
    res = _sample_pos_result()
    assert bar.btn_overlay.isHidden()
    bar.show_result(res)
    assert not bar.btn_overlay.isHidden() and bar.btn_overlay.text() == "屏幕显示"
    bar.btn_overlay.click()
    assert toggled == ["方案一"]
    bar.set_overlay_visible(True)
    assert bar.btn_overlay.text() == "收起显示"
    bar.clear_result()
    assert bar.btn_overlay.isHidden()
