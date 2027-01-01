"""对手双两星（追三预警）跟踪器：纯内存聚类对手小小英雄，汇总右侧合成播报与棋盘扫描结果。

不写盘、不存其他玩家标识；每局开局自动重置，发现任意对手持有 ≥ 2 个两星同名弈子即触发强提醒。
"""

from __future__ import annotations

import math
from collections import Counter
from dataclasses import dataclass
from typing import Protocol, Sequence

from grandmaster.data.tft.model import Catalog
from grandmaster.engine.tft.battle_sim import SimBoard

AVATAR_MATCH_MIN = 0.78  # 同名小小英雄头像跨排位余弦相似度阈值
DEDUP_WINDOW_S = 12.0  # 单条合成播报停留约 4~5 秒，12 秒内同人同弈子只计 1 次
MAX_PLAYERS = 12  # 单局最多 7 名对手，预留少量容错避免阴影波动建过多簇


class ToastLike(Protocol):
    row_idx: int
    unit_id: str
    star: int
    player_vec: tuple[float, ...]


@dataclass(frozen=True)
class DoubleTwoStarAlert:
    """发现对手持有至少 2 个两星同名弈子时发出的强提醒。"""

    unit_id: str
    unit_name: str
    cost: int
    icon: str
    count: int  # 持有的两星个数（通常为 2）
    source: str  # "toast" 右侧播报 | "board" 棋盘/备战席读屏 | "demo" 设置试看
    player_tag: str  # 如 "对手 #3 (9级)" 或 "当前侦查对手"
    at: float = 0.0
    player_level: int | None = None  # 对手实时人口等级（右侧榜单圆圈读出，用于区分赌狗/拉9抢高费）


def _cosine(a: tuple[float, ...], b: tuple[float, ...]) -> float:
    if not a or len(a) != len(b):
        return 0.0
    return sum(x * y for x, y in zip(a, b))


def _blend(old: tuple[float, ...], new: tuple[float, ...], alpha: float = 0.25) -> tuple[float, ...]:
    merged = [(1.0 - alpha) * x + alpha * y for x, y in zip(old, new)]
    norm = math.sqrt(sum(v * v for v in merged))
    return tuple(v / norm for v in merged) if norm > 1e-6 else old


class DoubleTwoStarTracker:
    """单局内按小小英雄头像聚类追踪 7 名对手的 2★ 合成次数，命中 ≥ 2 次立即报警。"""

    def __init__(self, *, dedup_s: float = DEDUP_WINDOW_S, avatar_min: float = AVATAR_MATCH_MIN) -> None:
        self._dedup_s = dedup_s
        self._avatar_min = avatar_min
        self._game_id: float = 0.0
        self._players: list[tuple[float, ...]] = []  # 内存内对手头像聚类中心
        self._counts: dict[tuple[int, str], int] = {}
        self._last_seen: dict[tuple[int, str, int], float] = {}
        self._alerted: dict[tuple[int, str], int] = {}

    def reset(self, game_id: float = 0.0) -> None:
        self._game_id = game_id
        self._players.clear()
        self._counts.clear()
        self._last_seen.clear()
        self._alerted.clear()

    def ensure_game(self, game_id: float) -> None:
        """进入新一局时清空上一局的全部记录。"""
        if game_id and self._game_id and abs(game_id - self._game_id) > 0.1:
            self.reset(game_id)
        elif game_id and not self._game_id:
            self._game_id = game_id

    def _identify_player(self, vec: tuple[float, ...], row_idx: int) -> int:
        if not vec or sum(v * v for v in vec) < 1e-6:
            return -(row_idx + 1)
        best_idx, best_sim = -1, -1.0
        for idx, proto in enumerate(self._players):
            sim = _cosine(proto, vec)
            if sim > best_sim:
                best_idx, best_sim = idx, sim
        if best_idx >= 0 and best_sim >= self._avatar_min:
            self._players[best_idx] = _blend(self._players[best_idx], vec)
            return best_idx
        if len(self._players) < MAX_PLAYERS:
            self._players.append(vec)
            return len(self._players) - 1
        return best_idx if best_idx >= 0 else 0

    def observe(
        self,
        toasts: Sequence[ToastLike],
        catalog: Catalog,
        at: float,
        *,
        game_id: float = 0.0,
        row_levels: dict[int, int] | None = None,
    ) -> tuple[DoubleTwoStarAlert, ...]:
        """吸收当前帧的播报，返回新触发的双两星强提醒（可能为空）。"""
        self.ensure_game(game_id)
        alerts: list[DoubleTwoStarAlert] = []
        for t in toasts:
            pid = self._identify_player(t.player_vec, t.row_idx)
            dedup_key = (pid, t.unit_id, t.star)
            prev_t = self._last_seen.get(dedup_key)
            if prev_t is not None and at - prev_t < self._dedup_s:
                continue
            self._last_seen[dedup_key] = at
            key = (pid, t.unit_id)
            if t.star >= 3:
                # 已经追出三星，重置两星计数
                self._counts[key] = 0
                self._alerted.pop(key, None)
                continue
            if t.star != 2:
                continue
            count = self._counts.get(key, 0) + 1
            self._counts[key] = count
            if count >= 2 and count > self._alerted.get(key, 0):
                self._alerted[key] = count
                u = catalog.unit(t.unit_id)
                name = u.name if u is not None else t.unit_id
                cost = u.cost if u is not None else 0
                icon = u.icon if u is not None else ""
                tag = f"对手 #{pid + 1}" if pid >= 0 else f"右侧第 {-pid} 行对手"
                lv = row_levels.get(t.row_idx) if row_levels else None
                if lv is not None:
                    tag = f"{tag} ({lv}级)"
                alerts.append(DoubleTwoStarAlert(
                    unit_id=t.unit_id,
                    unit_name=name,
                    cost=cost,
                    icon=icon,
                    count=count,
                    source="toast",
                    player_tag=tag,
                    at=at,
                    player_level=lv,
                ))
        return tuple(alerts)


def detect_double_two_star_on_board(
    catalog: Catalog,
    board: SimBoard,
    *,
    bench_units: Sequence[tuple[str, int]] = (),
    at: float = 0.0,
    player_tag: str = "当前侦查对手",
    player_level: int | None = None,
) -> tuple[DoubleTwoStarAlert, ...]:
    """检查对手棋盘与备战席合计是否持有 ≥ 2 个两星同名弈子（备战席藏两星也能提前预警）。"""
    counts = Counter(u.unit_id for u in board.units if u.star == 2)
    for uid, star in bench_units:
        if star == 2:
            counts[uid] += 1
    tag = f"{player_tag} ({player_level}级)" if player_level is not None else player_tag
    alerts: list[DoubleTwoStarAlert] = []
    for uid, count in sorted(counts.items(), key=lambda kv: (-kv[1], kv[0])):
        if count < 2:
            continue
        u = catalog.unit(uid)
        alerts.append(DoubleTwoStarAlert(
            unit_id=uid,
            unit_name=u.name if u is not None else uid,
            cost=u.cost if u is not None else 0,
            icon=u.icon if u is not None else "",
            count=count,
            source="board",
            player_tag=tag,
            at=at,
            player_level=player_level,
        ))
    return tuple(alerts)
