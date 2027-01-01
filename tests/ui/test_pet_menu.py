"""路飞功能菜单（方案 B 按住呼出 · 零点击）、云顶识盘与截图入局、大乱斗联动。"""

from __future__ import annotations

import pytest
from PIL import Image

pytest.importorskip("PySide6")

from PySide6.QtCore import QPoint

from grandmaster.config import ARAM, TFT
from grandmaster.data.tft.journal import Game, Piece, Round
from grandmaster.data.tft.model import Catalog
from grandmaster.data.tft.shots import Shot
from grandmaster.engine.tft.review import Review
from grandmaster.geometry import Rect
from grandmaster.services.models import ClientSnapshot
from grandmaster.services.tft.recorder import Look
from grandmaster.system.windows import GAME_WINDOW_CLASS, WindowInfo
from grandmaster.ui.ingame.pet import ACTIVE_OPACITY, IDLE_OPACITY
from grandmaster.ui.widgets.tft.games import GameCard
from tests.helpers import wait_for


@pytest.fixture()
def settings(settings, monkeypatch):
    from grandmaster.services import pet as pet_mod
    from grandmaster.services import quick_chat

    monkeypatch.setattr(quick_chat.ChatKeys, "start", lambda self: False)
    monkeypatch.setattr(pet_mod.PetKeys, "start", lambda self: False)
    return settings


@pytest.fixture()
def rig(window, ingame, monkeypatch):
    c = window.c
    c.pet._grab = lambda _rect: Image.new("RGB", (120, 68), (20, 40, 60))
    mouse_pos = [QPoint(600, 360)]
    ingame.pet.mouse = lambda: mouse_pos[0]
    ingame.pet.menu.mouse = lambda: mouse_pos[0]

    def move_to(x: int, y: int) -> None:
        mouse_pos[0] = QPoint(x, y)
        ingame.pet.menu.follow()

    def over_action(row: int) -> None:
        m = ingame.pet.menu
        move_to(m.x() + 60, m.y() + m.actions.y() + int((row + 0.5) * m.actions.ROW_H))

    return c, window, ingame, move_to, over_action


def test_hold_to_open_brightens_luffy_and_triggers_tft_scan(rig, monkeypatch):
    c, _window, ingame, _move_to, over = rig
    pet = ingame.pet
    c.journal.seen.emit(Look(Rect(0, 0, 1920, 1080), False, 100.0, Round("4-2", 30, 30, 8, 60)))
    pet._talk_until = pet._mood_until = 0.0
    pet._place(pet.clock())
    assert pet.pet.pose.opacity == IDLE_OPACITY

    scanned = []
    monkeypatch.setattr(c.tft_sim, "scan_screen", lambda target="auto", **kw: scanned.append(target))

    c.pet._opened.emit(TFT)
    assert pet.menu.isVisible() and pet.menu.choosing
    assert pet.pet.pose.active and pet.pet.pose.opacity == ACTIVE_OPACITY
    assert c.pet.pointed == -1  # 刚打开落标题栏，不误触

    ids = [a.id for a in c.pet.actions]
    assert ids[:3] == ["screenshot", "tft_scan_auto", "tft_scan_enemy"]
    over(ids.index("tft_scan_enemy"))
    assert c.pet.pointed == ids.index("tft_scan_enemy")
    pet.menu.grab()

    c.pet._released.emit()
    assert not pet.menu.isVisible() and not pet.pet.pose.active
    assert scanned == ["enemy_next"]
    assert "识别敌方棋盘" in "".join(pet.bubble.lines)

    # 识别结果回来，路飞冒泡回报
    c.tft_sim.boardScanned.emit(None, "enemy", "已从画面识别对手 7 名弈子")
    assert "对手 7 名弈子" in "".join(pet.bubble.lines)


def test_tft_screenshot_saves_links_and_renders_in_game_card(rig):
    c, _window, ingame, _move_to, over = rig
    pet = ingame.pet
    c.journal.seen.emit(Look(Rect(0, 0, 1920, 1080), False, 100.0, Round("4-2", 30, 30, 8, 60)))
    c.journal.rounds.see("4-2", 30, 8, 60, 1000.0)
    c.journal.rounds.see("4-2", 30, 8, 60, 1000.2)

    c.pet._opened.emit(TFT)
    over(0)  # 截游戏画面
    c.pet._released.emit()

    assert wait_for(lambda: len(c.journal.shots.items) == 1)
    shot = c.journal.shots.items[0]
    assert shot.stage == "4-2"
    assert "存本局" in "".join(pet.bubble.lines)

    # 在「对局」卡片中渲染缩略图
    game = Game("g1", shot.at - 10, shot.at + 10, 1100, 19, 1, 9, (Piece("u1", 2),))
    review = Review(game, (), None, (), (Shot(shot.at, shot.file, shot.stage),))
    card = GameCard(_window.theme, None, Catalog("S19", "19.2", 19, {}, {}, {}, {}), review)
    assert card.shot_line is not None and len(card.shot_line.thumbs) == 1
    card.grab()


def test_aram_linkage_shows_pet_and_runs_aram_actions(rig, monkeypatch):
    c, _window, ingame, _move_to, over = rig
    pet = ingame.pet
    ingame.found[GAME_WINDOW_CLASS] = WindowInfo(Rect(0, 0, 1920, 1080), True)
    c.game.snapshot = ClientSnapshot(lcu_connected=True, phase="InProgress", queue_id=2400)
    ingame.aram.refresh()
    assert pet.pet.isVisible() and pet._mode == ARAM

    scans, toggles = [], []
    monkeypatch.setattr(c.scan, "scan", lambda: scans.append(1))
    monkeypatch.setattr(ingame.aram, "toggle_build", lambda: toggles.append(1))

    c.pet._opened.emit(ARAM)
    ids = [a.id for a in c.pet.actions]
    assert "aram_scan" in ids and "aram_build" in ids
    over(ids.index("aram_scan"))
    c.pet._released.emit()
    assert scans == [1]

    c.pet._opened.emit(ARAM)
    over(ids.index("aram_build"))
    c.pet._released.emit()
    assert toggles == [1]

    # 切走窗口，大乱斗桌宠自动收起
    ingame.found[GAME_WINDOW_CLASS] = WindowInfo(Rect(0, 0, 1920, 1080), False)
    ingame.aram.refresh()
    assert not pet.pet.isVisible()


def test_quiet_match_silences_chatter_but_keeps_action_feedback(rig):
    c, _window, ingame, _move_to, over = rig
    pet = ingame.pet
    c.journal.seen.emit(Look(Rect(0, 0, 1920, 1080), False, 100.0, Round("2-1", 10, 10, 4, 100)))
    c.pet._opened.emit(TFT)
    ids = [a.id for a in c.pet.actions]
    over(ids.index("toggle_quiet"))
    c.pet._released.emit()
    assert pet.quiet_match and "安静" in "".join(pet.bubble.lines)


def test_pet_coach_voice_speaks_urgent_alerts_and_test_button(rig):
    from grandmaster.engine.tft.double_two_star import DoubleTwoStarAlert

    c, window, ingame, _move_to, _over = rig
    pet = ingame.pet
    spoken: list[tuple[str, int, bool, bool]] = []
    orig_say = c.pet.voice.say

    def fake_say(text: str, *, weight: int = 2, urgent: bool = False, force: bool = False) -> bool:
        spoken.append((text, weight, urgent, force))
        return orig_say(text, weight=weight, urgent=urgent, force=force)

    c.pet.voice.say = fake_say  # type: ignore[method-assign]

    # 开局见到 2-1，触发开局高手提醒并走语音播报
    c.journal.seen.emit(Look(Rect(0, 0, 1920, 1080), False, 200.0, Round("2-1", 10, 10, 4, 100)))
    assert spoken and spoken[-1][1] == 3 and spoken[-1][2] is True

    # 对手双两星追三提醒，以 urgent=True 高优语音打断播报
    ingame.tft.alertShown.emit(DoubleTwoStarAlert("TFT19_Ahri", "阿狸", 4, "", 2, "toast", "对手 #1"))
    assert "阿狸" in spoken[-1][0] and spoken[-1][1] == 3 and spoken[-1][2] is True

    # 设置页「试听语音」强制播报一条完整高手提醒
    assert c.pet.test_voice()
    assert spoken[-1][3] is True and "破抗" in spoken[-1][0]
    assert window.tft_settings is not None
