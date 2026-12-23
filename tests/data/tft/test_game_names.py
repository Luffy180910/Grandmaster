"""海克斯换成游戏里的叫法：官网写「升级咯！」，游戏里叫别的，按编号对上。"""

import pytest

from hexaram.data.tft import TftSource
from hexaram.data.tft.game_names import NAMES_URL
from tests.data.tft import raw
from tests.helpers import FakeHttp

URL = NAMES_URL.format(patch="16.24")


def sync(folder, names=None):
    return TftSource(folder, FakeHttp({**raw.serve(), **({URL: names.encode()} if names else {})})).sync()


def test_names_follow_the_game(tmp_path):
    got = sync(tmp_path, raw.names()).catalog.augments
    assert (got["DA_LevelUp"].name, got["DA_LevelUp"].aka) == ("Level Up", "升级咯！")
    assert (got["DA_AdvancedLoan"].name, got["DA_AdvancedLoan"].aka) == ("高级贷款", "")
    assert got["DA_Aug2"].name == "符文2" and "TFT_Old" not in got  # 占位的名字不用，别的赛季的不管
    assert TftSource(tmp_path, FakeHttp({})).load().augments == got  # 存在缓存里，下次不联网也是这样


@pytest.mark.parametrize("bad", [None, "<html>", "[]", '{"data": 5}', '{"data": {"DA_LevelUp": 5, "DA_Aug1": {"name": null}}}'])
def test_official_names_when_unavailable(tmp_path, bad):
    assert sync(tmp_path, bad).catalog.augments["DA_LevelUp"].name == "升级咯！"


def test_old_names_survive_a_failed_download(tmp_path):
    assert sync(tmp_path, raw.names()).changed
    again = sync(tmp_path)
    assert not again.changed and again.catalog.augments["DA_LevelUp"].name == "Level Up"


def test_recognition_accepts_both_names(tmp_path):
    from hexaram.services.tft_recorder import augment_names

    catalog = sync(tmp_path, raw.names(DA_Aug3="符文3 I")).catalog
    ids, names = augment_names(catalog)
    by_name = {n: ids[i] for i, n in names.items()}
    assert by_name["Level Up"] == by_name["升级咯！"] == "DA_LevelUp"
    assert by_name["符文3 I"] == "DA_Aug3" and "符文3" not in by_name  # 只差罗马数字的旧名字不认
