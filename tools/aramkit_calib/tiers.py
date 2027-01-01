"""ARAMKit 实验 1：分轮次阈值（TIER_THRESHOLDS）与 all - high → high 经验贝叶斯分层收缩校准。"""

from __future__ import annotations

import math
import random
import statistics
from collections import Counter
from pathlib import Path

from aramkit_calib import pct, wpct
from grandmaster.data.aram.aramkit import load_aramkit, read_aramkit_band_records
from grandmaster.engine.aram.augments import AugmentModel, tier_for
from grandmaster.engine.aram.stats import expit, logit, shrink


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
        p10, p25, p50, p75, p90, p95 = (pct(deltas, q) for q in (0.10, 0.25, 0.50, 0.75, 0.90, 0.95))
        dist = "/".join(f"{tier_cnt[t] / n * 100:.0f}%" for t in ("S", "A", "B", "C", "D"))
        lines.append(
            f"| {label} | {n:,} | {mean:+.2f} | {std:.2f} | {p75 - p25:.2f} | "
            f"{p10:+.2f} | {p25:+.2f} | {p50:+.2f} | {p75:+.2f} | {p90:+.2f} | {p95:+.2f} | {dist} |"
        )
        if label == "all·全局":
            wp10, wp50, wp75, wp90 = (wpct(w_pairs, q) for q in (0.10, 0.50, 0.75, 0.90))
            lines.append(
                f"| all·全局（按局数加权） | {n:,} | — | — | — | "
                f"{wp10:+.2f} | — | {wp50:+.2f} | {wp75:+.2f} | {wp90:+.2f} | — | — |"
            )

    pair = read_aramkit_band_records(aramkit_dir)
    assert pair is not None
    (h_champs, h_augs), (r_champs, r_augs) = pair

    lines.extend(["", "### 1B. 独立 `rest (all - high) → high` 经验贝叶斯跨段方差与分层收缩验证", ""])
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
        tau_pp = math.sqrt(tau2) * 25.0
        lines.append(
            f"| `n_high >= {min_nh}` | {len(sub):,} | {obs_v:.5f} | {noise_v:.5f} | "
            f"{tau2:.5f} | {tau_pp:.2f}pp | {4.0 / tau2:.0f} 局 |"
        )
    lines.append(f"\n> 英雄总体基线跨段 `τ² = {tau2_hero:.5f}`（`τ ≈ {math.sqrt(tau2_hero) * 25:.2f}pp`，理论先验强度 ≈ `{m_hero:.0f}` 局）。")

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
        prior_curr = expit(logit(base_h) + m_high.effects.get(aid, 0.0))
        p_rest = shrink(rr.wins, rr.games, expit(logit(base_r) + m_all.effects.get(aid, 0.0)), 300.0)
        prior_hier = expit(logit(base_h) + (logit(p_rest) - logit(base_r)))
        gold_cells.append((p_true, prior_curr, prior_hier))

    def _rmse(preds: list[float]) -> float:
        return math.sqrt(statistics.fmean(((pred - p) * 100.0) ** 2 for pred, (p, _, _) in zip(preds, gold_cells)))

    lines.extend([
        "",
        f"#### 二项式降采样交叉验证（真值集：`n_high >= 4000` 共 {len(gold_cells):,} 个格子，预测胜率 RMSE，单位 pp）",
        "",
        "| 模拟观测局数 | 裸 `high` | 现行（向 `high` 全英雄收缩 `m=300`） | 分层 `rest→high (m=300)` | `m=600` | `m=1000` | `m=1500` | `m=2500` |",
        "|---|---:|---:|---:|---:|---:|---:|---:|",
    ])
    for n_sim in (50, 150, 400, 1000):
        obs_wins = [sum(1 for _ in range(n_sim) if rng.random() < p) for p, _, _ in gold_cells]
        raw_r = _rmse([w / n_sim for w in obs_wins])
        cur_r = _rmse([shrink(w, n_sim, pc, 300.0) for w, (_, pc, _) in zip(obs_wins, gold_cells)])
        h_rs = [
            _rmse([shrink(w, n_sim, ph, float(m)) for w, (_, _, ph) in zip(obs_wins, gold_cells)])
            for m in (300, 600, 1000, 1500, 2500)
        ]
        lines.append(f"| `n = {n_sim}` | {raw_r:.2f} | {cur_r:.2f} | " + " | ".join(f"{r:.2f}" for r in h_rs) + " |")
    return lines
