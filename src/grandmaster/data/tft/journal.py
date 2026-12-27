"""自己的云顶对局：名次和阵容来自客户端的战绩，选过的海克斯、每回合的金币等级血量来自读屏（战绩里没有）。

只存自己的，同一局里别人的名字、编号和阵容读到就丢掉。存在本机的一个文件里，不上传。
战绩里自己的其他数据（伤害、羁绊这些）在 ``details.py``，另存一个文件。
"""

from __future__ import annotations

import json
from dataclasses import asdict, astuple, dataclass, replace
from pathlib import Path
from typing import Any, Iterable, Iterator

SCHEMA = 1
MAX_GAMES = 500
QUEUES = {1090: "匹配", 1100: "排位", 1130: "狂暴模式", 1160: "双人作战"}
SOLO = (0, 1090, 1100)  # 匹配和排位才算平均名次；双人、狂暴模式的名次不是一回事


@dataclass(frozen=True)
class Piece:
    unit: str
    star: int
    items: tuple[str, ...] = ()


@dataclass(frozen=True)
class Game:
    id: str
    start: float  # 秒
    end: float
    queue: int
    set_no: int
    place: int
    level: int
    pieces: tuple[Piece, ...]


@dataclass(frozen=True)
class Offer:
    """一次选海克斯。"""

    at: float  # 第一次看到的时间，也当编号用
    end: float
    set_no: int
    stage: str  # 「3-2」，没读出来时为空
    choices: tuple[str, ...]  # 最后摆着的几张，从左到右；没认出来的是空字符串
    rerolled: tuple[str, ...] = ()  # 刷新掉的
    picked: str = ""  # 选了哪张，不知道时为空
    confirmed: bool = False  # 玩家自己点过；否则是按鼠标位置猜的


@dataclass(frozen=True)
class Round:
    """一个回合里自己的金币、等级、血量。没读出来的是 None。"""

    stage: str  # 「3-2」
    gold: int | None = None  # 回合结束时剩多少，利息按它算
    peak: int | None = None  # 这个回合里最多有过多少，减去 gold 大致就是花掉的
    level: int | None = None  # 回合结束时
    hp: int | None = None  # 这个回合打完以后


@dataclass(frozen=True)
class Track:
    """一局里各个回合。中途重开过本程序的话，一局会有好几段。"""

    at: float  # 第一次看到的时间，也当编号用
    end: float
    rounds: tuple[Round, ...]


def stage_order(stage: str) -> tuple[int, int]:
    """「3-2」→ (3, 2)，排先后用。"""
    a, _, b = stage.partition("-")
    return _int(a), _int(b)


def _int(value: Any) -> int:
    try:
        return int(value)
    except (TypeError, ValueError, OverflowError):
        return 0


def history_rows(payload: dict) -> list:
    """战绩接口给了几局，看不懂的也在里面。只用来数这一页有多少，里面有别人的，内容一律用 own_rows 取。"""
    rows = payload.get("games")
    if isinstance(rows, dict):
        rows = rows.get("games")
    return rows if isinstance(rows, list) else []


def own_rows(payload: dict, puuid: str) -> Iterator[tuple[str, dict, dict]]:
    """战绩接口的原文 → 每一局的 (编号, 这一局的信息, 自己的那一份)。看不懂的、没有自己的跳过。

    别人的那几份在这里就去掉，后面用的地方拿不到。
    """
    for row in history_rows(payload):
        info = row.get("json", row) if isinstance(row, dict) else None
        if isinstance(info, str):
            try:
                info = json.loads(info)
            except ValueError:
                continue
        if not isinstance(info, dict):
            continue
        players, meta = info.get("participants"), row.get("metadata")
        me = next((p for p in (players if isinstance(players, list) else ()) if isinstance(p, dict) and p.get("puuid") == puuid), None)
        gid = (meta.get("match_id") if isinstance(meta, dict) else None) or info.get("gameId") or info.get("game_id")
        if me is not None and gid:
            yield str(gid), {k: v for k, v in info.items() if k != "participants"}, me


def parse_history(payload: dict, puuid: str) -> list[Game]:
    """客户端战绩接口的原文 → 自己的对局，新的在前。看不懂的跳过。"""
    out: dict[str, Game] = {}
    for gid, info, me in own_rows(payload, puuid):
        game = _parse_game(gid, info, me)
        if game is not None:
            out.setdefault(game.id, game)
    return sorted(out.values(), key=lambda g: -g.end)


def _parse_game(gid: str, info: dict, me: dict) -> Game | None:
    place = _int(me.get("placement"))
    if not 1 <= place <= 8:
        return None
    try:
        length = float(info.get("game_length") or info.get("gameDuration") or 0)
    except (TypeError, ValueError):
        length = 0.0
    created, ended = _int(info.get("gameCreation")) / 1000, _int(info.get("game_datetime")) / 1000
    start = created or ended - length
    if start <= 0:
        return None
    pieces = tuple(
        Piece(uid, _int(u.get("tier")), tuple(i for i in u.get("itemNames") or () if isinstance(i, str) and i))
        for u in me.get("units") or () if isinstance(u, dict)
        and isinstance(uid := u.get("character_id") or u.get("characterId"), str) and uid)
    return Game(gid, start, max(ended, start + length), _int(info.get("queue_id") or info.get("queueId")),
                _int(info.get("tft_set_number")), place, _int(me.get("level")), pieces)


class Journal:
    """存对局和选过的海克斯的文件。只在主线程里用。"""

    def __init__(self, path: Path) -> None:
        self.path = path
        self.games: list[Game] = []  # 新的在前
        self.offers: list[Offer] = []  # 旧的在前
        self.tracks: list[Track] = []  # 旧的在前
        self.cleared = 0.0  # 上次清空是什么时候，这以前的对局不会又自己冒出来
        self._load()

    def _load(self) -> None:
        try:
            raw = json.loads(self.path.read_text(encoding="utf-8"))
            if raw["schema"] != SCHEMA:
                return
            self.games = [Game(**{**g, "pieces": tuple(Piece(p["unit"], p["star"], tuple(p["items"])) for p in g["pieces"])})
                          for g in raw["games"]]
            self.offers = [Offer(**{**o, "choices": tuple(o["choices"]), "rerolled": tuple(o["rerolled"])}) for o in raw["offers"]]
            # 以前的文件里没有这一项。不要为它改 SCHEMA：装回旧版本时，旧版本会把编号不认识的文件当成空的
            self.tracks = [Track(t["at"], t["end"], tuple(Round(*r) for r in t["rounds"])) for t in raw.get("tracks", ())]
            self.cleared = float(raw.get("cleared", 0.0))
        except FileNotFoundError:
            return
        except (OSError, ValueError, KeyError, TypeError):
            self.games, self.offers, self.tracks = [], [], []
            try:  # 文件坏了：留一份，别让下一次保存盖掉
                self.path.replace(self.path.with_suffix(".bad"))
            except OSError:
                pass

    def _save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".tmp")
        data = {"schema": SCHEMA, "games": [asdict(g) for g in self.games], "offers": [asdict(o) for o in self.offers],
                "tracks": [{"at": t.at, "end": t.end, "rounds": [astuple(r) for r in t.rounds]} for t in self.tracks],
                "cleared": self.cleared}
        tmp.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
        tmp.replace(self.path)

    def add_games(self, games: Iterable[Game]) -> bool:
        known = {g.id for g in self.games}
        new = [g for g in games if g.id not in known]
        if not new:
            return False
        self.games = sorted([*self.games, *new], key=lambda g: -g.end)[:MAX_GAMES]
        if len(self.games) == MAX_GAMES:
            self.offers = [o for o in self.offers if o.at >= self.games[-1].start]
            self.tracks = [t for t in self.tracks if t.end >= self.games[-1].start]
        self._save()
        return True

    def put_offer(self, offer: Offer) -> None:
        """同一次选择收起来又打开时，换掉原来那条。"""
        self.offers = sorted([*(o for o in self.offers if o.at != offer.at), offer], key=lambda o: o.at)
        self._save()

    def put_track(self, track: Track) -> None:
        """一局里每过一个回合存一次，换掉原来那条。"""
        self.tracks = sorted([*(t for t in self.tracks if t.at != track.at), track], key=lambda t: t.at)
        self._save()

    def pick(self, at: float, augment: str) -> None:
        """玩家自己标记选了哪张；再点一次已经确认的就取消。"""
        for o in self.offers:
            if o.at == at and augment in o.choices:
                again = o.confirmed and o.picked == augment
                self.put_offer(replace(o, picked="" if again else augment, confirmed=not again))
                return

    def clear(self, now: float) -> None:
        self.games, self.offers, self.tracks, self.cleared = [], [], [], now
        self._save()
