"""云顶每回合备战（开打前约 0.5 秒）、主动侦查对手、开打与结束画面本地采集器：纯 Python 状态机，零 Qt、零联网。"""

from __future__ import annotations

import json
import shutil
import time
from collections.abc import Sequence
from dataclasses import dataclass, field
from pathlib import Path

MAX_GAMES = 15  # 最多保留最近 15 局，避免长期占用磁盘
PREP_TARGET_OFFSET_S = 0.5  # 优先保留开打前约 0.5 秒的备战定型帧（无横幅、无特效、站位已定）
PREP_MIN_OFFSET_S = 0.2
PREP_MAX_OFFSET_S = 6.0  # 兼顾备战末段切屏侦查/转场延迟，提升 prep 帧捕获率
PREP_BUF_LIMIT = 12
SCOUT_HOLD_S = 0.55  # 备战期切去侦查对手且停留 >= 0.55 秒，顺手留一张干净对手快照
MAX_SCOUTS_PER_STAGE = 4  # 单阶段最多留 4 张不同对手侦查帧，防快速切屏刷盘
OPEN_REFINE_WINDOW_S = 2.4
OPEN_SETTLE_S = 1.1
MIN_FIGHT_S = 3.0
END_STREAK = 2
ENEMY_TOP_MAX_Y = 225  # 720p 下敌方上半盘血条 y < 225；备战侦查对手时红条在下半盘（>= 215）


@dataclass
class _PrepSample:
    ts: float
    image: object
    ally: int
    hp: int | None
    gold: int | None
    level: int | None
    shop: tuple[str, ...] = ()
    bench_count: int = 0
    lobby_levels: tuple[int | None, ...] = ()
    streak: int | None = None
    streak_kind: str = ""


@dataclass
class _RoundState:
    stage: str
    open_at: float = 0.0
    prep_saved: bool = False
    prep_ally: int = 0
    prep_offset_s: float | None = None
    open_saved: bool = False
    open_settled: bool = False
    end_saved: bool = False
    open_ally: int = 0
    open_enemy: int = 0
    end_ally: int = 0
    end_enemy: int = 0
    hp_before: int | None = None
    hp_after: int | None = None
    gold: int | None = None
    level: int | None = None
    streak: int | None = None
    streak_kind: str = ""
    augments: tuple[str, ...] = ()
    lobby_levels: tuple[int | None, ...] = ()
    shop: tuple[str, ...] = ()
    bench_count: int = 0
    damage_panel: list[dict[str, object]] = field(default_factory=list)
    scouts: list[dict[str, object]] = field(default_factory=list)
    zero_streak: int = 0
    duration_s: float | None = None


@dataclass
class _GameMeta:
    game_id: float
    folder_name: str
    started_at: float
    augments: tuple[str, ...] = ()
    rounds: dict[str, dict[str, object]] = field(default_factory=dict)


def split_combat_bars(bars: list[tuple[str, int, int, int]]) -> tuple[int, int]:
    """统计己方血条数与上半盘敌方血条数（过滤掉备战侦查时下半盘的红条）。"""
    ally = sum(1 for team, _bx, _by, _bw in bars if team == "a")
    enemy_top = sum(1 for team, _bx, by, _bw in bars if team == "b" and by < ENEMY_TOP_MAX_Y)
    return ally, enemy_top


def count_scout_bars(bars: list[tuple[str, int, int, int]]) -> tuple[int, int]:
    """统计备战期侦查对手时下半盘红条数与粗略重心横坐标（用于同阶段不同对手去重）。"""
    pts = [bx for team, bx, by, _bw in bars if team == "b" and by >= ENEMY_TOP_MAX_Y - 10]
    if not pts:
        return 0, 0
    return len(pts), round(sum(pts) / len(pts) / 40.0)


def _pick_best_prep(buf: list[_PrepSample], open_ts: float) -> _PrepSample | None:
    fresh = [s for s in buf if 0.0 <= open_ts - s.ts <= PREP_MAX_OFFSET_S]
    if not fresh:
        return None
    max_ally = max(s.ally for s in fresh)
    full = [s for s in fresh if s.ally >= max_ally]
    preferred = [s for s in full if open_ts - s.ts >= PREP_MIN_OFFSET_S] or full
    return min(preferred, key=lambda s: abs((open_ts - s.ts) - PREP_TARGET_OFFSET_S))


class BattleCaptureStore:
    """按对局分目录保存每阶段的 ``prep / scout / open / end`` 画面及海克斯、伤害面板、8 家等级与商店元数据。"""

    def __init__(self, folder: Path, max_games: int = MAX_GAMES) -> None:
        self.folder = folder
        self.max_games = max(1, max_games)
        self._game: _GameMeta | None = None
        self._rounds: dict[str, _RoundState] = {}
        self._last_stage: str = ""
        self._prep_stage: str = ""
        self._prep_buf: list[_PrepSample] = []
        self._scout_hold: tuple[str, tuple[int, int], float] | None = None  # (stage, fp, started_at)
        self._scout_seen: dict[str, set[tuple[int, int]]] = {}

    def reset_session(self) -> None:
        self._game = None
        self._rounds.clear()
        self._last_stage = ""
        self._prep_stage = ""
        self._prep_buf.clear()
        self._scout_hold = None
        self._scout_seen.clear()

    @property
    def wants_fast_poll(self) -> bool:
        """备战期（待开打或侦查中）或刚开打精修窗口内返回 True，便于更高频抓住 t-0.5s 帧。"""
        if self._prep_buf or self._scout_hold is not None:
            return True
        st = self._rounds.get(self._last_stage)
        return bool(st is not None and st.open_saved and not st.end_saved and not st.open_settled)

    def observe(
        self,
        image,
        *,
        game_id: float,
        stage: str,
        bars: list[tuple[str, int, int, int]],
        hp: int | None = None,
        gold: int | None = None,
        level: int | None = None,
        augments: Sequence[str] = (),
        lobby_levels: Sequence[int | None] = (),
        streak: int | None = None,
        streak_kind: str = "",
        shop: Sequence[str] = (),
        bench_count: int = 0,
        traits: Sequence[tuple[str, int]] = (),
        damage_panel: Sequence[dict[str, object]] = (),
        now: float | None = None,
    ) -> str | None:
        """喂入当前一帧画面与状态；触发落盘时返回 ``"scout"`` / ``"open"`` / ``"open_refined"`` / ``"end"``。"""
        if not stage:
            return None
        ts = time.time() if now is None else now
        gid = round(game_id, 1) if game_id > 0 else round(ts, 1)
        if self._game is None or (game_id > 0 and abs(self._game.game_id - gid) > 5.0):
            self._start_game(gid, ts)

        aug_tuple = tuple(a for a in augments if a)
        if aug_tuple and self._game is not None:
            self._game.augments = aug_tuple

        if self._last_stage and self._last_stage != stage:
            prev = self._rounds.get(self._last_stage)
            if prev is not None and prev.open_saved and hp is not None:
                # 败局在小小英雄伤害弹道落地前就触发了 end，导致 hp_after 仍停在掉血前；切入下一回合时用真实血量回填
                stale_loss_hp = (
                    prev.end_ally == 0
                    and prev.end_enemy > 0
                    and prev.hp_before is not None
                    and prev.hp_after == prev.hp_before
                    and hp < prev.hp_before
                )
                if prev.hp_after is None or stale_loss_hp:
                    prev.hp_after = hp
                    self._flush_meta(prev)
            self._prep_buf.clear()
            self._prep_stage = ""
            self._scout_hold = None
        self._last_stage = stage

        ally, enemy = split_combat_bars(bars)
        st = self._rounds.setdefault(stage, _RoundState(stage=stage))
        if aug_tuple:
            st.augments = aug_tuple
        if damage_panel:
            st.damage_panel = [dict(row) for row in damage_panel]

        if not st.open_saved:
            # 备战期主动侦查对手：无己方绿条且下半盘出现 >= 2 个敌方红条，停留 >= SCOUT_HOLD_S 顺手存干净快照
            scout_n, scout_cx = count_scout_bars(bars) if (ally == 0 and enemy == 0) else (0, 0)
            if scout_n >= 2:
                fp = (scout_n, scout_cx)
                seen = self._scout_seen.setdefault(stage, set())
                if len(st.scouts) < MAX_SCOUTS_PER_STAGE and fp not in seen:
                    if self._scout_hold is None or self._scout_hold[0] != stage or self._scout_hold[1] != fp:
                        self._scout_hold = (stage, fp, ts)
                    elif ts - self._scout_hold[2] >= SCOUT_HOLD_S:
                        seen.add(fp)
                        self._scout_hold = None
                        idx = len(st.scouts) + 1
                        fname = self._save_frame(stage, f"scout_{idx}", image).name
                        st.scouts.append({
                            "file": fname,
                            "enemy": scout_n,
                            "traits": [[t, c] for t, c in traits],
                            "at": round(ts, 2),
                        })
                        if lobby_levels:
                            st.lobby_levels = tuple(lobby_levels)
                        self._flush_meta(st)
                        return "scout"
                return None
            self._scout_hold = None

            # 己方备战期：滚动缓存最近 3 秒画面，静待开打瞬间挑出 t-0.5s 帧
            if ally >= 1 and enemy == 0:
                if self._prep_stage != stage:
                    self._prep_buf.clear()
                    self._prep_stage = stage
                self._prep_buf.append(_PrepSample(
                    ts, image, ally, hp, gold, level,
                    tuple(shop), bench_count, tuple(lobby_levels), streak, streak_kind,
                ))
                self._prep_buf = [s for s in self._prep_buf if ts - s.ts <= PREP_MAX_OFFSET_S][-PREP_BUF_LIMIT:]
                return None

            if ally >= 1 and enemy >= 1:
                st.open_saved = True
                st.open_at = ts
                st.open_ally, st.open_enemy = ally, enemy
                st.hp_before, st.gold, st.level = hp, gold, level
                if lobby_levels:
                    st.lobby_levels = tuple(lobby_levels)
                if streak is not None:
                    st.streak, st.streak_kind = streak, streak_kind
                if shop:
                    st.shop = tuple(shop)
                if bench_count:
                    st.bench_count = bench_count
                best_prep = _pick_best_prep(self._prep_buf, ts) if self._prep_stage == stage else None
                self._prep_buf.clear()
                self._prep_stage = ""
                if best_prep is not None:
                    st.prep_saved = True
                    st.prep_ally = best_prep.ally
                    st.prep_offset_s = round(max(0.0, ts - best_prep.ts), 2)
                    st.hp_before = st.hp_before if st.hp_before is not None else best_prep.hp
                    st.gold = st.gold if st.gold is not None else best_prep.gold
                    st.level = st.level if st.level is not None else best_prep.level
                    st.shop = st.shop or best_prep.shop
                    st.bench_count = st.bench_count or best_prep.bench_count
                    st.lobby_levels = st.lobby_levels or best_prep.lobby_levels
                    if st.streak is None and best_prep.streak is not None:
                        st.streak, st.streak_kind = best_prep.streak, best_prep.streak_kind
                    self._save_frame(stage, "prep", best_prep.image)
                self._save_frame(stage, "open", image)
                self._flush_meta(st)
                return "open"
            return None

        if st.end_saved:
            return None

        elapsed = ts - st.open_at
        if elapsed <= OPEN_REFINE_WINDOW_S and ally >= 1 and enemy >= 1:
            grew = (ally + enemy) > (st.open_ally + st.open_enemy)
            settled_now = (not st.open_settled) and elapsed >= OPEN_SETTLE_S and (ally + enemy) >= (st.open_ally + st.open_enemy)
            if grew or settled_now:
                st.open_ally, st.open_enemy = ally, enemy
                if elapsed >= OPEN_SETTLE_S:
                    st.open_settled = True
                self._save_frame(stage, "open", image)
                self._flush_meta(st)
                return "open_refined"

        if ts - st.open_at >= MIN_FIGHT_S and (ally == 0 or enemy == 0):
            st.zero_streak += 1
            if st.zero_streak >= END_STREAK:
                st.end_saved = True
                st.end_ally, st.end_enemy = ally, enemy
                st.hp_after = hp
                st.duration_s = round(max(0.0, ts - st.open_at), 1)
                self._save_frame(stage, "end", image)
                self._flush_meta(st)
                return "end"
        elif ally >= 1 and enemy >= 1:
            st.zero_streak = 0
        return None

    def summary(self) -> tuple[int, int]:
        if not self.folder.is_dir():
            return 0, 0
        games = rounds = 0
        for d in self.folder.iterdir():
            if not d.is_dir():
                continue
            opens = list(d.glob("*_open.png"))
            if opens:
                games += 1
                rounds += len(opens)
        return games, rounds

    def clear(self) -> None:
        self.reset_session()
        if not self.folder.is_dir():
            return
        for item in list(self.folder.iterdir()):
            try:
                if item.is_dir():
                    shutil.rmtree(item, ignore_errors=True)
                else:
                    item.unlink(missing_ok=True)
            except OSError:
                pass

    # ------------------------------------------------------------------ 内部落盘
    def _start_game(self, gid: float, ts: float) -> None:
        stamp = time.strftime("%Y%m%d-%H%M%S", time.localtime(ts))
        self._game = _GameMeta(game_id=gid, folder_name=stamp, started_at=ts)
        self._rounds.clear()
        self._last_stage = ""
        self._prep_stage = ""
        self._prep_buf.clear()
        self._scout_hold = None
        self._scout_seen.clear()

    def _game_dir(self) -> Path:
        assert self._game is not None
        d = self.folder / self._game.folder_name
        if not d.exists():
            d.mkdir(parents=True, exist_ok=True)
            self._prune()
        return d

    def _save_frame(self, stage: str, kind: str, image) -> Path:
        safe_stage = stage.replace("/", "-").replace("\\", "-").replace(" ", "")
        out = self._game_dir() / f"{safe_stage}_{kind}.png"
        tmp = out.with_suffix(".tmp.png")
        image.save(tmp, format="PNG")
        tmp.replace(out)
        return out

    def _flush_meta(self, st: _RoundState) -> None:
        if self._game is None:
            return
        row: dict[str, object] = {
            "stage": st.stage,
            "prep_saved": st.prep_saved,
            "prep_ally": st.prep_ally,
            "prep_offset_s": st.prep_offset_s,
            "open_at": round(st.open_at, 2),
            "open_ally": st.open_ally,
            "open_enemy": st.open_enemy,
            "end_saved": st.end_saved,
            "end_ally": st.end_ally,
            "end_enemy": st.end_enemy,
            "duration_s": st.duration_s,
            "hp_before": st.hp_before,
            "hp_after": st.hp_after,
            "gold": st.gold,
            "level": st.level,
        }
        if st.streak is not None:
            row["streak"] = st.streak
            row["streak_kind"] = st.streak_kind
        if st.augments:
            row["augments"] = list(st.augments)
        if st.lobby_levels:
            row["lobby_levels"] = list(st.lobby_levels)
        if st.shop:
            row["shop"] = list(st.shop)
        if st.bench_count:
            row["bench_count"] = st.bench_count
        if st.damage_panel:
            row["damage_panel"] = st.damage_panel
        if st.scouts:
            row["scouts"] = st.scouts
        self._game.rounds[st.stage] = row
        payload: dict[str, object] = {
            "game_id": self._game.game_id,
            "started_at": round(self._game.started_at, 2),
            "rounds": self._game.rounds,
        }
        if self._game.augments:
            payload["augments"] = list(self._game.augments)
        (self._game_dir() / "meta.json").write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")

    def _prune(self) -> None:
        if not self.folder.is_dir():
            return
        dirs = sorted((d for d in self.folder.iterdir() if d.is_dir()), key=lambda p: p.name)
        while len(dirs) > self.max_games:
            shutil.rmtree(dirs.pop(0), ignore_errors=True)
