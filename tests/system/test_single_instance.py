"""只开一个程序。"""


def test_single_instance(qapp):
    import time
    import uuid

    from grandmaster.system.single_instance import SingleInstance

    name = f"grandmaster-test-{uuid.uuid4().hex[:8]}"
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

    from grandmaster.system.single_instance import SingleInstance

    name = f"grandmaster-test-{uuid.uuid4().hex[:8]}"
    first, second = SingleInstance(name), SingleInstance(name)
    assert first.already_running() is False
    first.release()
    assert second.already_running() is False
    second.release()
    first.listen()
    assert SingleInstance(name).already_running() is True
    first.release()
