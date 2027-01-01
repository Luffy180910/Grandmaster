"""云顶每回合开打与结束画面本地采集器：纯 Python 状态机，零 Qt、零联网，专供后续校准战斗模拟器。"""

from __future__ import annotations

import json
import shutil
import time
from dataclasses import dataclass, field
from pathlib import Path

MAX_GAMES = 15  # 最多保留最近 15 局，避免长期占用磁盘
OPEN_REFINE_WINDOW_S = 2.4  # 开打后 2.4 秒内若场上弈子数继续增加或刚传送落地，自动刷新为更完整的开打帧
OPEN_SETTLE_S = 1.1  # 开打 1.1 秒后补刷一次，避开开场瞬间弈子仍在传送渐显、肉身透明的帧
MIN_FIGHT_S = 3.0  # 至少开打这么久以后出现一边清零，才判为结束画面
END_STREAK = 2  # 连续 2 次看到一边清零再截结束画面，避开单帧遮挡误判
ENEMY_TOP_MAX_Y = 225  # 720p 下敌方上半盘血条 y < 225；备战侦查对手时红条在下半盘（>= 215），不误判为开打


@dataclass
class _RoundState:
    stage: str
    open_at: float = 0.0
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


class BattleCaptureStore:
    """按对局分目录保存每个阶段的 ``<stage>_open.png``、``<stage>_end.png`` 与 ``meta.json``。"""

    def __init__(self, folder: Path, max_games: int = MAX_GAMES) -> None:
        self.folder = folder
        self.max_games = max(1, max_games)
        self._game: _GameMeta | None = None
        self._rounds: dict[str, _RoundState] = {}
        self._last_stage: str = ""

    def reset_session(self) -> None:
        self._game = None
        self._rounds.clear()
        self._last_stage = ""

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
        """喂入当前一帧画面与血条检测结果；触发保存时返回 ``"open"`` / ``"open_refined"`` / ``"end"``。"""
        if not stage:
            return None
        ts = time.time() if now is None else now
        gid = round(game_id, 1) if game_id > 0 else round(ts, 1)
        if self._game is None or (game_id > 0 and abs(self._game.game_id - gid) > 5.0):
            self._start_game(gid, ts)

        # 回合推进时，把新一回合开始时的血量补记为上一回合的 hp_after（即便上一回合漏截结束帧）
        if self._last_stage and self._last_stage != stage:
            prev = self._rounds.get(self._last_stage)
            if prev is not None and prev.open_saved and prev.hp_after is None and hp is not None:
                prev.hp_after = hp
                self._flush_meta(prev)
        self._last_stage = stage

        ally, enemy = split_combat_bars(bars)
        st = self._rounds.setdefault(stage, _RoundState(stage=stage))

        if not st.open_saved:
            if ally >= 1 and enemy >= 1:
                st.open_saved = True
                st.open_at = ts
                st.open_ally, st.open_enemy = ally, enemy
                st.hp_before, st.gold, st.level = hp, gold, level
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
