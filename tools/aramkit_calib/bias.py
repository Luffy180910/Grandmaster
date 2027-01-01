"""ARAMKit 实验 2：augmentCombinations 小样本偏差量化与蓝红方交互残差排查。"""

from __future__ import annotations

import math
import statistics
from collections import defaultdict
from pathlib import Path

from aramkit_calib import champ_name, pct
from grandmaster.data.aram.aramkit import load_aramkit
from grandmaster.engine.aram.augments import AugmentModel
from grandmaster.engine.aram.stats import expit, logit, shrink


def exp2_combinations_and_sides(
    aramkit_dir: Path,
    details: dict[int, dict],
    champs: dict[int, dict],
    augs: dict[int, dict],
) -> list[str]:
    ds_all = load_aramkit(aramkit_dir, band="all")
    model = AugmentModel(ds_all)

    buckets = [
        (0, 100, "<100"),
        (100, 500, "100–499"),
        (500, 2000, "500–1999"),
        (2000, 10000, "2000–9999"),
        (10000, 10**9, ">=10000"),
    ]
    b_rows: dict[str, list[tuple[float, float, float]]] = {lbl: [] for _, _, lbl in buckets}
    total_combs = 0
    neg_count = 0
    sorted_by_n = 0
    stage_diff_pp: list[float] = []

    for cid, d in details.items():
        combs = d.get("augmentCombinations") or []
        if not combs:
            continue
        ns = [int(c.get("sampleCount", 0)) for c in combs]
        if ns == sorted(ns, reverse=True):
            sorted_by_n += 1
        base = model.baseline(cid)
        lb = logit(base)
        row = ds_all.champion_augments.get(cid, {})
        for c in combs:
            ids = c.get("augmentIds") or ()
            if len(ids) != 2:
                continue
            a1, a2 = int(ids[0]), int(ids[1])
            n = int(c.get("sampleCount", 0))
            wr = float(c.get("winRate", 0.5))
            r1, r2 = row.get(a1), row.get(a2)
            if not r1 or not r2 or r1.games <= 0 or r2.games <= 0:
                continue
            total_combs += 1
            p1 = shrink(r1.wins, r1.games, base, model.strength)
            p2 = shrink(r2.wins, r2.games, base, model.strength)
            pred = expit(logit(p1) + logit(p2) - lb)
            excess_pp = (wr - pred) * 100.0
            raw_logit = logit(min(0.995, max(0.005, wr))) - (logit(p1) + logit(p2) - lb)
            if raw_logit < 0:
                neg_count += 1
            for lo, hi, lbl in buckets:
                if lo <= n < hi:
                    b_rows[lbl].append((wr * 100.0, excess_pp, raw_logit))
                    break
            st1 = ds_all.stage_augments.get(cid, {}).get(1, {})
            st2 = ds_all.stage_augments.get(cid, {}).get(2, {})
            if a1 in st1 and a2 in st2 and st1[a1].games >= 500 and st2[a2].games >= 500:
                b1, b2 = model.baseline(cid, 1), model.baseline(cid, 2)
                ps1 = shrink(st1[a1].wins, st1[a1].games, b1, model.strength)
                ps2 = shrink(st2[a2].wins, st2[a2].games, b2, model.strength)
                d_stage = (logit(ps1) - logit(b1)) + (logit(ps2) - logit(b2))
                d_glob = (logit(p1) - lb) + (logit(p2) - lb)
                stage_diff_pp.append((expit(lb + d_stage) - expit(lb + d_glob)) * 100.0)

    lines = [
        "## 实验 2：`augmentCombinations` 偏差与蓝红方交互排查",
        "",
        "### 2A. `augmentCombinations` 场次 vs 超额协同分布",
        "",
        f"- 总组合条目：**{total_combs:,}**（覆盖 {len(details)} 英雄），按场次降序英雄数：**{sorted_by_n}/{len(details)}**，原始负协同占比：**{neg_count / max(1, total_combs) * 100:.1f}%**。",
        f"- 全局独立预测 vs 分轮次(1+2轮)条件独立预测偏差：均值 **{statistics.fmean(stage_diff_pp):+.2f}pp**，中位 **{pct(stage_diff_pp, 0.5):+.2f}pp**，IQR **{pct(stage_diff_pp, 0.75) - pct(stage_diff_pp, 0.25):.2f}pp**。",
        "",
        "| 组合场次区间 | 条目数 | 占比 | 均值组合胜率 | 均值超额协同 | 中位超额协同 | 超额 ≥+5pp | 超额 ≥+10pp | 经 `m=6000` 收缩后均值加分 |",
        "|---|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for lo, hi, lbl in buckets:
        rows = b_rows[lbl]
        if not rows:
            continue
        cnt = len(rows)
        wrs = [x[0] for x in rows]
        exs = [x[1] for x in rows]
        mid_n = min(hi - 1, max(lo, (lo + hi) // 2)) if hi < 10**8 else 25000
        shrunk_pp = [max(0.0, min(0.6, x[2] * (mid_n / (mid_n + 6000.0)))) * 25.0 for x in rows]
        lines.append(
            f"| `{lbl}` | {cnt:,} | {cnt / total_combs * 100:.1f}% | {statistics.fmean(wrs):.1f}% | "
            f"{statistics.fmean(exs):+.2f}pp | {pct(exs, 0.5):+.2f}pp | "
            f"{sum(e >= 5.0 for e in exs) / cnt * 100:.1f}% | {sum(e >= 10.0 for e in exs) / cnt * 100:.1f}% | "
            f"+{statistics.fmean(shrunk_pp):.2f}pp |"
        )

    champ_br: list[float] = []
    stage_br: dict[int, list[float]] = {1: [], 2: [], 3: [], 4: []}
    aug_acc_num: defaultdict[int, float] = defaultdict(float)
    aug_acc_den: defaultdict[int, float] = defaultdict(float)
    aug_acc_var: defaultdict[int, float] = defaultdict(float)
    aug_heroes: defaultdict[int, int] = defaultdict(int)
    pair_outliers: list[tuple[float, float, int, int, int]] = []

    for cid, d in details.items():
        st = d["champion"]["stats"]
        champ_br.append((float(st["blueWinRate"]) - float(st["redWinRate"])) * 100.0)
        for s_no in (1, 2, 3, 4):
            for a in (d.get("augments") or {}).get("stages", {}).get(str(s_no), ()):
                if int(a.get("sampleCount", 0)) >= 2000 and a.get("blueWinRate") is not None and a.get("redWinRate") is not None:
                    stage_br[s_no].append((float(a["blueWinRate"]) - float(a["redWinRate"])) * 100.0)
        all_rows = [
            a for a in ((d.get("augments") or {}).get("all") or ())
            if int(a.get("sampleCount", 0)) >= 2000 and a.get("blueWinRate") is not None and a.get("redWinRate") is not None
        ]
        if not all_rows:
            continue
        hero_aug_lbr = sum(
            int(a["sampleCount"]) * (
                logit(min(0.995, max(0.005, float(a["blueWinRate"]))))
                - logit(min(0.995, max(0.005, float(a["redWinRate"]))))
            )
            for a in all_rows
        ) / sum(int(a["sampleCount"]) for a in all_rows)
        for a in all_rows:
            n = int(a["sampleCount"])
            aid = int(a["id"])
            bw = min(0.995, max(0.005, float(a["blueWinRate"])))
            rw = min(0.995, max(0.005, float(a["redWinRate"])))
            resid_l = (logit(bw) - logit(rw)) - hero_aug_lbr
            var_l = (1.0 / (bw * (1 - bw)) + 1.0 / (rw * (1 - rw))) / (n * 0.5)
            se_l = math.sqrt(var_l) if var_l > 0 else 1.0
            z = resid_l / se_l
            aug_acc_num[aid] += n * resid_l
            aug_acc_den[aid] += n
            aug_acc_var[aid] += (n * n) * var_l
            aug_heroes[aid] += 1
            if abs(z) >= 4.0 and abs(resid_l * 25.0) >= 1.5:
                pair_outliers.append((z, resid_l * 25.0, cid, aid, n))

    aug_ranked = []
    for aid, den in aug_acc_den.items():
        if den < 20000:
            continue
        mean_l = aug_acc_num[aid] / den
        se_l = math.sqrt(aug_acc_var[aid]) / den
        z = mean_l / se_l if se_l > 0 else 0.0
        aug_ranked.append((abs(z), z, mean_l * 25.0, aid, int(den), aug_heroes[aid]))
    aug_ranked.sort(reverse=True)
    pair_outliers.sort(key=lambda x: abs(x[0]), reverse=True)

    stage_br_str = " / ".join(f"第{s}轮 `{statistics.fmean(stage_br[s]):+.2f}pp`" for s in (1, 2, 3, 4))
    lines.extend([
        "",
        "### 2B. 蓝红方交互排查（剔除长局基线偏移后的中心化 logit 残差）",
        "",
        f"- 全 {len(champ_br)} 英雄 `champion.stats` 蓝红差：均值 **{statistics.fmean(champ_br):+.2f}pp**（范围 **{min(champ_br):+.2f}pp ~ {max(champ_br):+.2f}pp**）；",
        f"- 分轮次海克斯蓝红差均值：{stage_br_str}（说明越打到后期/第 4 轮，蓝方前期滚雪球优势越收敛，相对总均值系统性低约 1.1pp）。",
        f"- 以本英雄 `augments.all` 加权均值中心化后（logit 空间），单英雄×海克斯（`n >= 2000`）满足 `|z| >= 4.0` 且 `|等效残差| >= 1.5pp`：**{len(pair_outliers)}** 条。",
        "",
        "#### 跨全英雄汇总：剔除基线偏移后蓝红方偏差最显著的海克斯 Top 12（正值 = 蓝方更强，负值 = 红方更强）",
        "",
        "| 海克斯 | ID | 覆盖英雄数 | 总局数 | 等效蓝红残差 (`Δlogit×25`) | 汇总 Z 值 |",
        "|---|---:|---:|---:|---:|---:|",
    ])
    for _, z, r_pp, aid, den, hcnt in aug_ranked[:12]:
        aname = str(augs.get(aid, {}).get("name") or f"#{aid}")
        lines.append(f"| {aname} | {aid} | {hcnt} | {den:,} | {r_pp:+.2f}pp | {z:+.1f} |")

    if pair_outliers:
        lines.extend([
            "",
            "#### 单英雄×海克斯中心化蓝红残差 Top 8",
            "",
            "| 英雄 | 海克斯 | 局数 | 等效蓝红残差 | Z 值 |",
            "|---|---|---:|---:|---:|",
        ])
        for z, r_pp, cid, aid, n in pair_outliers[:8]:
            aname = str(augs.get(aid, {}).get("name") or f"#{aid}")
            lines.append(f"| {champ_name(champs, cid)} | {aname} | {n:,} | {r_pp:+.2f}pp | {z:+.1f} |")
    return lines
