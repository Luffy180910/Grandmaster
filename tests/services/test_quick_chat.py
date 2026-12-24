"""快捷发话：默认关着；对局里打字，选人时交给客户端；按一下只发一句。"""

import pytest

pytest.importorskip("PySide6")

from hexaram.config import CHAT_LINES, Settings  # noqa: E402
from hexaram.game.lcu import LcuClient, LcuCredentials  # noqa: E402
from hexaram.game.live import LiveState  # noqa: E402
from hexaram.services import quick_chat as mod  # noqa: E402
from hexaram.services.game_watcher import GameWatcher  # noqa: E402
from hexaram.services.models import ClientSnapshot  # noqa: E402
from hexaram.services.workers import Workers  # noqa: E402
from hexaram.system.chat_keys import GAME, SELECT  # noqa: E402
from tests.helpers import FakeClient, wait_for  # noqa: E402

ROOM = "abc-123@champ-select.hn1.pvp.net"


class FakeKeys:
    """代替真的监听：测试直接调用它的回调。"""

    made: list["FakeKeys"] = []

    def __init__(self, key, on_open, on_pick, on_close, on_taken) -> None:
        self.key, self.opened, self.pick, self.close, self.taken = key, on_open, on_pick, on_close, on_taken
        self.places, self.running = frozenset(), False
        FakeKeys.made.append(self)

    def start(self) -> None:
        self.running = True

    def stop(self) -> None:
        self.running = False


@pytest.fixture()
def rig(qapp, tmp_path, monkeypatch):
    """假的按键和打字，假的客户端开着真的端口。"""
    FakeKeys.made, typed, clock = [], [], [100.0]
    monkeypatch.setattr(mod, "ChatKeys", FakeKeys)
    monkeypatch.setattr(mod, "type_line", lambda text, front: typed.append(text) or "")
    monkeypatch.setattr(mod.time, "monotonic", lambda: clock[0])
    monkeypatch.setattr(mod, "is_admin", lambda: True)
    client = FakeClient(tmp_path)
    client.routes["/lol-chat/v1/conversations"] = [
        {"id": "friend@pvp.net", "type": "chat", "lastMessage": {"body": "私聊"}}, {"id": ROOM, "type": "championSelect"}]
    settings = Settings(quick_chat=True)
    settings.save = lambda *a, **k: None
    workers = Workers()
    game = GameWatcher(settings, workers)
    game._lcu = LcuClient(LcuCredentials(client.server.server_port, "secret", "http"))
    chat = mod.QuickChat(settings, workers, game)
    chat.start()

    def press(number: int, where: str = GAME) -> None:
        if not chat.where:
            FakeKeys.made[-1].opened(where, True)
        FakeKeys.made[-1].pick(number)

    chat.client, chat.typed, chat.clock, chat.press = client, typed, clock, press
    yield chat
    chat.stop()
    workers.shutdown()
    client.server.shutdown()


def rested(chat) -> bool:
    return not chat._sending


def test_off_by_default(qapp):
    workers = Workers()
    chat = mod.QuickChat(Settings(), workers, GameWatcher(Settings(), workers))
    chat.start()
    assert Settings().quick_chat is Settings().run_as_admin is False and chat._keys is None
    workers.shutdown()


def test_types_in_game(rig):
    rig.press(2)
    assert wait_for(lambda: rig.typed == [CHAT_LINES[1]] and rested(rig))
    assert rig.note == "" and rig.client.calls == []  # 对局里不往客户端发


def test_uses_the_client_chat_in_champ_select(rig):
    rig.press(1, SELECT)
    assert wait_for(lambda: rig.client.posted and rested(rig))
    assert rig.client.posted == [(f"/lol-chat/v1/conversations/{ROOM}/messages", {"type": "chat", "body": CHAT_LINES[0]})]
    assert rig.typed == [] and rig.client.sent("GET") == ["/lol-chat/v1/conversations"] and rig.note == ""


def test_says_so_when_it_did_not_go_out(rig):
    rig.client.routes["/lol-chat/v1/conversations"].pop()  # 选人已经结束了
    rig.press(1, SELECT)
    assert wait_for(lambda: rig.note == mod.NO_ROOM) and rig.client.posted == []
    rig.client.routes["/lol-chat/v1/conversations"].append({"id": ROOM, "type": "championSelect"})
    rig.client.on_post = lambda path: 500
    rig.press(1, SELECT)
    assert wait_for(lambda: len(rig.client.posted) == 1 and rested(rig)) and rig.note == mod.NO_ROOM
    rig.game._lcu = None  # 客户端断开了
    rig.press(1, SELECT)
    assert wait_for(lambda: rested(rig)) and len(rig.client.posted) == 1


def test_one_press_one_line_and_a_rest(rig):
    rig.press(1)
    rig.press(2)  # 上一句还没打完
    assert rig.note == mod.TOO_FAST
    assert wait_for(lambda: rested(rig)) and rig.typed == [CHAT_LINES[0]]
    rig.clock[0] += mod.REST_S - 0.1
    rig.press(3)
    assert rig.note == mod.TOO_FAST and rested(rig)
    rig.clock[0] += 0.2
    rig.press(4)
    assert wait_for(lambda: rig.typed == [CHAT_LINES[0], CHAT_LINES[3]])


def test_a_failed_line_can_be_sent_again_at_once(rig, monkeypatch):
    monkeypatch.setattr(mod, "type_line", lambda text, front: "游戏不在最前面，没有发")
    rig.press(1)
    assert wait_for(lambda: rig.note == "游戏不在最前面，没有发" and rested(rig))
    monkeypatch.setattr(mod, "type_line", lambda text, front: rig.typed.append(text) or "")
    rig.press(1)
    assert wait_for(lambda: rig.typed == [CHAT_LINES[0]])


def test_errors_do_not_block_the_next_one(rig, monkeypatch):
    def broken(text, front):
        raise OSError("坏了")

    monkeypatch.setattr(mod, "type_line", broken)
    rig.press(1)
    assert wait_for(lambda: rig.note == "没发出去：OSError" and rested(rig))


def test_numbers_without_a_phrase_do_nothing(rig):
    rig.set_lines(["一", "二"])
    for number in (3, 9, 0):
        rig.press(number)
    assert rested(rig) and rig.note == "" and not wait_for(lambda: rig.typed, timeout=0.1)
    FakeKeys.made[-1].close()
    rig.send(1)  # 面板没开着
    assert rested(rig)


def test_needs_admin_when_the_game_has_it(rig, monkeypatch):
    keys = FakeKeys.made[-1]
    keys.opened(GAME, False)
    assert rig.blocked and rig.note == mod.NEED_ADMIN
    keys.pick(1)
    assert rested(rig) and not wait_for(lambda: rig.typed, timeout=0.1)
    keys.close()
    assert (rig.where, rig.note) == ("", "")
    keys.opened(SELECT, False)  # 选人时不用打字，照样能发
    assert not rig.blocked and rig.note == ""
    keys.close()
    monkeypatch.setattr(mod, "is_admin", lambda: False)
    keys.opened(GAME, True)
    assert not rig.blocked and rig.note == mod.MAYBE_ADMIN


def test_only_listens_in_champ_select_and_in_game(rig):
    keys = FakeKeys.made[-1]
    live = LiveState("CLASSIC", 5.0, "", "", 3, (), False)
    for phase, places in (("Lobby", set()), ("Matchmaking", set()), ("ReadyCheck", set()), ("ChampSelect", {SELECT}),
                          ("GameStart", {GAME}), ("InProgress", {GAME}), ("EndOfGame", set()), ("None", set())):
        rig.game.apply(ClientSnapshot(lcu_connected=True, phase=phase))
        assert keys.places == places, phase
    rig.game.apply(ClientSnapshot(live=live))  # 客户端关掉了，游戏还在
    assert keys.places == {GAME}


def test_switching_it_and_changing_the_key(rig):
    first = FakeKeys.made[-1]
    first.opened(GAME, True)
    rig.set_enabled(False)
    assert not first.running and rig.where == "" and rig.settings.quick_chat is False
    rig.set_key("f6")  # 关着的时候换键不会打开它
    assert len(FakeKeys.made) == 1
    rig.set_enabled(True)
    second = FakeKeys.made[-1]
    assert second.running and second.key == "f6"
    rig.set_key("~")
    assert not second.running and FakeKeys.made[-1].running and FakeKeys.made[-1].key == "~"


def test_another_program_has_the_key(rig):
    seen = []
    rig.changed.connect(lambda: seen.append(rig.key_taken))
    FakeKeys.made[-1].taken(True)
    assert rig.key_taken and seen == [True]
    rig.set_key("f7")
    assert not rig.key_taken


def test_phrases_are_tidied():
    assert mod.tidy(["  一句  ", "", "   ", "换\n行\t和\x07响铃", "长" * 60]) == ["一句", "换 行 和 响铃", "长" * mod.MAX_CHARS]
    assert mod.tidy(str(i) for i in range(20)) == [str(i) for i in range(mod.MAX_LINES)]
    assert mod.tidy(CHAT_LINES) == list(CHAT_LINES) and len(CHAT_LINES) == mod.MAX_LINES
    assert mod.tidy([None, 5]) == ["None", "5"]


def test_phrases_survive_a_restart(tmp_path):
    path = tmp_path / "settings.json"
    s = Settings()
    s.chat_lines, s.chat_key, s.quick_chat = ["上"], "f6", True
    s.save(path)
    loaded = Settings.load(path)
    assert (loaded.chat_lines, loaded.chat_key, loaded.quick_chat) == (["上"], "f6", True)
    assert Settings().chat_lines == list(CHAT_LINES) and Settings().chat_lines is not Settings().chat_lines
