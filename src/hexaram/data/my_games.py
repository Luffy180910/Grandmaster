"""自己的海斗对局：来自英雄联盟客户端的战绩，每局只留英雄、打完时拿着的海克斯和输赢。

客户端一次只给最近一二十局，所以读到的都攒在本机的一个文件里，不上传。同一局里别人的名字、编号和英雄读到就丢掉。
"""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any, Collection, Iterable

from hexaram import MAYHEM_GAME_MODE, MAYHEM_QUEUE_IDS

SCHEMA = 1
MAX_GAMES = 2000
SLOTS = 6  # 战绩里放海克斯的格子：playerAugment1 到 6
PAGE = 20
MAX_PAGES = 5  # 一次最多往前翻这么多页


@dataclass(frozen=True)
class MyGame:
    id: str
    at: float  # 开始的时间，秒
    champion: int
    augments: tuple[int, ...]  # 打完时拿着的，去掉了重复的
    win: bool


# ---------------------------------------------------------------------- 客户端给的原文
def _int(value: Any) -> int:
    try:
        return int(value)
    except (TypeError, ValueError, OverflowError):
        return 0


def _dicts(value: Any) -> list[dict]:
    return [v for v in value if isinstance(v, dict)] if isinstance(value, list) else []


def history_rows(payload: Any) -> list[dict]:
    """战绩接口的原文 → 一局一条，什么模式都有。"""
    games = payload.get("games") if isinstance(payload, dict) else None
    return [g for g in _dicts(games.get("games") if isinstance(games, dict) else games) if _int(g.get("gameId")) > 0]


def started(row: dict) -> float:
    """什么时候开始的，秒。"""
    return _int(row.get("gameCreation")) / 1000


def is_mayhem(row: dict, queues: Iterable[int] = MAYHEM_QUEUE_IDS) -> bool:
    return row.get("gameMode") == MAYHEM_GAME_MODE or row.get("queueId") in set(queues)


def _me(row: dict, puuid: str) -> dict | None:
    """这一局里的自己。战绩列表里通常只有自己一个人，单独查一局时十个人都在。"""
    people = _dicts(row.get("participants"))
    if len(people) == 1:
        return people[0]
    number = next((i.get("participantId") for i in _dicts(row.get("participantIdentities"))
                   if isinstance(i.get("player"), dict) and i["player"].get("puuid") == puuid), None)
    return next((p for p in people if number is not None and p.get("participantId") == number), None)


def parse_game(row: dict, puuid: str) -> MyGame | None:
    """一局的原文 → 自己的那一份。重开的、中断的、看不懂的返回 None。"""
    me = _me(row, puuid)
    stats = me.get("stats") if me else None
    if not isinstance(stats, dict) or not isinstance(stats.get("win"), bool) or _int(me.get("championId")) <= 0:
        return None
    if stats.get("gameEndedInEarlySurrender") or str(row.get("endOfGameResult") or "").startswith("Abort"):
        return None
    held = (_int(stats.get(f"playerAugment{i}")) for i in range(1, SLOTS + 1))
    return MyGame(str(_int(row.get("gameId"))), started(row), _int(me["championId"]),
                  tuple(dict.fromkeys(a for a in held if a > 0)), stats["win"])


def read_history(lcu, queues: Iterable[int] = MAYHEM_QUEUE_IDS, since: float = 0.0,
                 known: Collection[str] = ()) -> tuple[list[MyGame], float] | None:
    """从最新的往前翻，返回 (没记过的海斗对局, 最新一局的时间)；没登录、客户端没给时返回 None。

    lcu 是连着客户端的 :class:`~hexaram.game.lcu.LcuClient`。翻到 since 以前的、没有更多的、或者翻满几页就停。
    国服客户端不管要第几页，给的都是同样的一二十局：第二页全是见过的，也算没有更多。
    """
    puuid = lcu.my_puuid()
    if puuid is None:
        return None
    games: list[MyGame] = []
    newest, met = since, set()
    for page in range(MAX_PAGES):
        payload = lcu.my_matches(puuid, page * PAGE, (page + 1) * PAGE - 1)
        if payload is None and page == 0:
            return None
        rows = [r for r in history_rows(payload) if _int(r["gameId"]) not in met]
        fresh = [r for r in rows if started(r) > since]
        for row in fresh:
            number = _int(row["gameId"])
            if is_mayhem(row, queues) and str(number) not in known:
                game = parse_game(row, puuid)
                if game is not None and not game.augments:  # 每局都有海克斯，没有就是列表里没带，单独查这一局
                    game = parse_game(lcu.my_match(number) or {}, puuid) or game
                if game is not None:
                    games.append(game)
        newest = max([newest, *map(started, fresh)])
        met |= {_int(r["gameId"]) for r in rows}
        if not rows or len(fresh) < len(rows):
            break
    return games, newest


# ---------------------------------------------------------------------- 本机的记录
class MyGames:
    """攒对局的文件。只在主线程里用。"""

    def __init__(self, path: Path) -> None:
        self.path = path
        self.games: list[MyGame] = []  # 新的在前
        self.seen = 0.0  # 这个时间以前开始的都看过了，平时只读之后的
        self.unsaved = ""  # 没写进文件的原因，正常时为空；记录还在内存里，下次有新对局时再一起写
        self._load()

    def _load(self) -> None:
        try:
            raw = json.loads(self.path.read_text(encoding="utf-8"))
            if raw["schema"] != SCHEMA:
                raise ValueError(raw["schema"])
            self.games = [MyGame(**{**g, "augments": tuple(g["augments"])}) for g in raw["games"]]
            self.seen = float(raw["seen"])
        except FileNotFoundError:
            pass
        except (OSError, ValueError, KeyError, TypeError):
            self.games = []
            try:  # 文件坏了，或者是别的版本写的：留一份，别让下一次保存盖掉
                self.path.replace(self.path.with_suffix(".bad"))
            except OSError:
                pass

    def _save(self) -> None:
        data = {"schema": SCHEMA, "seen": self.seen, "games": [asdict(g) for g in self.games]}
        tmp = self.path.with_suffix(".tmp")
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            tmp.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
            tmp.replace(self.path)
            self.unsaved = ""
        except OSError as exc:  # 磁盘满了、文件正被杀毒软件占着
            self.unsaved = exc.strerror or exc.__class__.__name__

    def add(self, games: Iterable[MyGame], seen: float) -> bool:
        """记下新的对局。返回有没有多出来的。"""
        known = {g.id for g in self.games}
        new = [g for g in games if g.id not in known]
        if new or seen > self.seen:
            self.games = sorted([*self.games, *new], key=lambda g: -g.at)[:MAX_GAMES]
            self.seen = max(self.seen, seen)
            self._save()
        return bool(new)

    def clear(self, now: float) -> None:
        """清空，并且记住清空的时间：以前的对局不会又自己冒出来，除非玩家点了重新读。"""
        self.games, self.seen = [], now
        self._save()
