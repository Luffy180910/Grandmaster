"""采集程序：限速、汇总的数字对不对、阵容合并、断点续采、密钥不外泄。用假的 Riot 接口，不联网。"""

import gzip
import json
import random
from collections import Counter
from datetime import datetime, timedelta, timezone

import pytest

from hexaram.data.tft.stats import parse_riot
from hexaram.data.tft.tencent import parse_catalog
from hexaram.engine.tft import rate_comps
from tests.data.tft import raw
from tools.tft_collect.__main__ import current_window, run
from tools.tft_collect.riot import DEFAULT_LIMITS, KeyRejected, OutOfTime, RateLimiter, RiotClient, Unavailable
from tools.tft_collect.tally import Tally

NOW = datetime(2026, 12, 23, tzinfo=timezone.utc)
START = int(datetime(2026, 12, 17, tzinfo=timezone.utc).timestamp() * 1000)
END = int(datetime(2027, 1, 6, tzinfo=timezone.utc).timestamp() * 1000)
KEY = "RGAPI-secret-for-test"


@pytest.fixture(scope="module")
def catalog():
    return parse_catalog(raw.files())


class Clock:
    def __init__(self):
        self.t = 0.0

    def __call__(self):
        return self.t

    def sleep(self, s):
        assert s > 0
        self.t += s


class Resp:
    def __init__(self, status=200, data=None, headers=None):
        self.status_code, self._data, self.headers = status, data, headers or {}

    def json(self):
        return self._data


class Scripted:
    """按顺序返回准备好的响应。"""

    def __init__(self, *responses):
        self.responses, self.requests = list(responses), []

    def get(self, url, params=None, headers=None, timeout=None):
        self.requests.append((url, params, headers))
        r = self.responses.pop(0)
        if isinstance(r, Exception):
            raise r
        return r


# ---------------------------------------------------------------------- 限速和重试
def test_rate_limiter_never_exceeds_limits():
    clock = Clock()
    limiter = RateLimiter(DEFAULT_LIMITS, clock, clock.sleep)
    sent = []
    for _ in range(400):
        limiter.acquire(deadline=1e9)
        sent.append(clock.t)
        clock.t += 0.01
    for n, sec in DEFAULT_LIMITS:
        assert max(sum(1 for x in sent if t <= x < t + sec) for t in sent) <= n
    assert clock.t < 600  # 也没有慢得离谱：400 次大约要 4 个两分钟


def test_limiter_follows_header_and_deadline():
    clock = Clock()
    limiter = RateLimiter(clock=clock, sleep=clock.sleep)
    limiter.read_header("500:10,30000:600")
    assert limiter.limits == ((475, 10.0), (28500, 600.0))
    limiter.read_header("乱写")
    assert limiter.limits[0][0] == 475
    limiter.read_header("1:10")
    limiter.acquire(deadline=5)
    with pytest.raises(OutOfTime):
        limiter.acquire(deadline=5)


def client(session, clock=None, deadline=1e6):
    clock = clock or Clock()
    return RiotClient(KEY, deadline, session, clock, clock.sleep)


def test_retry_after_and_server_errors():
    clock = Clock()
    s = Scripted(Resp(429, headers={"Retry-After": "7"}), Resp(503), OSError("断了"), Resp(200, {"ok": 1}))
    assert client(s, clock).get("asia", "/x") == {"ok": 1}
    assert clock.t >= 7 and len(s.requests) == 4
    assert s.requests[0][2] == {"X-Riot-Token": KEY} and KEY not in s.requests[0][0]


def test_errors():
    assert client(Scripted(Resp(404))).get("asia", "/x") is None
    with pytest.raises(KeyRejected):
        client(Scripted(Resp(403))).get("asia", "/x")
    s = Scripted(Resp(400))
    with pytest.raises(Unavailable) as exc:
        client(s).get("asia", "/tft/match/v1/matches/by-puuid/SOMEONE/ids")
    assert len(s.requests) == 1 and "SOMEONE" not in str(exc.value)  # 玩家编号不写进错误信息
    with pytest.raises(OutOfTime):
        client(Scripted(Resp(429, headers={"Retry-After": "90"})), deadline=60).get("asia", "/x")


# ---------------------------------------------------------------------- 汇总
def unit(uid, star=2, items=()):
    return {"character_id": uid, "tier": star, "itemNames": list(items)}


def player(place, units, traits=(), level=8):
    return {"placement": place, "level": level, "puuid": f"P{place}-secret", "riotIdGameName": "某人",
            "units": units, "traits": [{"name": n, "tier_current": t, "num_units": k} for n, t, k in traits]}


def match(players, when=START + 1000, queue=1100, set_no=19):
    return {"metadata": {"participants": ["x"]},
            "info": {"queue_id": queue, "tft_set_number": set_no, "game_datetime": when, "participants": players}}


AHRI = [unit("DA_19_Ahri", 2, ["DA_InfinityEdge", "DA_Craft1", "DA_Craft1"]), unit("DA_Leona19", 2, ["DA_Craft2", "DA_Craft3", "DA_Craft4"]),
        unit("DA_Summon19")]
KDA = [("DA_KDA19", 1, 3), ("DA_Arcanist19", 0, 1), ("DA_Unknown", 1, 1)]


def test_tally_counts(catalog):
    t = Tally(catalog, "19.2")
    assert t.add("KR_1", match([player(p, AHRI, KDA) for p in range(1, 9)]), START, END)
    s = t.state
    assert (s["games"], s["boards"], s["regions"]) == (1, 8, {"KR": 1})
    ahri = s["units"]["DA_Ahri19"]  # 编号统一成国服资料的写法
    assert ahri["r"] == [8, 36, 4, 1]
    assert ahri["items"] == {"DA_InfinityEdge": [8, 36, 4, 1], "DA_Craft1": [8, 36, 4, 1]}  # 两件一样的只算一次
    assert ahri["builds"] == {"DA_Craft1+DA_Craft1+DA_InfinityEdge": [8, 36, 4, 1]}
    assert s["traits"] == {"DA_KDA19:3": [8, 36, 4, 1]}  # 没激活的、不认识的不算
    assert list(s["groups"]) == ["DA_Ahri19|DA_KDA19"]  # 坦克带三件也不算主 C


def test_tally_skips_what_does_not_count(catalog):
    t = Tally(catalog, "19.2")
    eight = [player(p, AHRI) for p in range(1, 9)]
    assert not t.add("KR_1", match(eight, queue=1090), START, END)  # 匹配
    assert not t.add("KR_2", match(eight, set_no=18), START, END)
    assert not t.add("KR_3", match(eight, when=START - 1), START, END)  # 上个版本
    assert not t.add("KR_4", match(eight[:7]), START, END)
    assert t.state["games"] == 0 and t.seen("KR_1")  # 但记住编号，不再下载
    assert t.add("KR_5", match(eight), START, END) and not t.add("KR_5", match(eight), START, END)


def test_special_items_and_duplicate_units(catalog):
    t = Tally(catalog, "19.2")
    board = [unit("DA_Ahri19", 1), unit("DA_Ahri19", 2, ["DA_ThiefsGloves", "DA_Craft1", "DA_Craft2"]),
             unit("DA_Seraphine19", 2, ["DA_Component_BFSword", "DA_Craft1"])]
    t.add("KR_1", match([player(p, board) for p in range(1, 9)]), START, END)
    ahri = t.state["units"]["DA_Ahri19"]
    assert ahri["r"][0] == 8 and set(ahri["items"]) == {"DA_ThiefsGloves"} and not ahri["builds"]
    assert set(t.state["units"]["DA_Seraphine19"]["items"]) == {"DA_Craft1"}  # 散件不算
    assert not t.state["groups"]  # 没有人带两件成装：不算成型的阵容


def test_two_carry_comp_is_merged(catalog):
    """双 C 阵容：主 C 装备多少不一样会分成两组，发布时合回一套。"""
    t = Tally(catalog, "19.2")
    team = [unit(f"DA_FillerA{c}19") for c in "ABCDE"]
    three, two = ["DA_Craft1", "DA_Craft2", "DA_Craft3"], ["DA_Craft1", "DA_Craft2"]
    a = [unit("DA_Ahri19", 2, three), unit("DA_Seraphine19", 3, two), *team]
    b = [unit("DA_Ahri19", 2, two), unit("DA_Seraphine19", 3, three), *team]
    other = [unit("DA_FillerBA19", 3, three), *(unit(f"DA_FillerB{c}19") for c in "BCDEF")]
    for i in range(20):
        t.add(f"KR_{i}", match([player(p, (a, b, other, other)[p % 4], KDA) for p in range(1, 9)]), START, END)
    assert len(t.state["groups"]) == 3
    comps = {c["carries"][0]: c for c in t.publish("现在")["comps"]}
    assert set(comps) == {"DA_Ahri19", "DA_FillerBA19"}
    assert set(comps["DA_Ahri19"]["carries"]) == {"DA_Ahri19", "DA_Seraphine19"} and comps["DA_Ahri19"]["r"][0] == 80
    assert comps["DA_FillerBA19"]["reroll"] and not comps["DA_Ahri19"]["reroll"]


# ---------------------------------------------------------------------- 整个流程
def test_current_window():
    patches = [{"patch": "19.2", "from": "2026-12-17T00:00:00Z", "to": "2027-01-06T00:00:00Z"},
               {"patch": "19.3", "from": "2027-01-08T00:00:00Z", "to": None}]
    assert current_window(NOW, patches).patch == "19.2"
    assert current_window(datetime(2027, 1, 7, tzinfo=timezone.utc), patches) is None  # 正在换版本
    assert current_window(datetime(2027, 1, 9, tzinfo=timezone.utc), patches).patch == "19.3"
    assert current_window(datetime(2027, 1, 8, tzinfo=timezone.utc) + timedelta(days=21), patches) is None  # 忘了加新版本


class FakeRiot:
    """三个大区，每区 30 名玩家、60 局。阿狸阵容平均名次更好。"""

    def __init__(self):
        self.downloads = Counter()
        rng = random.Random(7)
        weak = [unit("DA_Seraphine19", 2, ["DA_Craft1", "DA_Craft2"]), unit("DA_FillerAA19"), unit("DA_FillerAB19")]
        self.matches, self.truth = {}, {"DA_Ahri19": [], "DA_Seraphine19": []}
        for region in ("KR", "EUW1", "NA1"):
            for i in range(60):
                order = sorted([(rng.random() * 0.8, "DA_Ahri19", AHRI) for _ in range(4)]
                               + [(rng.random(), "DA_Seraphine19", weak) for _ in range(4)], key=lambda x: x[0])
                self.matches[f"{region}_{i}"] = match([player(p, b, KDA) for p, (_, _, b) in enumerate(order, 1)])
                for p, (_, uid, _) in enumerate(order, 1):
                    self.truth[uid].append(p)

    def get(self, url, params=None, headers=None, timeout=None):
        assert headers["X-Riot-Token"] == KEY
        host = url.split("//")[1].split(".")[0]
        tail = url.rsplit("/", 1)[-1]
        if "/league/" in url:
            n = {"challenger": range(5), "grandmaster": range(5, 10), "master": range(10, 30)}[tail]
            return Resp(200, {"entries": [{"puuid": f"{host}-player-{k}"} for k in n]})
        if tail == "ids":
            assert params["startTime"] == START // 1000
            region = {"asia": "KR", "europe": "EUW1", "americas": "NA1"}[host]
            k = int(url.split("/")[-2].rsplit("-", 1)[1])
            return Resp(200, [f"{region}_{j % 60}" for j in range(k * 2, k * 2 + 8)])
        self.downloads[tail] += 1
        return Resp(200, self.matches[tail])


def test_run_end_to_end_and_resume(tmp_path, catalog, monkeypatch, capsys):
    monkeypatch.setattr("tools.tft_collect.riot.DEFAULT_LIMITS", ((10 ** 6, 1.0),))
    monkeypatch.setattr(RateLimiter.__init__, "__defaults__", (((10 ** 6, 1.0),), *RateLimiter.__init__.__defaults__[1:]))
    riot = FakeRiot()
    assert run(KEY, tmp_path, 5, catalog, NOW, riot) == 0
    assert len(riot.downloads) == 180 and max(riot.downloads.values()) == 1  # 每局只下载一次

    published = json.loads((tmp_path / "latest.json").read_text(encoding="utf-8"))
    stats = parse_riot(published, catalog)
    assert (stats.games, stats.boards, stats.patch) == (180, 1440, "19.2")
    for uid, places in riot.truth.items():  # 汇总结果和逐局算出来的完全一样
        got = stats.units[uid].place
        assert got.n == len(places) and got.avg == pytest.approx(sum(places) / len(places))
        assert got.top4 == pytest.approx(sum(p <= 4 for p in places) / len(places))
    assert [r.name for r in rate_comps(stats, catalog)] == ["K/DA 阿狸", "K/DA 萨勒芬妮"]

    assert run(KEY, tmp_path, 5, catalog, NOW, riot) == 0  # 再跑一次：没有新对局，什么都不重复算
    assert max(riot.downloads.values()) == 1
    assert json.loads((tmp_path / "latest.json").read_text(encoding="utf-8")) == published

    state = gzip.decompress((tmp_path / "state-19.2.json.gz").read_bytes()).decode()
    everything = state + (tmp_path / "latest.json").read_text(encoding="utf-8") + capsys.readouterr().out
    for private in (KEY, "secret", "player-", "某人", "puuid"):
        assert private not in everything


def test_run_with_bad_key(tmp_path, catalog):
    class Denied:
        def get(self, *a, **k):
            return Resp(403)

    lines = []
    assert run(KEY, tmp_path, 1, catalog, NOW, Denied(), log=lines.append) == 1
    assert "密钥无效" in lines[-1] and KEY not in "".join(lines) and not (tmp_path / "latest.json").exists()


def test_run_between_patches(tmp_path, catalog):
    assert run(KEY, tmp_path, 1, catalog, datetime(2027, 1, 7, tzinfo=timezone.utc), None, log=lambda *_: None) == 0
    assert not list(tmp_path.iterdir())
