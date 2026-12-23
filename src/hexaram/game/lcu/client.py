"""LCU REST 客户端（只读）。

只用 GET 请求读取游戏阶段、队列和选人会话，不发送任何改变游戏状态的请求
（不自动换人、不自动选海克斯），符合「给建议、由玩家自己决定」的原则。
"""

from __future__ import annotations

import re
from typing import Any

from hexaram.game.lcu.champ_select import ChampSelectState, parse_session
from hexaram.game.lcu.credentials import LcuCredentials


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
