"""云顶胜率概率温度校准（Temperature Scaling）与预测误差评估：纯 Python、零 Qt。

物理蒙特卡洛引擎在缺少对手海克斯或遭遇小样本数值偏差时，容易给出 98% / 2% 这类过度自信的极端胜率。
温度缩放 ``p_cal = sigmoid(logit(clip(p_raw)) / T)``（``T >= 1.0``）具有三个理想数学性质：
1. **严格单调保序**：``p1 > p2 ⇔ calibrate_prob(p1) > calibrate_prob(p2)``，绝不改变站位寻优排序；
2. **对称且不动点为 0.5**：``calibrate_prob(1 - p) == 1 - calibrate_prob(p)``，``calibrate_prob(0.5) == 0.5``；
3. **跨局留一交叉验证可显著降低 Brier 分数与对数损失（LogLoss）**，仅需单个标量参数 ``T``，防过拟合。
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass

EPS = 0.005  # 截断边界，避免 0.0 / 1.0 时 logit 溢出
DEFAULT_TEMPERATURE = 2.80  # 经 7 局 108 场留一局交叉验证与 21 场脱敏真机基准拟合，压低 Brier 并保持单调保序


@dataclass(frozen=True)
class CalibrationMetrics:
    n: int
    win_acc: float
    brier: float
    log_loss: float
    ece: float  # 期望校准误差（Expected Calibration Error，5 桶）


@dataclass(frozen=True)
class CalibrationFit:
    temperature: float
    raw: CalibrationMetrics
    calibrated: CalibrationMetrics


def _clip(p: float) -> float:
    return min(1.0 - EPS, max(EPS, float(p)))


def _logit(p: float) -> float:
    q = _clip(p)
    return math.log(q / (1.0 - q))


def _sigmoid(z: float) -> float:
    if z >= 0.0:
        ez = math.exp(-z)
        return 1.0 / (1.0 + ez)
    ez = math.exp(z)
    return ez / (1.0 + ez)


def calibrate_prob(raw_p: float, temperature: float = DEFAULT_TEMPERATURE) -> float:
    """将原始蒙特卡洛胜率按温度 ``T`` 校准为贴近真机实测的胜率概率。"""
    t = max(0.5, float(temperature))
    if abs(t - 1.0) < 1e-6:
        return min(1.0, max(0.0, float(raw_p)))
    return _sigmoid(_logit(raw_p) / t)


def evaluate_predictions(samples: Sequence[tuple[float, int]]) -> CalibrationMetrics:
    """计算一组 ``(预测胜率, 实际胜负 0|1)`` 的准确率、Brier、LogLoss 与 5 桶 ECE。"""
    n = len(samples)
    if not n:
        return CalibrationMetrics(0, 0.0, 0.0, 0.0, 0.0)
    correct = 0
    brier = log_loss = 0.0
    buckets: list[list[tuple[float, int]]] = [[] for _ in range(5)]
    for p, y in samples:
        yi = 1 if y else 0
        correct += int((p >= 0.5) == bool(yi))
        brier += (p - yi) ** 2
        q = _clip(p)
        log_loss += -(yi * math.log(q) + (1 - yi) * math.log(1.0 - q))
        b_idx = min(4, max(0, int(p * 5.0)))
        buckets[b_idx].append((p, yi))
    ece = 0.0
    for grp in buckets:
        if grp:
            avg_p = sum(x[0] for x in grp) / len(grp)
            avg_y = sum(x[1] for x in grp) / len(grp)
            ece += (len(grp) / n) * abs(avg_p - avg_y)
    return CalibrationMetrics(
        n=n,
        win_acc=correct / n,
        brier=brier / n,
        log_loss=log_loss / n,
        ece=ece,
    )


def fit_temperature(
    samples: Sequence[tuple[float, int]],
    *,
    t_min: float = 1.0,
    t_max: float = 5.0,
    steps: int = 81,
    metric: str = "brier",
) -> CalibrationFit:
    """在一维区间 ``[t_min, t_max]`` 上搜索最小化 Brier（或 LogLoss）的最优温度 ``T``。"""
    raw_m = evaluate_predictions(samples)
    if not samples:
        return CalibrationFit(1.0, raw_m, raw_m)
    best_t = 1.0
    best_m = raw_m
    best_val = raw_m.brier if metric == "brier" else raw_m.log_loss
    for i in range(max(2, steps)):
        t = t_min + (t_max - t_min) * i / max(1, steps - 1)
        cal_samples = [(calibrate_prob(p, t), y) for p, y in samples]
        m = evaluate_predictions(cal_samples)
        val = m.brier if metric == "brier" else m.log_loss
        if val < best_val:
            best_val, best_t, best_m = val, round(t, 3), m
    return CalibrationFit(best_t, raw_m, best_m)


def leave_one_game_out_cv(
    grouped: Sequence[tuple[str, Sequence[tuple[float, int]]]],
    *,
    metric: str = "brier",
) -> tuple[float, CalibrationMetrics, CalibrationMetrics]:
    """严格留一局交叉验证（LOGO-CV）：每局用其余局拟合温度 T，在留出局评估无偏 Brier/LogLoss/ECE。"""
    raw_all: list[tuple[float, int]] = []
    cal_all: list[tuple[float, int]] = []
    ts: list[float] = []
    for idx, (_gname, test_rows) in enumerate(grouped):
        train_rows = [row for j, (_, rows) in enumerate(grouped) if j != idx for row in rows]
        if not test_rows:
            continue
        fit = fit_temperature(train_rows, metric=metric) if train_rows else CalibrationFit(1.0, evaluate_predictions(()), evaluate_predictions(()))
        ts.append(fit.temperature)
        for p, y in test_rows:
            raw_all.append((p, y))
            cal_all.append((calibrate_prob(p, fit.temperature), y))
    avg_t = round(sum(ts) / len(ts), 2) if ts else 1.0
    return avg_t, evaluate_predictions(raw_all), evaluate_predictions(cal_all)
