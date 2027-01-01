"""云顶每回合备战（开打前约 0.5 秒）、开打与结束画面本地采集器：纯 Python 状态机，零 Qt、零联网。"""

from __future__ import annotations

import json
import shutil
import time
from dataclasses import dataclass, field
from pathlib import Path

MAX_GAMES = 15  # 最多保留最近 15 局，避免长期占用磁盘
PREP_TARGET_OFFSET_S = 0.5  # 优先保留开打前约 0.5 秒的备战定型帧（无横幅、无特效、站位已定）
PREP_MIN_OFFSET_S = 0.2  # 太贴近开打瞬间可能已出现横幅渐入，尽量选 >= 0.2s 之前的干净帧
PREP_MAX_OFFSET_S = 3.0  # 滚动缓冲保留最近 3 秒备战帧
PREP_BUF_LIMIT = 8  # 最多在内存里暂存 8 帧，开打落盘后立刻清空
OPEN_REFINE_WINDOW_S = 2.4  # 开打后 2.4 秒内若场上弈子数继续增加或刚传送落地，自动刷新为更完整的开打帧
OPEN_SETTLE_S = 1.1  # 开打 1.1 秒后补刷一次，避开开场瞬间弈子仍在传送渐显、肉身透明的帧
MIN_FIGHT_S = 3.0  # 至少开打这么久以后出现一边清零，才判为结束画面
END_STREAK = 2  # 连续 2 次看到一边清零再截结束画面，避开单帧遮挡误判
ENEMY_TOP_MAX_Y = 225  # 720p 下敌方上半盘血条 y < 225；备战侦查对手时红条在下半盘（>= 215），不误判为开打


@dataclass
class _PrepSample:
    ts: float
    image: object
    ally: int
    hp: int | None
    gold: int | None
    level: int | None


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
    zero_streak: int = 0
    duration_s: float | None = None


@dataclass
class _GameMeta:
    game_id: float
    folder_name: str
    started_at: float
    rounds: dict[str, dict[str, object]] = field(default_factory=dict)


def split_combat_bars(bars: list[tuple[str, int, int, int]]) -> tuple[int, int]:
    """统计己方血条数与上半盘敌方血条数（过滤掉备战侦查时下半盘的红条）。"""
    ally = sum(1 for team, _bx, _by, _bw in bars if team == "a")
    enemy_top = sum(1 for team, _bx, by, _bw in bars if team == "b" and by < ENEMY_TOP_MAX_Y)
    return ally, enemy_top


def _pick_best_prep(buf: list[_PrepSample], open_ts: float) -> _PrepSample | None:
    """从滚动备战缓冲中挑出最接近开打前 0.5 秒、且己方人数最完整的干净帧。"""
    fresh = [s for s in buf if 0.0 <= open_ts - s.ts <= PREP_MAX_OFFSET_S]
    if not fresh:
        return None
    max_ally = max(s.ally for s in fresh)
    full = [s for s in fresh if s.ally >= max_ally]
    preferred = [s for s in full if open_ts - s.ts >= PREP_MIN_OFFSET_S] or full
    return min(preferred, key=lambda s: abs((open_ts - s.ts) - PREP_TARGET_OFFSET_S))


class BattleCaptureStore:
    """按对局分目录保存每阶段的 ``<stage>_prep.png``（开打前约 0.5s）、``<stage>_open.png``、``<stage>_end.png`` 与 ``meta.json``。"""

    def __init__(self, folder: Path, max_games: int = MAX_GAMES) -> None:
        self.folder = folder
        self.max_games = max(1, max_games)
        self._game: _GameMeta | None = None
        self._rounds: dict[str, _RoundState] = {}
        self._last_stage: str = ""
        self._prep_stage: str = ""
        self._prep_buf: list[_PrepSample] = []

    def reset_session(self) -> None:
        self._game = None
        self._rounds.clear()
        self._last_stage = ""
        self._prep_stage = ""
        self._prep_buf.clear()

    @property
    def wants_fast_poll(self) -> bool:
        """备战期（已看到己方弈子等待开打）或刚开打精修窗口内返回 True，便于更高频采到开打前 0.5 秒帧。"""
        if self._prep_buf:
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
        now: float | None = None,
    ) -> str | None:
        """喂入当前一帧画面与血条检测结果；触发落盘时返回 ``"open"`` / ``"open_refined"`` / ``"end"``。"""
        if not stage:
            return None
        ts = time.time() if now is None else now
        gid = round(game_id, 1) if game_id > 0 else round(ts, 1)
        if self._game is None or (game_id > 0 and abs(self._game.game_id - gid) > 5.0):
            self._start_game(gid, ts)

        # 回合推进时，把新一回合开始时的血量补记为上一回合的 hp_after，并清空旧回合备战缓冲
        if self._last_stage and self._last_stage != stage:
            prev = self._rounds.get(self._last_stage)
            if prev is not None and prev.open_saved and prev.hp_after is None and hp is not None:
                prev.hp_after = hp
                self._flush_meta(prev)
            self._prep_buf.clear()
            self._prep_stage = ""
        self._last_stage = stage

        ally, enemy = split_combat_bars(bars)
        st = self._rounds.setdefault(stage, _RoundState(stage=stage))

        if not st.open_saved:
            # 备战期（只看到己方绿条、没有上半盘敌方红条）：滚动暂存最近 3 秒画面，静待开打瞬间挑出 t-0.5s 帧
            if ally >= 1 and enemy == 0:
                if self._prep_stage != stage:
                    self._prep_buf.clear()
                    self._prep_stage = stage
                self._prep_buf.append(_PrepSample(ts, image, ally, hp, gold, level))
                self._prep_buf = [s for s in self._prep_buf if ts - s.ts <= PREP_MAX_OFFSET_S][-PREP_BUF_LIMIT:]
                return None

            if ally >= 1 and enemy >= 1:
                st.open_saved = True
                st.open_at = ts
                st.open_ally, st.open_enemy = ally, enemy
                st.hp_before, st.gold, st.level = hp, gold, level
                best_prep = _pick_best_prep(self._prep_buf, ts) if self._prep_stage == stage else None
                self._prep_buf.clear()
                self._prep_stage = ""
                if best_prep is not None:
                    st.prep_saved = True
                    st.prep_ally = best_prep.ally
                    st.prep_offset_s = round(max(0.0, ts - best_prep.ts), 2)
                    if st.hp_before is None:
                        st.hp_before = best_prep.hp
                    if st.gold is None:
                        st.gold = best_prep.gold
                    if st.level is None:
                        st.level = best_prep.level
                    self._save_frame(stage, "prep", best_prep.image)
                self._save_frame(stage, "open", image)
                self._flush_meta(st)
                return "open"
            return None

        if st.end_saved:
            return None

        # 开打后极短窗口内若敌我棋子数继续上升，或过 1.1 秒刚落地显形时，刷新一次更完整的开打画面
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

        # 战斗结束判定：至少开打 MIN_FIGHT_S 后连续 END_STREAK 次有一方清空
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
        """返回 ``(已采集局数, 已采集回合数)``。"""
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
        self._game.rounds[st.stage] = {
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
        payload = {
            "game_id": self._game.game_id,
            "started_at": round(self._game.started_at, 2),
            "rounds": self._game.rounds,
        }
        meta_path = self._game_dir() / "meta.json"
        meta_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")

    def _prune(self) -> None:
        if not self.folder.is_dir():
            return
        dirs = sorted((d for d in self.folder.iterdir() if d.is_dir()), key=lambda p: p.name)
        while len(dirs) > self.max_games:
            shutil.rmtree(dirs.pop(0), ignore_errors=True)
