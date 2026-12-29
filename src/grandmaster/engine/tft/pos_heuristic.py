"""云顶站位 Phase 1 五维启发式评估函数 H(S)、形态回归权重与白话改动理由生成。"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

from grandmaster.engine.tft.pos_model import (
    BOARD_COLS,
    DIST_TABLE,
    NEIGHBORS,
    BoardMechanics,
    UnitProfile,
    bfs_steps_to_attack,
    cell_index,
    forward_neighbors_ally,
    local_to_global,
)

# 三种阵容形态对应的五维权重 (w_focus, w_aggro, w_path, w_safety, w_mech)
# 2026-12-29 由 tools/fit_tft_positioning.py 在 S19 真实资料 + tftstats 36 套阵容（960 组对阵内固定效应样本）
# 上通过岭回归标定；w_mech 仅在触发显式站位装备/符文时非零，保留机制权重下限 1.15。
# 400 局 CRN 留出消融结果：仅 Phase 1 +0.56%，Phase 1+2 胜率 +6.98%、净扣血 +3.11、零负优化 100%、平均 108ms。
ARCHETYPE_WEIGHTS: dict[str, tuple[float, float, float, float, float]] = {
    "ranged_carry": (1.23, 0.52, 1.08, 2.66, 1.15),
    "melee_carry": (0.50, 0.50, 1.81, 2.68, 1.15),
    "balanced": (0.56, 0.73, 1.14, 3.01, 1.15),
}


@dataclass(frozen=True)
class HeuristicBreakdown:
    focus: float
    aggro: float
    path: float
    safety: float
    mech: float
    total: float
    main_carry_idx: int = 0
    main_tank_idx: int | None = None
    tank_aggro: int = 0
    carry_exposed: int = 0
    deadlocks: int = 0
    detour_steps: int = 0
    line_col_diff: int | None = None
    shred_covered: bool = False
    bait_caught_farthest: bool = False
    mech_hits: tuple[str, ...] = ()


def _nearest_index(src_cell: int, target_cells: Sequence[int]) -> int:
    dist_row = DIST_TABLE[src_cell]
    best_i = 0
    best_d = dist_row[target_cells[0]]
    for i in range(1, len(target_cells)):
        d = dist_row[target_cells[i]]
        if d < best_d:
            best_d = d
            best_i = i
    return best_i


def evaluate_layout(
    ally_coords: Sequence[tuple[int, int]],
    ally_profiles: Sequence[UnitProfile],
    ally_mechs: BoardMechanics,
    enemy_coords: Sequence[tuple[int, int]],
    enemy_profiles: Sequence[UnitProfile],
    weights: tuple[float, float, float, float, float] | None = None,
) -> HeuristicBreakdown:
    """计算单个己方阵型面对敌方阵型的五维启发式评估得分与诊断明细。"""
    if not ally_profiles or not enemy_profiles:
        return HeuristicBreakdown(0.0, 0.0, 0.0, 0.0, 0.0, 0.0)

    w_focus, w_aggro, w_path, w_safety, w_mech = weights or ARCHETYPE_WEIGHTS["balanced"]

    ally_globals = [local_to_global("a", r, c) for r, c in ally_coords]
    enemy_globals = [local_to_global("b", r, c) for r, c in enemy_coords]
    ally_cells = [cell_index(y, x) for y, x in ally_globals]
    enemy_cells = [cell_index(y, x) for y, x in enemy_globals]

    occupied_mask = 0
    ally_mask = 0
    for ci in ally_cells:
        bit = 1 << ci
        occupied_mask |= bit
        ally_mask |= bit
    for ci in enemy_cells:
        occupied_mask |= 1 << ci

    # 1) 双方 t=0 初始仇恨锁定（跳后排单位开局隐身，不计入地面首波仇恨池）
    ally_target_idx = [_nearest_index(ac, enemy_cells) for ac in ally_cells]
    ground_ally_indices = [i for i, u in enumerate(ally_profiles) if not u.jumps_backline]
    if not ground_ally_indices:
        ground_ally_indices = list(range(len(ally_profiles)))
    ground_ally_cells = [ally_cells[i] for i in ground_ally_indices]

    aggro_count = [0] * len(ally_profiles)
    for e_i, e_prof in enumerate(enemy_profiles):
        if e_prof.jumps_backline:
            continue
        hit_local = _nearest_index(enemy_cells[e_i], ground_ally_cells)
        aggro_count[ground_ally_indices[hit_local]] += 1

    # 定位己方主 C 与主坦
    carry_pool = [i for i, u in enumerate(ally_profiles) if u.role in ("ranged_carry", "melee_carry")]
    main_carry_idx = max(carry_pool or range(len(ally_profiles)), key=lambda i: ally_profiles[i].dps)
    main_tank_idx = next((i for i, u in enumerate(ally_profiles) if u.role == "main_tank"), None)
    main_carry_tgt_cell = enemy_cells[ally_target_idx[main_carry_idx]]

    # 归一化输出权重，防止高星数值规模漂移
    max_dps = max(1.0, max(u.dps for u in ally_profiles))
    avg_enemy_ehp = max(500.0, sum(e.ehp for e in enemy_profiles) / len(enemy_profiles))

    # --- 子项 1: 同侧集火与破抗联动 (f_focus) ---
    f_focus = 0.0
    shred_covered = False
    for i, u in enumerate(ally_profiles):
        tgt_i = ally_target_idx[i]
        tgt_cell = enemy_cells[tgt_i]
        if u.role in ("ranged_carry", "melee_carry"):
            dps_w = 10.0 * (u.dps / max_dps)
            soft_ratio = min(2.2, avg_enemy_ehp / max(400.0, enemy_profiles[tgt_i].ehp))
            f_focus += dps_w * (1.2 * soft_ratio)
            if DIST_TABLE[tgt_cell][main_carry_tgt_cell] <= 1:
                f_focus += dps_w * 1.45
        if u.has_shred_aura and DIST_TABLE[ally_cells[i]][main_carry_tgt_cell] <= u.shred_radius:
            f_focus += 16.0
            shred_covered = True

    # --- 子项 2: 聚怪与前排分摊承伤 / 后排仇恨保护 (f_aggro) ---
    f_aggro = 0.0
    tank_aggro = 0
    carry_exposed = 0
    if main_tank_idx is not None:
        mt = ally_profiles[main_tank_idx]
        tank_aggro = aggro_count[main_tank_idx]
        if mt.has_gargoyle:
            f_aggro += min(tank_aggro, 5) * 7.5
            if ally_coords[main_tank_idx][0] == 0 and not ally_mechs.hold_the_line:
                front_peers = sum(1 for j, (r, _) in enumerate(ally_coords) if j != main_tank_idx and r == 0)
                f_aggro -= front_peers * 3.0
        else:
            # 无石像鬼时主坦最佳承伤区间为 2~3 人，避免单顶瞬间融化；鼓励副坦同在第一排分摊承伤并受击回蓝
            sweet = min(tank_aggro, 3)
            overload = max(0, tank_aggro - 3)
            f_aggro += sweet * (6.0 if mt.has_cc else 5.0) - overload * 3.5
            for j, u in enumerate(ally_profiles):
                if j != main_tank_idx and u.role == "off_tank":
                    if ally_coords[j][0] == 0:
                        f_aggro += 2.5
                    if 1 <= aggro_count[j] <= 2:
                        f_aggro += 3.0
    for i, u in enumerate(ally_profiles):
        if u.jumps_backline:
            continue
        k = aggro_count[i]
        if k <= 0:
            continue
        if u.role in ("ranged_carry", "melee_carry"):
            carry_exposed += k
            pen = 24.0 if u.role == "ranged_carry" else 13.0
            f_aggro -= pen * k * k
        elif u.role == "bait" and u.attack_range >= 3:
            f_aggro -= 9.0 * k

    # --- 子项 3: 防假赛寻路与走位流畅度 (f_path) ---
    f_path = 0.0
    deadlocks = 0
    detour_steps = 0
    for i, u in enumerate(ally_profiles):
        if u.attack_range > 1 or u.jumps_backline:
            continue
        tgt_cell = enemy_cells[ally_target_idx[i]]
        ideal = max(0, DIST_TABLE[ally_cells[i]][tgt_cell] - u.attack_range)
        actual = bfs_steps_to_attack(ally_cells[i], tgt_cell, u.attack_range, occupied_mask)
        priority = 2.4 if u.role == "melee_carry" else 1.0
        if actual < 0:
            deadlocks += 1
            f_path -= 55.0 * priority
        else:
            detour = max(0, actual - ideal)
            detour_steps += detour
            f_path -= detour * 8.0 * priority
        if u.role == "melee_carry" and ally_coords[i][0] > 0:
            ay, ax = ally_globals[i]
            fwd = forward_neighbors_ally(ay, ax)
            if fwd and all(occupied_mask & (1 << nb) for nb in fwd):
                f_path -= 14.0

    # --- 子项 4: 对角避险、防扎堆、边角钓鱼与刺客切入 (f_safety) ---
    f_safety = 0.0
    mc_y, mc_x = ally_globals[main_carry_idx]
    line_diffs: list[int] = []
    enemy_has_aoe = any(e.aoe_radius >= 1 for e in enemy_profiles)
    enemy_jumpers = [e_i for e_i, e in enumerate(enemy_profiles) if e.jumps_backline]
    bait_caught_farthest = False

    for e_i, e in enumerate(enemy_profiles):
        ey, ex = enemy_globals[e_i]
        if e.is_line_threat:
            cd = abs(mc_x - ex)
            line_diffs.append(cd)
            if cd >= 3:
                f_safety += 10.0
            elif cd == 0:
                f_safety -= 22.0
            elif cd == 1:
                f_safety -= 8.0
        if e.targets_farthest:
            e_cell = enemy_cells[e_i]
            farthest_i = max(range(len(ally_profiles)), key=lambda idx: DIST_TABLE[e_cell][ally_cells[idx]])
            if ally_profiles[farthest_i].role == "bait":
                f_safety += 15.0
                bait_caught_farthest = True
            elif farthest_i == main_carry_idx:
                f_safety -= 24.0

    # 后排输出防扎堆（有抱团符文时反转策略交给 f_mech）
    if not ally_mechs.group_hug:
        backliners = [i for i, u in enumerate(ally_profiles) if u.role == "ranged_carry"]
        clump_pen = 9.0 if enemy_has_aoe else 5.0
        for a_idx in range(len(backliners)):
            c1 = ally_cells[backliners[a_idx]]
            for b_idx in range(a_idx + 1, len(backliners)):
                if DIST_TABLE[c1][ally_cells[backliners[b_idx]]] <= 1:
                    f_safety -= clump_pen

    # 己方跳后排刺客对准敌方后排最高输出核心所在列
    enemy_back_carry = max(
        (i for i, e in enumerate(enemy_profiles) if e.attack_range >= 2),
        key=lambda i: enemy_profiles[i].dps,
        default=None,
    )
    for i, u in enumerate(ally_profiles):
        if u.jumps_backline and enemy_back_carry is not None:
            tx = enemy_globals[enemy_back_carry][1]
            cd = abs(ally_globals[i][1] - tx)
            f_safety += 12.0 if cd <= 1 else (-4.0 * cd)

    # 敌方跳后排刺客：如果己方后排主 C 旁边有挂件或副坦护驾加分
    if enemy_jumpers and ally_profiles[main_carry_idx].role == "ranged_carry":
        mc_cell = ally_cells[main_carry_idx]
        guard = any(
            j != main_carry_idx and ally_profiles[j].role in ("bait", "off_tank") and DIST_TABLE[mc_cell][ally_cells[j]] <= 1
            for j in range(len(ally_profiles))
        )
        f_safety += 8.0 if guard else -6.0

    # --- 子项 5: 站位敏感装备、羁绊与强化符文 (f_mech) ---
    f_mech = 0.0
    mech_hits: list[str] = []

    for i, u in enumerate(ally_profiles):
        r, c = ally_coords[i]
        ci = ally_cells[i]
        adj_allies = sum(1 for nb in NEIGHBORS[ci] if ally_mask & (1 << nb))

        if u.has_hullcrusher:
            if adj_allies == 0:
                f_mech += 24.0
                mech_hits.append("破舰者孤立触发加成")
            else:
                f_mech -= 18.0
        if u.has_adaptive_helm:
            wants_front = u.role in ("main_tank", "off_tank")
            f_mech += 8.0 if ((r <= 1) == wants_front) else -10.0
        if u.has_row_aura:
            covered = sum(
                1 for j, (rj, cj) in enumerate(ally_coords)
                if j != i and rj == r and abs(cj - c) <= 2 and ally_profiles[j].role in ("ranged_carry", "melee_carry")
            )
            f_mech += covered * 11.0
            if covered > 0:
                mech_hits.append("同排光环覆盖输出核心")
        if u.has_neighbor_aura:
            covered = sum(
                1 for j in range(len(ally_profiles))
                if j != i and DIST_TABLE[ci][ally_cells[j]] <= 1
            )
            f_mech += min(4, covered) * 6.5
        if ally_mechs.choreographer_active and u.has_choreographer:
            wants_front = u.role in ("main_tank", "off_tank")
            f_mech += 7.0 if ((r <= 1) == wants_front) else -7.0

    if ally_mechs.glass_cannon:
        ok = sum(1 for i, u in enumerate(ally_profiles) if u.role == "ranged_carry" and ally_coords[i][0] == 3)
        bad = sum(1 for i, u in enumerate(ally_profiles) if u.role == "ranged_carry" and ally_coords[i][0] != 3)
        f_mech += ok * 10.0 - bad * 24.0
        if ok > 0 and bad == 0:
            mech_hits.append("玻璃大炮输出落底排")

    if ally_mechs.twin_guardians:
        front2 = sum(1 for r, _ in ally_coords if r <= 1)
        if front2 == 2:
            f_mech += 32.0
            mech_hits.append("双生守护精准双前排")
        else:
            f_mech -= abs(front2 - 2) * 20.0

    if ally_mechs.find_your_center:
        center_idx = next((i for i, (r, c) in enumerate(ally_coords) if r == 0 and c == 3), None)
        if center_idx is not None:
            role_c = ally_profiles[center_idx].role
            f_mech += 24.0 if role_c in ("main_tank", "melee_carry") else 10.0
            if role_c in ("main_tank", "melee_carry"):
                mech_hits.append("前排核心居中触发「找到你的中心」")
        else:
            f_mech -= 18.0

    if ally_mechs.hold_the_line:
        f_mech += sum(1 for r, _ in ally_coords if r == 0) * 5.0

    if ally_mechs.group_hug:
        hug_pairs = 0
        for i in range(len(ally_cells)):
            ci = ally_cells[i]
            for j in range(i + 1, len(ally_cells)):
                if DIST_TABLE[ci][ally_cells[j]] <= 1:
                    hug_pairs += 1
        f_mech += hug_pairs * 4.5
        if hug_pairs >= 3:
            mech_hits.append("抱团邻格叠加双抗")

    total = w_focus * f_focus + w_aggro * f_aggro + w_path * f_path + w_safety * f_safety + w_mech * f_mech
    return HeuristicBreakdown(
        focus=f_focus,
        aggro=f_aggro,
        path=f_path,
        safety=f_safety,
        mech=f_mech,
        total=total,
        main_carry_idx=main_carry_idx,
        main_tank_idx=main_tank_idx,
        tank_aggro=tank_aggro,
        carry_exposed=carry_exposed,
        deadlocks=deadlocks,
        detour_steps=detour_steps,
        line_col_diff=min(line_diffs) if line_diffs else None,
        shred_covered=shred_covered,
        bait_caught_farthest=bait_caught_farthest,
        mech_hits=tuple(dict.fromkeys(mech_hits)),
    )


def explain_improvement(
    before: HeuristicBreakdown,
    after: HeuristicBreakdown,
    ally_profiles: Sequence[UnitProfile],
    before_coords: Sequence[tuple[int, int]],
    after_coords: Sequence[tuple[int, int]],
) -> str:
    """对比优化前后的启发式诊断，生成 1～3 条玩家可读的大白话站位理由。"""
    reasons: list[tuple[float, str]] = []
    mc = ally_profiles[after.main_carry_idx] if ally_profiles else None

    if after.deadlocks < before.deadlocks or after.detour_steps + 1 < before.detour_steps:
        reasons.append((after.path - before.path + 20.0, "拉开近战切入通道，减少开局绕路卡位"))

    if after.carry_exposed < before.carry_exposed:
        reasons.append((after.aggro - before.aggro + 18.0, "后置输出核心，避免开局直接吃集火"))

    if after.line_col_diff is not None and (before.line_col_diff is None or after.line_col_diff > before.line_col_diff):
        side_txt = "左侧" if after_coords[after.main_carry_idx][1] <= 2 else ("右侧" if after_coords[after.main_carry_idx][1] >= 4 else "中路")
        name_txt = mc.name if mc else "主C"
        reasons.append((after.safety - before.safety + 15.0, f"{name_txt}挪至{side_txt}避开敌方直线威胁"))

    if after.tank_aggro > before.tank_aggro and after.main_tank_idx is not None:
        mt_name = ally_profiles[after.main_tank_idx].name
        reasons.append((after.aggro - before.aggro + 10.0, f"{mt_name}顶前聚怪承伤（吸引 {after.tank_aggro} 名敌人）"))

    if after.shred_covered and not before.shred_covered:
        reasons.append((after.focus - before.focus + 12.0, "破抗前排对准主C集火侧"))
    elif after.focus - before.focus >= 6.0:
        reasons.append((after.focus - before.focus, "调整输出同侧集火，优先突破敌方软前排"))

    if after.bait_caught_farthest and not before.bait_caught_farthest:
        reasons.append((14.0, "边角挂件承接敌方最远目标技能"))

    new_mechs = [m for m in after.mech_hits if m not in before.mech_hits]
    for m in new_mechs[:1]:
        reasons.append((after.mech - before.mech + 12.0, m))

    if not reasons:
        # 兜底：若主要靠模拟阶段决出胜负，按位移最明显的核心描述
        if mc is not None and before_coords[mc.index] != after_coords[mc.index]:
            r2, c2 = after_coords[mc.index]
            side_txt = "左半区" if c2 <= 2 else ("右半区" if c2 >= 4 else "中路")
            return f"微调{mc.name}至第{r2 + 1}排{side_txt}并优化前排承伤与集火节奏"
        return "优化整体前后排承伤与技能覆盖"

    reasons.sort(key=lambda x: -x[0])
    return " · ".join(text for _, text in reasons[:3])
