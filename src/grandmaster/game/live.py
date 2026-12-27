"""游戏内 Live Client Data API（https://127.0.0.1:2999，只读）。

能拿到：游戏模式（海克斯大乱斗为 ``KIWI``）、时间、自己的英雄、等级、装备、钱、是否阵亡。
拿不到：当前可选的海克斯（所以三选一要靠截屏识别）。
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

LIVE_BASE = "https://127.0.0.1:2999/liveclientdata"
OPENING_S = 90  # 开局这么久以后，人都离开泉水了
SPARE_GOLD = 300  # 剩的钱不到这么多（一双鞋），就算买完了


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
    gold: float | None = None  # 身上的钱，没读到时为空

    @property
    def opening(self) -> bool:
        """刚开局，还在泉水里买第一批装备。"""
        return self.game_time < OPENING_S and (self.gold is None or self.gold >= SPARE_GOLD)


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
    gold = active.get("currentGold")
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
        gold=float(gold) if isinstance(gold, (int, float)) else None,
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
