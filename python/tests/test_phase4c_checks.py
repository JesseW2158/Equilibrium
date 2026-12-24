"""Tests for equilibrium_analysis.phase4c_checks: fixed arrays with hand-computed answers.

The definitions are ADR-011 s7 and the draft thresholds file. No simulation runs here.
"""

from __future__ import annotations

import math
import re
from pathlib import Path

import numpy as np
import pytest

from equilibrium_analysis import phase4b_gate as g
from equilibrium_analysis import phase4c_checks as c

# --------------------------------------------------------------------------------------
# Student t quantile: reference values by numerical integration of the t density
# --------------------------------------------------------------------------------------


def reference_quantile(p: float, df: int) -> float:
    """t with P(T <= t) = p (p > 0.5): Simpson's rule on the density, then bisection."""
    const = math.exp(math.lgamma((df + 1) / 2) - math.lgamma(df / 2)) / math.sqrt(df * math.pi)
    n = 4000

    def cdf(t: float) -> float:
        x = np.linspace(0.0, t, n + 1)
        f = const * (1.0 + x * x / df) ** (-(df + 1) / 2)
        w = np.ones(n + 1)
        w[1:-1:2], w[2:-1:2] = 4.0, 2.0
        return 0.5 + float(np.sum(w * f)) * t / n / 3.0

    lo, hi = 0.0, 80.0
    for _ in range(60):
        mid = 0.5 * (lo + hi)
        lo, hi = (mid, hi) if cdf(mid) < p else (lo, mid)
    return lo


LEVELS = (0.0125, 0.0125 / 12, 0.0125 / 24, 0.0125 / 48)


@pytest.mark.parametrize("alpha", LEVELS)
def test_the_gates_t_quantile_is_accurate_at_the_attempts_199_degrees_of_freedom(alpha):
    assert g.t_quantile(1.0 - alpha, 199) == pytest.approx(
        reference_quantile(1.0 - alpha, 199), abs=1e-4
    )


def test_there_is_one_t_quantile_the_gates(monkeypatch):
    assert not hasattr(c, "_t_central")
    monkeypatch.setattr(g, "t_quantile", lambda p, df: 100.0)
    d = np.tile(np.arange(11.0)[:, None], (1, 12))[:, None, :]
    pair = read(d).pairs[0]
    assert pair.upper == pytest.approx(5.0 + 100.0 * math.sqrt(11.0 / 11.0))
    assert pair.lower == pytest.approx(5.0 - 100.0 * math.sqrt(11.0 / 11.0))


def test_fewer_than_11_seeds_have_no_t_bound():
    with pytest.raises(ValueError, match="df"):
        read(np.tile(np.arange(10.0)[:, None], (1, 12))[:, None, :])


# --------------------------------------------------------------------------------------
# The constants block
# --------------------------------------------------------------------------------------


def test_constants_block():
    assert c.DELTA == 5_000.0
    assert c.STEPS == 10_000
    assert c.ATTEMPT_BLOCKS == {"1": (51_200, 51_399), "rerun": (51_400, 51_599)}
    assert c.REHEARSAL_BLOCK == (1_600, 1_699)
    assert c.WINDOW == (1_001, 10_000)
    assert c.ALPHA == 0.05 / 4 == 0.0125
    assert c.MIN_ELIGIBLE == 190
    assert c.M0_BENCHMARK == 0.5
    assert c.TOO_GOOD_EDGE == 130_000.0
    assert c.LOOK_FAMILY == 4 and c.LOOK_HORIZON == 10
    assert c.ETA_B == 63.4
    assert c.LEARNERS == {"ff": 1, "n4": 4, "n2": 2, "n1": 1}
    assert c.GATED == ("FF-BR", "CCE-4", "CCE-2", "HS-4")


SANITY = Path(__file__).resolve().parents[2] / ".10x/sanity"


@pytest.mark.parametrize(
    "path", sorted(SANITY.glob("phase-4c-thresholds*.md")), ids=lambda p: p.stem
)
def test_the_thresholds_file_and_its_draft_state_the_same_numbers(path):
    text = path.read_text(encoding="utf-8")

    def numbers(pattern: str) -> list[float]:
        found = re.findall(pattern, text)
        assert found, pattern
        return [float(x.replace(",", "")) for x in found]

    assert set(numbers(r"delta = ([\d,]+) u units")) == {c.DELTA}
    assert set(numbers(r"m = (\d+), each item")) == {len(c.GATED)}
    assert set(numbers(r"alpha = 0\.05 / 4 = (0\.\d+)")) == {c.ALPHA}
    assert set(numbers(r"level (0\.\d+) per \(seat, k\) pair")) == {c.ALPHA}
    assert set(numbers(r"level (0\.\d+) / \(12 N\)")) == {c.ALPHA}
    assert set(numbers(r"at least (\d+) (?:eligible )?")) == {c.MIN_ELIGIBLE}
    assert set(numbers(r"mean edge above ([\d,]+) \(")) == {c.TOO_GOOD_EDGE}
    block = re.search(r"seeds ([\d,]+)-([\d,]+), 10,000 steps", text)
    assert tuple(int(x.replace(",", "")) for x in block.groups()) == c.ATTEMPT_BLOCKS["1"]
    rerun = re.search(r"rerun repeats every population and mode on ([\d,]+)-([\d,]+)", text)
    assert tuple(int(x.replace(",", "")) for x in rerun.groups()) == c.ATTEMPT_BLOCKS["rerun"]


# --------------------------------------------------------------------------------------
# Checks 3 and 3b: the two baselines, structural identity, the reading
# --------------------------------------------------------------------------------------


def mix_of(weights: dict[int, float]) -> np.ndarray:
    m = np.zeros(12)
    for k, w in weights.items():
        m[k] = w
    return m / m.sum()


def test_weighted_baseline_differs_from_the_realized_baseline():
    # u_i(k) = k on seed 0 and 10 + k on seed 1; sigma is half on k = 0 and half on k = 2
    u = np.array([np.arange(12.0), 10.0 + np.arange(12.0)])
    d = c.deviation_gains(u, mix_of({0: 1, 2: 1}))  # baseline 1 and 11
    assert np.array_equal(d, np.array([np.arange(12.0) - 1.0] * 2))
    r = c.realized_gains(u, np.array([2, 5]))  # baseline u(2) = 2 and u(5) = 15
    assert np.array_equal(r, np.array([np.arange(12.0) - 2.0, np.arange(12.0) - 5.0]))


def test_structural_identity_comes_from_the_support_and_from_the_play():
    assert list(np.flatnonzero(c.structural_from_mix(mix_of({7: 3})))) == [7]
    assert not c.structural_from_mix(mix_of({7: 3, 8: 1})).any()
    # seat 0 only ever played 3; seat 1 played 0 and 1
    played = np.array([[3, 0], [3, 1], [3, 1]])
    s = c.structural_from_play(played)
    assert list(np.flatnonzero(s[0])) == [3]
    assert not s[1].any()


def gains_of(per_k: dict[int, np.ndarray], n: int, default: float = -100.0) -> np.ndarray:
    """[n, 1, 12]: every pair is default +- 1 (alternating) unless given."""
    wiggle = np.where(np.arange(n) % 2 == 0, 1.0, -1.0)
    d = np.stack([default + wiggle for _ in range(12)], axis=1)
    for k, values in per_k.items():
        d[:, k] = values
    return d[:, None, :]


def read(d: np.ndarray, structural: np.ndarray | None = None, **kw) -> c.GainReading:
    structural = np.zeros(d.shape[1:], dtype=bool) if structural is None else structural
    return c.read_gains(d, structural, n_resamples=kw.pop("n_resamples", 500), **kw)


def test_the_bounds_of_one_pair_by_hand():
    d = np.tile(np.arange(1.0, 12.0)[:, None], (1, 12))[:, None, :]  # 1..11: variance 11
    r = read(d, delta=10.0)
    p = r.pairs[0]
    se = math.sqrt(11.0 / 11.0)
    assert p.mean == 6.0
    assert p.upper == pytest.approx(6.0 + reference_quantile(1 - 0.0125, 10) * se, abs=2e-3)
    assert p.lower == pytest.approx(6.0 - reference_quantile(1 - 0.0125 / 12, 10) * se, abs=2e-3)
    assert p.skew == pytest.approx(0.0, abs=1e-12)
    assert 6.0 < p.boot_upper <= 11.0
    assert r.reading == "supports"
    assert r.epsilon_upper == pytest.approx(p.upper)
    assert r.exploitability[0] == 6.0
    assert r.above_zero == (p.lower > 0.0)


def test_the_maximum_is_taken_outside_the_mean():
    # k = 1 and k = 2 gain 10 on alternating seeds: max of the means is 0, mean of the max is 10
    n = 20
    swing = np.where(np.arange(n) % 2 == 0, 10.0, -10.0)
    d = gains_of({0: np.zeros(n), 1: swing, 2: -swing}, n)
    structural = np.zeros((1, 12), dtype=bool)
    structural[0, 0] = True
    r = read(d, structural, delta=5_000.0)
    assert r.exploitability[0] == 0.0
    assert float(np.mean(np.max(d[:, 0, :], axis=1))) == 10.0


def test_reading_supports_against_and_inconclusive():
    n = 20
    wiggle = np.where(np.arange(n) % 2 == 0, 1.0, -1.0)
    ok = read(gains_of({}, n))
    assert ok.reading == "supports" and ok.epsilon_upper == 0.0 and not ok.above_zero
    bad = read(gains_of({5: 6_000.0 + wiggle}, n))
    assert bad.reading == "against" and bad.above_zero
    wide = read(gains_of({5: 4_000.0 + 10_000.0 * wiggle}, n))
    assert wide.reading == "inconclusive"
    assert wide.epsilon_upper > 5_000.0


def one_outlier(base: float, jump: float, n: int = 20) -> np.ndarray:
    d = np.full(n, base)
    d[-1] += jump
    return d


def test_t_and_bootstrap_disagreeing_reads_inconclusive():
    # n = 20, one seed differs. The t upper bound is base + 0.05 J + t_19 0.05 J (J > 0) or
    # base - 0.05 |J| + t_19 0.05 |J|; the bootstrap 98.75 % mean has at most 4 or at least 0
    # outliers in the resample.
    up = read(gains_of({0: one_outlier(0.0, 27_000.0)}, 20), n_resamples=4_000)
    p = up.pairs[0]
    assert p.upper <= c.DELTA < p.boot_upper
    assert up.reading == "inconclusive"
    down = read(gains_of({0: one_outlier(4_000.0, -27_000.0)}, 20), n_resamples=4_000)
    p = down.pairs[0]
    assert p.boot_upper <= c.DELTA < p.upper
    assert down.reading == "inconclusive"


def test_constant_positive_gains_are_inconclusive_not_against():
    r = read(gains_of({3: np.full(20, 7_000.0)}, 20))
    assert r.pairs[3].zero_variance
    assert r.reading == "inconclusive" and r.epsilon_upper is None


def test_constant_zero_gains_are_inconclusive_unless_structural():
    d = gains_of({3: np.zeros(20)}, 20)
    assert read(d).reading == "inconclusive"
    structural = np.zeros((1, 12), dtype=bool)
    structural[0, 3] = True
    r = read(d, structural)
    assert r.reading == "supports"
    assert r.pairs[3].structural and r.pairs[3].upper == 0.0 and r.pairs[3].lower == 0.0


def test_concentrated_play_is_found_from_the_sample_and_the_episodes():
    played = np.array([[3, 0], [3, 1], [3, 0], [5, 0]])  # p_3 = 3/4 at seat 0, p_0 = 3/4 at 1
    found = c.concentrated_play(np.array([[3, 0], [3, 1], [3, 0]]), played, 1_000.0)
    assert found == [c.Concentrated(0, 3, 0.25, 1_000.0)]  # seat 1's sample is mixed
    assert found[0].bound == 500.0
    # never anything else: that is the structural case, not this one
    assert c.concentrated_play(np.full((3, 1), 3), np.full((9, 1), 3), 1_000.0) == []


@pytest.mark.parametrize(
    "other_share, reading, eps", [(0.01, "supports", 3_000.0), (0.02, "inconclusive", 6_000.0)]
)
def test_the_concentrated_bound_decides_and_never_reads_against(other_share, reading, eps):
    d = gains_of({3: np.zeros(20)}, 20)
    rule = [c.Concentrated(0, 3, other_share, 150_000.0)]
    assert read(d).reading == "inconclusive"  # without the rule
    r = read(d, concentrated=rule)
    p = r.pairs[3]
    assert r.reading == reading and r.epsilon_upper == pytest.approx(eps)
    assert p.concentrated and not p.structural and not p.zero_variance
    assert p.upper == p.boot_upper == -p.lower == pytest.approx(eps)
    assert not r.above_zero


def test_the_concentrated_rule_touches_no_other_zero_variance_pair():
    d = gains_of({3: np.zeros(20), 4: np.zeros(20)}, 20)
    r = read(d, concentrated=[c.Concentrated(0, 3, 0.001, 1_000.0)])
    assert r.reading == "inconclusive" and r.pairs[4].zero_variance
    wiggle = np.where(np.arange(20) % 2 == 0, 1.0, -1.0)
    d = gains_of({3: np.zeros(20), 5: 6_000.0 + wiggle}, 20)
    assert read(d, concentrated=[c.Concentrated(0, 3, 0.001, 1_000.0)]).reading == "against"


def test_against_from_one_valid_pair_beside_a_zero_variance_pair():
    wiggle = np.where(np.arange(20) % 2 == 0, 1.0, -1.0)
    r = read(gains_of({3: np.zeros(20), 5: 6_000.0 + wiggle}, 20))
    assert r.reading == "against"


def test_a_sole_support_deviation_is_exactly_zero_and_a_duplicate_exactly_constant():
    rng = np.random.default_rng(1)
    u = rng.normal(0.0, 1e5, size=(50, 12))
    assert np.array_equal(c.deviation_gains(u, mix_of({4: 1}))[:, 4], np.zeros(50))
    # three supported strategies with identical payoffs, and a deviation worth exactly 3 more
    u[:, :3] = u[:, [0]]
    u[:, 5] = u[:, 0]
    d = c.deviation_gains(u, mix_of({0: 1, 1: 1, 2: 1}))
    assert np.array_equal(d[:, 5], np.zeros(50))


def test_vacuity_is_the_gain_over_uniform_play():
    u = np.zeros((3, 2, 12))
    u[:, 0, :] = np.arange(12.0)  # D_0 = 11 - 5.5
    u[:, 1, :] = 7.0  # D_1 = 0
    gains = c.uniform_gain(u)
    assert gains.tolist() == [5.5, 0.0]
    assert c.vacuous(gains, delta=5.5)
    assert not c.vacuous(gains, delta=5.4)


# --------------------------------------------------------------------------------------
# Check 4: Goodman-Kruskal gamma and the rank shares
# --------------------------------------------------------------------------------------


def test_gamma_counts_with_ties_and_one_sided_steps():
    nan = math.nan
    inventory = np.array([[1, 2, 3], [1, 2, 3], [4, 4, 0], [5, 1, 0]])
    price = np.array(
        [
            [103.0, 102.0, 102.0],  # (0,1) D, (0,2) D, (1,2) tie
            [nan, nan, 100.0],  # one posting dealer: no pair
            [101.0, 102.0, 100.0],  # (0,1) inventory tie, (0,2) C, (1,2) C
            [99.0, nan, 100.0],  # (0,2): inventory 5 > 0, price lower: D
        ]
    )
    conc, disc, ties = c.gamma_counts(inventory, price)
    assert (conc, disc, ties) == (2, 3, 2)
    assert c.gamma_value(conc, disc) == pytest.approx(-0.2)
    assert math.isnan(c.gamma_value(0, 0))
    all_tied = c.gamma_counts(np.array([[1, 1]]), np.array([[100.0, 101.0]]))
    assert all_tied == (0, 0, 1)


def test_rank_share_credits_one_over_m_t():
    nan = math.nan
    inventory = np.array([[5, 5, 1], [2, 2, 2], [9, 1, 0], [3, 1, 2]])
    ask = np.array(
        [
            [101.0, 101.0, 101.0],  # two tied largest, three hold the best: 2 x 1/6
            [101.0, 102.0, 103.0],  # all inventories equal: does not qualify
            [101.0, nan, nan],  # one posting dealer: does not qualify
            [102.0, 101.0, 101.0],  # the largest (dealer 0) does not hold the best ask
        ]
    )
    credit, benchmark, steps = c.rank_share(inventory, ask, largest=True)
    assert steps == 2
    assert credit == pytest.approx(1 / 3)
    assert benchmark == pytest.approx(2 / 3)  # 1 / 3 per qualifying step
    bid = np.array([[99.0, 98.0, 97.0]])
    credit, benchmark, steps = c.rank_share(np.array([[3, -2, -2]]), bid, largest=False)
    assert (credit, steps) == (0.0, 1)
    bid = np.array([[99.0, 99.0, 97.0]])  # best bid 99 held by two, one of them shortest
    credit, _, _ = c.rank_share(np.array([[3, -2, -2]]), bid, largest=False)
    assert credit == pytest.approx(1 / 4)  # 1 / (m = 2 x t = 2)


def test_hs_side_needs_190_eligible_seeds():
    values = np.full(200, -0.5)
    values[:11] = math.nan  # 189
    side = c.gamma_side(values, n_resamples=200)
    assert side.eligible == 189 and side.excluded == 11 and not side.evaluable
    values[0] = -0.5
    side = c.gamma_side(values, n_resamples=200)
    assert side.eligible == 190 and side.evaluable
    assert side.mean == -0.5 and side.upper == -0.5 and side.passes


# --------------------------------------------------------------------------------------
# Checks 5 and 6
# --------------------------------------------------------------------------------------


def test_m0_is_a_ratio_of_sums_and_a_seed_without_fills_is_excluded():
    # seed 0: dealer A 10 shares at markout 1, dealer B 30 shares at 3: (10 + 90) / 40, not 2
    num = np.array([10.0 + 90.0, 0.0, 6.0])
    den = np.array([40.0, 0.0, 2.0])
    values = c.per_seed_ratio(num, den)
    assert values[0] == 2.5 and math.isnan(values[1]) and values[2] == 3.0


def test_paired_differences_use_only_seeds_with_both_values():
    nan = math.nan
    a = np.array([1.0, nan, 3.0, 4.0])  # N = 1
    b = np.array([2.0, 5.0, nan, 9.0])  # N = 2
    assert c.paired_differences(b, a).tolist() == [1.0, 5.0]


def test_trend_and_benchmark_readings():
    assert c.trend_reading(-2.0, -1.0) == "falls"
    assert c.trend_reading(1.0, 2.0) == "rises"
    assert c.trend_reading(-1.0, 1.0) == "not resolved"
    assert c.benchmark_reading(0.6, 0.9) == "above the competitive benchmark"
    assert c.benchmark_reading(0.1, 0.4) == "at or below it"
    assert c.benchmark_reading(0.4, 0.6) == "not resolved"
    assert c.benchmark_reading(0.5, 0.6) == "not resolved"


def test_grid_masses():
    m = np.arange(12.0)
    masses = c.grid_masses(m / m.sum())
    assert masses["f1"] == pytest.approx((1 + 3 + 5 + 7 + 9 + 11) / 66)
    assert masses["join"] == pytest.approx((4 + 5 + 6 + 7) / 66)
    assert masses["behind"] == pytest.approx((8 + 9 + 10 + 11) / 66)


# --------------------------------------------------------------------------------------
# Checks 1 and 2
# --------------------------------------------------------------------------------------


def test_regret_series_with_a_voided_episode_and_the_bound():
    u = np.array([[1.0, 3.0], [2.0, 0.0], [9.0, 900.0]])
    r = c.regret_series(u, np.array([0, 1, 0]), np.array([False, False, True]), scale=10.0)
    assert r.e_ok.tolist() == [1, 2, 2]
    # scaled: R = (0, 0.2) then (0.2, 0.2); the voided episode changes nothing
    assert r.scaled == pytest.approx([0.2, 0.1, 0.1])
    assert r.raw == pytest.approx([2.0, 1.0, 1.0])
    assert c.regret_bound(3) == pytest.approx(2 * math.sqrt(12 / 3))
    assert math.isnan(c.regret_bound(0))


def test_regret_series_clips_the_scaled_payoff_only():
    u = np.array([[0.0, 50.0]])
    r = c.regret_series(u, np.array([0]), np.array([False]), scale=10.0)
    assert r.scaled == pytest.approx([1.0])
    assert r.raw == pytest.approx([50.0])


def test_regret_before_any_update_is_zero():
    u = np.array([[1.0, 3.0]])
    r = c.regret_series(u, np.array([0]), np.array([True]), scale=10.0)
    assert r.scaled.tolist() == [0.0] and r.e_ok.tolist() == [0]


def test_epsilon_ratio_uses_the_second_half_and_is_undefined_for_a_flat_game():
    u = np.tile(np.arange(12.0), (4, 1))
    u[:2] = 1_000.0 * np.arange(12.0)  # the first half must not count
    spread, ratio = c.epsilon_ratio(2.2, u, np.zeros(4, dtype=bool), scale=100.0)
    assert spread == 11.0 and ratio == pytest.approx(0.2)
    flat = np.full((4, 12), 5.0)
    spread, ratio = c.epsilon_ratio(2.2, flat, np.zeros(4, dtype=bool), scale=100.0)
    assert spread == 0.0 and ratio is None
    _, ratio = c.epsilon_ratio(1.0, u * 1e-12, np.zeros(4, dtype=bool), scale=100.0)
    assert ratio is None  # range below 1e-9 x S
    voided = np.array([False, False, False, True])
    u2 = u.copy()
    u2[3] = 1e6 * np.arange(12.0)
    spread, _ = c.epsilon_ratio(1.0, u2, voided, scale=100.0)
    assert spread == 11.0


def one_hot(k: int, n: int = 3) -> np.ndarray:
    v = np.zeros(n)
    v[k] = 1.0
    return v


def test_l1_at_half_and_the_last_iterate_windows():
    # 20 episodes: 0..9 play action 0, 10..17 action 1, 18..19 action 2
    mixes = np.array([one_hot(0)] * 10 + [one_hot(1)] * 8 + [one_hot(2)] * 2)
    voided = np.zeros(20, dtype=bool)
    assert c.average_mix(mixes, voided, 10).tolist() == [1.0, 0.0, 0.0]
    assert c.average_mix(mixes, voided, 20) == pytest.approx([0.5, 0.4, 0.1])
    assert c.stability(mixes, voided, 20) == pytest.approx(0.5 + 0.4 + 0.1)
    last, previous = c.last_iterate_windows(mixes)
    assert last.tolist() == [0.0, 0.0, 1.0]  # episodes 18-19
    assert previous.tolist() == [0.0, 1.0, 0.0]  # episodes 16-17
    assert c.l1(last, previous) == 2.0


def test_average_mix_skips_voided_episodes_and_is_uniform_before_any():
    mixes = np.array([one_hot(0), one_hot(1), one_hot(2)])
    voided = np.array([False, True, False])
    assert c.average_mix(mixes, voided, 3).tolist() == [0.5, 0.0, 0.5]
    assert c.average_mix(mixes, voided, 0) == pytest.approx([1 / 3] * 3)
