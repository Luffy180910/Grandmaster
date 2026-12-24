"""全局热键的写法、只开一个程序。"""

import pytest


def test_hotkey_parse():
    from hexaram.system.hotkey import parse_hotkey

    assert parse_hotkey("ctrl+alt+h") == (0x0002 | 0x0001, ord("H"))
    assert parse_hotkey("Shift+F9") == (0x0004, 0x78)
    with pytest.raises(ValueError):
        parse_hotkey("ctrl+alt")


def test_single_instance(qapp):
    import time
    import uuid

    from hexaram.system.single_instance import SingleInstance

    name = f"hexaram-test-{uuid.uuid4().hex[:8]}"
    first = SingleInstance(name)
    assert first.already_running() is False
    hits = []
    first.on_activate(lambda: hits.append(1))
    second = SingleInstance(name)
    assert second.already_running() is True
    deadline = time.time() + 3
    while not hits and time.time() < deadline:
        qapp.processEvents()
        time.sleep(0.01)
    assert hits


def test_makes_room_for_the_next_one(qapp):
    """换成管理员身份重新打开之前先让出位置；玩家没同意就再占回来。"""
    import uuid

    from hexaram.system.single_instance import SingleInstance

    name = f"hexaram-test-{uuid.uuid4().hex[:8]}"
    first, second = SingleInstance(name), SingleInstance(name)
    assert first.already_running() is False
    first.release()
    assert second.already_running() is False
    second.release()
    first.listen()
    assert SingleInstance(name).already_running() is True
    first.release()
