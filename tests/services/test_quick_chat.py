"""快捷发话：默认关着；对局里打字，选人时交给客户端；松开一次只发一句。"""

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

    def __init__(self, key, on_open, on_release, on_cancel) -> None:
        self.key, self.open, self.release, self.cancel = key, on_open, on_release, on_cancel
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
        """按住，移到第几句上（从 1 数，0 是没指着），松开。"""
        FakeKeys.made[-1].open(where)
        chat.point(number - 1)
        FakeKeys.made[-1].release()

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
    assert rig.where == rig.note == "" and rig.client.calls == []  # 对局里不往客户端发


def test_uses_the_client_chat_in_champ_select(rig):
    rig.press(1, SELECT)
    assert wait_for(lambda: rig.client.posted and rested(rig))
    assert rig.client.posted == [(f"/lol-chat/v1/conversations/{ROOM}/messages", {"type": "chat", "body": CHAT_LINES[0]})]
    assert rig.typed == [] and rig.client.sent("GET") == ["/lol-chat/v1/conversations"] and rig.where == ""


def test_the_list_is_there_only_while_the_key_is_held(rig):
    keys, seen = FakeKeys.made[-1], []
    rig.changed.connect(lambda: seen.append((rig.where, rig.holding)))
    keys.open(GAME)
    rig.point(3)
    keys.cancel()  # 按着的时候切走了：不发，之后再松开也不发
    keys.release()
    keys.open(GAME)
    assert rig.pointed == -1  # 上一次指着的不算数
    keys.release()  # 没指着哪一句就松开：也不发
    assert seen == [(GAME, True), ("", False)] * 2
    keys.release()  # 没按着时收到松开，什么也不做
    assert rested(rig) and not wait_for(lambda: rig.typed, timeout=0.1)


def test_says_so_when_it_did_not_go_out(rig):
    rig.client.routes["/lol-chat/v1/conversations"].pop()  # 选人已经结束了
    rig.press(1, SELECT)
    assert wait_for(lambda: rig.note == mod.NO_ROOM) and rig.client.posted == []
    assert (rig.where, rig.holding) == (SELECT, False)
    rig._timer.timeout.emit()  # 过几秒自己收起
    assert rig.where == rig.note == ""
    rig.client.routes["/lol-chat/v1/conversations"].append({"id": ROOM, "type": "championSelect"})
    rig.client.on_post = lambda path: 500
    rig.press(1, SELECT)
    assert wait_for(lambda: len(rig.client.posted) == 1 and rested(rig)) and rig.note == mod.NO_ROOM
    rig.game._lcu = None  # 客户端断开了
    rig.press(1, SELECT)
    assert wait_for(lambda: rested(rig)) and len(rig.client.posted) == 1


def test_a_note_goes_away_by_itself(rig, monkeypatch):
    monkeypatch.setattr(mod, "NOTE_MS", 30)
    monkeypatch.setattr(mod, "type_line", lambda text, front: "游戏不在最前面，没有发")
    rig.press(1)
    assert wait_for(lambda: rig.note) and wait_for(lambda: rig.where == "")


def test_a_late_answer_does_not_interrupt_the_next_choice(rig):
    """上一句的结果回来时，玩家已经又按住在挑了：不能把短语收掉。"""
    FakeKeys.made[-1].open(GAME)
    rig._sent.emit(GAME, "游戏不在最前面，没有发")
    assert rig.holding and rig.note == "" and not rig._timer.isActive()
    FakeKeys.made[-1].release()
    rig._say(GAME, "上一句没发出去")
    FakeKeys.made[-1].open(GAME)  # 话还没收起又按住了：到时间不能把短语收掉
    assert rig.holding and not rig._timer.isActive()


def test_one_line_at_a_time_and_a_rest(rig):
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


def test_rows_without_a_phrase_do_nothing(rig):
    rig.set_lines(["一", "二"])
    for number in (3, 9, 0):
        rig.press(number)
    assert rested(rig) and rig.note == "" and not wait_for(lambda: rig.typed, timeout=0.1)


def test_the_last_try_is_written_down(rig, monkeypatch):
    """按了没反应时，设置里看得出卡在哪一步：没收到按键、没挑、没打进去。"""
    monkeypatch.setattr(mod.time, "strftime", lambda _format: "20:05")
    assert rig.last == ""
    rig.press(0)
    assert rig.last == "20:05 对局里：收到了按键，没有挑哪一句"
    rig.press(1)
    assert wait_for(lambda: rig.last == "20:05 对局里：收到了按键，字也打进去了")
    rig.press(1)
    assert rig.last == f"20:05 对局里：{mod.TOO_FAST}"
    rig.clock[0] += 9
    rig.press(1, SELECT)
    assert wait_for(lambda: rig.last == "20:05 选人时：交给客户端发出去了")


# ---------------------------------------------------------------------- 管理员身份
def begin(rig, seconds: float = 5.0) -> None:
    live = LiveState("KIWI", seconds, "", "", 3, (), False)
    rig.game.apply(ClientSnapshot(lcu_connected=True, phase="InProgress", live=live))


def test_reminds_once_a_game_when_it_cannot_hear_the_key(rig, monkeypatch):
    monkeypatch.setattr(mod, "is_admin", lambda: False)
    begin(rig)
    assert (rig.where, rig.holding, rig.note) == (GAME, False, mod.NOT_ADMIN) and rig._timer.interval() == mod.REMIND_MS
    rig._timer.timeout.emit()
    begin(rig, 6.0)
    assert rig.where == ""  # 一局只说一次
    rig.game.apply(ClientSnapshot(lcu_connected=True, phase="Lobby"))
    begin(rig)
    assert rig.note == mod.NOT_ADMIN  # 下一局再说


def test_does_not_remind_when_there_is_no_need(rig, monkeypatch):
    begin(rig)
    assert rig.where == ""  # 有管理员身份
    rig.game.apply(ClientSnapshot(lcu_connected=True, phase="Lobby"))
    monkeypatch.setattr(mod, "is_admin", lambda: False)
    begin(rig, 600.0)
    assert rig.where == ""  # 不是刚开局：打到一半才打开的助手，不去打扰
    FakeKeys.made[-1].open(GAME)  # 收到了按键：用得了
    FakeKeys.made[-1].release()
    rig.game.apply(ClientSnapshot(lcu_connected=True, phase="Lobby"))
    begin(rig)
    assert rig.where == ""
    rig.set_enabled(False)
    rig._heard = False
    rig.game.apply(ClientSnapshot(lcu_connected=True, phase="Lobby"))
    begin(rig)
    assert rig.where == ""  # 没打开快捷发话


def test_only_listens_in_champ_select_and_in_game(rig):
    keys = FakeKeys.made[-1]
    live = LiveState("CLASSIC", 5.0, "", "", 3, (), False)
    for phase, places in (("Lobby", set()), ("Matchmaking", set()), ("ReadyCheck", set()), ("ChampSelect", {SELECT}),
                          ("GameStart", {GAME}), ("InProgress", {GAME}), ("EndOfGame", set()), ("None", set())):
        rig.game.apply(ClientSnapshot(lcu_connected=True, phase=phase))
        assert keys.places == places, phase
    rig.game.apply(ClientSnapshot(live=live))  # 客户端关掉了，游戏还在
    assert keys.places == {GAME}
    rig.game.apply(ClientSnapshot(lcu_connected=True, phase="InProgress", queue_id=1100))  # 云顶局中不放面板
    assert keys.places == set()


def test_switching_it_and_changing_the_key(rig):
    first = FakeKeys.made[-1]
    first.open(GAME)
    rig.set_enabled(False)
    assert not first.running and rig.where == "" and rig.settings.quick_chat is False
    rig.set_key("f7")  # 关着的时候换键不会打开它
    assert len(FakeKeys.made) == 1
    rig.set_enabled(True)
    second = FakeKeys.made[-1]
    assert second.running and second.key == "f7"
    rig.set_key("~")
    assert not second.running and FakeKeys.made[-1].running and FakeKeys.made[-1].key == "~"


def test_phrases_are_tidied():
    assert mod.tidy(["  一句  ", "", "   ", "换\n行\t和\x07响铃", "长" * 60]) == ["一句", "换 行 和 响铃", "长" * mod.MAX_CHARS]
    assert mod.tidy(str(i) for i in range(20)) == [str(i) for i in range(mod.MAX_LINES)]
    assert mod.tidy(CHAT_LINES) == list(CHAT_LINES) and len(CHAT_LINES) == mod.MAX_LINES
    assert mod.tidy([None, 5]) == ["None", "5"]


def test_phrases_survive_a_restart(tmp_path):
    path = tmp_path / "settings.json"
    s = Settings()
    s.chat_lines, s.chat_key, s.quick_chat = ["上"], "mouse4", True
    s.save(path)
    loaded = Settings.load(path)
    assert (loaded.chat_lines, loaded.chat_key, loaded.quick_chat) == (["上"], "mouse4", True)
    assert Settings().chat_lines == list(CHAT_LINES) and Settings().chat_lines is not Settings().chat_lines


def test_the_old_key_is_replaced_once(tmp_path):
    """试用版原来按住 ~，它在游戏里是「仅攻击英雄」：升级时换成 F6；后来自己又选回 ~ 的不动。"""
    path = tmp_path / "settings.json"
    path.write_text('{"chat_key": "~", "profile_version": 5}', encoding="utf-8")
    assert Settings.load(path).chat_key == Settings().chat_key == "f6"
    path.write_text('{"chat_key": "~", "profile_version": 6}', encoding="utf-8")
    assert Settings.load(path).chat_key == "~"
