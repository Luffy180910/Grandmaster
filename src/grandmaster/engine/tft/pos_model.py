"""云顶自动站位几何模型与战术画像：对齐 tft-sim 8×7 even-r 网格、位掩码 BFS 与 S19 站位敏感机制。"""

from __future__ import annotations

from collections import deque
from collections.abc import Sequence
from dataclasses import dataclass

from grandmaster.data.tft.model import Catalog, match_key
from grandmaster.engine.tft.battle_sim import SimBoard, SimUnit
from grandmaster.engine.tft.sim_items_traits import compile_augment, compile_item, norm_item_key
from grandmaster.engine.tft.sim_skills import compile_unit

BOARD_ROWS = 8
BOARD_COLS = 7
CELL_COUNT = BOARD_ROWS * BOARD_COLS


def local_to_global(side: str, row: int, col: int) -> tuple[int, int]:
    """将阵营局部坐标 ``(0..3, 0..6)`` 映射为 8×7 全局坐标（敌方与 sim-core 一致做 180° 旋转）。"""
    return (4 + row, col) if side == "a" else (3 - row, 6 - col)


def global_to_local(y: int, x: int) -> tuple[str, int, int]:
    return ("a", y - 4, x) if y >= 4 else ("b", 3 - y, 6 - x)


def hex_distance(y1: int, x1: int, y2: int, x2: int) -> int:
    """与 sim-core/src/hex.rs 及 sim_board.py 完全一致的 even-r 六角格距离。"""
    q1 = x1 - ((y1 + (y1 & 1)) >> 1)
    q2 = x2 - ((y2 + (y2 & 1)) >> 1)
    dq, dr = q1 - q2, y1 - y2
    ds = (-q1 - y1) - (-q2 - y2)
    return max(abs(dq), abs(dr), abs(ds))


def _build_neighbors() -> tuple[tuple[int, ...], ...]:
    out: list[tuple[int, ...]] = []
    for y in range(BOARD_ROWS):
        dirs = ((-1, 0), (-1, 1), (0, -1), (0, 1), (1, 0), (1, 1)) if (y % 2 == 0) else (
            (-1, -1), (-1, 0), (0, -1), (0, 1), (1, -1), (1, 0),
        )
        for x in range(BOARD_COLS):
            out.append(tuple(
                (y + dy) * BOARD_COLS + (x + dx)
                for dy, dx in dirs
                if 0 <= y + dy < BOARD_ROWS and 0 <= x + dx < BOARD_COLS
            ))
    return tuple(out)


def _build_dist_table() -> tuple[tuple[int, ...], ...]:
    return tuple(
        tuple(hex_distance(i // BOARD_COLS, i % BOARD_COLS, j // BOARD_COLS, j % BOARD_COLS) for j in range(CELL_COUNT))
        for i in range(CELL_COUNT)
    )


NEIGHBORS: tuple[tuple[int, ...], ...] = _build_neighbors()
DIST_TABLE: tuple[tuple[int, ...], ...] = _build_dist_table()


def cell_index(y: int, x: int) -> int:
    return y * BOARD_COLS + x


def forward_neighbors_ally(y: int, x: int) -> tuple[int, ...]:
    """己方弈子朝敌方方向（``y - 1`` 排）的相邻全局格编号。"""
    if y <= 0:
        return ()
    return tuple(nb for nb in NEIGHBORS[y * BOARD_COLS + x] if nb // BOARD_COLS == y - 1)


def bfs_steps_to_attack(start_idx: int, target_idx: int, attack_range: int, occupied_mask: int, max_steps: int = 6) -> int:
    """56 格位掩码 BFS：返回绕过障碍到达可攻击目标格的最短步数，彻底堵死返回 -1。"""
    dist_row = DIST_TABLE[target_idx]
    if dist_row[start_idx] <= attack_range:
        return 0
    visited = 1 << start_idx
    queue: deque[tuple[int, int]] = deque(((start_idx, 0),))
    while queue:
        cur, steps = queue.popleft()
        if steps >= max_steps:
            continue
        nxt = steps + 1
        for nb in NEIGHBORS[cur]:
            bit = 1 << nb
            if (visited & bit) or (occupied_mask & bit):
                continue
            if dist_row[nb] <= attack_range:
                return nxt
            visited |= bit
            queue.append((nb, nxt))
    return -1


@dataclass(frozen=True)
class UnitProfile:
    index: int
    unit_id: str
    name: str
    star: int
    cost: int
    items: tuple[str, ...]
    role: str  # main_tank | off_tank | melee_carry | ranged_carry | bait
    sim_role: str
    attack_range: int
    ehp: float
    dps: float
    has_shred_aura: bool = False
    shred_radius: int = 2
    has_gargoyle: bool = False
    has_hullcrusher: bool = False
    has_adaptive_helm: bool = False
    has_row_aura: bool = False
    has_neighbor_aura: bool = False
    has_choreographer: bool = False
    is_line_threat: bool = False
    targets_farthest: bool = False
    aoe_radius: int = 0
    has_cc: bool = False
    jumps_backline: bool = False
    allowed_rows: tuple[int, ...] = (0, 1, 2, 3)


@dataclass(frozen=True)
class BoardMechanics:
    glass_cannon: bool = False
    twin_guardians: bool = False
    find_your_center: bool = False
    hold_the_line: bool = False
    group_hug: bool = False
    choreographer_active: bool = False


def _detect_mechanics(catalog: Catalog, board: SimBoard) -> BoardMechanics:
    set_no = catalog.set_no
    glass = twin = center = hold = hug = False
    for raw_aug in board.augments:
        aug = catalog.augment(raw_aug)
        ak = match_key(aug.id if aug else raw_aug, set_no)
        comp = compile_augment(aug, set_no) if aug else None
        modes = {e.get("mode") for e in (comp.get("effects", ()) if comp else ()) if e.get("kind") == "position_condition"}
        glass = glass or ("back_row" in modes) or ("glasscannon" in ak)
        twin = twin or ("front_two_only" in modes) or ("twinguardians" in ak)
        center = center or ("front_center" in modes) or ("findyourcenter" in ak)
        hold = hold or bool(modes & {"per_front_to_back", "per_front_to_team"}) or ("holdtheline" in ak) or ("boxinglessons" in ak)
        hug = hug or ("neighbor_hug" in modes) or ("grouphug" in ak)

    choreo_units: set[str] = set()
    choreo_emblems = 0
    for u in board.units:
        cu = catalog.unit(u.unit_id)
        if cu and any(match_key(t, set_no) == "dachoreographer" for t in cu.traits):
            choreo_units.add(cu.id)
        for iid in u.items:
            it = catalog.item(iid)
            if it and it.trait and match_key(it.trait, set_no) == "dachoreographer":
                choreo_emblems += 1
    return BoardMechanics(glass, twin, center, hold, hug, (len(choreo_units) + choreo_emblems) >= 2)


def _extract_skill_flags(compiled_unit: dict, star_idx: int) -> tuple[bool, bool, int, bool, bool, float]:
    """从编译后的 skill_v2 提取直线威胁、锁最远、范围半径、强控、跳后排与技能估算爆发。"""
    sv2 = compiled_unit.get("skill_v2") or {}
    is_line = targets_far = has_cc = jumps_back = False
    aoe_rad, skill_burst = 0, 0.0

    for p in sv2.get("passives") or ():
        if p.get("kind") == "stealth_start" and p.get("jump_backline"):
            jumps_back = True
        if p.get("kind") == "periodic_pulse":
            aoe_rad = max(aoe_rad, int(p.get("radius", 0)))
            base = p.get("base") or (0.0,)
            skill_burst += float(base[min(star_idx, len(base) - 1)])

    for eff in [*(sv2.get("effects") or ()), *(sv2.get("nth_effects") or ())]:
        kind = eff.get("kind")
        if kind == "dash" and eff.get("mode") in ("best_cluster", "farthest_in_range"):
            aoe_rad = max(aoe_rad, 1)
        if kind in ("damage", "damage_over_time"):
            tgt = eff.get("target") or {}
            mode = tgt.get("mode", "")
            is_line = is_line or (mode == "line")
            targets_far = targets_far or (mode == "farthest")
            if mode in ("area_around_target", "area_around_self"):
                aoe_rad = max(aoe_rad, int(tgt.get("radius", 1)))
            elif mode == "all_enemies":
                aoe_rad = max(aoe_rad, 3)
            stuns = eff.get("stun_ticks") or ()
            if stuns and max(stuns) >= 20:
                has_cc = True
            base_arr = eff.get("base") or eff.get("total_base") or (0.0,)
            base_val = float(base_arr[min(star_idx, len(base_arr) - 1)])
            hits_arr = eff.get("hits") or (1,)
            hits_val = int(hits_arr[min(star_idx, len(hits_arr) - 1)])
            skill_burst += base_val * (max(1.0, hits_val * 0.25) if eff.get("split_damage") else min(4.0, max(1.0, hits_val * 0.5)))
    return is_line, targets_far, aoe_rad, has_cc, jumps_back, skill_burst


def _inspect_items(catalog: Catalog, item_ids: Sequence[str]) -> tuple[dict[str, float], dict[str, object]]:
    totals = {k: 0.0 for k in ("max_hp", "hp_pct", "ad_pct", "ap", "armor", "mr", "as_pct", "damage_amp", "durability", "range_bonus", "offense_count", "defense_count")}
    flags: dict[str, object] = {"shred_aura": False, "shred_radius": 2, "gargoyle": False, "hullcrusher": False, "adaptive_helm": False, "row_aura": False, "neighbor_aura": False}
    for iid in item_ids:
        it = catalog.item(iid)
        key = norm_item_key(it.id if it else iid)
        comp = compile_item(it) if it else None
        st = comp["stats"] if comp else {}
        for dst_k, src_k in (("max_hp", "max_hp"), ("hp_pct", "hp_pct"), ("ad_pct", "ad_pct"), ("ap", "ap"),
                             ("armor", "armor"), ("mr", "mr"), ("as_pct", "attack_speed_pct"),
                             ("damage_amp", "damage_amp"), ("durability", "durability"), ("range_bonus", "range_bonus")):
            totals[dst_k] += float(st.get(src_k, 0.0))
        off = float(st.get("ad_pct", 0.0)) * 100 + float(st.get("ap", 0.0)) + float(st.get("attack_speed_pct", 0.0)) * 80 + float(st.get("crit_chance", 0.0)) * 60
        defn = float(st.get("max_hp", 0.0)) / 10 + float(st.get("armor", 0.0)) + float(st.get("mr", 0.0)) + float(st.get("hp_pct", 0.0)) * 150
        if off >= defn and off > 0:
            totals["offense_count"] += 1.0
        elif defn > 0:
            totals["defense_count"] += 1.0
        for h in (comp["hooks_v2"] if comp else ()):
            hk = h.get("kind")
            if hk in ("aura_sunder", "aura_shred_zap", "periodic_burn_wound"):
                flags["shred_aura"], flags["shred_radius"] = True, max(int(flags["shred_radius"]), int(h.get("radius", 2)))
            elif hk == "stoneplate":
                flags["gargoyle"] = True
            elif hk == "isolated_bonus":
                flags["hullcrusher"] = True
            elif hk == "adaptive_helm":
                flags["adaptive_helm"] = True
            elif hk == "neighbor_aura":
                flags["row_aura" if h.get("same_row_range") else "neighbor_aura"] = True
        flags["gargoyle"] = flags["gargoyle"] or ("gargoyle" in key)
        flags["shred_aura"] = flags["shred_aura"] or ("evenshroud" in key) or ("ionicspark" in key)
        flags["hullcrusher"] = flags["hullcrusher"] or ("hullcrusher" in key)
    return totals, flags


def _allowed_rows_for(role: str, mechs: BoardMechanics, *, jumps_backline: bool, attack_range: int = 1) -> tuple[int, ...]:
    if jumps_backline:
        return (3,) if mechs.glass_cannon else (2, 3)
    if role == "main_tank":
        return (0, 1)
    if role == "off_tank":
        return (0, 1, 2) if mechs.twin_guardians else (0, 1)
    if role == "melee_carry":
        return (0, 1, 2)
    if role == "ranged_carry":
        return (3,) if mechs.glass_cannon else (2, 3)
    return (2, 3) if attack_range >= 3 else (0, 1, 2, 3)


def profile_board(catalog: Catalog, board: SimBoard) -> tuple[tuple[UnitProfile, ...], BoardMechanics, str]:
    """将 ``SimBoard`` 编译为站位引擎所需的角色/威胁/机制画像与阵容形态分类。"""
    mechs = _detect_mechanics(catalog, board)
    set_no = catalog.set_no
    prelim: list[dict] = []

    for idx, su in enumerate(board.units):
        cu = catalog.unit(su.unit_id)
        star_idx = max(0, min(2, su.star - 1))
        if cu is not None:
            comp = compile_unit(cu, set_no)
            name, cost, sim_role = cu.name, max(1, int(cu.cost)), comp["role"]
            base_hp, base_ad = float(comp["health"][star_idx]), float(comp["attack"][star_idx])
            armor, mr = float(comp["armor"]), float(comp["magic_resist"])
            atk_spd, atk_rng, mana_max = float(comp["attack_speed"]), int(comp["attack_range"]), float(comp["mana_max"] or 0.0)
            is_choreo = any(match_key(t, set_no) == "dachoreographer" for t in cu.traits)
            is_line, targets_far, aoe_rad, has_cc, jumps_back, skill_burst = _extract_skill_flags(comp, star_idx)
        else:
            name, cost, sim_role = su.unit_id, 2, "default"
            base_hp, base_ad, armor, mr, atk_spd, atk_rng, mana_max = 900.0, 60.0, 35.0, 35.0, 0.7, 1, 80.0
            is_choreo = is_line = targets_far = has_cc = jumps_back = False
            aoe_rad, skill_burst = 0, 200.0

        ist, iflags = _inspect_items(catalog, su.items)
        eff_rng = atk_rng + int(ist["range_bonus"])
        hp = (base_hp + ist["max_hp"]) * (1.0 + ist["hp_pct"])
        avg_res = 0.5 * ((armor + ist["armor"]) + (mr + ist["mr"]))
        dur = min(0.65, ist["durability"] + (0.08 if sim_role == "tank" else 0.0))
        ehp = hp * (1.0 + avg_res / 100.0) / max(0.35, 1.0 - dur)

        eff_ad, eff_as, ap_mul = base_ad * (1.0 + ist["ad_pct"]), atk_spd * (1.0 + ist["as_pct"]), 1.0 + ist["ap"] / 100.0
        cast_freq = (eff_as * 10.0 / max(30.0, mana_max)) if mana_max > 0 else 0.0
        dps = (eff_ad * eff_as + (skill_burst * ap_mul * cast_freq if mana_max > 0 else skill_burst * 0.45))
        dps *= (1.0 + ist["damage_amp"]) * (1.0 + 0.12 * len(su.items))
        prelim.append({
            "index": idx, "su": su, "name": name, "cost": cost, "sim_role": sim_role, "eff_rng": eff_rng,
            "ehp": ehp, "dps": dps, "ist": ist, "iflags": iflags, "is_choreo": is_choreo,
            "is_line": is_line, "targets_far": targets_far, "aoe_rad": aoe_rad, "has_cc": has_cc, "jumps_back": jumps_back,
        })

    if not prelim:
        return (), mechs, "balanced"

    front = [p for p in prelim if p["eff_rng"] <= 2 and not p["jumps_back"]]
    tank_pool = [p for p in front if p["sim_role"] == "tank"] or front
    main_tank_idx = (
        max(tank_pool, key=lambda p: p["ehp"] * (1.35 if p["iflags"]["gargoyle"] else 1.0) * (1.2 if p["ist"]["defense_count"] >= 1 else 1.0))["index"]
        if tank_pool else None
    )
    max_dps = max(p["dps"] for p in prelim)

    profiles: list[UnitProfile] = []
    for p in prelim:
        su: SimUnit = p["su"]
        rng, sr = p["eff_rng"], p["sim_role"]
        off_cnt, def_cnt = p["ist"]["offense_count"], p["ist"]["defense_count"]
        if p["index"] == main_tank_idx and (sr == "tank" or def_cnt >= off_cnt or len(prelim) == 1):
            role = "main_tank"
        elif p["jumps_back"]:
            role = "melee_carry"
        elif rng >= 3:
            role = "ranged_carry" if (len(su.items) > 0 or p["dps"] >= max_dps * 0.58 or sr in ("marksman", "caster")) else "bait"
        elif sr in ("fighter", "assassin") and (off_cnt > 0 or p["dps"] >= max_dps * 0.65):
            role = "melee_carry"
        elif sr == "tank" or def_cnt > 0 or p["iflags"]["shred_aura"]:
            role = "off_tank"
        elif not su.items and p["dps"] < max_dps * 0.42 and p["cost"] <= 3:
            role = "bait"
        elif rng <= 2:
            role = "off_tank" if p["ehp"] > 1400 else "melee_carry"
        else:
            role = "ranged_carry"

        profiles.append(UnitProfile(
            index=p["index"], unit_id=su.unit_id, name=p["name"], star=su.star, cost=p["cost"], items=su.items,
            role=role, sim_role=sr, attack_range=rng, ehp=p["ehp"], dps=p["dps"],
            has_shred_aura=bool(p["iflags"]["shred_aura"]), shred_radius=int(p["iflags"]["shred_radius"]),
            has_gargoyle=bool(p["iflags"]["gargoyle"]), has_hullcrusher=bool(p["iflags"]["hullcrusher"]),
            has_adaptive_helm=bool(p["iflags"]["adaptive_helm"]), has_row_aura=bool(p["iflags"]["row_aura"]),
            has_neighbor_aura=bool(p["iflags"]["neighbor_aura"]), has_choreographer=bool(p["is_choreo"]),
            is_line_threat=bool(p["is_line"]), targets_farthest=bool(p["targets_far"]), aoe_radius=int(p["aoe_rad"]),
            has_cc=bool(p["has_cc"]), jumps_backline=bool(p["jumps_back"]),
            allowed_rows=_allowed_rows_for(role, mechs, jumps_backline=p["jumps_back"], attack_range=rng),
        ))

    ranged = [u for u in profiles if u.role == "ranged_carry"]
    if not any(u.role == "bait" for u in profiles) and len(profiles) >= 5 and len(ranged) >= 2:
        weakest = min(ranged, key=lambda u: (len(u.items), u.dps))
        if not weakest.items and weakest.dps < max_dps * 0.72:
            bait_rows = (2, 3) if weakest.attack_range >= 3 else (0, 1, 2, 3)
            profiles[weakest.index] = UnitProfile(**{**weakest.__dict__, "role": "bait", "allowed_rows": bait_rows})
    return tuple(profiles), mechs, classify_archetype(profiles)


def classify_archetype(profiles: Sequence[UnitProfile]) -> str:
    """按己方输出核心的射程结构分为三类形态：远程主C阵 / 近战战士阵 / 均衡阵。"""
    ranged_dps = sum(u.dps for u in profiles if u.role == "ranged_carry")
    melee_dps = sum(u.dps for u in profiles if u.role == "melee_carry")
    total = ranged_dps + melee_dps
    if total <= 1e-6:
        return "balanced"
    ratio = melee_dps / total
    return "melee_carry" if ratio >= 0.58 else ("ranged_carry" if ratio <= 0.25 else "balanced")
