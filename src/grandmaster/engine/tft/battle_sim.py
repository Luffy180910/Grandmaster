"""云顶小局对局胜负预测适配层：将 Grandmaster 的盘面与资料转成 tft-sim 蒙特卡洛引擎的输入。"""

from __future__ import annotations

import json
import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass

from grandmaster.data.tft.model import Catalog, Unit

try:
    import tft_sim as _tft_sim
except ImportError:  # pragma: no cover - 未安装 Rust 扩展时优雅降级
    _tft_sim = None

STAGES = ("2-1", "3-2", "4-2", "5-2", "6-2")
RUN_COUNTS = (500, 1000, 2000)

_ITEM_HOOKS: dict[str, str] = {
    "guinsoosrageblade": "guinsoos_rageblade",
    "jeweledgauntlet": "jeweled_gauntlet",
    "spearofshojin": "spear_of_shojin",
    "bluebuff": "blue_buff",
    "warmogsarmor": "warmogs_armor",
    "gargoylestoneplate": "gargoyle_stoneplate",
    "infinityedge": "infinity_edge",
}

_COMPONENT_STATS: dict[str, dict[str, float]] = {
    "bfsword": {"ad_pct": 0.10},
    "chainvest": {"armor": 20.0},
    "giantsbelt": {"max_hp": 150.0},
    "needlesslylargerod": {"ap": 10.0},
    "negatroncloak": {"mr": 20.0},
    "recurvebow": {"attack_speed_pct": 0.10},
    "sparringgloves": {"crit_chance": 0.20},
    "tearofthegoddess": {"mana_start": 15.0},
}

_EFFECT_PATTERNS = (
    (r"获得\s*(\d+(?:\.\d+)?)%\s*最大生命值", "hp_pct", 0.01),
    (r"\+\s*(\d+(?:\.\d+)?)\s*生命值", "max_hp", 1.0),
    (r"获得\s*(\d+(?:\.\d+)?)%\s*(?:额外)?物理加成", "ad_pct", 0.01),
    (r"获得\s*(\d+(?:\.\d+)?)%\s*(?:额外)?法术加成", "ap", 1.0),
    (r"获得\s*(\d+(?:\.\d+)?)\s*护甲", "armor", 1.0),
    (r"获得\s*(\d+(?:\.\d+)?)\s*魔抗", "mr", 1.0),
    (r"战斗开始时[：:]\s*获得\s*(\d+(?:\.\d+)?)\s*法力值", "mana_start", 1.0),
    (r"获得\s*(\d+(?:\.\d+)?)%\s*(?:额外)?全能吸血", "omnivamp", 0.01),
    (r"获得\s*(\d+(?:\.\d+)?)%\s*(?:额外)?伤害增幅", "damage_amp", 0.01),
)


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
    unknown_units: tuple[str, ...] = ()
    unknown_items: tuple[str, ...] = ()


def available() -> bool:
    """本地环境是否已安装 tft_sim 模拟内核。"""
    return _tft_sim is not None


def engine_version() -> str:
    """模拟内核版本号；未安装时返回空字符串。"""
    return _tft_sim.version() if _tft_sim is not None and hasattr(_tft_sim, "version") else ""


def _zero_stats() -> dict[str, float]:
    return {
        "max_hp": 0.0, "hp_pct": 0.0, "ad": 0.0, "ad_pct": 0.0, "ap": 0.0,
        "armor": 0.0, "mr": 0.0, "attack_speed_pct": 0.0, "crit_chance": 0.0,
        "crit_damage": 0.0, "mana_start": 0.0, "mana_per_attack": 0.0,
        "damage_amp": 0.0, "durability": 0.0, "omnivamp": 0.0,
    }


def _norm_suffix(item_id: str) -> str:
    s = re.sub(r"[^0-9a-z]", "", item_id.lower())
    for prefix in ("dacomponent", "tftitem", "da"):
        if s.startswith(prefix):
            s = s[len(prefix):]
    return s


def _stars3(vals: tuple[float, ...], fallback: float) -> list[float]:
    if len(vals) >= 3:
        return [float(vals[0]), float(vals[1]), float(vals[2])]
    base = float(vals[0]) if vals else fallback
    return [round(base, 2), round(base * 1.8, 2), round(base * 3.24, 2)]


def _default_skill(unit: Unit) -> dict:
    text = unit.skill_text or ""
    cost = max(1, min(5, int(unit.cost or 1)))
    dmg_scale = (140.0, 180.0, 230.0, 290.0, 380.0)[cost - 1]
    base = [round(dmg_scale, 1), round(dmg_scale * 1.5, 1), round(dmg_scale * 2.5, 1)]
    is_phys = "物理伤害" in text and "魔法伤害" not in text
    dmg_type = "physical" if is_phys else "magic"

    if "护盾" in text:
        sh = [round(dmg_scale * 1.4, 1), round(dmg_scale * 2.0, 1), round(dmg_scale * 3.2, 1)]
        return {
            "kind": "self_shield_and_hit", "shield_base": sh, "shield_ap_ratio": 1.2,
            "shield_duration_ticks": 120, "damage_type": dmg_type,
            "damage_base": [round(x * 0.7, 1) for x in base], "damage_ap_ratio": 0.8,
        }
    if any(k in text for k in ("治疗", "回复生命")) and "造成" not in text:
        return {"kind": "heal_lowest_ally", "heal_base": [round(x * 1.2, 1) for x in base], "ap_ratio": 1.2}
    if any(k in text for k in ("附近", "格内", "范围", "所有敌人", "沿途")):
        return {
            "kind": "aoe_damage", "damage_type": dmg_type, "radius": 1,
            "base": [round(x * 0.85, 1) for x in base],
            "ap_ratio": 0.0 if is_phys else 1.2, "ad_ratio": 1.4 if is_phys else 0.0,
        }
    return {
        "kind": "single_target_damage", "damage_type": dmg_type, "base": base,
        "ap_ratio": 0.0 if is_phys else 1.5, "ad_ratio": 1.6 if is_phys else 0.0,
        "stun_ticks": 30 if ("晕眩" in text or "眩晕" in text) else 0,
    }


def catalog_to_ruleset(catalog: Catalog) -> dict:
    """将当前赛季的 Catalog 转为 tft-sim 的 Ruleset 字典。"""
    units = [{
        "id": u.id, "name": u.name, "cost": max(1, int(u.cost)), "traits": list(u.traits),
        "health": _stars3(u.stats.health, 700.0), "attack": _stars3(u.stats.attack, 50.0),
        "armor": float(u.stats.armor or 30.0), "magic_resist": float(u.stats.magic_resist or 30.0),
        "attack_speed": float(u.stats.attack_speed or 0.7), "attack_range": max(1, int(u.stats.attack_range or 1)),
        "mana_start": float(u.stats.mana_start or 0.0), "mana_max": float(u.stats.mana_max or 0.0),
        "cast_ticks": 15, "skill": _default_skill(u) if (u.stats.mana_max or 0.0) > 0 else None,
    } for u in sorted(catalog.units.values(), key=lambda x: (x.cost, x.id))]

    items = []
    for it in sorted(catalog.items.values(), key=lambda x: (x.kind, x.id)):
        stats = _zero_stats()
        suffix = _norm_suffix(it.id)
        if it.kind == 1 and suffix in _COMPONENT_STATS:
            for k, v in _COMPONENT_STATS[suffix].items():
                stats[k] = round(stats[k] + v, 4)
        else:
            for comp_id in it.recipe:
                for k, v in _COMPONENT_STATS.get(_norm_suffix(comp_id), {}).items():
                    stats[k] = round(stats[k] + v, 4)
            for pat, key, scale in _EFFECT_PATTERNS:
                if m := re.search(pat, it.text):
                    stats[key] = round(stats[key] + float(m.group(1)) * scale, 4)
        items.append({
            "id": it.id, "name": it.name, "stats": stats,
            "hook": _ITEM_HOOKS.get(suffix, "none"), "grants_trait": it.trait or None,
        })

    traits = [{
        "id": tr.id, "name": tr.name,
        "breakpoints": [{"count": int(lv.count), "team_stats": _zero_stats(), "trait_unit_stats": _zero_stats()}
                        for lv in tr.levels],
    } for tr in sorted(catalog.traits.values(), key=lambda x: x.id)]

    return {"season": catalog.season, "season_no": catalog.set_no, "units": units, "items": items, "traits": traits}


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


def _parse_units(raw_units: list[dict], catalog: Catalog) -> tuple[UnitPrediction, ...]:
    out = []
    for u in raw_units:
        found = catalog.unit(u["unit_id"])
        dmg = u["avg_damage_dealt"]
        out.append(UnitPrediction(
            slot_index=int(u["slot_index"]),
            unit_id=str(u["unit_id"]),
            name=found.name if found else str(u["unit_id"]),
            star=int(u["star"]),
            survival_rate=float(u["survival_rate"]),
            damage_dealt=float(dmg["physical"]) + float(dmg["magic"]) + float(dmg["true_dmg"]),
            damage_taken=float(u["avg_damage_taken"]),
            shield_heal=float(u["avg_shield_heal"]),
            casts=float(u["avg_casts"]),
        ))
    return tuple(out)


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

    def serialize(board: SimBoard) -> dict:
        return {
            "units": [
                {"unit_id": u.unit_id, "star": u.star, "row": u.row, "col": u.col, "items": list(u.items)}
                for u in board.units
            ],
            "augments": list(board.augments),
        }

    req = {
        "season": catalog.season,
        "stage": stage,
        "team_a": serialize(team_a),
        "team_b": serialize(team_b),
        "config": {"runs": int(runs), "seed": int(seed), "rotate_team_b": True},
    }
    rules = ruleset_json if ruleset_json is not None else catalog_ruleset_json(catalog)
    raw = json.loads(_tft_sim.simulate_json(json.dumps(req, ensure_ascii=False), rules))
    unknown = raw.get("unknown_ids", {})
    return BattlePrediction(
        runs=int(raw["runs"]),
        elapsed_ms=float(raw["elapsed_ms"]),
        win_rate=float(raw["team_a_win_rate"]),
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
        unknown_units=tuple(unknown.get("units", ())),
        unknown_items=tuple(unknown.get("items", ())),
    )
