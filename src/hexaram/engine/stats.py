"""小样本胜率的统计工具（纯 Python，无第三方依赖）。

核心是 Beta-Binomial 经验贝叶斯收缩：把 (wins, games) 看成二项观测，
先验是均值 ``prior`` 、等效样本量 ``strength`` 的 Beta 分布，后验均值为

    (wins + prior * strength) / (games + strength)

样本越少，结果越靠近先验；样本远大于 strength 时基本等于原始胜率。
"""

from __future__ import annotations

import math

_EPS = 1e-6


def clamp_prob(p: float) -> float:
    return min(1.0 - _EPS, max(_EPS, p))


def logit(p: float) -> float:
    p = clamp_prob(p)
    return math.log(p / (1.0 - p))


def expit(x: float) -> float:
    if x >= 0:
        z = math.exp(-x)
        return 1.0 / (1.0 + z)
    z = math.exp(x)
    return z / (1.0 + z)


def shrink(wins: float, games: float, prior: float, strength: float) -> float:
    """Beta-Binomial 后验均值。"""
    if games <= 0 and strength <= 0:
        return prior
    return (wins + prior * strength) / (games + strength)


def posterior_interval(
    wins: float, games: float, prior: float, strength: float, z: float = 1.645
) -> tuple[float, float]:
    """后验 Beta 分布的近似置信区间（默认 90%，正态近似）。"""
    a = wins + prior * strength
    b = (games - wins) + (1.0 - prior) * strength
    n = a + b
    if n <= 0:
        return (0.0, 1.0)
    mean = a / n
    sd = math.sqrt(mean * (1.0 - mean) / (n + 1.0))
    return (max(0.0, mean - z * sd), min(1.0, mean + z * sd))


def wilson_lower(wins: float, games: float, z: float = 1.96) -> float:
    """Wilson 置信下界，便于和其他数据站的排序对照。"""
    if games <= 0:
        return 0.0
    p = wins / games
    denom = 1.0 + z * z / games
    centre = p + z * z / (2.0 * games)
    margin = z * math.sqrt(p * (1.0 - p) / games + z * z / (4.0 * games * games))
    return (centre - margin) / denom


def expected_max(threshold: float, values: list[float]) -> float:
    """E[max(threshold, X)]，X 在 values 中均匀抽取。values 为空时返回 threshold。"""
    if not values:
        return threshold
    return sum(max(threshold, v) for v in values) / len(values)
