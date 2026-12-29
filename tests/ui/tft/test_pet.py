"""桌宠：图齐不齐、走到哪、什么时候出来和藏起来。说什么在 ``tests/engine/tft/test_pet.py``。"""

import random
import shutil
from types import SimpleNamespace

import pytest

pytest.importorskip("PySide6")

from grandmaster.data.tft.journal import Round
from grandmaster.engine.tft.pet import Chatter, last_place
from grandmaster.geometry import Rect
from grandmaster.ui.ingame.pet_walk import SHOP_LEFT, SHOP_RIGHT, SHOP_TOP, Walker, ground

BODY = (64.0, 96.0)  # 1080 高的画面上，路飞多宽多高


# ---------------------------------------------------------------------- 图
def test_pictures_are_the_same_size_and_stand_on_the_ground(qapp):
    from PySide6.QtGui import QImage

    from grandmaster.ui.ingame.pet_art import Art
    from grandmaster.ui.theme import ASSETS

    art = Art()
    files = {f.stem: QImage(str(f)) for f in ASSETS.glob("pet-*.png")}
    assert {(p.width(), p.height()) for p in files.values()} == {(art.w, art.h)}, "和 pet-stand 不一样大的不会用"
    for name, picture in files.items():
        if not name.startswith(("pet-coin", "pet-crack")):
            assert any(picture.pixelColor(x, art.h - 1).alpha() for x in range(art.w)), f"{name} 没踩在最下面一行"


def test_one_picture_is_enough(qapp, tmp_path):
    """换角色只要一张站着的，上一个角色剩下的图不会混进来。"""
    from grandmaster.ui.ingame.pet_art import Art
    from grandmaster.ui.theme import ASSETS

    for f in ASSETS.glob("pet-*.png"):
        shutil.copy(f, tmp_path)
    shutil.copy(ASSETS / "luffy.png", tmp_path / "pet-stand.png")
    art = Art(tmp_path)
    assert (art.w, art.h, art.walk) == (32, 46, ())
    assert art.draw("hurt", gold=50, hp=10) == art.draw("stand")
    assert art.h * art.cell(1.0) in range(70, 100) and Art().h * Art().cell(1.0) in range(70, 100)  # 换谁都差不多高


def test_wears_my_gold_and_blood(qapp):
    from grandmaster.ui.ingame.pet_art import Art

    art = Art()
    assert art.draw("stand", gold=9, hp=41) == art.draw("stand")
    looks = [art.draw("stand", gold, hp) for gold, hp in ((0, 100), (10, 100), (50, 100), (0, 40), (0, 20))]
    assert all(a != b for i, a in enumerate(looks) for b in looks[:i])
    assert art.draw("stand", 50) == art.draw("stand", 99)
    right, left = art.draw("walk1", 30, 40), art.draw("walk1", 30, 40, left=True)
    assert left.size() == right.size() and all(left.pixel(x, y) == right.pixel(art.w - 1 - x, y) for x in range(art.w) for y in range(art.h))


# ---------------------------------------------------------------------- 走路
@pytest.mark.parametrize("place", ["free", "shop", "corners"])
@pytest.mark.parametrize("width, height", [(1920, 1080), (2017, 1080), (2520, 1080), (1920, 1440)])
def test_never_walks_over_the_shop(place, width, height):
    """身子不压到商店和回合条，也不走出窗口。"""
    walker, went = Walker(random.Random(5)), set()
    walker.set_ground(ground(place, width, height, BODY))
    walker.enter()
    for _ in range(8000):
        walker.tick(0.1)
        left, right, top = walker.x - BODY[0] / 2, walker.x + BODY[0] / 2, walker.y - BODY[1]
        assert left >= 0 and right <= width and top >= 100 and walker.y <= height
        beside = right <= SHOP_LEFT or left >= width - SHOP_RIGHT
        assert beside or walker.y <= height - (1080 - SHOP_TOP) + 1, (walker.x, walker.y)
        went.add((walker.x > width / 2, walker.y > height - 212))
    assert len(went) == {"free": 4, "shop": 2, "corners": 2}[place]  # 左右都会去


def test_aram_stays_above_minimap_on_right():
    walker = Walker(random.Random(3))
    walker.set_ground(ground("aram", 1920, 1080, BODY))
    walker.enter()
    for _ in range(3000):
        walker.tick(0.1)
        assert walker.x + BODY[0] / 2 <= 1920 and walker.y <= 1080 - 350


def test_faces_where_it_goes_and_stops_to_talk():
    walker = Walker(random.Random(2))
    walker.set_ground(ground("free", 1920, 1080, BODY))
    walker.enter()
    for _ in range(3000):
        x, was = walker.x, walker.mode
        walker.tick(0.1)
        if walker.mode == was == "walk" and walker.x != x:
            assert (walker.x > x) == (walker.turn > 0)
    while walker.mode != "walk":
        walker.tick(0.1)
    walker.hold(3.0)
    here = walker.here
    for _ in range(29):
        walker.tick(0.1)
    assert walker.here == here and walker.mode == "rest"


def test_moves_off_the_shop_when_the_window_changes():
    walker = Walker(random.Random(2))
    walker.set_ground(ground("free", 2520, 1080, BODY))
    walker.enter()
    walker.sunk, walker.mode, walker.x, walker.y = 0.0, "rest", 2400.0, 1000.0
    walker.set_ground(ground("shop", 1920, 1080, BODY))
    assert SHOP_LEFT < walker.x < 1920 - SHOP_RIGHT and walker.y == SHOP_TOP


# ---------------------------------------------------------------------- 出来、藏起来
class World:
    """假的时钟和读屏，跑真的桌宠。"""

    WINDOW = Rect(0, 0, 1920, 1080)

    def __init__(self, qapp, **settings):
        from PySide6.QtCore import QObject, QPoint, Signal

        from grandmaster.config import Settings
        from grandmaster.ui.ingame.pet import PetHud
        from grandmaster.ui.theme import Theme

        class Recorder(QObject):
            seen = Signal(object)
            journal = SimpleNamespace(games=[])

        self.settings, self.recorder = Settings(**settings), Recorder()
        self.now, self.mouse = 1000.0, QPoint(-500, -500)
        self.began, self.round, self.choosing, self.front = 500.0, None, False, True
        self.hud = PetHud(
            SimpleNamespace(settings=self.settings, journal=self.recorder),
            Theme.create(),
            chatter=Chatter(self.settings.tft_pet_talk),
            last_place_fn=last_place,
            clock=lambda: self.now,
            mouse=lambda: self.mouse,
        )

    def run(self, seconds, looking=True):
        from grandmaster.services.tft.recorder import Look

        for _ in range(round(seconds * 2)):
            if looking:
                self.recorder.seen.emit(Look(self.WINDOW, self.choosing, self.began, self.round) if self.front else None)
            for _ in range(5):
                self.now += 0.1
                if self.hud._timer.isActive():
                    self.hud.tick()
        return self

    @property
    def shown(self):
        return self.hud.pet.isVisible()

    @property
    def line(self):
        return "".join(self.hud.bubble.lines) if self.hud.bubble.isVisible() else ""


@pytest.fixture
def world(qapp, monkeypatch):
    from grandmaster.ui.theme import motion

    monkeypatch.setattr(motion, "allowed", lambda: True)
    w = World(qapp)
    yield w
    w.hud.close()


def test_comes_out_with_the_first_round_and_leaves_when_i_am_out(world):
    assert not world.run(3).shown
    world.round = Round("1-1", 0, 0, 1, 100)
    assert world.run(1).shown and world.line
    world.round = Round("5-1", 8, 30, 8, 0)
    assert world.run(3).shown and world.line
    assert not world.run(6).shown and not world.run(20).shown  # 留下来看别人打时不再出来
    world.began, world.round = 5000.0, Round("1-1", 0, 0, 1, 100)
    assert world.run(1).shown


def test_does_not_come_when_i_am_already_out(world):
    world.round = Round("4-2", 30, 30, 7, 0)
    assert not world.run(3).shown


def test_gets_out_of_the_way(world):
    """切走、选海克斯、读屏停了，都要藏起来。回来接着待，不重新打招呼。"""
    world.round = Round("3-1", 30, 30, 6, 80)
    assert world.run(8).shown
    world.choosing = True
    assert not world.run(40).shown
    world.choosing = False
    assert world.run(1).shown and not world.line
    world.front = False
    assert not world.run(1).shown
    world.front = True
    assert world.run(1).shown and not world.run(5, looking=False).shown
    world.round = None  # 回到大厅：窗口还在最前面，但读不到回合号了
    assert not world.run(30).shown


def test_can_be_turned_off_in_the_middle_of_a_game(world):
    world.round = Round("3-1", 30, 30, 6, 80)
    world.run(2)
    world.settings.tft_pet = False
    world.hud.apply()
    assert not world.shown and not world.run(5).shown
    world.settings.tft_pet = True
    assert world.run(1).shown


def test_fades_under_the_mouse_and_stays_semi_transparent_when_idle(world):
    from grandmaster.ui.ingame.pet import FAINT, IDLE_OPACITY, TALK_OPACITY

    world.round = Round("3-1", 30, 30, 6, 80)
    world.run(1)
    assert world.line and not world.hud.pet.pose.faint and not world.hud.bubble.faint
    assert world.hud.pet.pose.opacity == TALK_OPACITY
    world.mouse = world.hud.pet.geometry().center()
    world.hud.tick()
    assert world.hud.pet.pose.faint and world.hud.pet.pose.opacity == FAINT
    world.mouse = world.hud.bubble.geometry().center()
    world.hud.tick()
    assert world.hud.bubble.faint and not world.hud.pet.pose.faint
    world.mouse = world.mouse.__class__(-500, -500)
    world.run(8)  # 气泡收起后，平时大部分时候保持半透明
    assert not world.line and world.hud.pet.pose.opacity == IDLE_OPACITY


def test_stands_still_when_the_system_turns_motion_off(world, monkeypatch):
    from grandmaster.ui.theme import motion

    monkeypatch.setattr(motion, "allowed", lambda: False)
    world.round = Round("3-1", 30, 30, 6, 80)
    world.run(1)
    here = world.hud.pet.pos()
    assert world.shown and world.line and world.run(60).hud.pet.pos() == here


def test_can_be_tried_without_the_game(world):
    from grandmaster.ui.ingame.pet import DEMO, DEMO_MS

    world.settings.tft_pet = world.front = False
    world.hud.demo()
    said = []
    for _ in DEMO:
        world.run(1.5)
        said.append(world.line)
        world.run(DEMO_MS / 1000 - 1.5)
        world.hud._demo_step()
    assert all(said) and len(set(said)) == len(DEMO)
    assert not world.run(3).shown and not world.hud._demo.isActive()


def test_a_real_game_ends_the_trial(world):
    world.front = False
    world.hud.demo()
    assert world.run(2).shown
    world.front, world.round = True, Round("2-1", 5, 5, 4, 100)
    world.run(1)
    assert world.shown and "2-1" in world.line and not world.hud._demo.isActive()


def test_bubble_stays_inside_the_window(world):
    from PySide6.QtCore import QRect

    world.round = Round("3-1", 30, 30, 6, 80)
    world.run(1)
    w = world.hud.walker
    for x, y in ((40, 1060), (1880, 1060), (290, 220), (1630, 868)):
        w.mode, w.sunk, w.x, w.y, w._wait = "rest", 0.0, x, y, 99
        world.hud._talk_until = world.now + 5
        world.hud._place(world.now)
        assert QRect(0, 0, 1920, 1080).contains(world.hud.bubble.geometry()), (x, y)
