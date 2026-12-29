"""路飞桌宠服务：菜单按住/滑选/松开触发，截图存盘并自动关联到云顶对局记录。"""

from __future__ import annotations

from pathlib import Path

import pytest
from PIL import Image

pytest.importorskip("PySide6")

from grandmaster.config import ARAM, TFT
from grandmaster.data.tft.journal import Game, Piece
from grandmaster.data.tft.model import Catalog
from grandmaster.data.tft.shots import Shot, ShotStore
from grandmaster.engine.tft.review import reviews
from grandmaster.geometry import Rect
from grandmaster.services.pet import PetAction, PetService
from tests.helpers import wait_for


def _fake_grab(_rect: Rect) -> Image.Image:
    return Image.new("RGB", (64, 36), (30, 60, 90))


def test_pet_service_menu_point_release_and_cancel(controller):
    pet = controller.pet
    pet.set_actions_provider(lambda where: [
        PetAction("screenshot", "截游戏画面"),
        PetAction("tft_scan_enemy", "识盘 · 敌方"),
    ])
    fired = []
    pet.triggered.connect(lambda aid, where: fired.append((aid, where)))

    pet._opened.emit(TFT)
    assert pet.holding and pet.where == TFT and pet.pointed == -1
    pet._released.emit()  # 没指着任何按钮，松开不触发
    assert not pet.holding and fired == []

    pet._opened.emit(TFT)
    pet.point(1)
    pet._released.emit()
    assert not pet.holding and fired == [("tft_scan_enemy", TFT)]

    pet._opened.emit(ARAM)
    pet.point(0)
    pet._cancelled.emit()
    assert not pet.holding and fired == [("tft_scan_enemy", TFT)]


def test_screenshot_saves_png_and_links_to_tft_match(controller, tmp_path):
    pet = PetService(controller.settings, controller.workers, controller.game, grabber=_fake_grab)
    pet.tftShotCaptured.connect(controller.journal.record_shot)
    got = []
    pet.screenshotTaken.connect(lambda p, img, w, s, err: got.append((p, img, w, s, err)))

    pet.capture_window(TFT, Rect(0, 0, 1920, 1080), stage="4-2")
    assert wait_for(lambda: len(got) == 1)
    path, img, where, stage, err = got[0]
    assert err == "" and where == TFT and stage == "4-2"
    assert isinstance(path, Path) and path.is_file() and path.suffix == ".png"
    assert img.size == (64, 36)
    assert len(controller.journal.shots.items) == 1
    shot = controller.journal.shots.items[0]
    assert shot.file == str(path) and shot.stage == "4-2"

    # 赛后战绩回来，按时间戳自动配到对应对局上
    game = Game("match-1", shot.at - 300, shot.at + 300, 1100, 19, 1, 9, (Piece("u1", 2),))
    catalog = Catalog("S19", "19.2", 19, {}, {}, {}, {})
    rev = reviews([game], [], [], catalog, shots=controller.journal.shots.items)[0]
    assert rev.shots == (shot,)

    # 清空对局记录只清索引，不删玩家截图文件
    controller.journal.clear()
    assert controller.journal.shots.items == [] and path.is_file()


def test_shot_store_persists_and_prunes(tmp_path):
    p = tmp_path / "tft-shots.json"
    store = ShotStore(p)
    store.add(Shot(100.0, "/a.png", "2-1"))
    store.add(Shot(200.0, "/b.png", "4-2"))
    reloaded = ShotStore(p)
    assert [s.stage for s in reloaded.items] == ["2-1", "4-2"]
    reloaded.prune(150.0)
    assert [s.file for s in ShotStore(p).items] == ["/b.png"]
