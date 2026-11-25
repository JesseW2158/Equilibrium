"""Tests for equilibrium_analysis.metrics.

Every expected number is computed by hand; the arithmetic is in a comment beside it.
No test depends on the clock or on unseeded randomness.
"""

import math

import numpy as np
import pytest

from equilibrium_analysis.metrics import (
    Interval,
    PassiveFill,
    bootstrap_ci,
    bootstrap_mean_ci,
    calmar,
    markout,
    max_drawdown,
    realised_spread,
    sharpe_across_seeds,
)

# --------------------------------------------------------------------------------------
# sharpe_across_seeds
# --------------------------------------------------------------------------------------


def test_sharpe_simple():
    # mean = 2; deviations -1, 0, 1; sample variance = (1 + 0 + 1) / 2 = 1; std = 1
    # Sharpe = 2 / 1 = 2
    assert sharpe_across_seeds([1, 2, 3]) == pytest.approx(2.0, abs=1e-12)


def test_sharpe_negative_mean():
    # mean = -2; std = 1 (same spread as above); Sharpe = -2
    assert sharpe_across_seeds([-1, -2, -3]) == pytest.approx(-2.0, abs=1e-12)


def test_sharpe_two_values():
    # values 4 and 8: mean = 6; deviations -2, 2; variance = (4 + 4) / (2 - 1) = 8
    # std = sqrt(8); Sharpe = 6 / sqrt(8) = 2.1213203...
    assert sharpe_across_seeds([4.0, 8.0]) == pytest.approx(6.0 / math.sqrt(8.0), abs=1e-12)


def test_sharpe_accepts_numpy_array_and_returns_float():
    result = sharpe_across_seeds(np.array([1.0, 2.0, 3.0]))
    assert isinstance(result, float)
    assert result == pytest.approx(2.0, abs=1e-12)


def test_sharpe_zero_std_raises():
    with pytest.raises(ValueError, match="standard deviation"):
        sharpe_across_seeds([1.0, 1.0])


def test_sharpe_single_value_raises():
    with pytest.raises(ValueError, match="at least 2"):
        sharpe_across_seeds([3.0])


def test_sharpe_empty_raises():
    with pytest.raises(ValueError, match="at least 2"):
        sharpe_across_seeds([])


def test_sharpe_non_finite_raises():
    with pytest.raises(ValueError, match="finite"):
        sharpe_across_seeds([1.0, math.nan, 3.0])


# --------------------------------------------------------------------------------------
# max_drawdown
# --------------------------------------------------------------------------------------


def test_max_drawdown_rise_then_fall():
    # running peak (starting at 0): 1, 3, 3, 5, 5; falls: 0, 0, 1, 0, 5; largest = 5
    assert max_drawdown([1, 3, 2, 5, 0]) == pytest.approx(5.0, abs=1e-12)


def test_max_drawdown_all_negative_path_counts_from_zero():
    # peak starts at 0 and stays 0; falls: 0 - (-2) = 2, 0 - (-1) = 1; largest = 2
    assert max_drawdown([-2, -1]) == pytest.approx(2.0, abs=1e-12)


def test_max_drawdown_monotone_rise_is_zero():
    # peak = path at every step, so every fall is 0
    assert max_drawdown([1, 2, 3]) == pytest.approx(0.0, abs=1e-12)


def test_max_drawdown_single_element_negative():
    # peak = 0, value = -4; fall = 4
    assert max_drawdown([-4]) == pytest.approx(4.0, abs=1e-12)


def test_max_drawdown_single_element_positive():
    # peak = max(0, 7) = 7, value = 7; fall = 0
    assert max_drawdown([7]) == pytest.approx(0.0, abs=1e-12)


def test_max_drawdown_earlier_larger_drop_wins():
    # peaks 2, 2, 6, 6, 6; falls 0, 2, 0, 1, 1 (path 2, 0, 6, 5, 5); largest = 2
    assert max_drawdown([2, 0, 6, 5, 5]) == pytest.approx(2.0, abs=1e-12)


def test_max_drawdown_returns_float():
    assert isinstance(max_drawdown(np.array([1.0, 0.0])), float)


def test_max_drawdown_empty_raises():
    with pytest.raises(ValueError, match="empty"):
        max_drawdown([])


def test_max_drawdown_non_finite_raises():
    with pytest.raises(ValueError, match="finite"):
        max_drawdown([1.0, math.inf])


# --------------------------------------------------------------------------------------
# calmar
# --------------------------------------------------------------------------------------


def test_calmar_normal():
    # 12 / 4 = 3
    assert calmar(12.0, 4.0) == pytest.approx(3.0, abs=1e-12)


def test_calmar_negative_pnl():
    # -6 / 4 = -1.5
    assert calmar(-6.0, 4.0) == pytest.approx(-1.5, abs=1e-12)


def test_calmar_zero_drawdown_is_nan():
    assert math.isnan(calmar(5.0, 0.0))


def test_calmar_negative_drawdown_raises():
    with pytest.raises(ValueError, match="max_dd"):
        calmar(5.0, -1.0)


def test_calmar_non_finite_raises():
    with pytest.raises(ValueError, match="finite"):
        calmar(math.nan, 1.0)


# --------------------------------------------------------------------------------------
# realised_spread and markout
#
# ref (reference price at the end of each step; index 0 unused here):
#   t:    0    1    2    3    4    5
#   ref: 100  100  102  101  103  104
# horizon h = 2.  Fills (step, side, price, qty):
#   A: (1, sell, 101, 2)   passive sell, d = +1, ref[1] = 100, ref[3] = 101
#   B: (2, buy,  101, 3)   passive buy,  d = -1, ref[2] = 102, ref[4] = 103
#   C: (3, sell, 103, 1)   passive sell, d = +1, ref[3] = 101, ref[5] = 104
#   D: (4, buy,  102, 5)   t + h = 6 is past the end of ref (length 6): skipped
# --------------------------------------------------------------------------------------

REF = [100.0, 100.0, 102.0, 101.0, 103.0, 104.0]
FILLS = [
    PassiveFill(step=1, side="sell", price=101.0, qty=2.0),
    PassiveFill(step=2, side="buy", price=101.0, qty=3.0),
    PassiveFill(step=3, side="sell", price=103.0, qty=1.0),
    PassiveFill(step=4, side="buy", price=102.0, qty=5.0),
]


def test_realised_spread_quantity_weighted_with_skipped_fill():
    # A: +1 * (101 - 101) = 0     weight 2
    # B: -1 * (101 - 103) = 2     weight 3
    # C: +1 * (103 - 104) = -1    weight 1
    # D skipped. Weighted sum = 0*2 + 2*3 + (-1)*1 = 5; weight = 2 + 3 + 1 = 6; mean = 5/6
    assert realised_spread(FILLS, REF, 2) == pytest.approx(5.0 / 6.0, abs=1e-12)


def test_realised_spread_is_not_the_unweighted_mean():
    # unweighted mean of (0, 2, -1) = 1/3, which differs from the weighted 5/6
    assert realised_spread(FILLS, REF, 2) != pytest.approx(1.0 / 3.0, abs=1e-6)


def test_markout_quantity_weighted_with_skipped_fill():
    # A: +1 * (ref[3] - ref[1]) = 101 - 100 = 1     weight 2
    # B: -1 * (ref[4] - ref[2]) = -(103 - 102) = -1  weight 3
    # C: +1 * (ref[5] - ref[3]) = 104 - 101 = 3     weight 1
    # D skipped. Weighted sum = 1*2 + (-1)*3 + 3*1 = 2; weight = 6; mean = 2/6 = 1/3
    assert markout(FILLS, REF, 2) == pytest.approx(1.0 / 3.0, abs=1e-12)


def test_markout_horizon_one_includes_last_fill():
    # h = 1: D now has t + h = 5 which is inside ref, so all four fills count.
    # A: +1 * (ref[2] - ref[1]) = 102 - 100 = 2    weight 2
    # B: -1 * (ref[3] - ref[2]) = -(101 - 102) = 1  weight 3
    # C: +1 * (ref[4] - ref[3]) = 103 - 101 = 2    weight 1
    # D: -1 * (ref[5] - ref[4]) = -(104 - 103) = -1 weight 5
    # Weighted sum = 2*2 + 1*3 + 2*1 + (-1)*5 = 4; weight = 2 + 3 + 1 + 5 = 11; mean = 4/11
    assert markout(FILLS, REF, 1) == pytest.approx(4.0 / 11.0, abs=1e-12)


def test_realised_spread_horizon_one_includes_last_fill():
    # h = 1.
    # A: +1 * (101 - ref[2]=102) = -1    weight 2
    # B: -1 * (101 - ref[3]=101) = 0     weight 3
    # C: +1 * (103 - ref[4]=103) = 0     weight 1
    # D: -1 * (102 - ref[5]=104) = 2     weight 5
    # Weighted sum = -1*2 + 0*3 + 0*1 + 2*5 = 8; weight = 11; mean = 8/11
    assert realised_spread(FILLS, REF, 1) == pytest.approx(8.0 / 11.0, abs=1e-12)


def test_fill_measures_return_float():
    assert isinstance(realised_spread(FILLS, REF, 2), float)
    assert isinstance(markout(FILLS, REF, 2), float)


def test_fill_measures_accept_numpy_ref():
    assert markout(FILLS, np.array(REF), 2) == pytest.approx(1.0 / 3.0, abs=1e-12)


def test_fill_measures_all_fills_run_off_the_end_raises():
    # h = 5: every fill has t + 5 >= 6 = len(ref), so none remain
    with pytest.raises(ValueError, match="no fills"):
        markout(FILLS, REF, 5)
    with pytest.raises(ValueError, match="no fills"):
        realised_spread(FILLS, REF, 5)


def test_fill_measures_empty_fills_raise():
    with pytest.raises(ValueError, match="no fills"):
        markout([], REF, 1)
    with pytest.raises(ValueError, match="no fills"):
        realised_spread([], REF, 1)


def test_fill_measures_horizon_below_one_raises():
    with pytest.raises(ValueError, match="horizon"):
        markout(FILLS, REF, 0)
    with pytest.raises(ValueError, match="horizon"):
        realised_spread(FILLS, REF, -1)


def test_fill_measures_non_finite_ref_raises():
    with pytest.raises(ValueError, match="finite"):
        markout(FILLS, [100.0, math.nan, 102.0, 101.0, 103.0, 104.0], 2)


def test_passive_fill_rejects_bad_side():
    with pytest.raises(ValueError, match="side"):
        PassiveFill(step=1, side="bid", price=100.0, qty=1.0)


def test_passive_fill_rejects_non_positive_qty():
    with pytest.raises(ValueError, match="qty"):
        PassiveFill(step=1, side="buy", price=100.0, qty=0.0)
    with pytest.raises(ValueError, match="qty"):
        PassiveFill(step=1, side="buy", price=100.0, qty=-2.0)


def test_passive_fill_rejects_negative_step():
    with pytest.raises(ValueError, match="step"):
        PassiveFill(step=-1, side="buy", price=100.0, qty=1.0)


def test_passive_fill_is_frozen():
    fill = PassiveFill(step=1, side="buy", price=100.0, qty=1.0)
    with pytest.raises(AttributeError):
        fill.qty = 2.0  # type: ignore[misc]


# --------------------------------------------------------------------------------------
# bootstrap_ci and bootstrap_mean_ci
# --------------------------------------------------------------------------------------

SAMPLE = np.array([1.0, 4.0, 2.0, 8.0, 5.0, 7.0, 3.0, 6.0])


def test_bootstrap_same_seed_gives_identical_interval():
    first = bootstrap_mean_ci(SAMPLE, seed=7, n_resamples=500)
    second = bootstrap_mean_ci(SAMPLE, seed=7, n_resamples=500)
    assert first == second


def test_bootstrap_different_seed_gives_different_bounds():
    first = bootstrap_mean_ci(SAMPLE, seed=7, n_resamples=500)
    second = bootstrap_mean_ci(SAMPLE, seed=8, n_resamples=500)
    assert (first.low, first.high) != (second.low, second.high)
    # The estimate is the statistic on the original data, so it does not depend on the seed.
    assert first.estimate == second.estimate


def test_bootstrap_constant_sample_has_zero_width():
    interval = bootstrap_mean_ci([3.5] * 10, seed=1, n_resamples=200)
    assert interval.low == 3.5
    assert interval.high == 3.5
    assert interval.estimate == 3.5


def test_bootstrap_estimate_is_statistic_on_original_data():
    # mean of 1..8 = 36 / 8 = 4.5
    interval = bootstrap_mean_ci(SAMPLE, seed=3, n_resamples=100)
    assert interval.estimate == pytest.approx(4.5, abs=1e-12)
    # A different statistic: the max of 1..8 is 8
    assert bootstrap_ci([SAMPLE], np.max, seed=3, n_resamples=100).estimate == 8.0


def test_bootstrap_level_is_recorded_and_bounds_are_ordered():
    interval = bootstrap_mean_ci(SAMPLE, seed=3, n_resamples=300, level=0.9)
    assert interval.level == 0.9
    assert interval.low <= interval.high


def test_bootstrap_keeps_pairing():
    # b = a + 5, so b - a = 5 for every index. If the same indices are applied to both arrays,
    # every resample has mean(b - a) = 5 exactly. Independent resampling would not.
    a = np.array([0.5, -3.0, 12.0, 7.25, 1.0, 9.0])
    b = a + 5.0
    interval = bootstrap_ci([a, b], lambda x, y: float(np.mean(y - x)), seed=11, n_resamples=300)
    assert (interval.estimate, interval.low, interval.high) == (5.0, 5.0, 5.0)


def test_bootstrap_resamples_whole_seed_for_sharpe():
    # The statistic is recomputed inside each resample (ADR-006). Sharpe of a resample is not
    # a function of the original Sharpe, so the interval should be a proper range around it.
    pnl = np.array([1.0, 2.0, 3.0, 2.0, 4.0, 0.0, 3.0, 5.0])
    interval = bootstrap_ci([pnl], sharpe_across_seeds, seed=5, n_resamples=500)
    assert interval.low < interval.estimate < interval.high


def test_bootstrap_covers_true_mean_with_expected_width():
    # 200 draws from Normal(mean 10, sd 3), fixed numpy seed. The true mean is 10.
    # Normal-theory 95% width = 2 * 1.96 * 3 / sqrt(200) = 1.6652...; the bootstrap
    # width should be within 30% of that: between 1.1656 and 2.1648.
    rng = np.random.default_rng(12345)
    draws = rng.normal(loc=10.0, scale=3.0, size=200)
    interval = bootstrap_mean_ci(draws, seed=99)
    assert interval.low <= 10.0 <= interval.high
    expected_width = 2.0 * 1.96 * 3.0 / math.sqrt(200)
    width = interval.high - interval.low
    assert abs(width - expected_width) <= 0.3 * expected_width


def test_bootstrap_percentile_method_on_a_tiny_case():
    # Two observations [0, 10]. A resample of size 2 has mean 0, 5 or 10 and the bounds are
    # always within [0, 10]; with many resamples low is 0 and high is 10 at level 0.99
    # because P(mean = 0) = P(mean = 10) = 1/4 > 0.005.
    interval = bootstrap_mean_ci([0.0, 10.0], seed=2, n_resamples=2000, level=0.99)
    assert interval.low == 0.0
    assert interval.high == 10.0
    assert interval.estimate == 5.0


def test_bootstrap_seed_is_required():
    with pytest.raises(TypeError):
        bootstrap_mean_ci(SAMPLE)  # type: ignore[call-arg]
    with pytest.raises(TypeError):
        bootstrap_ci([SAMPLE], np.mean)  # type: ignore[call-arg]


def test_bootstrap_rejects_fewer_than_two_observations():
    with pytest.raises(ValueError, match="at least 2"):
        bootstrap_mean_ci([1.0], seed=1)
    with pytest.raises(ValueError, match="at least 2"):
        bootstrap_mean_ci([], seed=1)


def test_bootstrap_rejects_mismatched_lengths():
    with pytest.raises(ValueError, match="length"):
        bootstrap_ci([[1.0, 2.0, 3.0], [1.0, 2.0]], lambda a, b: 0.0, seed=1)


def test_bootstrap_rejects_no_arrays():
    with pytest.raises(ValueError, match="at least one"):
        bootstrap_ci([], lambda: 0.0, seed=1)


def test_bootstrap_rejects_bad_level():
    for level in (0.0, 1.0, -0.5, 1.5):
        with pytest.raises(ValueError, match="level"):
            bootstrap_mean_ci(SAMPLE, seed=1, level=level)


def test_bootstrap_rejects_bad_n_resamples():
    with pytest.raises(ValueError, match="n_resamples"):
        bootstrap_mean_ci(SAMPLE, seed=1, n_resamples=0)


def test_bootstrap_rejects_non_finite_samples():
    with pytest.raises(ValueError, match="finite"):
        bootstrap_mean_ci([1.0, math.nan, 2.0], seed=1)


def test_bootstrap_rejects_non_1d_samples():
    with pytest.raises(ValueError, match="1-D"):
        bootstrap_ci([[[1.0, 2.0], [3.0, 4.0]]], np.mean, seed=1)


def test_interval_is_frozen():
    interval = Interval(estimate=1.0, low=0.0, high=2.0, level=0.95)
    with pytest.raises(AttributeError):
        interval.low = -1.0  # type: ignore[misc]
