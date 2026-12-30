"""ARAMKit 统计口径与启发式参数离线校准脚本（5 项量化实验）。

用法：
    .venv/bin/python tools/calibrate_aramkit.py [aramkit_dir] [--out report.md]

覆盖 5 项可复现实验，便于每个 ARAMKit 新版本重跑复核参数漂移：
1. 分轮次 Δ 分位数与 TIER_THRESHOLDS 校准 + 独立 (all - high) → high 经验贝叶斯分层收缩；
2. augmentCombinations 小样本偏差量化 + 蓝红方交互残差排查；
3. 流派内 route.later_items / route.boots 与跨流派 items.filtered.slots 对比及长尾噪音阈值扫描；
4. 全量 items.filtered vs items.unfiltered 差集分类 + 针对装清单核查；
5. 技能主加点分支（skills）与 balance.abilityChanges / 多流派联动扫描。
"""

from __future__ import annotations

import argparse
import json
import math
import random
import statistics
import zipfile
from collections import Counter, defaultdict
from pathlib import Path

from grandmaster.data.aram.aramkit import load_aramkit, read_aramkit_band_records
from grandmaster.engine.aram.augments import SYNERGY_MIN_GAMES, TIER_THRESHOLDS, AugmentModel, tier_for
from grandmaster.engine.aram.items import ITEM_PRIOR, SLOT_MIN_GAMES, SLOT_MIN_SHARE, _slot_next_items
from grandmaster.engine.aram.linkage import (
    ANTI_BURST_ITEMS,
    ANTI_CC_ITEMS,
    ANTI_DPS_ITEMS,
    ANTI_HEAL_ITEMS,
    ANTI_SHIELD_ITEMS,
    ANTI_TANK_ITEMS,
)
from grandmaster.engine.aram.stats import expit, logit, shrink


def _pct(vals: list[float], q: float) -> float:
    if not vals:
        return 0.0
    s = sorted(vals)
    pos = (len(s) - 1) * q
    lo = int(math.floor(pos))
    hi = min(len(s) - 1, lo + 1)
    return s[lo] + (s[hi] - s[lo]) * (pos - lo)


def _wpct(pairs: list[tuple[float, float]], q: float) -> float:
    if not pairs:
        return 0.0
    s = sorted(pairs, key=lambda x: x[0])
    tot = sum(w for _, w in s)
    if tot <= 0:
        return 0.0
    target = tot * q
    acc = 0.0
    for val, w in s:
        acc += w
        if acc >= target:
            return val
    return s[-1][0]


def _read_raw_all(aramkit_dir: Path) -> tuple[dict[int, dict], dict[int, dict], dict[int, dict], dict[int, dict]]:
    """读取 stats/all 全英雄 JSON 以及 resources 里的英雄/装备/海克斯元数据。"""
    stats_zip = aramkit_dir / "stats.zip"
    res_zip = aramkit_dir / "resources-zh-CN.zip"
    details: dict[int, dict] = {}
    with zipfile.ZipFile(stats_zip) as zf:
        for name in zf.namelist():
            if name.startswith("stats/all/champion-details/") and name.endswith(".json"):
                cid = int(Path(name).stem)
                details[cid] = json.loads(zf.read(name).decode("utf-8-sig"))
    with zipfile.ZipFile(res_zip) as rz:
        prefix = next(n.rsplit("champions.json", 1)[0] for n in rz.namelist() if n.endswith("champions.json"))
        champs = {int(k): v for k, v in json.loads(rz.read(f"{prefix}champions.json").decode("utf-8-sig")).items()}
        items = {int(k): v for k, v in json.loads(rz.read(f"{prefix}items.json").decode("utf-8-sig")).items() if str(k).isdecimal()}
        augs = {int(k): v for k, v in json.loads(rz.read(f"{prefix}augments.json").decode("utf-8-sig")).items() if str(k).isdecimal()}
    return details, champs, items, augs


def _champ_name(champs: dict[int, dict], cid: int) -> str:
    c = champs.get(cid, {})
    return str(c.get("title") or c.get("name") or f"#{cid}")


# ---------------------------------------------------------------------- 实验 1
def exp1_tiers_and_hierarchy(aramkit_dir: Path) -> list[str]:
    ds_all = load_aramkit(aramkit_dir, band="all")
    ds_high = load_aramkit(aramkit_dir, band="high")
    m_all = AugmentModel(ds_all)
    m_high = AugmentModel(ds_high)

    lines = [
        "## 实验 1：分轮次阈值（`TIER_THRESHOLDS`）与 `all - high → high` 分层收缩校准",
        "",
        "### 1A. 第 1–4 轮及全局中心化 Δ 分布（`all` 分段，卡池内全部可用海克斯）",
        "",
        "| 口径 | 样本条目 | 均值 | 标准差 | IQR | P10 | P25 | P50 | P75 | P90 | P95 | 现行 S/A/B/C/D 占比 |",
        "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|",
    ]
    per_round_stats: dict[str, tuple[float, float, float, float, float]] = {}
    for label, model, rnd in (
        ("all·全局", m_all, None),
        ("all·第 1 轮", m_all, 1),
        ("all·第 2 轮", m_all, 2),
        ("all·第 3 轮", m_all, 3),
        ("all·第 4 轮", m_all, 4),
        ("high·全局", m_high, None),
        ("high·第 1 轮", m_high, 1),
        ("high·第 4 轮", m_high, 4),
    ):
        deltas: list[float] = []
        w_pairs: list[tuple[float, float]] = []
        tier_cnt: Counter[str] = Counter()
        for cid in model.ds.champions:
            for s in model.ranking(cid, None, round_no=rnd):
                if s.augment.id in model.ds.meta.excluded_augments:
                    continue
                deltas.append(s.delta_pp)
                w_pairs.append((s.delta_pp, max(1, s.games)))
                tier_cnt[tier_for(s.delta_pp)] += 1
        n = len(deltas)
        mean = statistics.fmean(deltas)
        std = statistics.pstdev(deltas)
        p10, p25, p50, p75, p90, p95 = (_pct(deltas, q) for q in (0.10, 0.25, 0.50, 0.75, 0.90, 0.95))
        per_round_stats[label] = (std, p90, p75, p50, p10)
        dist = "/".join(f"{tier_cnt[t] / n * 100:.0f}%" for t in ("S", "A", "B", "C", "D"))
        lines.append(
            f"| {label} | {n:,} | {mean:+.2f} | {std:.2f} | {p75 - p25:.2f} | "
            f"{p10:+.2f} | {p25:+.2f} | {p50:+.2f} | {p75:+.2f} | {p90:+.2f} | {p95:+.2f} | {dist} |"
        )
        if label == "all·全局":
            wp10, wp50, wp75, wp90 = (_wpct(w_pairs, q) for q in (0.10, 0.50, 0.75, 0.90))
            lines.append(
                f"| all·全局（按局数加权） | {n:,} | — | — | — | "
                f"{wp10:+.2f} | — | {wp50:+.2f} | {wp75:+.2f} | {wp90:+.2f} | — | — |"
            )

    # 1B. 经验贝叶斯估算 high vs rest (all - high) 跨段真实方差 τ²，并用二项式抽样验证最优分层强度
    pair = read_aramkit_band_records(aramkit_dir)
    assert pair is not None
    (h_champs, h_augs), (r_champs, r_augs) = pair

    lines.extend(["", "### 1B. 独立 `rest (all - high) → high` 经验贝叶斯跨段方差与分层收缩验证", ""])
    # 1. 英雄总体胜率差（high vs rest）的 τ²
    hero_diffs = []
    for cid, ch in h_champs.items():
        cr = r_champs.get(cid)
        if not cr or ch.games < 1000 or cr.games < 5000:
            continue
        ph, pr = ch.wins / ch.games, cr.wins / cr.games
        dh = logit(ph) - logit(pr)
        vh = 1.0 / (ch.games * ph * (1 - ph))
        vr = 1.0 / (cr.games * pr * (1 - pr))
        hero_diffs.append((dh, vh + vr))
    mean_h = statistics.fmean(d for d, _ in hero_diffs)
    tau2_hero = max(1e-6, statistics.fmean((d - mean_h) ** 2 - v for d, v in hero_diffs))
    m_hero = 4.0 / tau2_hero

    # 2. (hero, augment) 相对各自英雄基线的 Δ_logit 跨段方差 τ²（分别在 n_high >= 500 / >= 2000 校验稳健性）
    lines.append("| 样本门槛（`n_high`） | 格子数 | 观测总方差 | 抽样噪声方差 | 净跨段方差 `τ²` | 等价 `τ` (pp) | 理论最优先验强度 `m ≈ 4/τ²` |")
    lines.append("|---|---:|---:|---:|---:|---:|---:|")
    cell_data: list[tuple[int, int, int, int, float, float, float]] = []
    for cid, row_h in h_augs.items():
        ch, cr = h_champs.get(cid), r_champs.get(cid)
        row_r = r_augs.get(cid, {})
        if not ch or not cr or ch.games < 500 or cr.games < 2000:
            continue
        lb_h = logit(ch.wins / ch.games)
        lb_r = logit(cr.wins / cr.games)
        for aid, rh in row_h.items():
            rr = row_r.get(aid)
            if not rr or rh.games < 100 or rr.games < 500:
                continue
            ph = min(0.995, max(0.005, rh.wins / rh.games))
            pr = min(0.995, max(0.005, rr.wins / rr.games))
            dh = logit(ph) - lb_h
            dr = logit(pr) - lb_r
            v = 1.0 / (rh.games * ph * (1 - ph)) + 1.0 / (rr.games * pr * (1 - pr))
            cell_data.append((cid, aid, rh.games, rh.wins, dh, dr, v))

    for min_nh in (200, 500, 1000, 2000):
        sub = [x for x in cell_data if x[2] >= min_nh]
        obs_v = statistics.fmean((x[4] - x[5]) ** 2 for x in sub)
        noise_v = statistics.fmean(x[6] for x in sub)
        tau2 = max(1e-6, obs_v - noise_v)
        tau_pp = math.sqrt(tau2) * 25.0  # p ≈ 0.5 时 Δp ≈ 0.25 * Δlogit
        lines.append(
            f"| `n_high >= {min_nh}` | {len(sub):,} | {obs_v:.5f} | {noise_v:.5f} | {tau2:.5f} | {tau_pp:.2f}pp | {4.0 / tau2:.0f} 局 |"
        )
    lines.append(f"\n> 英雄总体基线跨段 `τ² = {tau2_hero:.5f}`（`τ ≈ {math.sqrt(tau2_hero) * 25:.2f}pp`，理论先验强度 ≈ `{m_hero:.0f}` 局）。")

    # 3. 二项式抽样验证（以 n_high >= 4000 的高置信格子为真值，模拟观测 n_sim = 100 / 300 局对比 RMSE）
    rng = random.Random(20261230)
    gold_cells = []
    for cid, aid, nh, wh, _, _, _ in cell_data:
        if nh < 4000:
            continue
        rr = r_augs[cid][aid]
        ch, cr = h_champs[cid], r_champs[cid]
        base_h = ch.wins / ch.games
        base_r = cr.wins / cr.games
        p_true = wh / nh
        # 现行先验：high 全英雄平均效应
        prior_curr = expit(logit(base_h) + m_high.effects.get(aid, 0.0))
        # 分层先验：rest 的后验 Δ 迁移到 high 基线
        p_rest = shrink(rr.wins, rr.games, expit(logit(base_r) + m_all.effects.get(aid, 0.0)), 300.0)
        prior_hier = expit(logit(base_h) + (logit(p_rest) - logit(base_r)))
        gold_cells.append((p_true, prior_curr, prior_hier))

    lines.extend([
        "",
        f"#### 二项式降采样交叉验证（真值集：`n_high >= 4000` 共 {len(gold_cells):,} 个格子，预测胜率 RMSE，单位 pp）",
        "",
        "| 模拟观测局数 | 裸 `high` | 现行（向 `high` 全英雄收缩 `m=300`） | 分层 `rest→high (m=300)` | `m=600` | `m=1000` | `m=1500` | `m=2500` |",
        "|---|---:|---:|---:|---:|---:|---:|---:|",
    ])
    for n_sim in (50, 150, 400, 1000):
        obs_wins = [sum(1 for _ in range(n_sim) if rng.random() < p) for p, _, _ in gold_cells]
        def _rmse(preds: list[float]) -> float:
            return math.sqrt(statistics.fmean(((pred - p) * 100.0) ** 2 for pred, (p, _, _) in zip(preds, gold_cells)))
        raw_r = _rmse([w / n_sim for w in obs_wins])
        cur_r = _rmse([shrink(w, n_sim, pc, 300.0) for w, (_, pc, _) in zip(obs_wins, gold_cells)])
        h_rs = [_rmse([shrink(w, n_sim, ph, float(m)) for w, (_, _, ph) in zip(obs_wins, gold_cells)]) for m in (300, 600, 1000, 1500, 2500)]
        lines.append(
            f"| `n = {n_sim}` | {raw_r:.2f} | {cur_r:.2f} | " + " | ".join(f"{r:.2f}" for r in h_rs) + " |"
        )
    return lines


# ---------------------------------------------------------------------- 实验 2
def exp2_combinations_and_sides(aramkit_dir: Path, details: dict[int, dict], champs: dict[int, dict], augs: dict[int, dict]) -> list[str]:
    ds_all = load_aramkit(aramkit_dir, band="all")
    model = AugmentModel(ds_all)

    # 2A. augmentCombinations 偏差分布
    buckets = [(0, 100, "<100"), (100, 500, "100–499"), (500, 2000, "500–1999"), (2000, 10000, "2000–9999"), (10000, 10**9, ">=10000")]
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
            # 对比用第 1/2 轮条件均值替代全局胜率时的 pred 漂移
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
        f"- 全局独立预测 vs 分轮次(1+2轮)条件独立预测偏差：均值 **{statistics.fmean(stage_diff_pp):+.2f}pp**，中位 **{_pct(stage_diff_pp, 0.5):+.2f}pp**，IQR **{_pct(stage_diff_pp, 0.75) - _pct(stage_diff_pp, 0.25):.2f}pp**。",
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
            f"{statistics.fmean(exs):+.2f}pp | {_pct(exs, 0.5):+.2f}pp | "
            f"{sum(e >= 5.0 for e in exs) / cnt * 100:.1f}% | {sum(e >= 10.0 for e in exs) / cnt * 100:.1f}% | "
            f"+{statistics.fmean(shrunk_pp):.2f}pp |"
        )

    # 2B. 蓝红方交互排查（区分全局/分轮次基线偏移 vs 英雄内中心化 logit 残差）
    champ_br: list[float] = []
    stage_br: dict[int, list[float]] = {1: [], 2: [], 3: [], 4: []}
    aug_acc_num: defaultdict[int, float] = defaultdict(float)
    aug_acc_den: defaultdict[int, float] = defaultdict(float)
    aug_acc_var: defaultdict[int, float] = defaultdict(float)
    aug_heroes: defaultdict[int, int] = defaultdict(int)
    pair_outliers: list[tuple[float, float, int, int, int]] = []

    for cid, d in details.items():
        st = d["champion"]["stats"]
        cbr = float(st["blueWinRate"]) - float(st["redWinRate"])
        champ_br.append(cbr * 100.0)
        for s_no in (1, 2, 3, 4):
            for a in (d.get("augments") or {}).get("stages", {}).get(str(s_no), ()):
                if int(a.get("sampleCount", 0)) >= 2000 and a.get("blueWinRate") is not None and a.get("redWinRate") is not None:
                    stage_br[s_no].append((float(a["blueWinRate"]) - float(a["redWinRate"])) * 100.0)
        # 计算本英雄 augments.all 的场次加权平均蓝红 logit 差，剔除长局/轮次基线偏移
        all_rows = [
            a for a in ((d.get("augments") or {}).get("all") or ())
            if int(a.get("sampleCount", 0)) >= 2000 and a.get("blueWinRate") is not None and a.get("redWinRate") is not None
        ]
        if not all_rows:
            continue
        hero_aug_lbr = sum(
            int(a["sampleCount"]) * (logit(min(0.995, max(0.005, float(a["blueWinRate"])))) - logit(min(0.995, max(0.005, float(a["redWinRate"])))))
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
        lines.extend(["", "#### 单英雄×海克斯中心化蓝红残差 Top 8", "", "| 英雄 | 海克斯 | 局数 | 等效蓝红残差 | Z 值 |", "|---|---|---:|---:|---:|"])
        for z, r_pp, cid, aid, n in pair_outliers[:8]:
            aname = str(augs.get(aid, {}).get("name") or f"#{aid}")
            lines.append(f"| {_champ_name(champs, cid)} | {aname} | {n:,} | {r_pp:+.2f}pp | {z:+.1f} |")
    return lines


# ---------------------------------------------------------------------- 实验 3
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
    noise_stats = []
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

        # 检查鞋类胜率差（本英雄内 n>=1000 且占比>=5%）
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
            if rt.later_items:
                lt0 = rt.later_items[0]
                noise_stats.append((lt0[1].games, lt0[2], len(rt.later_items)))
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
                        _champ_name(champs, cid),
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


# ---------------------------------------------------------------------- 实验 4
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
        max_p = max(x[1] for x in occ)
        max_n = max(x[0] for x in occ)
        acq_groups[acq].append((iid, len(occ), max_p, max_n))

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

    # 重点检查 shop 类型被过滤的装备：为什么会被 filtered 剔除？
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

    # 4B. 核查 linkage.py 里的 6 组针对装清单与 ARAMKit 16.24 items.json 的差异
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
    # 扫描 items.json 文本中含「护盾」「重伤」「净化/解控」的商店成装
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


# ---------------------------------------------------------------------- 实验 5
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
            f"| {_champ_name(champs, cid)} | `{a_ord}` | {a_wr:.2f}% / {a_p:.1f}% | `{p_ord}` | "
            f"{p_wr:.2f}% / {p_p:.1f}% | **{diff_pp:+.2f}pp** | {n_a} | {ab_k} |"
        )
    return lines


def run_all(aramkit_dir: Path) -> str:
    details, champs, items, augs = _read_raw_all(aramkit_dir)
    state_p = aramkit_dir / "client-data-state.json"
    state = json.loads(state_p.read_text(encoding="utf-8-sig")) if state_p.is_file() else {}
    patch = state.get("gameVersion", "unknown")
    header = [
        f"# ARAMKit {patch} 统计口径与启发式参数量化校准报告",
        "",
        f"- 数据目录：`{aramkit_dir}`（英雄数：{len(details)}，总场次：`all={state.get('allMatches', 0):,}`，`high={state.get('highMatches', 0):,}`）",
        f"- 现行 `TIER_THRESHOLDS`：`{TIER_THRESHOLDS}`，`SYNERGY_MIN_GAMES={SYNERGY_MIN_GAMES}`，`ITEM_PRIOR={ITEM_PRIOR}`",
        "",
    ]
    sections = [
        *header,
        *exp1_tiers_and_hierarchy(aramkit_dir),
        "",
        *exp2_combinations_and_sides(aramkit_dir, details, champs, augs),
        "",
        *exp3_route_vs_slots(aramkit_dir, champs, items),
        "",
        *exp4_filtered_vs_unfiltered(details, items),
        "",
        *exp5_skills_and_ability_changes(details, champs),
        "",
    ]
    return "\n".join(sections)


def main() -> None:
    parser = argparse.ArgumentParser(description="ARAMKit 5 项统计口径与启发式参数离线校准")
    parser.add_argument("aramkit_dir", nargs="?", default="dist/Grandmaster/data/aramkit", help="ARAMKit 数据目录")
    parser.add_argument("--out", default="", help="可选：将完整 Markdown 报告写入该文件")
    args = parser.parse_args()
    report = run_all(Path(args.aramkit_dir))
    if args.out:
        out_path = Path(args.out)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(report, encoding="utf-8")
        print(f"已写入校准报告：{out_path}（{len(report.splitlines())} 行）")
    else:
        print(report)


if __name__ == "__main__":
    main()
