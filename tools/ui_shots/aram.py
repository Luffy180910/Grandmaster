"""大乱斗的每一页：从选人、选海克斯、出装，到打完以后。"""

from __future__ import annotations

from grandmaster.engine.aram.post_game import review
from grandmaster.game.lcu import ChampSelectState
from grandmaster.game.live import LiveState
from grandmaster.geometry import Box, Rect
from grandmaster.services.models import ClientSnapshot
from grandmaster.vision.aram.cards import standard_layouts
from grandmaster.vision.matcher import DetectedCard
from ui_shots import aram_data
from ui_shots.ingame import overlay_shot
from ui_shots.stage import Stage

GAME = Rect(0, 0, 1920, 1080)
LAYOUTS = {lay.count: lay for lay in standard_layouts(GAME)}
OFFERED = ("装甲冲击", "高压锅", "尖端发明家")
PLAYING = "盖伦"


def shoot(stage: Stage) -> None:
    _before_the_game(stage)
    _choosing(stage)
    _people(stage)
    _afterwards(stage)
    _bench(stage)


def champion(stage: Stage, name: str) -> int:
    return stage.c.dataset.champion_by_name(name).id


def _before_the_game(stage: Stage) -> None:
    w, c = stage.window, stage.c
    stage.shot("1-heroes", w.heroes)
    stage.shot("2-augments-empty", w.augments)
    mine, *others = (champion(stage, name) for name in (PLAYING, "金克丝", "拉克丝", "锤石", "墨菲特", "亚索"))
    cs = ChampSelectState(0, mine, tuple(others[:3]), tuple(others[3:]), True, 1)
    c.game.apply(ClientSnapshot(lcu_connected=True, phase="ChampSelect", queue_id=2400, champ_select=cs))
    stage.shot("3-champ-select", w.heroes)
    live = LiveState("KIWI", 600.0, PLAYING, "", 11, (), False, ("拉克丝", "安妮", "辛德拉", "金克丝", "墨菲特"))
    c.game.apply(ClientSnapshot(lcu_connected=True, phase="InProgress", queue_id=2400, live=live))
    c.coach.set_champion(mine)


def _choosing(stage: Stage) -> None:
    """四选一、有一张正在换、有一张没认出来、平常的三选一。游戏里的提示和页面一起截。"""
    w, c, overlay = stage.window, stage.c, stage.ingame.aram.overlay
    ids = [c.dataset.augment_by_name(name).id for name in OFFERED]

    def offer(ids: list[int], missing: int = 0) -> None:
        lay = LAYOUTS[len(ids) + missing]
        c.coach.handle_cards([DetectedCard(a, "", 100, Box(lay.name(GAME, k).left, 429, 260, 32), "", lay.card(GAME, k))
                              for k, a in enumerate(ids)], GAME, missing)

    four = [*ids, c.dataset.augment_by_name("水果化").id]  # 四选一，稀有度混着
    offer(four)
    stage.shot("4-augments-four", w.augments)
    if stage.look == "dark":
        overlay_shot(stage, overlay, LAYOUTS[4], GAME, "hud-overlay-four")
    c.scan.cardsChanging.emit(tuple(four[:2] + four[3:]))
    stage.shot("4-augments-waiting", w.augments)
    if stage.look == "dark":
        overlay_shot(stage, overlay, LAYOUTS[4], GAME, "hud-overlay-waiting")
    offer(ids[:2], 1)
    stage.shot("4-augments-missing", w.augments)
    c.coach.history.clear()
    c.coach._mixed_rarity = False
    offer(ids)
    w.augments.visible_cards()[0].btn_owned.click()
    stage.shot("4-augments", w.augments)
    if stage.look == "light":
        overlay_shot(stage, overlay, LAYOUTS[3], GAME, "hud-overlay")
    stage.shot("5-build", w.builds)


def _people(stage: Stage) -> None:
    w, c = stage.window, stage.c
    w.players.toggle.setChecked(False)
    stage.shot("5-players-off", w.players)
    w.players.toggle.setChecked(True)
    stage.shot("5-players-waiting", w.players)
    seats, c.players._found = aram_data.players(c.dataset)
    for name, shown in (("5-players-select", seats[:4]), ("5-players", seats)):  # 选人时只看得到队友
        c.players.seats = shown
        c.players.changed.emit()
        stage.shot(name, w.players)


def _afterwards(stage: Stage) -> None:
    w, c = stage.window, stage.c
    stage.shot("5-post-game-empty", w.post_game)
    c.post_game.state, c.post_game.review = "done", review(aram_data.battle(c.dataset), c.dataset.items)
    c.post_game.changed.emit()
    stage.shot("5-post-game", w.post_game)
    stage.shot("5-record-empty", w.record)
    c.record.store.games = aram_data.my_games(c.dataset)
    c.record.changed.emit()
    stage.shot("5-record", w.record)


def _bench(stage: Stage) -> None:
    w, c = stage.window, stage.c
    stage.shot("5-bench-waiting", w.bench)
    aram_data.swaps(c.bench, c.dataset)
    c.bench.changed.emit()
    stage.shot("5-bench", w.bench)
