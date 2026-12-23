"""LCU REST 客户端。除了接受对局，全部只读。

用 GET 请求读取游戏阶段、队列和选人会话，不自动换人、不自动选海克斯，符合「给建议、由玩家自己决定」的原则。
唯一会改变客户端状态的是 :meth:`LcuClient.accept_ready_check`，只有自己打开了「自动接受」才会用到
（见 ``services/auto_accept.py`` 和 AGENTS.md 第 3 节）。
"""

from __future__ import annotations

import re
from typing import Any

from hexaram.game.lcu.champ_select import ChampSelectState, parse_session
from hexaram.game.lcu.credentials import LcuCredentials
from hexaram.game.lcu.ready_check import ReadyCheck, parse_ready_check

READY_CHECK = "/lol-matchmaking/v1/ready-check"


class LcuClient:
    def __init__(self, creds: LcuCredentials, session=None, timeout: float = 2.5, ca_cert: str | None = None) -> None:
        self.creds = creds
        self.timeout = timeout
        if session is None:
            import requests
            import urllib3

            session = requests.Session()
            if ca_cert:
                session.verify = ca_cert  # Riot 公布的 riotgames.pem
            else:
                # LCU 只监听 127.0.0.1，使用 Riot 自签名证书
                session.verify = False
                urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)
            session.auth = creds.auth
            session.headers["Accept"] = "application/json"
        self.session = session

    def get(self, path: str) -> Any | None:
        """GET 一个接口；404/未就绪返回 None，连接失败抛出异常。"""
        resp = self.session.get(self.creds.base_url + path, timeout=self.timeout)
        if resp.status_code in (204, 404):
            return None
        if resp.status_code >= 400:
            return None
        try:
            return resp.json()
        except ValueError:
            return None

    # ------------------------------------------------------------------ 常用接口
    def gameflow_phase(self) -> str | None:
        """None / Lobby / Matchmaking / ReadyCheck / ChampSelect / InProgress / EndOfGame ..."""
        phase = self.get("/lol-gameflow/v1/gameflow-phase")
        return phase if isinstance(phase, str) else None

    def queue_id(self) -> int | None:
        """当前队列编号。在房间里、排队时对局会话可能还没有队列，再看房间信息。"""
        for path, keys in (("/lol-gameflow/v1/session", ("gameData", "queue", "id")),
                           ("/lol-lobby/v2/lobby", ("gameConfig", "queueId"))):
            value = self.get(path)
            try:
                for k in keys:
                    value = value[k]
                if int(value) > 0:
                    return int(value)
            except (TypeError, KeyError, ValueError):
                continue
        return None

    def champ_select(self) -> ChampSelectState | None:
        return parse_session(self.get("/lol-champ-select/v1/session"))

    def ready_check(self) -> ReadyCheck | None:
        return parse_ready_check(self.get(READY_CHECK))

    def accept_ready_check(self) -> bool:
        """接受这次对局。返回 False 是没接受成功，要玩家自己去点。

        发之前再看一眼确认框：自己已经点过接受或拒绝的，以自己点的为准，什么都不发。
        """
        check = self.ready_check()
        if check is None or not check.waiting:
            return check is not None
        resp = self.session.post(f"{self.creds.base_url}{READY_CHECK}/accept", timeout=self.timeout)
        return resp.status_code < 400

    def owned_champion_ids(self) -> set[int] | None:
        data = self.get("/lol-champions/v1/owned-champions-minimal")
        if not isinstance(data, list):
            return None
        out = set()
        for c in data:
            owned = (c.get("ownership") or {}).get("owned", True)
            free = c.get("freeToPlay", False)
            if (owned or free) and int(c.get("id", -1)) > 0:
                out.add(int(c["id"]))
        return out or None

    def current_summoner(self) -> dict | None:
        data = self.get("/lol-summoner/v1/current-summoner")
        return data if isinstance(data, dict) else None

    def my_tft_matches(self) -> tuple[str, dict] | None:
        """自己的云顶战绩：(自己的编号, 原文)。只查登录的这个账号，不查别人。"""
        puuid = (self.current_summoner() or {}).get("puuid")
        if not isinstance(puuid, str) or not re.fullmatch(r"[\w-]{1,128}", puuid, re.ASCII):
            return None
        data = self.get(f"/lol-match-history/v1/products/tft/{puuid}/matches")
        return (puuid, data) if isinstance(data, dict) else None
