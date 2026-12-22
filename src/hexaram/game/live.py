"""游戏内 Live Client Data API（https://127.0.0.1:2999，只读）。

能拿到：游戏模式（海克斯大乱斗为 ``KIWI``）、时间、自己的英雄、等级、装备、是否阵亡。
拿不到：当前可选的海克斯（所以三选一要靠截屏识别）。
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

LIVE_BASE = "https://127.0.0.1:2999/liveclientdata"

# 海克斯三选一解锁的等级（开局一次，之后 3 / 7 / 11 / 15 级）；解锁后要等阵亡才能选，
# 所以识别节奏按「是否阵亡」而不是等级来定（见 services/scan_policy.py）
AUGMENT_LEVELS = (1, 3, 7, 11, 15)


@dataclass(frozen=True)
class LiveState:
    game_mode: str
    game_time: float
    champion_name: str
    raw_champion_name: str
    level: int
    item_ids: tuple[int, ...]
    is_dead: bool
    enemy_champions: tuple[str, ...] = ()  # 对面五个英雄的名字（游戏内接口给的，可能是称号）


def _same_player(a: dict, b: dict) -> bool:
    for key in ("riotId", "summonerName", "riotIdGameName"):
        va, vb = a.get(key), b.get(key)
        if va and vb and va == vb:
            return True
    return False


def parse_live(data: dict | None) -> LiveState | None:
    if not data or not isinstance(data, dict):
        return None
    game = data.get("gameData") or {}
    active = data.get("activePlayer") or {}
    me: dict[str, Any] = {}
    for p in data.get("allPlayers") or []:
        if _same_player(p, active):
            me = p
            break
    items = tuple(int(i.get("itemID", 0)) for i in me.get("items") or [] if int(i.get("itemID", 0)) > 0)
    my_team = me.get("team")
    enemies = tuple(
        str(p.get("championName", ""))
        for p in data.get("allPlayers") or []
        if my_team and p.get("team") and p.get("team") != my_team and p.get("championName")
    )
    return LiveState(
        game_mode=str(game.get("gameMode", "")),
        game_time=float(game.get("gameTime", 0.0) or 0.0),
        champion_name=str(me.get("championName", "")),
        raw_champion_name=str(me.get("rawChampionName", "")),
        level=int(active.get("level") or me.get("level") or 0),
        item_ids=items,
        is_dead=bool(me.get("isDead", False)),
        enemy_champions=enemies,
    )


class LiveClient:
    def __init__(self, session=None, timeout: float = 1.0, base_url: str = LIVE_BASE) -> None:
        self.base_url = base_url
        self.timeout = timeout
        if session is None:
            import requests
            import urllib3

            session = requests.Session()
            session.verify = False  # 本地自签名证书，只连 127.0.0.1
            urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)
        self.session = session

    def all_game_data(self) -> dict | None:
        try:
            resp = self.session.get(f"{self.base_url}/allgamedata", timeout=self.timeout)
        except Exception:
            return None  # 不在游戏中时端口不存在
        if resp.status_code != 200:
            return None
        try:
            return resp.json()
        except ValueError:
            return None

    def state(self) -> LiveState | None:
        return parse_live(self.all_game_data())
