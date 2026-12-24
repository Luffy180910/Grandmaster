"""解析 LCU 的选人会话 ``/lol-champ-select/v1/session``。"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class ChampSelectState:
    local_cell_id: int | None
    my_champion_id: int | None
    teammate_champion_ids: tuple[int, ...]  # 不含自己
    bench_champion_ids: tuple[int, ...]
    bench_enabled: bool
    rerolls_remaining: int | None
    phase: str = ""  # timer.phase，例如 BAN_PICK / FINALIZATION

    @property
    def all_team_ids(self) -> tuple[int, ...]:
        mine = (self.my_champion_id,) if self.my_champion_id else ()
        return mine + self.teammate_champion_ids


def _int(v: Any) -> int | None:
    try:
        i = int(v)
    except (TypeError, ValueError):
        return None
    return i if i > 0 else None


def is_custom_room(flow: Any) -> bool:
    """``/lol-gameflow/v1/session`` 说现在是不是自定义房间的选人。读不到、说不清的都当作不是。"""
    game = flow.get("gameData") if isinstance(flow, dict) else None
    if not isinstance(game, dict) or flow.get("phase") != "ChampSelect" or game.get("isCustomGame") is not True:
        return False
    queue = game.get("queue")
    return not isinstance(queue, dict) or queue.get("category") != "PvP"  # 匹配的队列


def parse_session(data: dict | None) -> ChampSelectState | None:
    if not data or not isinstance(data, dict):
        return None
    local = data.get("localPlayerCellId")
    local = int(local) if isinstance(local, (int, float)) else None

    mine: int | None = None
    mates: list[int] = []
    for member in data.get("myTeam") or []:
        cid = _int(member.get("championId")) or _int(member.get("championPickIntent"))
        if member.get("cellId") == local:
            mine = cid
        elif cid:
            mates.append(cid)

    bench: list[int] = []
    for entry in data.get("benchChampions") or []:  # 新格式：[{championId, isPriority}]
        cid = _int(entry.get("championId") if isinstance(entry, dict) else entry)
        if cid:
            bench.append(cid)
    if not bench:
        bench = [c for c in (_int(x) for x in data.get("benchChampionIds") or []) if c]  # 旧格式

    rerolls = data.get("rerollsRemaining")
    timer = data.get("timer") or {}
    return ChampSelectState(
        local_cell_id=local,
        my_champion_id=mine,
        teammate_champion_ids=tuple(mates),
        bench_champion_ids=tuple(bench),
        bench_enabled=bool(data.get("benchEnabled", bool(bench))),
        rerolls_remaining=int(rerolls) if isinstance(rerolls, (int, float)) else None,
        phase=str(timer.get("phase", "")),
    )
