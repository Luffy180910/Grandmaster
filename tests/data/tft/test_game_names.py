"""海克斯的别名：官网写「升级咯！」，另一份官方资料叫别的，按编号对上，两个都认。"""

import pytest

from grandmaster.data.tft import TftSource
from grandmaster.data.tft.game_names import NAMES_URL
from tests.data.tft import raw
from tests.helpers import FakeHttp

URL = NAMES_URL.format(patch="16.24")


def sync(folder, names=None):
    return TftSource(folder, FakeHttp({**raw.serve(), **({URL: names.encode()} if names else {})})).sync()


def test_aliases_are_kept_beside_the_official_name(tmp_path):
    got = sync(tmp_path, raw.names()).catalog.augments
    assert (got["DA_LevelUp"].name, got["DA_LevelUp"].aka) == ("升级咯！", "Level Up")
    assert (got["DA_AdvancedLoan"].name, got["DA_AdvancedLoan"].aka) == ("高级贷款", "")
    assert got["DA_Aug2"].aka == "" and "TFT_Old" not in got  # 占位的名字不用，别的赛季的不管
    assert TftSource(tmp_path, FakeHttp({})).load().augments == got  # 存在缓存里，下次不联网也是这样


@pytest.mark.parametrize("bad", [None, "<html>", "[]", '{"data": 5}', '{"data": {"DA_LevelUp": 5, "DA_Aug1": {"name": null}}}'])
def test_no_aliases_when_unavailable(tmp_path, bad):
    assert sync(tmp_path, bad).catalog.augments["DA_LevelUp"].aka == ""


def test_old_aliases_survive_a_failed_download(tmp_path):
    assert sync(tmp_path, raw.names()).changed
    again = sync(tmp_path)
    assert not again.changed and again.catalog.augments["DA_LevelUp"].aka == "Level Up"


def test_recognition_accepts_both_names(tmp_path):
    from grandmaster.services.tft.recorder import augment_names

    catalog = sync(tmp_path, raw.names(DA_Aug3="符文3 I")).catalog
    ids, names = augment_names(catalog)
    by_name = {n: ids[i] for i, n in names.items()}
    assert by_name["Level Up"] == by_name["升级咯！"] == "DA_LevelUp"
    assert by_name["符文3"] == "DA_Aug3" and "符文3 I" not in by_name  # 只差罗马数字的别名不认
