"""云顶海克斯按效果文字分组。"""

import pytest

from grandmaster.data.tft import Augment
from grandmaster.data.tft.tencent import parse_catalog
from grandmaster.engine.tft.augments import GROUPS, augment_group
from tests.data.tft import raw


@pytest.fixture(scope="module")
def catalog():
    return parse_catalog(raw.files())


@pytest.mark.parametrize("text, group", [
    ("获得24金币。", "gold"),
    ("在你到达8级时，获得20次商店刷新。", "gold"),
    ("获得1件随机基础装备、2金币和1个随机5费弈子。", "gear"),  # 看先提到的那样
    ("获得1个【窃贼手套】。", "gear"),  # 【】里是哪件装备要去资料里查
    ("获得1个【成装锻造器】。", "gear"),
    ("获得1个【法师纹章】和1个【阿狸】。", "emblem"),  # 纹章也在装备表里，单独一组
    ("获得1个【阿狸】。你最强大的那个【阿狸】造成更多伤害。", "unit"),
    ("获得总价值10金币且拥有同一羁绊的弈子。", "unit"),  # 给的是弈子，不是金币
    ("如果你的第一排有且只有2个弈子，为他们提供100生命值。", "fight"),  # 条件里的弈子不算
    ("前两排的敌人每2秒损失3护甲和魔抗。", "fight"),  # 没写「获得」的，看整句
    ("获得1个随机白银阶强化符文和2金币。", "other"),
    ("投掷一个骰子。", "other"),
])
def test_group_follows_the_first_reward(catalog, text, group):
    assert augment_group(Augment("x", "测试", 1, text), catalog) == group


def test_every_group_has_a_name(catalog):
    assert {augment_group(a, catalog) for a in catalog.augments.values()} <= set(GROUPS)
