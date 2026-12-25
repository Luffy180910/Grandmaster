"""LCU REST 客户端。除了接受对局、在选人时发一句话、在自定义房间里换替补席上的英雄，全部只读。

用 GET 请求读取游戏阶段、队列、选人会话和战绩，不自动换人、不自动选海克斯，符合「给建议、由玩家自己决定」的原则。
会往客户端发东西的只有 :meth:`LcuClient.accept_ready_check` 和 :meth:`LcuClient.say_in_champ_select`，
都要玩家自己打开对应的开关才会用到；还有 :meth:`LcuClient.swap_in_custom_room`，只在自定义房间里、玩家点了才发
（规矩写在 AGENTS.md 第 3 节）。
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any
from urllib.parse import quote

from grandmaster.game.lcu.champ_select import ChampSelectState, is_custom_room, parse_session
from grandmaster.game.lcu.credentials import LcuCredentials
from grandmaster.game.lcu.seats import Seat, both_teams, teammates

READY_CHECK = "/lol-matchmaking/v1/ready-check"
CHAMP_SELECT = "/lol-champ-select/v1/session"
CONVERSATIONS = "/lol-chat/v1/conversations"
GAMEFLOW = "/lol-gameflow/v1/session"


@dataclass(frozen=True)
class SwapReply:
    """发了一次换人以后客户端怎么说。回应成功不等于换到了，要再看选人会话。"""

    sent: bool  # 不是自定义房间时没有发
    status: int = 0
    message: str = ""  # 不让换的时候客户端给的原因


class LcuClient:
    def __init__(self, creds: LcuCredentials, session=None, timeout: float = 2.5, ca_cert: str | None = None) -> None:
        self.creds = creds
        self.timeout = timeout
        self.status = 0  # 上一次 GET 客户端回的状态码，没读到东西时用来说明原因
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
        self.status = resp.status_code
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
        return parse_session(self.get(CHAMP_SELECT))

    def champ_select_and_mates(self) -> tuple[ChampSelectState | None, tuple[Seat, ...]]:
        """选人的情况，和队友都是谁。"""
        session = self.get(CHAMP_SELECT)
        return parse_session(session), teammates(session)

    def accept_ready_check(self) -> None:
        """找到对局后替玩家点接受。

        只在确认框还开着、自己也还没点的时候发：点过接受或拒绝的以自己点的为准，字段对不上时也不发。
        """
        check = self.get(READY_CHECK)
        if isinstance(check, dict) and check.get("state") == "InProgress" and check.get("playerResponse") == "None":
            self.session.post(f"{self.creds.base_url}{READY_CHECK}/accept", timeout=self.timeout)

    def say_in_champ_select(self, text: str) -> bool:
        """选人时在队伍聊天里说一句，和自己打字发出去一样。返回有没有发出去。

        会话列表里还有和好友的私聊，只找选人的这一个，别的不看。
        """
        rooms = self.get(CONVERSATIONS)
        room = next((r["id"] for r in rooms if isinstance(r, dict) and r.get("type") == "championSelect" and r.get("id")),
                    None) if isinstance(rooms, list) else None
        if room is None:
            return False
        resp = self.session.post(f"{self.creds.base_url}{CONVERSATIONS}/{quote(str(room), safe='@')}/messages",
                                 json={"type": "chat", "body": text}, timeout=self.timeout)
        return resp.status_code < 300

    # ------------------------------------------------------------------ 换替补席上的英雄：只在自定义房间里能用
    def in_custom_room(self) -> bool:
        return is_custom_room(self.get(GAMEFLOW))

    def swap_in_custom_room(self, champion_id: int) -> SwapReply:
        """换成替补席上的一个英雄，不等客户端界面上的三秒。

        每次发之前都重新问一遍客户端是不是自定义房间，说是才发。匹配到的对局里，那三秒是留给队友的，不能这样抢，
        所以这一步写在这里，不做成开关，也不给参数。
        """
        if not self.in_custom_room():
            return SwapReply(False)
        resp = self.session.post(f"{self.creds.base_url}{CHAMP_SELECT}/bench/swap/{int(champion_id)}", timeout=self.timeout)
        if resp.status_code < 300:
            return SwapReply(True, resp.status_code)
        try:
            message = str(resp.json().get("message") or "")
        except (ValueError, AttributeError):
            message = ""
        return SwapReply(True, resp.status_code, message[:80])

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

    # ------------------------------------------------------------------ 自己的战绩
    def my_puuid(self) -> str | None:
        """登录的账号的编号；还没登录时为空。"""
        puuid = (self.current_summoner() or {}).get("puuid")
        return puuid if isinstance(puuid, str) and re.fullmatch(r"[\w-]{1,128}", puuid, re.ASCII) else None

    def my_tft_matches(self) -> tuple[str, dict] | None:
        """自己的云顶战绩：(自己的编号, 原文)。"""
        puuid = self.my_puuid()
        data = self.get(f"/lol-match-history/v1/products/tft/{puuid}/matches") if puuid else None
        return (puuid, data) if isinstance(data, dict) else None

    def my_matches(self, puuid: str, first: int, last: int) -> dict | None:
        """自己的英雄联盟战绩里第 first 到 last 局（从 0 数，新的在前），各种模式都有。"""
        data = self.get(f"/lol-match-history/v1/products/lol/{puuid}/matches?begIndex={first}&endIndex={last}")
        return data if isinstance(data, dict) else None

    def my_match(self, game_id: int) -> dict | None:
        """自己打过的一局的详情，十个人的都在里面。记自己的战绩时只取自己的；赛后小结只取数字，名字不要留。"""
        data = self.get(f"/lol-match-history/v1/games/{int(game_id)}")
        return data if isinstance(data, dict) else None

    # ------------------------------------------------------------------ 刚打完的一局：赛后小结用
    def game_id(self) -> int:
        """正在打的这一局的编号；还不知道时是 0。"""
        session = self.get("/lol-gameflow/v1/session")
        data = session.get("gameData") if isinstance(session, dict) else None
        number = data.get("gameId") if isinstance(data, dict) else None
        return number if isinstance(number, int) and number > 0 else 0

    def end_of_game(self) -> dict | None:
        """结算画面上的数据，十个人都有。还没准备好、已经离开结算画面时为空。"""
        data = self.get("/lol-end-of-game/v1/eog-stats-block")
        return data if isinstance(data, dict) else None

    # ------------------------------------------------------------------ 队友和对手：打开了「查战绩」才用，只查正在打的这一局里的人
    def both_teams(self) -> tuple[Seat, ...]:
        """进了游戏以后两边都是谁，不含自己；还不知道时为空。"""
        return both_teams(self.get("/lol-gameflow/v1/session"), self.my_puuid())

    def summoner(self, puuid: str) -> dict | None:
        """一个人的名字，和他愿不愿意公开战绩。"""
        data = self.get(f"/lol-summoner/v2/summoners/puuid/{puuid}")
        return data if isinstance(data, dict) else None

    def recent_matches(self, puuid: str) -> dict | None:
        """他最近的一二十局。国服不管要第几页给的都是这些，所以只要一页。"""
        data = self.get(f"/lol-match-history/v1/products/lol/{puuid}/matches?begIndex=0&endIndex=19")
        return data if isinstance(data, dict) else None
