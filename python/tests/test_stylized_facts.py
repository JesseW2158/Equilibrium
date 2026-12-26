"""Tests for equilibrium_analysis.stylized_facts (.10x/sanity/phase-5-definitions.md).

Synthetic series only: no simulator output is read. Expected numbers are computed by hand or
from closed forms; the arithmetic is in a comment beside it. Every random draw is seeded.
"""

import json
import math
import shutil

import numpy as np
import pytest

from equilibrium_analysis import phase2_sanity as ps
from equilibrium_analysis import phase3_sanity as p3
from equilibrium_analysis import stylized_facts as sf

WINDOW = (1_001, 10_000)


def _seed(
    fundamental, reference=None, regime=None, one_sided=None, steps=(), prices=(), window=None
):
    n = len(fundamental)
    return sf.seed_sums(
        fundamental=np.asarray(fundamental, dtype=float),
        regime=np.full(n, "quiet") if regime is None else np.asarray(regime),
        reference_price=np.asarray(fundamental if reference is None else reference, dtype=float),
        one_sided=np.zeros(n, dtype=bool) if one_sided is None else np.asarray(one_sided),
        trade_step=np.asarray(steps, dtype=np.int64),
        trade_price=np.asarray(prices, dtype=float),
        window=window or (2, n),
    )


def _rows(seeds, n_resamples=300):
    return {row.statistic: row for row in sf.aggregate(seeds, n_resamples=n_resamples)}


def _walk(rng, sd, n, start=1000.0):
    return start * np.exp(np.cumsum(rng.standard_normal(n) * sd))


def _block_v(rng, n, block=500):
    """A V-like path on the half-tick grid and regimes that alternate every ``block`` steps."""
    stressed = (np.arange(n) // block) % 2 == 1
    v = np.round(_walk(rng, np.where(stressed, 0.001, 0.0002), n, 10_000.0) * 2) / 2
    return v, np.where(stressed, "stressed", "quiet")


def _from_returns(returns):
    """A price path whose log returns are ``returns``."""
    return 1000.0 * np.exp(np.concatenate([[0.0], np.cumsum(returns)]))


# --------------------------------------------------------------------------------------
# Returns, blocks and the window
# --------------------------------------------------------------------------------------


def test_log_returns_are_non_overlapping_and_drop_a_partial_block():
    prices = np.arange(100.0, 126.0)  # 26 prices: 25 steps
    np.testing.assert_allclose(
        sf.log_returns(prices, 10), [math.log(110 / 100), math.log(120 / 110)], rtol=1e-12
    )
    assert sf.log_returns(prices).size == 25
    assert sf.log_returns(prices[:5], 10).size == 0


def test_log_returns_refuses_a_non_positive_price():
    with pytest.raises(ValueError, match="positive"):
        sf.log_returns([1.0, 0.0])


@pytest.mark.parametrize(("h", "count"), [(1, 9000), (10, 900), (100, 90)])
def test_window_block_boundaries(h, count):
    # the price of step s is s, so a return names the two steps it was taken from. The base
    # price is the end of step 1,000.
    prices = sf.window_values(np.arange(1.0, 10_001.0), WINDOW)
    assert prices[0] == 1000.0 and prices[-1] == 10_000.0
    returns = sf.log_returns(prices, h)
    assert returns.size == count
    assert returns[0] == pytest.approx(math.log((1000 + h) / 1000), rel=1e-12)
    assert returns[-1] == pytest.approx(math.log(10_000 / (10_000 - h)), rel=1e-12)
    path = _walk(np.random.default_rng(0), 1e-4, 10_000)
    assert _seed(path, window=WINDOW)["price", f"M-{h}"][0] == count


def test_window_needs_the_price_before_it_and_every_step():
    with pytest.raises(ValueError, match="window"):
        sf.window_values(np.ones(100), (1, 50))
    with pytest.raises(ValueError, match="window"):
        sf.window_values(np.ones(100), (2, 101))


def test_step_last_prices():
    np.testing.assert_allclose(
        sf.step_last_prices(np.array([3, 3, 7, 9, 9]), np.array([1.0, 2.0, 3.0, 4.0, 5.0])),
        [2.0, 3.0, 5.0],
    )


# --------------------------------------------------------------------------------------
# Spells and the 20-step rule
# --------------------------------------------------------------------------------------


def test_settled_steps_hand_checked():
    # indices 0..24 quiet, 25..46 stressed, 47..51 quiet. A step counts when the regime has not
    # changed over its last 20 steps: the first spell from index 20, the second from 25 + 20,
    # the third never
    regime = np.array(["quiet"] * 25 + ["stressed"] * 22 + ["quiet"] * 5)
    settled, spell = sf.settled_steps(regime)
    assert np.flatnonzero(settled).tolist() == [20, 21, 22, 23, 24, 45, 46]
    assert spell.tolist() == [0] * 25 + [1] * 22 + [2] * 5


def test_pairs_lie_inside_one_spell():
    # two quiet spells of 23 steps around one stressed step: indices 20-22 and 44-46 count
    regime = np.array(["quiet"] * 23 + ["stressed"] + ["quiet"] * 23)
    settled, spell = sf.settled_steps(regime)
    x = np.arange(47.0)
    n, sx, _, pairs, pxy, px, py = sf.lag_sums(x, 1, settled, spell)
    assert (n, sx) == (6, 20 + 21 + 22 + 44 + 45 + 46)
    # (20, 21), (21, 22), (44, 45), (45, 46) and not (22, 44)
    assert (pairs, pxy) == (4, 20 * 21 + 21 * 22 + 44 * 45 + 45 * 46)
    assert (px, py) == (20 + 21 + 44 + 45, 21 + 22 + 45 + 46)
    assert sf.lag_sums(x, 24, settled, spell)[3] == 0  # (20, 44) crosses spells


def test_settled_steps_at_100_steps():
    regime = np.array(["quiet"] * 103 + ["stressed"] + ["quiet"] * 102)
    settled, _ = sf.settled_steps(regime, 100)
    # regimes t-100..t all equal: indices 100-102, then 104 + 100 and 104 + 101
    assert np.flatnonzero(settled).tolist() == [100, 101, 102, 204, 205]


def test_the_history_before_the_window_counts_towards_the_20_steps():
    path = _walk(np.random.default_rng(1), 1e-4, 100)
    got = _seed(path, window=(31, 60))
    assert got["price", "W-K-quiet"][0] == 30 and got["price", "W-K-stressed"][0] == 0
    assert got["price", "W-K-quiet-100"][0] == 0


# --------------------------------------------------------------------------------------
# Pooled estimators
# --------------------------------------------------------------------------------------


def test_kurtosis_pools_the_moments_before_the_ratio():
    # seeds with returns +/-0.01 and +/-0.03: each alone has K = -2; pooled, in units of 0.01,
    # K = mean(1, 81) / mean(1, 9)^2 - 3 = 41 / 25 - 3
    seeds = [_seed(_from_returns([a, -a] * 100)) for a in (0.01, 0.03)]
    rows = _rows(seeds)
    assert rows["K-1"].price.value == pytest.approx(41 / 25 - 3, abs=1e-9)
    assert rows["Median per-seed K-1"].price.value == pytest.approx(-2.0, abs=1e-9)


def test_kurtosis_pools_by_observation():
    # quiet settled returns in the window: 300 of +/-0.01 and 100 of +/-0.03. Over the 400, in
    # units of 0.01: m2 = (300 + 900) / 400 = 3 and m4 = (300 + 8100) / 400 = 21
    switching = np.array(["quiet"] * 121 + ["stressed"] * 200)
    seeds = [
        _seed(_from_returns([0.01, -0.01] * 160), window=(22, 321)),
        _seed(_from_returns([0.03, -0.03] * 160), regime=switching, window=(22, 321)),
    ]
    assert [s["price", "W-K-quiet"][0] for s in seeds] == [300, 100]
    assert _rows(seeds)["W-K-1-quiet"].price.value == pytest.approx(21 / 9 - 3, abs=1e-9)


def test_seeds_that_differ_only_in_variance_confound_the_pooled_mean_and_not_the_own_mean():
    # independent returns with sd 1 in half the seeds and 3 in the other half (times 1e-4):
    # the seeds' variances 1 and 9 give the pooled W-VC (81 + 1) / 2 - 25 = 16 over
    # E r^4 - (E r^2)^2 = 123 - 25 = 98, at every lag
    rng = np.random.default_rng(14)
    seeds = [_seed(_from_returns(rng.standard_normal(5_000) * sd)) for sd in [1e-4, 3e-4] * 20]
    rows = _rows(seeds)
    for lag in (1, 10):
        pooled, own = rows[f"W-VC-{lag}-quiet"].price, rows[f"W-VC-{lag}-quiet-own"].price
        assert pooled.value == pytest.approx(16 / 98, abs=0.01)
        assert pooled.word == "above 0"
        assert abs(own.value) < 0.01
    # Gaussian: pooled K = 3 (81 + 1) / 2 / 25 - 3 = 1.92; scaled by the seed's own variance, 0
    pooled, own = rows["W-K-1-quiet"].price, rows["W-K-1-quiet-own"].price
    assert pooled.value == pytest.approx(1.92, abs=0.1)
    assert pooled.word == "above 0"
    assert abs(own.value) < 0.05


def test_own_variance_kurtosis_weighs_seeds_by_observation():
    # 4 returns +/-1 (n s4 / s2^2 = 1) and 2 returns 0, 3 (2 * 81 / 81 = 2); a seed without
    # terms or variance adds nothing: (4 * 1 + 2 * 2) / 6 - 3
    n, s2, s4 = np.array([[4, 4, 4], [2, 9, 81], [0, 0, 0], [5, 0, 0]], dtype=float).T
    assert sf.own_variance_kurtosis(n, s2, s4) == pytest.approx(8 / 6 - 3)
    assert math.isnan(sf.own_variance_kurtosis(n[2:], s2[2:], s4[2:]))


def test_kurtosis_moments_are_about_zero():
    # every return 0.01: about zero m4 / m2^2 = 1; about the mean there would be no variance
    rows = _rows([_seed(_from_returns([0.01] * 200))] * 2)
    assert rows["K-1"].price.value == pytest.approx(-2.0, abs=1e-9)


def _naive_pooled(seeds, lag):
    """The definition on the concatenated data, pairs inside a seed only."""
    mean = np.concatenate(seeds).mean()
    products = [(x[t] - mean) * (x[t + lag] - mean) for x in seeds for t in range(len(x) - lag)]
    squares = (np.concatenate(seeds) - mean) ** 2
    return np.mean(products) / np.mean(squares)


@pytest.mark.parametrize("lag", [1, 10, 50])
def test_pooled_autocorrelation_against_the_concatenated_data(lag):
    rng = np.random.default_rng(2)
    seeds = [3.0 * i + rng.standard_normal(80 + 30 * i).cumsum() for i in range(5)]
    sums = np.array([sf.lag_sums(x, lag) for x in seeds])
    assert sf.pooled_autocorrelation(*sums.T) == pytest.approx(_naive_pooled(seeds, lag), abs=1e-9)
    # a resample has its own pooled mean: repeat some seeds and leave others out
    draw = [4, 4, 4, 0, 1]
    assert sf.pooled_autocorrelation(*sums[draw].T) == pytest.approx(
        _naive_pooled([seeds[i] for i in draw], lag), abs=1e-9
    )


def test_interval_recomputes_the_whole_statistic_on_resampled_seeds():
    rng = np.random.default_rng(3)
    seeds = [_seed(_walk(rng, 1e-4 * (1 + i), 500)) for i in range(6)]
    sums = np.array([s["price", "A-VC-1"] for s in seeds])
    want = sf.bootstrap_ci(
        list(sums.T), sf.pooled_autocorrelation, seed=ps.BOOTSTRAP_SEED, n_resamples=300
    )
    got = _rows(seeds)["VC-1"].price
    assert (got.value, got.low, got.high) == (want.estimate, want.low, want.high)
    assert got.seeds == 6


def test_autocorrelation_of_an_ar1():
    # r_t = 0.5 r_(t-1) + e_t: rho_1 = 0.5
    e = np.random.default_rng(4).standard_normal(100_000) * 1e-5
    r = np.empty_like(e)
    r[0] = e[0]
    for t in range(1, e.size):
        r[t] = 0.5 * r[t - 1] + e[t]
    rows = _rows([_seed(_from_returns(part)) for part in np.split(r, 10)])
    assert rows["AC-1"].price.value == pytest.approx(0.5, abs=0.02)
    assert rows["AC-1"].price.word == "above 0"


def test_roll_bid_ask_bounce_is_minus_one_half():
    # constant mid 1000, each step's fill at mid +/- 1 with an independent sign: the price
    # changes have variance 2 and lag-1 covariance -1
    rng = np.random.default_rng(5)
    flat = np.full(5_000, 1000.0)
    steps = np.arange(1, 5_001)
    seeds = [
        _seed(flat, steps=steps, prices=1000.0 + rng.choice([-1.0, 1.0], size=5_000))
        for _ in range(4)
    ]
    row = _rows(seeds)["TR-STEP"]
    assert row.price.value == pytest.approx(-0.5, abs=0.02)
    assert row.price.word == "below 0"
    assert row.control is None and row.difference is None


def test_a_walking_order_changes_per_fill_and_not_per_step():
    n = 2_000
    rng = np.random.default_rng(6)
    last = 1000 + rng.choice([-1, 1], size=n)
    one_steps = np.arange(1, n + 1)
    walked_steps, walked_prices = [], []
    for step, price in zip(one_steps, last, strict=True):
        levels = [price - 3, price - 2, price - 1, price] if step % 5 == 0 else [price]
        walked_steps += [step] * len(levels)
        walked_prices += levels
    flat = np.full(n, 1000.0)
    one = _seed(flat, steps=one_steps, prices=last)
    walked = _seed(flat, steps=walked_steps, prices=walked_prices)
    np.testing.assert_array_equal(walked["price", "A-TR-STEP"], one["price", "A-TR-STEP"])
    rows_one, rows_walked = _rows([one, one]), _rows([walked, walked])
    assert rows_walked["TR-FILL"].price.value > rows_one["TR-FILL"].price.value + 0.1


def test_trade_series_uses_only_the_fills_of_the_window():
    flat = np.full(400, 1000.0)
    prices = 1000.0 + np.random.default_rng(7).integers(-5, 6, size=400)
    got = _seed(flat, steps=np.arange(1, 401), prices=prices, window=(101, 300))
    want = sf.lag_sums(sf.log_returns(prices[100:300]), 1)
    np.testing.assert_array_equal(got["price", "A-TR-FILL"], want)
    np.testing.assert_array_equal(got["price", "A-TR-STEP"], want)


# --------------------------------------------------------------------------------------
# V's closed form (the project's regime parameters)
# --------------------------------------------------------------------------------------


def _v_path(rng, n=10_000):
    """V and its regime as ADR-002 draws them: quiet first, switch probabilities 0.001 and
    0.01, sigma 0.0002 and 0.001."""
    u = rng.random(n)
    stressed = np.empty(n, dtype=bool)
    state = False
    for t in range(n):
        if u[t] < (0.01 if state else 0.001):
            state = not state
        stressed[t] = state
    sigma = np.where(stressed, 0.001, 0.0002)
    v = 10_000.0 * np.exp(np.cumsum(sigma * rng.standard_normal(n) - sigma**2 / 2))
    return v, np.where(stressed, "stressed", "quiet")


@pytest.fixture(scope="module")
def v_rows():
    rng = np.random.default_rng(8)
    seeds = []
    for _ in range(200):
        v, regime = _v_path(rng)
        seeds.append(_seed(v, regime=regime, window=WINDOW))
    return _rows(seeds)


@pytest.mark.parametrize(
    ("statistic", "closed_form", "rounding"),
    [
        ("K-1", 14.1, 0.05),
        ("K-10", 13.6, 0.05),
        ("K-100", 10.1, 0.05),
        ("VC-1", 0.289, 0.0005),
        ("VC-10", 0.261, 0.0005),
        ("VC-50", 0.168, 0.0005),
        ("VC-100", 0.097, 0.0005),
    ],
)
def test_v_recovers_the_closed_form(v_rows, statistic, closed_form, rounding):
    # 200 seeds of 9,000 returns: within 3 bootstrap standard errors
    got = v_rows[statistic].control
    error = (got.high - got.low) / 3.92
    assert abs(got.value - closed_form) <= 3 * error + rounding
    assert error < 0.1 * closed_form


@pytest.mark.parametrize("regime", ["quiet", "stressed"])
def test_v_within_a_regime_is_near_0(v_rows, regime):
    assert abs(v_rows[f"W-K-1-{regime}"].control.value) < 0.1
    assert abs(v_rows[f"W-VC-1-{regime}"].control.value) < 0.015
    assert abs(v_rows[f"W-VC-10-{regime}"].control.value) < 0.015
    for lag in (1, 10):
        assert abs(v_rows[f"W-VC-{lag}-{regime}-own"].control.value) < 0.015


def _lag_seeds(follow):
    rng = np.random.default_rng(9)
    seeds = []
    for _ in range(30):
        v, regime = _v_path(rng)
        seeds.append(_seed(v, follow(v), regime=regime, window=WINDOW))
    return _rows(seeds)


def test_a_price_that_adjusts_to_v_over_a_few_steps_has_within_regime_clustering():
    # the price is the geometric mean of V over the last 5 steps, so its returns are an MA(4):
    # squared returns one step apart correlate by (4/5)^2 = 0.64
    def follow(v):
        smooth = np.convolve(np.log(v), np.ones(5) / 5.0)[: v.size]
        smooth[:4] = np.log(v[:4])
        return np.exp(smooth)

    rows = _lag_seeds(follow)
    for regime in ("quiet", "stressed"):
        row = rows[f"W-VC-1-{regime}"]
        assert row.price.value == pytest.approx(0.64, abs=0.03)
        assert row.price.word == "above 0"
        assert row.difference.word == "larger than V's"


def test_a_pure_delay_has_no_within_regime_clustering():
    # the price is V five steps ago: inside a settled spell its returns are still independent
    rows = _lag_seeds(lambda v: np.concatenate([v[:5], v[:-5]]))
    for regime in ("quiet", "stressed"):
        assert abs(rows[f"W-VC-1-{regime}"].price.value) < 0.04


# --------------------------------------------------------------------------------------
# Rows
# --------------------------------------------------------------------------------------

_ROWS = (
    "K-1",
    "K-1 (V rounded)",
    "K-10",
    "K-100",
    "K-1 minus K-10",
    "K-10 minus K-100",
    "VC-1",
    "VC-10",
    "VC-50",
    "VC-100",
    "W-K-1-quiet",
    "W-K-1-stressed",
    "W-VC-1-quiet",
    "W-VC-1-stressed",
    "W-VC-10-quiet",
    "W-VC-10-stressed",
    "W-K-1-quiet-100",
    "W-VC-1-quiet-100",
    "W-K-1-quiet-own",
    "W-K-1-stressed-own",
    "W-VC-1-quiet-own",
    "W-VC-1-stressed-own",
    "W-VC-10-quiet-own",
    "W-VC-10-stressed-own",
    "AC-1",
    "TR-FILL",
    "TR-STEP",
    "ZERO (V rounded)",
    "ONE-SIDED",
    "K-1 two-sided",
    "Median per-seed K-1",
    "Largest seed's share of m4",
)
_NO_CONTROL = ("TR-FILL", "TR-STEP", "ONE-SIDED", "K-1 two-sided")


def test_rows_and_controls():
    rng = np.random.default_rng(10)
    seeds = []
    for _ in range(4):
        regime = _block_v(rng, 3_000)[1]
        v = _walk(rng, 3e-4, 3_000)  # about 0.3 ticks a step, so rounding V matters
        price = np.round(_walk(rng, 3e-4, 3_000, 10_000.0) * 2) / 2
        seeds.append(_seed(v, price, regime=regime, steps=[5, 6, 7], prices=[10, 11, 10]))
    rows = _rows(seeds)
    assert tuple(rows) == _ROWS
    for name, row in rows.items():
        assert (row.control is None) == (name in _NO_CONTROL), name
    # the scale rows are the differences of the K rows, for the price and for V
    for series in ("price", "control"):
        k = {name: getattr(rows[name], series).value for name in ("K-1", "K-10", "K-100")}
        assert getattr(rows["K-1 minus K-10"], series).value == pytest.approx(k["K-1"] - k["K-10"])
        assert getattr(rows["K-10 minus K-100"], series).value == pytest.approx(
            k["K-10"] - k["K-100"]
        )
    assert rows["K-1 (V rounded)"].price == rows["K-1"].price
    assert rows["K-1 (V rounded)"].control != rows["K-1"].control
    assert rows["ZERO (V rounded)"].control.value > 0.0  # V itself never repeats a price


def test_price_equal_to_v_is_not_distinguished_from_v_anywhere():
    # V already on the half-tick grid, so the rounded V is the price too
    rng = np.random.default_rng(11)
    seeds = []
    for _ in range(5):
        v, regime = _block_v(rng, 4_000)
        seeds.append(_seed(v, v, regime=regime))
    rows = _rows(seeds)
    compared = [name for name in _ROWS if name not in _NO_CONTROL]
    for name in compared:
        difference = rows[name].difference
        assert difference.value == 0.0, name
        if name == "Largest seed's share of m4":
            assert difference.word is None
        else:
            assert (difference.low, difference.high) == (0.0, 0.0), name
            assert difference.word == "not distinguished from V's", name
    assert rows["K-1"].price.word == "above 0"


def test_wording():
    calm = [_seed(_from_returns([0.01, -0.01] * 100)) for _ in range(3)]
    rows = _rows(calm)
    assert rows["K-1"].price.word == "below 0"  # K = -2
    assert rows["ONE-SIDED"].price.word == "not distinguished from 0"  # the share is 0
    rng = np.random.default_rng(12)
    seeds = []
    for _ in range(10):
        wild = _from_returns(rng.standard_t(5, 1_000) * 1e-4)
        normal = _from_returns(rng.standard_normal(1_000) * 1e-4)
        seeds.append(_seed(normal, wild))
    assert _rows(seeds)["K-1"].difference.word == "larger than V's"
    swapped = []
    for _ in range(10):
        wild = _from_returns(rng.standard_t(5, 1_000) * 1e-4)
        swapped.append(_seed(wild, _from_returns(rng.standard_normal(1_000) * 1e-4)))
    assert _rows(swapped)["K-1"].difference.word == "smaller than V's"


def test_zero_one_sided_and_two_sided():
    # returns in units of 0.01: 1, 0, -1, 0, repeated: half are 0
    path = _from_returns([0.01, 0.0, -0.01, 0.0] * 50)
    one_sided = np.zeros(path.size, dtype=bool)
    one_sided[[0, 9]] = True  # the base step and one inside the window
    got = _seed(path, one_sided=one_sided)
    rows = _rows([got, got])
    assert rows["ZERO (V rounded)"].price.value == 0.5
    # the window is steps 2..201 (indices 1..200): index 9 is its one empty-sided step of 200
    assert rows["ONE-SIDED"].price.value == 1 / 200
    # returns into index 1 (from the base), into 9 and out of 9 are dropped
    assert got["price", "TWO-SIDED"][0] == 200 - 3


def test_largest_seeds_share_of_the_fourth_moment():
    # sum of r^4 is n a^4: a = 0.01, 0.01, 0.02 give 1, 1 and 16 of 18
    seeds = [_seed(_from_returns([a, -a] * 100)) for a in (0.01, 0.01, 0.02)]
    row = _rows(seeds)["Largest seed's share of m4"]
    assert row.price.value == pytest.approx(16 / 18, abs=1e-9)
    assert (row.price.low, row.price.high, row.price.word) == (None, None, None)
    assert row.price.seeds == 3


def test_a_quantity_without_terms_is_not_reported():
    flat = np.full(200, 1000.0)
    rows = _rows([_seed(flat)] * 3)
    for name in ("K-1", "VC-1", "AC-1", "TR-FILL", "W-K-1-stressed", "Median per-seed K-1",
                 "Largest seed's share of m4"):  # fmt: skip
        price = rows[name].price
        assert (price.value, price.low, price.high) == (None, None, None), name
        assert price.word == "not reported", name
    assert rows["K-1"].difference.word == "not reported"
    assert rows["W-K-1-stressed"].price.seeds == 0
    assert rows["ZERO (V rounded)"].price.value == 1.0


def test_constant_squared_returns_are_not_reported():
    # alternating prices: the squared returns are equal up to rounding
    path = np.where(np.arange(500) % 2, 101.0, 100.0)
    assert _rows([_seed(path)] * 3)["VC-1"].price.value is None


def test_seeds_that_contribute_are_counted_and_all_seeds_are_drawn():
    regime = np.array(["quiet"] * 200)
    switching = np.array(["quiet"] * 100 + ["stressed"] * 100)
    rng = np.random.default_rng(13)
    seeds = [_seed(_walk(rng, 1e-4, 200), regime=g) for g in (regime, switching, switching)]
    rows = _rows(seeds)
    assert rows["W-K-1-stressed"].price.seeds == 2
    assert rows["W-K-1-quiet"].price.seeds == 3
    # the seed without a stressed step stays in the draw
    sums = np.array([s["price", "W-K-stressed"] for s in seeds])
    want = sf.bootstrap_ci(
        list(sums.T), sf.pooled_kurtosis, seed=ps.BOOTSTRAP_SEED, n_resamples=300
    )
    got = rows["W-K-1-stressed"].price
    if math.isfinite(want.low) and math.isfinite(want.high):
        assert (got.low, got.high) == (want.low, want.high)
    else:  # a resample drew only the seed without a stressed step
        assert (got.value, got.word) == (None, "not reported")


# --------------------------------------------------------------------------------------
# Command line
# --------------------------------------------------------------------------------------


def _write_seed(directory, seed, n=10_000):
    rng = np.random.default_rng(seed)
    v = _walk(rng, 1e-4, n)
    ref = _walk(rng, 1e-4, n)
    directory.mkdir(parents=True)
    market = [",".join(ps.MARKET_HEADER)]
    trades = [",".join(p3.TRADES_HEADER)]
    seq = 0
    for t in range(n):
        fills = 2 if t % 3 == 0 else 1
        regime = "stressed" if (t // 500) % 2 else "quiet"
        bid = "" if t % 1000 == 500 else "999"
        market.append(f"{t + 1},{v[t]},{regime},{bid},1001,1000,2,{ref[t]},5,5,{fills},{fills},")
        for _ in range(fills):
            seq += 1
            price = 1000 + int(rng.integers(-2, 3))
            trades.append(f"{t + 1},{seq},{price},1,buy,1,2")
    for name, lines in (("market.csv", market), ("trades.csv", trades)):
        (directory / name).write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")


@pytest.fixture(scope="module")
def batch_source(tmp_path_factory):
    root = tmp_path_factory.mktemp("batch")
    for seed in (5, 6, 7):
        _write_seed(root / f"seed_{seed}", seed)
    return root


@pytest.fixture
def batch(tmp_path, batch_source):
    root = tmp_path / "batch"
    shutil.copytree(batch_source, root)
    return root


def _main(*args):
    return sf.main([str(a) for a in args], n_resamples=200)


def test_cli_round_trip(tmp_path, batch, capsys):
    out = tmp_path / "out"
    code = _main("--batch", f"FF={batch}", "--batch", f"N4={batch}", "--batch", f"N2={batch}",
                 "--not-anchored", "N2", "--seeds", "5..7", "--out", out)  # fmt: skip
    assert code == 0, capsys.readouterr().err
    doc = json.loads((out / "stylized_facts.json").read_text(encoding="utf-8"))
    assert doc["window"] == list(WINDOW) and doc["seeds"] == [5, 7]
    assert doc["headline"] == "N4"
    assert [(b["name"], b["anchored"]) for b in doc["batches"]] == [
        ("FF", True),
        ("N4", True),
        ("N2", False),
    ]
    rows = {r["statistic"]: r for r in doc["batches"][0]["rows"]}
    assert tuple(rows) == _ROWS
    assert rows["TR-FILL"]["control"] is None
    assert rows["ONE-SIDED"]["price"]["value"] == 9 / 9000  # steps 1,501, 2,501, ... 9,501
    assert rows["K-100"]["price"]["seeds"] == 3
    want = _rows([sf.seed_sums_of(batch / f"seed_{s}") for s in (5, 6, 7)], n_resamples=200)
    assert rows["VC-10"]["difference"]["value"] == want["VC-10"].difference.value
    text = (out / "stylized_facts.md").read_text(encoding="utf-8")
    headline, appendix = text.split("## Appendix")
    assert "## Headline: N4" in headline and "| FF |" not in headline
    assert "| FF |" in appendix and "| N2 (not anchored) |" in appendix
    assert "| N4 |" not in appendix
    # the confound note stands with the within-regime rows of both tables
    assert headline.count(sf.CONFOUND_NOTE) == 1 and appendix.count(sf.CONFOUND_NOTE) == 1


def test_cli_headline_option(tmp_path, batch, capsys):
    out = tmp_path / "out"
    code = _main("--batch", f"FF={batch}", "--headline", "FF", "--seeds", "5..7", "--out", out)
    assert code == 0, capsys.readouterr().err
    text = (out / "stylized_facts.md").read_text(encoding="utf-8")
    assert "## Headline: FF" in text and "## Appendix" not in text


def _refused(tmp_path, capsys, batch, *fragments, seeds="5..7", batches=None, extra=()):
    out = tmp_path / "refused"
    args = list(extra)
    for spec in batches or [f"N4={batch}"]:
        args += ["--batch", spec]
    assert _main(*args, "--seeds", seeds, "--out", out) == 2
    err = capsys.readouterr().err
    for fragment in fragments:
        assert fragment in err, err
    assert not out.exists()


def test_cli_refuses_an_existing_out(tmp_path, batch, capsys):
    assert _main("--batch", f"N4={batch}", "--seeds", "5..7", "--out", tmp_path) == 2
    assert "already exists" in capsys.readouterr().err


@pytest.mark.parametrize("name", ["market.csv", "trades.csv"])
def test_cli_refuses_a_missing_file(tmp_path, batch, capsys, name):
    (batch / "seed_6" / name).unlink()
    _refused(tmp_path, capsys, batch, "seed_6", name)


def test_cli_refuses_a_missing_seed(tmp_path, batch, capsys):
    _refused(tmp_path, capsys, batch, "seed_8", seeds="5..8")


def _edit(path, change):
    lines = path.read_text(encoding="utf-8").split("\n")[:-1]
    path.write_text("\n".join(change(lines)) + "\n", encoding="utf-8", newline="\n")


def _set(row, column, value):
    def change(lines):
        fields = lines[row].split(",")
        fields[column] = value
        lines[row] = ",".join(fields)
        return lines

    return change


@pytest.mark.parametrize(
    ("name", "change", "why"),
    [
        ("market.csv", lambda lines: lines[:9_000], "truncated"),
        ("market.csv", lambda lines: lines[:5] + lines[6:], "contiguous"),
        ("market.csv", _set(3, 1, "nan"), "fundamental"),
        ("market.csv", _set(3, 3, "nan"), "best_bid"),
        ("market.csv", _set(3, 4, "inf"), "best_ask"),
        ("market.csv", _set(3, 7, "inf"), "reference_price"),
        ("market.csv", _set(3, 7, ""), "reference_price"),
        ("market.csv", _set(3, 2, "calm"), "regime"),
        ("market.csv", _set(0, 0, "tick"), "header"),
        ("trades.csv", lambda lines: lines[:-1], "truncated"),
        ("trades.csv", _set(3, 2, "nan"), "price"),
        ("trades.csv", _set(3, 2, "0"), "price"),
        ("trades.csv", _set(3, 0, "10001"), "step"),
    ],
)
def test_cli_refuses_bad_input(tmp_path, batch, capsys, name, change, why):
    _edit(batch / "seed_6" / name, change)
    _refused(tmp_path, capsys, batch, "seed_6", name, why)


@pytest.mark.parametrize("name", ["market.csv", "trades.csv"])
def test_cli_refuses_a_file_cut_inside_its_last_line(tmp_path, batch, capsys, name):
    path = batch / "seed_6" / name
    path.write_bytes(path.read_bytes()[:-2])
    _refused(tmp_path, capsys, batch, "seed_6", name, "truncated")


@pytest.mark.parametrize(
    ("batches", "extra", "seeds", "why"),
    [
        (["N4"], (), "5..7", "NAME=DIR"),
        (["N4={d}", "N4={d}"], (), "5..7", "twice"),
        (["FF={d}"], (), "5..7", "headline"),
        (None, ("--headline", "N1"), "5..7", "headline"),
        (None, ("--not-anchored", "N1"), "5..7", "not-anchored"),
        (None, (), "5-7", "a..b"),
        (None, (), "7..5", "a..b"),
        (None, (), "999999..1000000", "test seed"),
    ],
)
def test_cli_refuses_bad_arguments(tmp_path, batch, capsys, batches, extra, seeds, why):
    batches = batches and [b.format(d=batch) for b in batches]
    _refused(tmp_path, capsys, batch, why, seeds=seeds, batches=batches, extra=extra)
