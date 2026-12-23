"""Riot 官方接口的客户端：限速、重试、区分「密钥不对」和「暂时连不上」。

密钥只放在请求头里，不写日志、不写进任何文件。
"""

from __future__ import annotations

import math
import time
from collections import deque
from dataclasses import dataclass
from typing import Callable


@dataclass(frozen=True)
class Region:
    name: str
    platform: str  # 天梯接口按服务器分
    cluster: str  # 对局接口按大区分


REGIONS = (Region("KR", "kr", "asia"), Region("EUW", "euw1", "europe"), Region("NA", "na1", "americas"))
# 个人密钥的限速：每秒 20 次、每 2 分钟 100 次，各大区分开算。实际以接口返回的 X-App-Rate-Limit 为准
DEFAULT_LIMITS = ((20, 1.0), (100, 120.0))
SAFETY = 0.95  # 留一点余量，两边的时钟不完全一致


class KeyRejected(RuntimeError):
    """密钥无效或过期，继续试没有意义。"""


class Unavailable(RuntimeError):
    """重试几次仍然失败，跳过这一个。"""


class OutOfTime(RuntimeError):
    """这次的时间用完了。"""


class RateLimiter:
    def __init__(self, limits=DEFAULT_LIMITS, clock: Callable[[], float] = time.monotonic,
                 sleep: Callable[[float], None] = time.sleep) -> None:
        self.clock, self.sleep = clock, sleep
        self.sent: deque[float] = deque()
        self.set_limits(limits)

    def set_limits(self, limits) -> None:
        self.limits = tuple((max(1, math.floor(n * SAFETY)), float(sec)) for n, sec in limits)

    def read_header(self, header: str | None) -> None:
        """``20:1,100:120`` → 每 1 秒 20 次、每 120 秒 100 次。"""
        try:
            limits = [tuple(map(int, part.split(":"))) for part in (header or "").split(",") if part]
        except ValueError:
            return
        if limits and all(len(x) == 2 and x[0] > 0 and x[1] > 0 for x in limits):
            self.set_limits(limits)

    def delay(self) -> float:
        now = self.clock()
        longest = max(sec for _, sec in self.limits)
        while self.sent and now - self.sent[0] >= longest:
            self.sent.popleft()
        wait = 0.0
        for n, sec in self.limits:
            if len(self.sent) >= n:
                wait = max(wait, self.sent[-n] + sec - now)
        return wait

    def acquire(self, deadline: float) -> None:
        while (wait := self.delay()) > 0:
            if self.clock() + wait > deadline:
                raise OutOfTime
            self.sleep(wait)
        if self.clock() > deadline:
            raise OutOfTime
        self.sent.append(self.clock())


class RiotClient:
    RETRIES = 3

    def __init__(self, key: str, deadline: float, session=None, clock: Callable[[], float] = time.monotonic,
                 sleep: Callable[[float], None] = time.sleep) -> None:
        if session is None:
            import requests

            session = requests.Session()
        self.session, self.deadline, self.clock, self.sleep = session, deadline, clock, sleep
        self._headers = {"X-Riot-Token": key}
        self._limiters: dict[str, RateLimiter] = {}
        self.calls = 0

    def get(self, host: str, path: str, params: dict | None = None):
        """GET 一个接口，返回 JSON；404 返回 ``None``。"""
        limiter = self._limiters.setdefault(host, RateLimiter(clock=self.clock, sleep=self.sleep))
        problem = ""
        for attempt in range(self.RETRIES + 1):
            limiter.acquire(self.deadline)
            self.calls += 1
            try:
                resp = self.session.get(f"https://{host}.api.riotgames.com{path}", params=params,
                                        headers=self._headers, timeout=(5.0, 20.0))
                status = resp.status_code
            except Exception as exc:  # noqa: BLE001 网络错误的种类很多，都是等一下再试
                problem = exc.__class__.__name__
                self._pause(2.0 * 3 ** attempt)
                continue
            limiter.read_header(resp.headers.get("X-App-Rate-Limit"))
            if status == 200:
                return resp.json()
            if status == 404:
                return None
            if status in (401, 403):
                raise KeyRejected(f"接口返回 {status}：密钥无效、过期，或者没有云顶接口的权限")
            problem = f"HTTP {status}"
            if status == 429:
                self._pause(float(resp.headers.get("Retry-After") or 10) + 0.5)
            elif status >= 500:
                self._pause(2.0 * 3 ** attempt)
            else:
                break  # 400 之类，重试也一样
        raise Unavailable(f"{path.split('/by-puuid/')[0]}：{problem}")  # 不把玩家编号写进日志

    def _pause(self, seconds: float) -> None:
        if self.clock() + seconds > self.deadline:
            raise OutOfTime
        self.sleep(seconds)

    # ------------------------------------------------------------------ 用到的三个接口
    def ladder(self, region: Region) -> list[str]:
        """大师以上全部玩家的加密编号。只在这次运行的内存里用，不保存。"""
        out = []
        for tier in ("challenger", "grandmaster", "master"):
            data = self.get(region.platform, f"/tft/league/v1/{tier}", {"queue": "RANKED_TFT"}) or {}
            out += [e["puuid"] for e in data.get("entries", ()) if e.get("puuid")]
        return out

    def match_ids(self, region: Region, puuid: str, start: int, end: int, count: int = 50) -> list[str]:
        ids = self.get(region.cluster, f"/tft/match/v1/matches/by-puuid/{puuid}/ids",
                       {"start": 0, "count": count, "startTime": start, "endTime": end})
        return [i for i in ids or () if isinstance(i, str)]

    def match(self, region: Region, match_id: str) -> dict | None:
        return self.get(region.cluster, f"/tft/match/v1/matches/{match_id}")
