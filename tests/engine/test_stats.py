import math

import pytest

from grandmaster.engine.stats import expected_max, expit, logit, posterior_interval, shrink, wilson_lower


def test_logit_expit_roundtrip():
    for p in (0.01, 0.3, 0.5, 0.77, 0.99):
        assert expit(logit(p)) == pytest.approx(p)
    assert expit(1000) == pytest.approx(1.0)
    assert expit(-1000) == pytest.approx(0.0)


def test_shrink_limits():
    assert shrink(0, 0, 0.53, 300) == pytest.approx(0.53)
    assert shrink(600_000, 1_000_000, 0.5, 300) == pytest.approx(0.6, abs=1e-4)
    # 小样本被拉向先验
    assert shrink(9, 10, 0.5, 300) == pytest.approx((9 + 150) / 310)


def test_posterior_interval_narrows_with_games():
    lo1, hi1 = posterior_interval(60, 100, 0.5, 100)
    lo2, hi2 = posterior_interval(6000, 10000, 0.5, 100)
    assert lo1 < shrink(60, 100, 0.5, 100) < hi1
    assert (hi2 - lo2) < (hi1 - lo1)


def test_wilson_lower_known_value():
    assert wilson_lower(50, 100) == pytest.approx(0.4038, abs=1e-3)
    assert wilson_lower(0, 0) == 0.0


def test_expected_max():
    assert expected_max(0.0, []) == 0.0
    assert expected_max(1.0, [0.0, 2.0, 4.0]) == pytest.approx((1 + 2 + 4) / 3)
    assert math.isclose(expected_max(10.0, [1.0, 2.0]), 10.0)
