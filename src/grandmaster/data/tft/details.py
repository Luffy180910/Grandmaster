"""战绩里自己的其他数据：激活的羁绊、对玩家的伤害、淘汰人数、剩余金币、打到第几回合、活了多久、游戏版本。

和 ``journal.py`` 分开存一个文件，有两个原因：

- 加进 ``Game`` 的话，装回旧版本时，旧版本读到不认识的项会把整个记录当成坏文件；
- ``tft-journal.json`` 局中每过一个回合就要重写一次，这些打完才有，不用跟着写。

只存自己的。战绩里没写的是 None，不当成 0：没有数据和一点伤害都没打出来不是一回事。
"""

from __future__ import annotations

import json
import math
import re
from dataclasses import dataclass, fields, replace
from pathlib import Path
from typing import Any, Collection, Mapping

from grandmaster.data.tft.journal import own_rows


@dataclass(frozen=True)
class TraitUse:
    """激活了的一个羁绊。"""

    trait: str
    units: int  # 场上有几个，算上纹章
    tier: int  # 到了第几档，从 1 数


@dataclass(frozen=True)
class Details:
    damage: int | None = None  # 对别的玩家一共造成多少伤害
    eliminated: int | None = None  # 亲手淘汰了几个人
    gold: int | None = None  # 出局或者赢下来时还剩多少金币
    last_round: int | None = None  # 打到第几个回合，从 1-1 数起，见 round_name
    alive: int | None = None  # 活了多少秒
    version: str | None = None  # 「16.24」
    traits: tuple[TraitUse, ...] | None = None  # 只有激活了的


NOTHING = Details()


def round_name(last_round: int) -> str:
    """第几个回合 → 「3-2」。第一阶段四个回合，以后每个阶段七个：Riot 的说明里 2-1 是第 5 个。"""
    if last_round <= 4:
        return f"1-{last_round}"
    a, b = divmod(last_round - 5, 7)
    return f"{a + 2}-{b + 1}"


# ---------------------------------------------------------------------- 解析
def _find(row: dict, name: str) -> Any:
    """国服客户端的写法还没在真机上核对过，``gold_left`` 和 ``goldLeft`` 都认。"""
    head, *rest = name.split("_")
    return row.get(name, row.get(head + "".join(word.capitalize() for word in rest)))


def _number(row: dict, name: str) -> int | None:
    value = _find(row, name)
    good = isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value) and value >= 0
    return int(value) if good else None


def _traits(me: dict) -> tuple[TraitUse, ...] | None:
    rows = me.get("traits")
    if not isinstance(rows, list):
        return None
    known = [(t["name"], _number(t, "num_units") or 0, tier) for t in rows if isinstance(t, dict)
             and isinstance(t.get("name"), str) and (tier := _number(t, "tier_current")) is not None]
    if rows and not known:  # 有内容但一个都看不懂，不能说成「没有激活羁绊」
        return None
    return tuple(TraitUse(*t) for t in known if t[2] > 0)


def parse_details(payload: dict, puuid: str) -> dict[str, Details]:
    """客户端战绩接口的原文 → 对局编号对应的详情。"""
    out = {}
    for gid, info, me in own_rows(payload, puuid):
        version = re.search(r"\d+\.\d+", str(_find(info, "game_version") or ""))
        out.setdefault(gid, Details(
            _number(me, "total_damage_to_players"), _number(me, "players_eliminated"), _number(me, "gold_left"),
            _number(me, "last_round") or None, _number(me, "time_eliminated"), version[0] if version else None, _traits(me)))
    return out


# ---------------------------------------------------------------------- 存取
class DetailStore:
    """存详情的文件，按对局编号找。只在主线程里用。"""

    def __init__(self, path: Path) -> None:
        self.path = path
        self.games: dict[str, Details] = {}
        self._load()

    def _load(self) -> None:
        try:
            raw = json.loads(self.path.read_text(encoding="utf-8"))
            self.games = {gid: _from_json(row) for gid, row in raw["games"].items()}
        except FileNotFoundError:
            return
        except (OSError, ValueError, KeyError, TypeError, AttributeError):
            self.games = {}
            try:  # 文件坏了：留一份，别让下一次保存盖掉
                self.path.replace(self.path.with_suffix(".bad"))
            except OSError:
                pass

    def _save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps({"games": {gid: _to_json(d) for gid, d in self.games.items()}}, ensure_ascii=False), encoding="utf-8")
        tmp.replace(self.path)

    def put(self, found: Mapping[str, Details], keep: Collection[str]) -> bool:
        """记下读到的；以前有几项没读到的，这次有了就补上。``keep`` 是记着的那些对局，别的不留。"""
        games = {gid: d for gid, d in self.games.items() if gid in keep}
        for gid, new in found.items():
            if gid in keep:
                games[gid] = _fill(new, games.get(gid, NOTHING))
        if games == self.games:
            return False
        self.games = games
        self._save()
        return True

    def clear(self) -> None:
        self.games = {}
        self.path.unlink(missing_ok=True)


def _fill(new: Details, old: Details) -> Details:
    """新的里没有的项，用旧的。"""
    return replace(new, **{f.name: getattr(old, f.name) for f in fields(Details) if getattr(new, f.name) is None})


def _to_json(d: Details) -> dict[str, Any]:
    out = {f.name: v for f in fields(Details) if f.name != "traits" and (v := getattr(d, f.name)) is not None}
    return out if d.traits is None else {**out, "traits": [[t.trait, t.units, t.tier] for t in d.traits]}


def _from_json(row: dict[str, Any]) -> Details:
    """不认识的项跳过：以后的版本可能会多记几样，装回这个版本时要能照常读。"""
    known = {f.name: row[f.name] for f in fields(Details) if f.name in row}
    if known.get("traits") is not None:
        known["traits"] = tuple(TraitUse(*t) for t in known["traits"])
    return Details(**known)
