
import pytest

from grandmaster.game.lcu import (
    LcuAccessDenied,
    LcuClient,
    LcuCredentials,
    SwapReply,
    is_custom_room,
    parse_cmdline,
    parse_lockfile,
    parse_session,
)
from grandmaster.game.lcu import credentials as cred_mod
from grandmaster.game.live import parse_live


def test_parse_cmdline_variants():
    c = parse_cmdline(["LeagueClientUx.exe", "--riotclient-auth-token=x", "--app-port=51234",
                       '"--remoting-auth-token=abc_DEF-1"', "--app-pid=777"])
    assert c == LcuCredentials(51234, "abc_DEF-1", "https", 777, "cmdline")
    assert c.base_url == "https://127.0.0.1:51234"
    assert c.auth == ("riot", "abc_DEF-1")
    c2 = parse_cmdline(["x", "--app-port", "6000", "--remoting-auth-token", "tok"])
    assert c2.port == 6000 and c2.token == "tok"
    assert parse_cmdline(["--app-port=1"]) is None


def test_parse_lockfile():
    c = parse_lockfile("LeagueClient:1234:56789:secretpw:https")
    assert (c.pid, c.port, c.token, c.protocol) == (1234, 56789, "secretpw", "https")
    assert parse_lockfile("garbage") is None
    assert parse_lockfile("a:b:notaport:pw:https") is None


class FakeProc:
    def __init__(self, name, cmdline=None, exe=None, denied=False):
        self.info = {"name": name}
        self._cmd, self._exe, self._denied = cmdline, exe, denied

    def cmdline(self):
        import psutil

        if self._denied:
            raise psutil.AccessDenied()
        return self._cmd

    def exe(self):
        import psutil

        if self._denied:
            raise psutil.AccessDenied()
        return self._exe


def test_find_credentials_from_process(monkeypatch):
    import psutil

    procs = [FakeProc("chrome.exe"), FakeProc("LeagueClientUx.exe", ["--app-port=4000", "--remoting-auth-token=t"], "C:/x/LeagueClientUx.exe")]
    monkeypatch.setattr(psutil, "process_iter", lambda attrs=None: iter(procs))
    c = cred_mod.find_credentials()
    assert c.port == 4000 and c.source == "cmdline"


def test_find_credentials_lockfile_fallback(monkeypatch, tmp_path):
    import psutil

    (tmp_path / "lockfile").write_text("LeagueClient:999999:4100:pw:https", encoding="utf-8")
    procs = [FakeProc("LeagueClientUx.exe", denied=True)]
    monkeypatch.setattr(psutil, "process_iter", lambda attrs=None: iter(procs))
    monkeypatch.setattr(cred_mod, "_pid_alive", lambda pid: True)
    c = cred_mod.find_credentials(extra_dirs=[tmp_path])
    assert c.port == 4100 and c.source == "lockfile"


def test_find_credentials_access_denied(monkeypatch, tmp_path):
    import psutil

    monkeypatch.setattr(psutil, "process_iter", lambda attrs=None: iter([FakeProc("LeagueClientUx.exe", denied=True)]))
    with pytest.raises(LcuAccessDenied):
        cred_mod.find_credentials(extra_dirs=[tmp_path])


def test_find_credentials_not_running(monkeypatch):
    import psutil

    monkeypatch.setattr(psutil, "process_iter", lambda attrs=None: iter([]))
    assert cred_mod.find_credentials() is None


SESSION = {
    "localPlayerCellId": 2,
    "myTeam": [
        {"cellId": 0, "championId": 157},
        {"cellId": 1, "championId": 0, "championPickIntent": 0},
        {"cellId": 2, "championId": 1},
        {"cellId": 3, "championId": 86},
    ],
    "benchChampions": [{"championId": 22, "isPriority": False}, {"championId": 99, "isPriority": True}],
    "benchEnabled": True,
    "rerollsRemaining": 1,
    "timer": {"phase": "BAN_PICK"},
}


def test_parse_session():
    s = parse_session(SESSION)
    assert s.my_champion_id == 1
    assert s.teammate_champion_ids == (157, 86)
    assert s.bench_champion_ids == (22, 99)
    assert s.rerolls_remaining == 1 and s.bench_enabled and s.phase == "BAN_PICK"
    assert s.all_team_ids == (1, 157, 86)


def test_parse_session_legacy_bench():
    data = dict(SESSION, benchChampions=None, benchChampionIds=[5, 6])
    assert parse_session(data).bench_champion_ids == (5, 6)
    assert parse_session(None) is None
    assert parse_session({}) is None


class FakeResp:
    def __init__(self, status, payload):
        self.status_code, self._payload = status, payload

    def json(self):
        if isinstance(self._payload, Exception):
            raise self._payload
        return self._payload


class FakeSession:
    def __init__(self, routes):
        self.routes, self.calls = routes, []
        self.posts, self.answer = [], FakeResp(204, None)

    def post(self, url, timeout=None):
        self.posts.append(url)
        return self.answer

    def get(self, url, timeout=None):
        self.calls.append(url)
        for path, resp in self.routes.items():
            if url.endswith(path):
                return resp
        return FakeResp(404, None)


def test_lcu_client():
    creds = LcuCredentials(1234, "tok")
    session = FakeSession({
        "/lol-gameflow/v1/gameflow-phase": FakeResp(200, "ChampSelect"),
        "/lol-gameflow/v1/session": FakeResp(200, {"gameData": {"queue": {"id": 2400}}}),
        "/lol-champ-select/v1/session": FakeResp(200, SESSION),
        "/lol-champions/v1/owned-champions-minimal": FakeResp(200, [
            {"id": 1, "ownership": {"owned": True}}, {"id": 2, "ownership": {"owned": False}},
            {"id": 3, "ownership": {"owned": False}, "freeToPlay": True}, {"id": -1}]),
    })
    lcu = LcuClient(creds, session=session)
    assert lcu.gameflow_phase() == "ChampSelect"
    assert lcu.queue_id() == 2400
    assert lcu.champ_select().my_champion_id == 1
    assert lcu.owned_champion_ids() == {1, 3}
    assert lcu.current_summoner() is None  # 404
    assert session.calls[0] == "https://127.0.0.1:1234/lol-gameflow/v1/gameflow-phase"


def test_accept_only_when_the_player_has_not_answered():
    """接受对局是唯一会发出去的操作：只发这一个地址，自己已经点过、确认框没了时都不发。"""
    path = "/lol-matchmaking/v1/ready-check"

    def lcu(answer):
        return LcuClient(LcuCredentials(1234, "tok"), session=FakeSession({path: answer}))

    waiting = lcu(FakeResp(200, {"state": "InProgress", "playerResponse": "None", "timer": 2.0}))
    waiting.accept_ready_check()
    assert waiting.session.posts == ["https://127.0.0.1:1234" + path + "/accept"]

    answers = [FakeResp(200, {"state": state, "playerResponse": response}) for state, response in (
        ("InProgress", "Accepted"), ("InProgress", "Declined"), ("StrangerNotReady", "None"))]
    answers += [FakeResp(404, None), FakeResp(200, []), FakeResp(200, ValueError()), FakeResp(200, {})]  # 没了、对不上
    for answer in answers:
        other = lcu(answer)
        other.accept_ready_check()
        assert other.session.posts == []


# ---------------------------------------------------------------------- 换替补席上的英雄
FLOW = "/lol-gameflow/v1/session"
CUSTOM = {"phase": "ChampSelect", "gameData": {"isCustomGame": True, "queue": {"id": 3270, "category": "Custom"}}}
NOT_CUSTOM = {
    "匹配到的": {"phase": "ChampSelect", "gameData": {"isCustomGame": False, "queue": {"id": 2400, "category": "PvP"}}},
    "两处说的不一样": {"phase": "ChampSelect", "gameData": {"isCustomGame": True, "queue": {"id": 2400, "category": "PvP"}}},
    "没说是不是": {"phase": "ChampSelect", "gameData": {"queue": {"id": 3270, "category": "Custom"}}},
    "说得不清楚": {"phase": "ChampSelect", "gameData": {"isCustomGame": "true"}},
    "不在选人": dict(CUSTOM, phase="Lobby"),
    "没有对局": {"phase": "ChampSelect", "gameData": None},
    "空的": {},
    "对不上": [],
    "读不到": None,
}


def test_which_rooms_are_custom():
    assert is_custom_room(CUSTOM)
    assert is_custom_room({"phase": "ChampSelect", "gameData": {"isCustomGame": True, "queue": None}})  # 有的客户端不写队列
    assert [name for name, flow in NOT_CUSTOM.items() if is_custom_room(flow)] == []


def test_bench_swaps_are_only_sent_in_a_custom_room():
    """匹配到的对局里，冷却是留给队友的：客户端没有明说是自定义房间，就一个请求都不发。"""
    lcu = LcuClient(LcuCredentials(1234, "tok"), session=FakeSession({FLOW: FakeResp(200, CUSTOM)}))
    assert lcu.swap_in_custom_room(99) == SwapReply(True, 204)
    assert lcu.session.posts == ["https://127.0.0.1:1234/lol-champ-select/v1/session/bench/swap/99"]
    for name, flow in NOT_CUSTOM.items():  # 每次都重新问，不记着上一次的答案
        lcu.session.routes[FLOW] = FakeResp(200, flow)
        assert lcu.swap_in_custom_room(99) == SwapReply(False), name
    lcu.session.routes[FLOW] = FakeResp(500, CUSTOM)
    assert lcu.swap_in_custom_room(99) == SwapReply(False)
    assert len(lcu.session.posts) == 1


def test_why_a_bench_swap_was_refused():
    lcu = LcuClient(LcuCredentials(1234, "tok"), session=FakeSession({FLOW: FakeResp(200, CUSTOM)}))
    for payload, message in (({"errorCode": "RPC_ERROR", "message": "champion on cooldown"}, "champion on cooldown"),
                             ({"message": "长" * 200}, "长" * 80), ({"message": None}, ""), ([], ""), (ValueError(), "")):
        lcu.session.answer = FakeResp(500, payload)
        assert lcu.swap_in_custom_room(99) == SwapReply(True, 500, message)


LIVE = {
    "activePlayer": {"riotId": "我#1234", "level": 7, "currentGold": 1234.5},
    "allPlayers": [
        {"riotId": "别人#1", "championName": "盖伦", "items": [{"itemID": 1001}]},
        {"riotId": "我#1234", "championName": "亚索", "rawChampionName": "game_character_displayname_Yasuo",
         "isDead": True, "level": 7, "items": [{"itemID": 6672, "slot": 0}, {"itemID": 3006, "slot": 1}]},
    ],
    "gameData": {"gameMode": "KIWI", "gameTime": 321.5},
}


def test_parse_live():
    s = parse_live(LIVE)
    assert s.game_mode == "KIWI" and s.champion_name == "亚索"
    assert s.level == 7 and s.is_dead
    assert s.item_ids == (6672, 3006)
    assert s.game_time == pytest.approx(321.5) and s.gold == pytest.approx(1234.5)
    assert parse_live(None) is None


def test_opening_lasts_until_the_first_shopping_is_done():
    def opening(time: float, **player) -> bool:
        return parse_live({"activePlayer": player, "gameData": {"gameMode": "KIWI", "gameTime": time}}).opening

    assert opening(0.0, currentGold=1400) and opening(60.0, currentGold=1400)
    assert not opening(60.0, currentGold=150)  # 买完了
    assert not opening(120.0, currentGold=1400)  # 早就离开泉水了
    assert opening(30.0) and not opening(120.0)  # 没读到钱：只看时间


def test_parse_live_summoner_name_fallback():
    data = {
        "activePlayer": {"summonerName": "国服玩家", "level": 3},
        "allPlayers": [{"summonerName": "国服玩家", "championName": "安妮", "items": []}],
        "gameData": {"gameMode": "KIWI"},
    }
    assert parse_live(data).champion_name == "安妮"
