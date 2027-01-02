"""云顶小局对局胜负预测与单局帧级回放适配层：将 Grandmaster 的盘面与资料转成 tft-sim 引擎输入。"""

from __future__ import annotations

import json
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field

from grandmaster.data.tft.model import Catalog
from grandmaster.engine.tft.sim_calibration import DEFAULT_TEMPERATURE, calibrate_prob
from grandmaster.engine.tft.sim_items_traits import compile_augments, compile_item, compile_trait
from grandmaster.engine.tft.sim_skills import compile_unit

try:
    import tft_sim as _tft_sim
except ImportError:  # pragma: no cover - 未安装 Rust 扩展时优雅降级
    _tft_sim = None

STAGES = ("2-1", "3-2", "4-2", "5-2", "6-2")
RUN_COUNTS = (500, 1000, 2000)


class SimUnavailable(RuntimeError):
    """未安装 tft_sim 扩展时抛出。"""


@dataclass(frozen=True)
class SimUnit:
    unit_id: str
    star: int = 2
    row: int = 0  # 0 = 最前排，3 = 最后排
    col: int = 3  # 0..6 从左到右
    items: tuple[str, ...] = ()


@dataclass(frozen=True)
class SimBoard:
    units: tuple[SimUnit, ...] = ()
    augments: tuple[str, ...] = ()


@dataclass(frozen=True)
class ActiveTrait:
    id: str
    name: str
    count: int
    active_breakpoint: int


@dataclass(frozen=True)
class RepresentativeSeeds:
    representative: int = 42
    team_a_win: int | None = None
    team_b_win: int | None = None


@dataclass(frozen=True)
class UnitPrediction:
    slot_index: int
    unit_id: str
    name: str
    star: int
    survival_rate: float
    damage_dealt: float
    damage_taken: float
    shield_heal: float
    casts: float
    physical_damage: float = 0.0
    magic_damage: float = 0.0
    true_damage: float = 0.0
    first_cast_s: float | None = None
    death_time_s: float | None = None


@dataclass(frozen=True)
class BattlePrediction:
    runs: int
    elapsed_ms: float
    win_rate: float
    loss_rate: float
    draw_rate: float
    avg_duration_s: float
    overtime_rate: float
    team_a_survivors: float
    team_b_survivors: float
    expected_damage_to_a: float
    expected_damage_to_b: float
    team_a_units: tuple[UnitPrediction, ...]
    team_b_units: tuple[UnitPrediction, ...]
    team_a_traits: tuple[ActiveTrait, ...] = ()
    team_b_traits: tuple[ActiveTrait, ...] = ()
    seeds: RepresentativeSeeds = field(default_factory=RepresentativeSeeds)
    unknown_units: tuple[str, ...] = ()
    unknown_items: tuple[str, ...] = ()
    calibrated_win_rate: float | None = None  # 温度校准后的真机口径胜率（单调保序，不改变站位排序）

    @property
    def display_win_rate(self) -> float:
        return self.calibrated_win_rate if self.calibrated_win_rate is not None else self.win_rate


@dataclass(frozen=True)
class ReplayUnitMeta:
    uid: int
    team: str  # "a" | "b"
    slot_index: int
    unit_id: str
    name: str
    star: int
    cost: int
    role: str
    range: int
    max_hp: float
    mana_max: float
    start_y: int
    start_x: int
    items: tuple[str, ...] = ()


@dataclass(frozen=True)
class ReplayUnitState:
    uid: int
    alive: bool
    y: int
    x: int
    to_y: int
    to_x: int
    move_progress: float
    hp: float
    max_hp: float
    shield: float
    mana: float
    mana_max: float
    state: str
    target_uid: int | None = None
    status_bits: int = 0


@dataclass(frozen=True)
class ReplayVisualCue:
    kind: str
    src_uid: int
    dst_uid: int | None
    y: int
    x: int
    radius: int
    damage_type: str
    amount: float
    is_crit: bool = False


@dataclass(frozen=True)
class ReplayKeyEvent:
    tick: int
    time_s: float
    kind: str
    actor_uid: int
    target_uid: int | None
    value: float


@dataclass(frozen=True)
class ReplayFrame:
    tick: int
    time_s: float
    overtime: bool
    units: tuple[ReplayUnitState, ...]
    cues: tuple[ReplayVisualCue, ...] = ()


@dataclass(frozen=True)
class BattleReplay:
    seed: int
    winner: str  # "team_a" | "team_b" | "draw"
    duration_s: float
    total_ticks: int
    tick_hz: int
    overtime_tick: int
    units: tuple[ReplayUnitMeta, ...]
    frames: tuple[ReplayFrame, ...]
    key_events: tuple[ReplayKeyEvent, ...]


def available() -> bool:
    """本地环境是否已安装 tft_sim 模拟内核。"""
    return _tft_sim is not None


def replay_available() -> bool:
    """本地 tft_sim 是否支持 v0.2+ 帧级可视化回放导出。"""
    return _tft_sim is not None and hasattr(_tft_sim, "simulate_replay_json")


def engine_version() -> str:
    """模拟内核版本号；未安装时返回空字符串。"""
    return _tft_sim.version() if _tft_sim is not None and hasattr(_tft_sim, "version") else ""


def catalog_to_ruleset(catalog: Catalog) -> dict:
    """将当前赛季的 Catalog（叠加可选 CommunityDragon 结构化数值）转为 tft-sim v2 Ruleset 字典。"""
    set_no = catalog.set_no
    cd = getattr(catalog, "cdragon", None)
    units = [
        compile_unit(u, set_no, cd.unit(u.id) if cd is not None else None)
        for u in sorted(catalog.units.values(), key=lambda x: (x.cost, x.id))
    ]
    items = [
        compile_item(it, cd.item(it.id) if cd is not None else None)
        for it in sorted(catalog.items.values(), key=lambda x: (x.kind, x.id))
    ]
    traits = [
        compile_trait(tr, set_no, cd.trait(tr.id) if cd is not None else None)
        for tr in sorted(catalog.traits.values(), key=lambda x: x.id)
    ]
    augments = compile_augments(catalog)
    return {
        "season": catalog.season,
        "season_no": set_no,
        "units": units,
        "items": items,
        "traits": traits,
        "augments": augments,
    }


def catalog_ruleset_json(catalog: Catalog) -> str:
    return json.dumps(catalog_to_ruleset(catalog), ensure_ascii=False)


def board_from_units(
    catalog: Catalog,
    unit_ids: Sequence[str],
    *,
    star: int = 2,
    items_by_unit: Mapping[str, Sequence[str]] | None = None,
) -> SimBoard:
    """按射程自动摆阵：近战放第 1 排（row=0），中程放第 2 排（row=1），远程放第 4 排（row=3）。"""
    buckets: dict[int, list[str]] = {0: [], 1: [], 2: [], 3: []}
    for uid in unit_ids:
        u = catalog.unit(uid)
        if u is None:
            continue
        rng = int(u.stats.attack_range or 1)
        row = 0 if rng <= 1 else (1 if rng == 2 else 3)
        buckets[row].append(u.id)

    placed: list[SimUnit] = []
    used: set[tuple[int, int]] = set()
    col_order = (3, 2, 4, 1, 5, 0, 6)
    back_order = (0, 6, 1, 5, 2, 4, 3)
    for row in (0, 1, 2, 3):
        order = back_order if row == 3 else col_order
        for uid in buckets[row]:
            pos = _pick_cell(row, order, used)
            if pos is None:
                continue
            used.add(pos)
            items = tuple((items_by_unit or {}).get(uid, ()))[:3]
            placed.append(SimUnit(uid, star=star, row=pos[0], col=pos[1], items=items))
    return SimBoard(units=tuple(placed))


def _pick_cell(prefer_row: int, col_order: tuple[int, ...], used: set[tuple[int, int]]) -> tuple[int, int] | None:
    rows = (prefer_row, *(r for r in (0, 1, 2, 3) if r != prefer_row))
    for r in rows:
        for c in col_order:
            if (r, c) not in used:
                return (r, c)
    return None


def _serialize_request(catalog: Catalog, team_a: SimBoard, team_b: SimBoard, stage: str, runs: int, seed: int) -> str:
    def ser(board: SimBoard) -> dict:
        return {
            "units": [
                {"unit_id": u.unit_id, "star": u.star, "row": u.row, "col": u.col, "items": list(u.items)}
                for u in board.units
            ],
            "augments": list(board.augments),
        }

    return json.dumps({
        "season": catalog.season,
        "stage": stage,
        "team_a": ser(team_a),
        "team_b": ser(team_b),
        "config": {"runs": max(1, int(runs)), "seed": int(seed), "rotate_team_b": True},
    }, ensure_ascii=False)


def _parse_units(raw_units: list[dict], catalog: Catalog) -> tuple[UnitPrediction, ...]:
    out = []
    for u in raw_units:
        found = catalog.unit(u["unit_id"])
        dmg = u["avg_damage_dealt"]
        phys, mag, tru = float(dmg["physical"]), float(dmg["magic"]), float(dmg["true_dmg"])
        fc, dt = u.get("avg_first_cast_s"), u.get("avg_death_time_s")
        out.append(UnitPrediction(
            slot_index=int(u["slot_index"]),
            unit_id=str(u["unit_id"]),
            name=found.name if found else str(u["unit_id"]),
            star=int(u["star"]),
            survival_rate=float(u["survival_rate"]),
            damage_dealt=phys + mag + tru,
            damage_taken=float(u["avg_damage_taken"]),
            shield_heal=float(u["avg_shield_heal"]),
            casts=float(u["avg_casts"]),
            physical_damage=phys,
            magic_damage=mag,
            true_damage=tru,
            first_cast_s=float(fc) if fc is not None else None,
            death_time_s=float(dt) if dt is not None else None,
        ))
    return tuple(out)


def _parse_traits(raw_traits: list[dict]) -> tuple[ActiveTrait, ...]:
    return tuple(
        ActiveTrait(str(t["id"]), str(t["name"]), int(t["count"]), int(t["active_breakpoint"]))
        for t in raw_traits
    )


def predict_battle(
    catalog: Catalog,
    team_a: SimBoard,
    team_b: SimBoard,
    *,
    stage: str = "4-2",
    runs: int = 1000,
    seed: int = 42,
    ruleset_json: str | None = None,
) -> BattlePrediction:
    """调用 tft-sim 执行蒙特卡洛小局胜负预测。"""
    if _tft_sim is None:
        raise SimUnavailable("未安装 tft_sim 模拟引擎，请先在 tft-sim 仓库执行 maturin develop --release")
    if not team_a.units or not team_b.units:
        raise ValueError("双方至少各上阵 1 个弈子才能预测胜负")
    if runs <= 0:
        raise ValueError("模拟局数必须大于 0")

    req_json = _serialize_request(catalog, team_a, team_b, stage, runs, seed)
    rules = ruleset_json if ruleset_json is not None else catalog_ruleset_json(catalog)
    raw = json.loads(_tft_sim.simulate_json(req_json, rules))
    unknown = raw.get("unknown_ids", {})
    rep = raw.get("representative_seeds") or {}
    seeds = RepresentativeSeeds(
        representative=int(rep.get("representative", seed)),
        team_a_win=int(rep["team_a_win"]) if rep.get("team_a_win") is not None else None,
        team_b_win=int(rep["team_b_win"]) if rep.get("team_b_win") is not None else None,
    )
    raw_wr = float(raw["team_a_win_rate"])
    return BattlePrediction(
        runs=int(raw["runs"]),
        elapsed_ms=float(raw["elapsed_ms"]),
        win_rate=raw_wr,
        loss_rate=float(raw["team_b_win_rate"]),
        draw_rate=float(raw["draw_rate"]),
        avg_duration_s=float(raw["avg_duration_s"]),
        overtime_rate=float(raw["overtime_rate"]),
        team_a_survivors=float(raw["team_a_survivors"]["mean"]),
        team_b_survivors=float(raw["team_b_survivors"]["mean"]),
        expected_damage_to_a=float(raw["expected_player_damage"]["to_a"]),
        expected_damage_to_b=float(raw["expected_player_damage"]["to_b"]),
        team_a_units=_parse_units(raw["team_a_units"], catalog),
        team_b_units=_parse_units(raw["team_b_units"], catalog),
        team_a_traits=_parse_traits(raw.get("team_a_traits", [])),
        team_b_traits=_parse_traits(raw.get("team_b_traits", [])),
        seeds=seeds,
        unknown_units=tuple(unknown.get("units", ())),
        unknown_items=tuple(unknown.get("items", ())),
        calibrated_win_rate=round(calibrate_prob(raw_wr, DEFAULT_TEMPERATURE), 4),
    )


def simulate_replay(
    catalog: Catalog,
    team_a: SimBoard,
    team_b: SimBoard,
    *,
    stage: str = "4-2",
    seed: int | None = None,
    sample_ticks: int = 2,
    ruleset_json: str | None = None,
) -> BattleReplay | None:
    """调用 tft-sim 导出单局帧级回放（含 8×7 棋盘位置、移动插值、血蓝护盾、攻击连线与关键事件）。"""
    if not replay_available() or not team_a.units or not team_b.units:
        return None
    req_json = _serialize_request(catalog, team_a, team_b, stage, 1, seed if seed is not None else 42)
    rules = ruleset_json if ruleset_json is not None else catalog_ruleset_json(catalog)
    raw = json.loads(_tft_sim.simulate_replay_json(req_json, rules, seed, max(1, int(sample_ticks))))

    units = tuple(
        ReplayUnitMeta(
            uid=int(u["uid"]), team=str(u["team"]), slot_index=int(u["slot_index"]),
            unit_id=str(u["unit_id"]),
            name=found.name if (found := catalog.unit(u["unit_id"])) else str(u["name"]),
            star=int(u["star"]), cost=int(u["cost"]), role=str(u["role"]), range=int(u["range"]),
            max_hp=float(u["max_hp"]), mana_max=float(u["mana_max"]),
            start_y=int(u["start_y"]), start_x=int(u["start_x"]), items=tuple(u.get("items", ())),
        )
        for u in raw["units"]
    )
    frames = tuple(
        ReplayFrame(
            tick=int(fr["tick"]), time_s=float(fr["time_s"]), overtime=bool(fr["overtime"]),
            units=tuple(
                ReplayUnitState(
                    uid=int(s["uid"]), alive=bool(s["alive"]), y=int(s["y"]), x=int(s["x"]),
                    to_y=int(s["to_y"]), to_x=int(s["to_x"]), move_progress=float(s["move_progress"]),
                    hp=float(s["hp"]), max_hp=float(s["max_hp"]), shield=float(s["shield"]),
                    mana=float(s["mana"]), mana_max=float(s["mana_max"]), state=str(s["state"]),
                    target_uid=int(s["target_uid"]) if s.get("target_uid") is not None else None,
                    status_bits=int(s.get("status_bits", 0)),
                )
                for s in fr["units"]
            ),
            cues=tuple(
                ReplayVisualCue(
                    kind=str(c["kind"]), src_uid=int(c["src_uid"]),
                    dst_uid=int(c["dst_uid"]) if c.get("dst_uid") is not None else None,
                    y=int(c["y"]), x=int(c["x"]), radius=int(c["radius"]),
                    damage_type=str(c["damage_type"]), amount=float(c["amount"]), is_crit=bool(c.get("is_crit", False)),
                )
                for c in fr.get("cues", ())
            ),
        )
        for fr in raw["frames"]
    )
    events = tuple(
        ReplayKeyEvent(
            tick=int(ev["tick"]), time_s=float(ev["time_s"]), kind=str(ev["kind"]),
            actor_uid=int(ev["actor_uid"]),
            target_uid=int(ev["target_uid"]) if ev.get("target_uid") is not None else None,
            value=float(ev["value"]),
        )
        for ev in raw.get("key_events", ())
    )
    return BattleReplay(
        seed=int(raw["seed"]), winner=str(raw["winner"]), duration_s=float(raw["duration_s"]),
        total_ticks=int(raw["total_ticks"]), tick_hz=int(raw["tick_hz"]), overtime_tick=int(raw["overtime_tick"]),
        units=units, frames=frames, key_events=events,
    )
