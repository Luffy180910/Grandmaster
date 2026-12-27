"""国服云顶独立客户端：从启动参数拿到本机接口的端口和令牌，只读自己的战绩。"""

from grandmaster.game.lcu import LcuClient, LcuCredentials
from grandmaster.game.tft_client import parse_command_line


def test_parse_command_line():
    text = r'"D:\WeGameApps\TFT\TFTTencentClient.exe" -LeagueClientPort=51234 -LeagueClientAuthToken=aB_c-9 -Region=TENCENT'
    c = parse_command_line(text)
    assert (c.port, c.token, c.base_url) == (51234, "aB_c-9", "https://127.0.0.1:51234")
    assert parse_command_line('x LeagueClientAuthToken="t0" LeagueClientPort="80"').port == 80
    for bad in (None, "", "TFTTencentClient.exe", "-LeagueClientPort=99999 -LeagueClientAuthToken=a", "-LeagueClientPort=80"):
        assert parse_command_line(bad) is None


class Session:
    def __init__(self, me):
        self.me, self.paths = me, []

    def get(self, url, timeout=None):
        self.paths.append(url.removeprefix("https://127.0.0.1:1234"))
        body = self.me if url.endswith("current-summoner") else {"games": []}
        return type("R", (), {"status_code": 200, "json": lambda self: body})()


def test_only_my_own_matches():
    s = Session({"puuid": "me-1_A"})
    assert LcuClient(LcuCredentials(1234, "t"), s).my_tft_matches() == ("me-1_A", {"games": []})
    assert s.paths == ["/lol-summoner/v1/current-summoner", "/lol-match-history/v1/products/tft/me-1_A/matches"]
    LcuClient(LcuCredentials(1234, "t"), s).my_tft_matches(40)
    assert s.paths[-1] == "/lol-match-history/v1/products/tft/me-1_A/matches?begin=40&count=20"
    for me in ({}, {"puuid": "../x"}, {"puuid": 5}, None):  # 编号不对就不往下问
        s = Session(me)
        assert LcuClient(LcuCredentials(1234, "t"), s).my_tft_matches() is None and len(s.paths) == 1
