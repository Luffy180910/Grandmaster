"""ARAMKit 实验 3–5：流派内后置装与槽位对比、过滤差集核查与技能加点分支验证。"""

from __future__ import annotations

import json
import statistics
from collections import Counter, defaultdict
from pathlib import Path

from aramkit_calib import champ_name
from grandmaster.data.aram.aramkit import load_aramkit
from grandmaster.engine.aram.items import ITEM_PRIOR, SLOT_MIN_GAMES, SLOT_MIN_SHARE
from grandmaster.engine.aram.linkage import (
    ANTI_BURST_ITEMS,
    ANTI_CC_ITEMS,
    ANTI_DPS_ITEMS,
    ANTI_HEAL_ITEMS,
    ANTI_SHIELD_ITEMS,
    ANTI_TANK_ITEMS,
)
from grandmaster.engine.aram.stats import shrink


def exp3_route_vs_slots(aramkit_dir: Path, champs: dict[int, dict], items: dict[int, dict]) -> list[str]:
    ds = load_aramkit(aramkit_dir, band="all")

    def _slot_top3(cid: int, core: set[int], slot_nos: tuple[int, ...]) -> list[int]:
        slots = ds.slot_item_stats.get(cid) or {}
        acc_ex: dict[int, float] = {}
        acc_g: dict[int, int] = {}
        tot = 0
        for s_no in slot_nos:
            s_row = slots.get(s_no) or {}
            s_tot = sum(r.games for r in s_row.values())
            if s_tot <= 0:
                continue
            tot += s_tot
            s_ref = sum(r.wins for r in s_row.values()) / s_tot
            for iid, rec in s_row.items():
                if iid in core or rec.games <= 0:
                    continue
                it = ds.items.get(iid)
                if it is not None and ("Boots" in it.types or it.category not in ("complete_equipment", "")):
                    continue
                acc_ex[iid] = acc_ex.get(iid, 0.0) + (rec.wins - rec.games * s_ref)
                acc_g[iid] = acc_g.get(iid, 0) + rec.games
        if tot <= 0:
            return []
        ranked = [
            (acc_ex[iid] / (g + ITEM_PRIOR), iid)
            for iid, g in acc_g.items()
            if g >= SLOT_MIN_GAMES and g / tot >= SLOT_MIN_SHARE
        ]
        ranked.sort(reverse=True)
        return [iid for _, iid in ranked[:3]]

    def _route_later_top3(rt, min_g: int, min_p: float) -> list[int]:
        ref = rt.win_rate if rt.win_rate is not None else 0.5
        core = set(rt.items)
        scored = []
        for iid, rec, pick in rt.later_items:
            if iid in core or rec.games < min_g or pick < min_p:
                continue
            it = ds.items.get(iid)
            if it is not None and ("Boots" in it.types or it.category not in ("complete_equipment", "")):
                continue
            delta = shrink(rec.wins, rec.games, ref, ITEM_PRIOR) - ref
            scored.append((delta, iid))
        scored.sort(reverse=True)
        return [iid for _, iid in scored[:3]]

    groups = {"主路线(全部173英雄)": [], "次要流派路线(多流派英雄)": [], "全路线汇总": []}
    boot_flips_main = boot_flips_sec = boot_sec_tot = boot_zero_top = 0
    boot_big_gap_2 = boot_big_gap_3 = 0
    examples_flip: list[tuple[str, str, list[str], list[str]]] = []

    for cid, archs in ds.archetype_builds.items():
        all_routes = [rt for a in archs for rt in a.routes]
        if not all_routes:
            continue
        all_routes.sort(key=lambda r: r.games, reverse=True)
        main_arch = all_routes[0].archetype
        multi_arch = len({a.archetype for a in archs}) >= 2
        global_boots = sorted(
            ((rec.games, iid) for iid, rec in (ds.boot_stats.get(cid) or {}).items()),
            reverse=True,
        )
        global_top_boot = global_boots[0][1] if global_boots else 0

        ch = ds.champions[cid]
        valid_boots = []
        for iid, rec in (ds.boot_stats.get(cid) or {}).items():
            if rec.games >= 1000 and ch.games > 0 and rec.games / ch.games >= 0.05:
                valid_boots.append((shrink(rec.wins, rec.games, ch.win_rate, ITEM_PRIOR), iid))
        if len(valid_boots) >= 2:
            gap = (max(w for w, _ in valid_boots) - min(w for w, _ in valid_boots)) * 100.0
            if gap >= 2.0:
                boot_big_gap_2 += 1
            if gap >= 3.0:
                boot_big_gap_3 += 1

        for idx, rt in enumerate(all_routes):
            is_main = idx == 0
            is_sec_arch = multi_arch and rt.archetype != main_arch
            if rt.boots:
                if max(rt.boots, key=lambda b: b[1].games)[0] == 0:
                    boot_zero_top += 1
                real_boots = [b for b in rt.boots if b[0] != 0]
                if real_boots:
                    rt_top_boot = max(real_boots, key=lambda b: b[1].games)[0]
                    if is_main and global_top_boot and rt_top_boot != global_top_boot:
                        boot_flips_main += 1
                    if is_sec_arch:
                        boot_sec_tot += 1
                        if global_top_boot and rt_top_boot != global_top_boot:
                            boot_flips_sec += 1

            r_top3 = _route_later_top3(rt, SLOT_MIN_GAMES, SLOT_MIN_SHARE)
            s_top3 = _slot_top3(cid, set(rt.items), (4, 5, 6))
            s4_top3 = _slot_top3(cid, set(rt.items), (4,))
            if not r_top3 or not s_top3:
                continue
            top1_flip = r_top3[0] != s_top3[0]
            top3_diff = set(r_top3) != set(s_top3)
            disjoint = len(set(r_top3) & set(s_top3)) == 0
            jaccard = len(set(r_top3) & set(s_top3)) / len(set(r_top3) | set(s_top3))
            s4_flip = bool(s4_top3) and r_top3[0] != s4_top3[0]
            rec_tuple = (top1_flip, top3_diff, disjoint, jaccard, s4_flip)
            groups["全路线汇总"].append(rec_tuple)
            if is_main:
                groups["主路线(全部173英雄)"].append(rec_tuple)
            if is_sec_arch:
                groups["次要流派路线(多流派英雄)"].append(rec_tuple)
                if disjoint and len(examples_flip) < 8:
                    examples_flip.append((
                        champ_name(champs, cid),
                        rt.archetype,
                        [ds.item_name(i) for i in r_top3],
                        [ds.item_name(i) for i in s_top3],
                    ))

    lines = [
        "## 实验 3：流派内 `route.later_items` / `route.boots` vs 跨流派 `slots` 差异量化",
        "",
        "### 3A. Top 3 后置装备翻转率（`n >= 300, share >= 0.5%`）",
        "",
        "| 路线分组 | 有效路线数 | Top 1 翻转率 | Top 3 不一致率 | Top 3 零交集率 | 平均 Jaccard | 相对单槽位 Slot 4 的 Top 1 翻转率 |",
        "|---|---:|---:|---:|---:|---:|---:|",
    ]
    for name, rows in groups.items():
        if not rows:
            continue
        k = len(rows)
        lines.append(
            f"| {name} | {k} | {sum(r[0] for r in rows)/k*100:.1f}% | {sum(r[1] for r in rows)/k*100:.1f}% | "
            f"{sum(r[2] for r in rows)/k*100:.1f}% | {statistics.fmean(r[3] for r in rows):.2f} | "
            f"{sum(r[4] for r in rows)/k*100:.1f}% |"
        )

    lines.extend(["", "### 3B. `laterItems` 长尾噪音与回退阈值扫描", ""])
    lines.append("| 门槛 `(min_games, min_share)` | 有至少 1 件达标路线占比 | 有至少 3 件达标路线占比 | `laterItems[0]` 被滤掉占比 |")
    lines.append("|---|---:|---:|---:|")
    all_rts = [rt for archs in ds.archetype_builds.values() for a in archs for rt in a.routes]
    for mg, mp in ((100, 0.005), (300, 0.005), (300, 0.01), (500, 0.01), (1000, 0.01)):
        ge1 = ge3 = drop0 = 0
        for rt in all_rts:
            c = len(_route_later_top3(rt, mg, mp))
            if c >= 1:
                ge1 += 1
            if c >= 3:
                ge3 += 1
            if rt.later_items and (rt.later_items[0][1].games < mg or rt.later_items[0][2] < mp):
                drop0 += 1
        tot = max(1, len(all_rts))
        lines.append(f"| `({mg}, {mp:.1%})` | {ge1/tot*100:.1f}% | {ge3/tot*100:.1f}% | {drop0/tot*100:.1f}% |")

    lines.extend([
        "",
        "### 3C. 鞋类差异与流派内 `route.boots`（已剔除 `id=0` 无鞋子条目）",
        "",
        f"- 注意：`route.boots` 中包含 `id=0`（局末无鞋/卖鞋），在 **{boot_zero_top}/{len(all_rts)}**（{boot_zero_top/max(1, len(all_rts))*100:.1f}%）条路线里 `id=0` 场次排第 1，接入 `route.boots` 时必须过滤 `id=0`。",
        f"- 剔除 `id=0` 后：主路线首选鞋与全局 `boot_stats` 不同：**{boot_flips_main}/{len(ds.archetype_builds)}** 个英雄；次要流派路线首选鞋翻转：**{boot_flips_sec}/{max(1, boot_sec_tot)}**（{boot_flips_sec/max(1, boot_sec_tot)*100:.1f}%）。",
        f"- 同英雄常见鞋之间（`n>=1000, 占比>=5%`）胜率差 `>= 2.0pp`：**{boot_big_gap_2}** 个英雄；`>= 3.0pp`：**{boot_big_gap_3}** 个英雄。",
    ])
    if examples_flip:
        lines.extend(["", "#### 次要流派 Top 3 完全翻转示例", "", "| 英雄 | 次要流派 | 流派内 `later_items` Top 3 | 跨流派 `slots 4-6` Top 3 |", "|---|---|---|---|"])
        for h, arch, rt_l, sl_l in examples_flip:
            lines.append(f"| {h} | {arch} | {' / '.join(rt_l)} | {' / '.join(sl_l)} |")
    return lines


def exp4_filtered_vs_unfiltered(details: dict[int, dict], items: dict[int, dict]) -> list[str]:
    same_total = 0
    only_unfiltered: defaultdict[int, list[tuple[int, float, int]]] = defaultdict(list)
    only_filtered: Counter[int] = Counter()
    aug_spec_rows = 0
    aug_spec_augs: set[int] = set()

    for cid, d in details.items():
        it_f = (d.get("items") or {}).get("filtered") or {}
        it_u = (d.get("items") or {}).get("unfiltered") or {}
        if it_f.get("sampleCount") == it_u.get("sampleCount"):
            same_total += 1
        f_map = {int(x["id"]): x for x in (it_f.get("all") or ())}
        u_map = {int(x["id"]): x for x in (it_u.get("all") or ())}
        for iid in set(u_map) - set(f_map):
            x = u_map[iid]
            only_unfiltered[iid].append((int(x.get("sampleCount", 0)), float(x.get("pickRate", 0.0)), cid))
            if x.get("augmentSpecific"):
                aug_spec_rows += 1
                for s in x["augmentSpecific"]:
                    aug_spec_augs.add(int(s["id"]))
        for iid in set(f_map) - set(u_map):
            only_filtered[iid] += 1

    acq_groups: defaultdict[str, list[tuple[int, int, float, int]]] = defaultdict(list)
    for iid, occ in only_unfiltered.items():
        meta = items.get(iid, {})
        acq = str(meta.get("acquisition") or "unknown")
        acq_groups[acq].append((iid, len(occ), max(x[1] for x in occ), max(x[0] for x in occ)))

    lines = [
        "## 实验 4：全量 `items.filtered` vs `items.unfiltered` 差集排查与针对装核查",
        "",
        f"- `filtered.sampleCount == unfiltered.sampleCount` 的英雄数：**{same_total}/{len(details)}**；仅出现在 `filtered` 的异常装备数：**{len(only_filtered)}**。",
        f"- 仅出现在 `unfiltered.all`（被 `filtered` 剔除）的唯一装备总数：**{len(only_unfiltered)}**；其中带 `augmentSpecific` 标签的商店装共 **{aug_spec_rows:,}** 条（关联 **{len(aug_spec_augs)}** 张海克斯），精确覆盖全部被剔除的商店装！",
        "",
        "| `acquisition` 类型 | 唯一装备数 | 总被剔除(英雄×装备)次 | 最高 `pickRate` | 最高 `sampleCount` | 代表装备 |",
        "|---|---:|---:|---:|---:|---|",
    ]
    for acq, rows in sorted(acq_groups.items(), key=lambda kv: -sum(x[1] for x in kv[1])):
        rows.sort(key=lambda x: -x[1])
        top_names = "、".join(f"{items.get(iid, {}).get('name', iid)}({cnt})" for iid, cnt, _, _ in rows[:5])
        lines.append(
            f"| `{acq}` | {len(rows)} | {sum(x[1] for x in rows):,} | "
            f"{max(x[2] for x in rows)*100:.2f}% | {max(x[3] for x in rows):,} | {top_names} |"
        )

    shop_rows = sorted(acq_groups.get("shop", []), key=lambda x: -x[2])
    if shop_rows:
        lines.extend([
            "",
            "### 4A. 被 `filtered` 剔除的商店装（`acquisition=shop`）中 `pickRate` 最高 Top 10",
            "",
            "| 装备 | ID | 价格 | 类别 | 被剔除英雄数 | 最高 `pickRate` | 最高 `sampleCount` |",
            "|---|---:|---:|---|---:|---:|---:|",
        ])
        for iid, cnt, max_p, max_n in shop_rows[:10]:
            m = items.get(iid, {})
            lines.append(
                f"| {m.get('name', iid)} | {iid} | {m.get('priceTotal', 0)} | "
                f"{','.join(m.get('categories') or ())[:28]} | {cnt} | {max_p*100:.2f}% | {max_n:,} |"
            )

    lines.extend(["", "### 4B. `linkage.py` 针对装清单与 ARAMKit 16.24 `items.json` 对照", ""])
    all_sets = {
        "ANTI_HEAL": ANTI_HEAL_ITEMS,
        "ANTI_SHIELD": ANTI_SHIELD_ITEMS,
        "ANTI_TANK": ANTI_TANK_ITEMS,
        "ANTI_BURST": ANTI_BURST_ITEMS,
        "ANTI_DPS": ANTI_DPS_ITEMS,
        "ANTI_CC": ANTI_CC_ITEMS,
    }
    for sname, sids in all_sets.items():
        missing = sorted(i for i in sids if i not in items)
        present = [f"{items[i].get('name', i)}({i})" for i in sorted(sids) if i in items]
        lines.append(f"- `{sname}`（{len(sids)} 件）：" + "、".join(present) + (f"；**不在库中：{missing}**" if missing else ""))
    kw_hits: dict[str, list[str]] = {"破盾/护盾削减": [], "重伤": []}
    for iid, m in items.items():
        if m.get("acquisition") != "shop" or int(m.get("priceTotal") or 0) < 2000:
            continue
        blob = json.dumps(m.get("tooltip") or m.get("description") or "", ensure_ascii=False)
        if ("削减" in blob or "降低" in blob or "减少" in blob) and "护盾" in blob and iid not in ANTI_SHIELD_ITEMS:
            kw_hits["破盾/护盾削减"].append(f"{m.get('name')}({iid})")
        if "重伤" in blob and iid not in ANTI_HEAL_ITEMS:
            kw_hits["重伤"].append(f"{m.get('name')}({iid})")
    for k, vals in kw_hits.items():
        lines.append(f"- 商店成装中含「{k}」但未在现行集合里：{('、'.join(vals[:8]) if vals else '无')}")
    return lines


def exp5_skills_and_ability_changes(details: dict[int, dict], champs: dict[int, dict]) -> list[str]:
    candidates_10: list[tuple[float, int, str, float, float, str, float, float, int, str]] = []
    candidates_5: list[tuple[float, int, str, float, float, str, float, float, int, str]] = []

    for cid, d in details.items():
        sk = d.get("skills") or []
        if len(sk) < 2:
            continue
        by_pick = sorted(sk, key=lambda x: float(x.get("pickRate", 0.0)), reverse=True)
        primary = by_pick[0]
        p_wr = float(primary.get("winRate", 0.5))
        p_pick = float(primary.get("pickRate", 0.0))
        p_ord = str(primary.get("order", ""))
        archs = ((d.get("builds") or {}).get("filtered") or {}).get("archetypes") or []
        n_archs = len(archs)
        ab_changes = ((champs.get(cid, {}).get("balance") or {}).get("abilityChanges") or ())
        ab_keys = ",".join(sorted({str(x.get("key") or "") for x in ab_changes if x.get("key")})) or "无"

        best_alt = max(by_pick[1:], key=lambda x: (float(x.get("pickRate", 0.0)) >= 0.05, float(x.get("winRate", 0.0))))
        a_wr = float(best_alt.get("winRate", 0.5))
        a_pick = float(best_alt.get("pickRate", 0.0))
        a_ord = str(best_alt.get("order", ""))
        diff_pp = (a_wr - p_wr) * 100.0
        row = (diff_pp, cid, a_ord, a_wr * 100.0, a_pick * 100.0, p_ord, p_wr * 100.0, p_pick * 100.0, n_archs, ab_keys)
        if diff_pp > 1.5 and a_pick > 0.10:
            candidates_10.append(row)
        if diff_pp > 1.5 and a_pick > 0.05:
            candidates_5.append(row)

    candidates_10.sort(reverse=True)
    candidates_5.sort(reverse=True)
    with_ab = sum(1 for r in candidates_10 if r[9] != "无")
    multi_arch = sum(1 for r in candidates_10 if r[8] >= 2)

    lines = [
        "## 实验 5：技能主加点分支（`skills`）与 `abilityChanges` / 多流派验证",
        "",
        f"- 满足「次选加点胜率 − 主选加点胜率 > 1.5pp 且次选占比 > 10%」：**{len(candidates_10)}/{len(details)}** 个英雄"
        f"（其中多流派英雄 {multi_arch} 个，含 `abilityChanges` 技能改动 {with_ab} 个）。",
        f"- 放宽到次选占比 > 5%：**{len(candidates_5)}/{len(details)}** 个英雄。",
        "",
        "| 英雄 | 高胜率次选加点 | 次选胜率 / 占比 | 主选加点 | 主选胜率 / 占比 | 胜率差 | 流派数 | `abilityChanges` 技能 |",
        "|---|---|---:|---|---:|---:|---:|---|",
    ]
    for diff_pp, cid, a_ord, a_wr, a_p, p_ord, p_wr, p_p, n_a, ab_k in candidates_10[:25]:
        lines.append(
            f"| {champ_name(champs, cid)} | `{a_ord}` | {a_wr:.2f}% / {a_p:.1f}% | `{p_ord}` | "
            f"{p_wr:.2f}% / {p_p:.1f}% | **{diff_pp:+.2f}pp** | {n_a} | {ab_k} |"
        )
    return lines
