"""把一句话打进聊天框：先后顺序、什么时候不该打。"""

import sys

import pytest

from grandmaster.system import typist
from grandmaster.system.typist import KEYUP, UNICODE, enter, format_all_chat, spell, type_line

DOWN, UP = [enter(False)], [enter(True)]


class FakeKeyboard:
    def __init__(self, held=()) -> None:
        self.held, self.sent, self.slept, self.works = set(held), [], [], True

    def send(self, events) -> bool:
        self.sent.append(events)
        return self.works

    def is_down(self, vk: int) -> bool:
        return vk in self.held

    def sleep(self, seconds: float) -> None:
        self.slept.append(seconds)


def test_opens_the_box_types_and_sends():
    keys = FakeKeyboard()
    assert type_line("先退，gg", lambda: True, keys) == ""
    assert keys.sent == [DOWN, UP, spell("先退，gg"), DOWN, UP]  # 整句话一次送，中间插不进别的键
    assert all(pause > 0 for pause in keys.slept) and len(keys.slept) == 5  # 每一步都给游戏留时间，最后等聊天框收起来
    assert keys.slept[1] == typist.OPEN_S and keys.slept[4] == typist.SHUT_S > 0.065  # League Akari 两句之间默认留 65 毫秒


def test_all_chat_prefixes_without_shift():
    assert format_all_chat("对面打得好") == "/all 对面打得好"
    assert format_all_chat("  /all 已经写了 ") == "/all 已经写了"
    assert format_all_chat("/ALL 大写") == "/ALL 大写"
    keys = FakeKeyboard()
    assert type_line("对面打得好", lambda: True, keys, all_chat=True) == ""
    assert keys.sent == [DOWN, UP, spell("/all 对面打得好"), DOWN, UP]


def test_every_character_goes_down_and_up():
    assert spell("退1") == [(0, 0x9000, UNICODE), (0, 0x9000, UNICODE | KEYUP), (0, 0x31, UNICODE), (0, 0x31, UNICODE | KEYUP)]
    assert [code for _vk, code, _flags in spell("👍")] == [0xD83D, 0xD83D, 0xDC4D, 0xDC4D]  # 占两个编码的分开送


def test_the_pauses_are_always_the_same():
    """不装成真人：停多久是固定的。"""
    first, second = FakeKeyboard(), FakeKeyboard()
    type_line("谢谢", lambda: True, first)
    type_line("谢谢", lambda: True, second)
    assert first.slept == second.slept


@pytest.mark.parametrize("vk", typist.MODIFIERS)
def test_waits_for_modifier_keys(vk):
    keys = FakeKeyboard([vk])
    assert type_line("谢谢", lambda: True, keys) == typist.HELD and keys.sent == []
    assert sum(keys.slept) == pytest.approx(typist.LET_GO_S, abs=typist.PRESS_S)
    keys = FakeKeyboard([vk])
    keys.sleep = lambda seconds: (keys.slept.append(seconds), keys.held.clear())  # 很快就松开了
    assert type_line("谢谢", lambda: True, keys) == "" and len(keys.sent) == 5


def test_never_types_into_another_window():
    keys = FakeKeyboard()
    assert type_line("谢谢", lambda: False, keys) == typist.NOT_IN_FRONT and keys.sent == []
    for looks in (1, 2):  # 打开聊天框以后、打完字以后切走了
        answers = iter([True] * looks + [False] * 5)
        keys = FakeKeyboard()
        assert type_line("谢谢", lambda answers=answers: next(answers), keys) == typist.NOT_IN_FRONT
        assert keys.sent == [DOWN, UP, spell("谢谢")][:looks + 1]
        assert keys.sent.count(DOWN) == keys.sent.count(UP)  # 不会把回车一直按着


def test_says_so_when_windows_refuses():
    keys = FakeKeyboard()
    keys.works = False
    assert type_line("谢谢", lambda: True, keys) == typist.BLOCKED and len(keys.sent) == 1


@pytest.mark.skipif(sys.platform == "win32", reason="Windows 上真的会按键，见 test_chat_on_windows.py")
def test_does_nothing_elsewhere():
    assert type_line("谢谢", lambda: True) == typist.NOT_WINDOWS
