"""把一局局对局汇总成计数。只留计数和对局编号，不留任何玩家的名字或编号。

每一组都记 ``[局数, 名次之和, 前四次数, 第一次数]``，可以直接相加，所以能分很多次慢慢攒。

阵容怎么分：先给每个盘面找主 C（装备最多的非坦克），用「主 C + 它的主要羁绊」当临时分组；发布时再把
弈子构成很像的分组合并（例如双 C 阵容会因为谁多一件装备被分成两组）。不看星级、等级和名次，
否则「凑成了的阵容」会自成一组，名次好看却没有参考价值。
"""

from __future__ import annotations

import math
from collections import Counter
from typing import Iterable

from hexaram.data.tft.model import Catalog
from hexaram.data.tft.stats import CORE_SHARE, FLEX_SHARE, SCHEMA

RANKED_QUEUE = 1100
COMPONENT = 1
THIEFS_GLOVES = "DA_ThiefsGloves"
MERGE_SIMILARITY = 0.85
MIN_COMP_BOARDS = 50
MIN_BUILD_BOARDS = 10
REROLL_STAR = 2.5  # 低费主 C 平均星级到这个数，就是赌三星的阵容


def _add(counts: list, place: int) -> None:
    counts[0] += 1
    counts[1] += place
    counts[2] += place <= 4
    counts[3] += place == 1


def _new() -> list:
    return [0, 0, 0, 0]


def empty_state(set_no: int, patch: str) -> dict:
    return {"schema": SCHEMA, "set": set_no, "patch": patch, "games": 0, "boards": 0, "regions": {},
            "units": {}, "traits": {}, "groups": {}, "seen": {}}


class Tally:
    def __init__(self, catalog: Catalog, patch: str, state: dict | None = None) -> None:
        self.catalog = catalog
        fresh = empty_state(catalog.set_no or 0, patch)
        usable = state is not None and all(state.get(k) == fresh[k] for k in ("schema", "set", "patch"))
        self.state: dict = state if usable else fresh  # type: ignore[assignment]
        self._seen = {(region, n) for region, ids in self.state["seen"].items() for n in ids}

    # ------------------------------------------------------------------ 收对局
    @staticmethod
    def _split(match_id: str) -> tuple[str, int]:
        region, _, number = match_id.partition("_")
        return region, int(number)

    def seen(self, match_id: str) -> bool:
        return self._split(match_id) in self._seen

    def add(self, match_id: str, match: dict, start_ms: int, end_ms: int) -> bool:
        """收进一局。不是这个版本的八人排位就不算，但会记住编号，下次不再下载。"""
        key = self._split(match_id)
        if key in self._seen:
            return False
        self._seen.add(key)
        self.state["seen"].setdefault(key[0], []).append(key[1])
        info = match.get("info") or {}
        players = info.get("participants") or []
        queue = info.get("queue_id", info.get("queueId"))
        if (queue != RANKED_QUEUE or info.get("tft_set_number") != self.catalog.set_no or len(players) != 8
                or not start_ms <= int(info.get("game_datetime") or 0) < end_ms):
            return False
        for p in players:
            self._board(p)
        self.state["games"] += 1
        self.state["regions"][key[0]] = self.state["regions"].get(key[0], 0) + 1
        return True

    def _board(self, player: dict) -> None:
        place = int(player["placement"])
        self.state["boards"] += 1
        board = self._units(player.get("units") or ())
        for uid, (star, items) in board.items():
            u = self.state["units"].setdefault(uid, {"r": _new(), "stars": {}, "items": {}, "builds": {}})
            _add(u["r"], place)
            _add(u["stars"].setdefault(str(star), _new()), place)
            for i in set(items):
                _add(u["items"].setdefault(i, _new()), place)
            if len(items) == 3:
                _add(u["builds"].setdefault("+".join(sorted(items)), _new()), place)
        active: dict[str, int] = {}
        for t in player.get("traits") or ():
            trait, tier = self.catalog.trait(str(t.get("name") or "")), int(t.get("tier_current") or 0)
            if trait is None or not 0 < tier <= len(trait.levels):
                continue
            active[trait.id] = int(t.get("num_units") or 0)
            _add(self.state["traits"].setdefault(f"{trait.id}:{trait.levels[tier - 1].count}", _new()), place)
        carry = self._carry(board)
        if carry is None:
            return
        own = [t for t in self.catalog.units[carry].traits if t in active and not self.catalog.traits[t].unique]
        main = max(own, key=lambda t: (active[t], t), default="")
        g = self.state["groups"].setdefault(f"{carry}|{main}", {"r": _new(), "level": 0, "units": {}, "items": {}})
        _add(g["r"], place)
        g["level"] += int(player.get("level") or 0)
        for uid, (star, items) in board.items():
            c = g["units"].setdefault(uid, [0, 0, 0])
            c[0] += 1
            c[1] += place
            c[2] += star
            for i in items:
                held = g["items"].setdefault(uid, {})
                held[i] = held.get(i, 0) + 1

    def _units(self, raw: Iterable[dict]) -> dict[str, tuple[int, list[str]]]:
        """盘面 → {弈子: (星级, 成装)}。同一个弈子上了两个时，取装备多、星级高的那个。"""
        out: dict[str, tuple[int, list[str]]] = {}
        for r in raw:
            unit = self.catalog.unit(str(r.get("character_id") or ""))
            if unit is None:
                continue  # 召唤物
            items = []
            for name in r.get("itemNames") or ():
                item = self.catalog.item(str(name))
                if item is not None and item.kind != COMPONENT:
                    items.append(item.id)
            if THIEFS_GLOVES in items:
                items = [THIEFS_GLOVES]  # 另外两件是每回合随机给的
            new = (int(r.get("tier") or 1), items)
            old = out.get(unit.id)
            if old is None or (len(new[1]), new[0]) > (len(old[1]), old[0]):
                out[unit.id] = new
        return out

    def _carry(self, board: dict[str, tuple[int, list[str]]]) -> str | None:
        """主 C：至少两件成装的非坦克里装备最多的，一样多时取费用高的。"""
        holders = [u for u, (_, items) in board.items()
                   if len(items) >= 2 and "坦克" not in self.catalog.units[u].role]
        return max(holders, key=lambda u: (len(board[u][1]), self.catalog.units[u].cost, u), default=None)

    # ------------------------------------------------------------------ 发布
    def publish(self, updated: str) -> dict:
        """给程序下载的那份：合并阵容、去掉零碎。格式由 :func:`hexaram.data.tft.stats.parse_riot` 读取。"""
        s = self.state
        units = {uid: {**u, "builds": {b: c for b, c in u["builds"].items() if c[0] >= MIN_BUILD_BOARDS}}
                 for uid, u in s["units"].items()}
        return {"schema": SCHEMA, "source": "riot", "set": s["set"], "patch": s["patch"], "updated": updated,
                "games": s["games"], "boards": s["boards"], "regions": s["regions"], "units": units,
                "traits": s["traits"], "comps": self._comps()}

    def _comps(self) -> list[dict]:
        boards = max(1, self.state["boards"])
        weight = {uid: math.log(1 / min(0.9, u["r"][0] / boards)) for uid, u in self.state["units"].items()}

        def vector(group: dict) -> dict[str, float]:
            return {u: c[0] / group["r"][0] * weight[u] for u, c in group["units"].items()}

        clusters: list[dict] = []
        for key, g in sorted(self.state["groups"].items(), key=lambda kv: (-kv[1]["r"][0], kv[0])):
            v = vector(g)
            best = max(clusters, key=lambda c: _cosine(v, c["vector"]), default=None)
            if best is None or _cosine(v, best["vector"]) < MERGE_SIMILARITY:
                best = {"key": key, "r": _new(), "level": 0, "units": {}, "items": {}, "carry": Counter(), "trait": Counter()}
                clusters.append(best)
            carry, _, trait = key.partition("|")
            _merge(best, g)
            best["carry"][carry] += g["r"][0]
            best["trait"][trait] += g["r"][0]
            best["vector"] = vector(best)
        return [self._comp(c) for c in clusters if c["r"][0] >= MIN_COMP_BOARDS]

    def _comp(self, c: dict) -> dict:
        n = c["r"][0]
        carries = [u for u, k in c["carry"].most_common(2) if k >= 0.25 * n]
        lead = carries[0]
        stars = c["units"][lead][2] / c["units"][lead][0]
        items = {}
        for uid, held in c["items"].items():
            on_board = c["units"][uid][0]
            if on_board >= CORE_SHARE * n and sum(held.values()) >= on_board:  # 平均至少带一件的固定成员
                items[uid] = [i for i, _ in Counter(held).most_common(3)]
        return {
            "key": c["key"], "carries": carries, "trait": c["trait"].most_common(1)[0][0], "r": c["r"],
            "level": round(c["level"] / n, 2),
            "reroll": self.catalog.units[lead].cost <= 3 and stars >= REROLL_STAR,
            "units": {u: k for u, k in sorted(c["units"].items(), key=lambda kv: -kv[1][0]) if k[0] >= FLEX_SHARE * n},
            "items": items,
        }


def _cosine(a: dict[str, float], b: dict[str, float]) -> float:
    dot = sum(v * b[k] for k, v in a.items() if k in b)
    norm = math.sqrt(sum(v * v for v in a.values()) * sum(v * v for v in b.values()))
    return dot / norm if norm else 0.0


def _merge(into: dict, g: dict) -> None:
    into["r"] = [x + y for x, y in zip(into["r"], g["r"])]
    into["level"] += g["level"]
    for uid, c in g["units"].items():
        into["units"][uid] = [x + y for x, y in zip(into["units"].get(uid, [0, 0, 0]), c)]
    for uid, held in g["items"].items():
        target = into["items"].setdefault(uid, {})
        for i, k in held.items():
            target[i] = target.get(i, 0) + k
