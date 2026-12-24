"""只开一个程序。"""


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
