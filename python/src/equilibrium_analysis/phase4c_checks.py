"""Phase 4c statistics: the numbers and the pure functions on arrays (ADR-011 s5-s9;
``.10x/sanity/phase-4c-thresholds.md`` and its draft, which fix the levels, windows and readings).

Nothing here reads a file. ``phase4c_load.py`` reads the runner's output and
``phase4c_eval.py`` is the command line.
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass

import numpy as np

from equilibrium_analysis import phase4a_metrics as pm
from equilibrium_analysis import phase4b_gate as gate

# ======================================================================================
# Constants fixed by the draft thresholds file (the only place a number is written)
# ======================================================================================

DELTA = 5_000.0  # the tolerance in u units; confirmed by the user on 2026-12-23
STEPS = 10_000
MAX_REFERENCE_GAP = 1_000.0  # ticks of |reference - fundamental|; above it a run diverged
WINDOW = (1_001, 10_000)  # checks 4 to 6, inclusive steps
ATTEMPT_BLOCKS = {"1": (51_200, 51_399), "rerun": (51_400, 51_599)}
REHEARSAL_BLOCK = (1_600, 1_699)

# Family: m = 4 gated items, each at alpha = 0.05 / 4; upper bounds at ALPHA, lower bounds at
# ALPHA / (12 N)
FAMILY_ALPHA = 0.05
GATED = ("FF-BR", "CCE-4", "CCE-2", "HS-4")
ALPHA = FAMILY_ALPHA / len(GATED)

POPULATIONS = ("ff", "n4", "n2", "n1")
LEARNERS = {"ff": 1, "n4": 4, "n2": 2, "n1": 1}
JOINT_POPULATIONS = ("n4", "n2")  # check 3b
LEARNER_PAYOFF_KEYS = ("edge", "pnl_fund")
ETA_B = 63.4

MIN_ELIGIBLE = 190  # checks 4, 5 and 6
M0_BENCHMARK = 0.5  # ticks per share, check 6
LOOK_HORIZON = 10
LOOK_FAMILY = 4
TOO_GOOD_EDGE = 130_000.0
REHEARSAL_ELIGIBLE_PERCENT = 95  # rehearsal: min_eligible as a share of its block, 190 of 200
FIXED_MAKERS = {"ff": 3, "n4": 0, "n2": 0, "n1": 0}  # fixed_spread_maker seats of each population

# Checks 1 and 2
REGRET_BOUND_FACTOR = 2.0 * math.sqrt(12.0)  # E[max_k R_k+ / T] <= 2 sqrt(12 / T)
RANGE_FLOOR = 1e-9  # times S: below it the epsilon ratio is undefined
LAST_ITERATE_SHARE = 10  # the windows are the last and previous 1/10 of the episodes
TRAJECTORY_POINTS = 200

NUM_STRATEGIES = 12


# ======================================================================================
# Checks 3 and 3b
# ======================================================================================


def deviation_gains(u: np.ndarray, mix: Sequence[float]) -> np.ndarray:
    """Check 3: ``d_k = u(k) - sum_j sigma(j) u(j)`` per seed, ``u`` [seed, 12].

    Summed as ``sum_j sigma(j) (u(k) - u(j))``, the same number for a normalised mix, so that a
    deviation whose payoffs equal (or differ by a constant from) the supported ones is exactly
    that constant and not rounding noise."""
    u = np.asarray(u, dtype=float)
    d = np.zeros_like(u)
    for j, weight in enumerate(np.asarray(mix, dtype=float)):
        if weight > 0.0:
            d += weight * (u - u[:, [j]])
    return d


def realized_gains(u: np.ndarray, played: np.ndarray) -> np.ndarray:
    """Check 3b: ``d_k = u(k) - u(played)`` per seed, ``u`` [seed, 12]."""
    u = np.asarray(u, dtype=float)
    return u - np.take_along_axis(u, np.asarray(played, dtype=int)[:, None], axis=1)


def structural_from_mix(mix: Sequence[float]) -> np.ndarray:
    """Check 3: k is structurally identical only when it is the sole positive strategy."""
    positive = np.asarray(mix, dtype=float) > 0.0
    return positive if positive.sum() == 1 else np.zeros(positive.size, dtype=bool)


def structural_from_play(profiles: np.ndarray) -> np.ndarray:
    """Check 3b: ``profiles`` [episode, learner] of the non-voided episodes; [learner, 12]."""
    profiles = np.asarray(profiles, dtype=int)
    out = np.zeros((profiles.shape[1], NUM_STRATEGIES), dtype=bool)
    for i in range(profiles.shape[1]):
        only = np.unique(profiles[:, i])
        if only.size == 1:
            out[i, only[0]] = True
    return out


@dataclass(frozen=True)
class Pair:
    """One (seat, k) deviation. ``upper``, ``lower`` and ``boot_upper`` are None for a
    zero-sample-variance d_k that is neither structurally zero nor ``concentrated``."""

    seat: int  # learner index
    k: int
    mean: float
    sd: float
    skew: float | None
    upper: float | None
    lower: float | None
    boot_upper: float | None
    structural: bool
    zero_variance: bool
    concentrated: bool = False


@dataclass(frozen=True)
class Concentrated:
    """Check 3b, a learner that played k on every sampled profile but not in every non-voided
    episode (ADR-011 s7). d_k is 0 on every seed only because the sample never drew the other
    episodes. Those hold the exact share ``other_share`` of the joint distribution, so
    |E[d_k]| <= 2 x payoff_bound x other_share, if no expected payoff exceeds payoff_bound."""

    seat: int  # learner index
    k: int
    other_share: float  # 1 - p_k
    payoff_bound: float  # B

    @property
    def bound(self) -> float:
        return 2.0 * self.payoff_bound * self.other_share


def concentrated_play(
    sampled: np.ndarray, played: np.ndarray, payoff_bound: float
) -> list[Concentrated]:
    """``sampled`` [seed, learner] and ``played`` [non-voided episode, learner]."""
    out = []
    for i in range(sampled.shape[1]):
        k = int(sampled[0, i])
        other = float(np.mean(played[:, i] != k))
        if np.all(sampled[:, i] == k) and other > 0.0:
            out.append(Concentrated(i, k, other, payoff_bound))
    return out


@dataclass(frozen=True)
class GainReading:
    reading: str  # supports, against or inconclusive
    epsilon_upper: float | None  # max(0, max upper bound); None if a pair has no bound
    above_zero: bool  # some lower bound is above 0 (separate diagnostic)
    exploitability: list[float]  # per learner, max_k mean(d_k): upward biased
    epsilon_by_seat: list[float | None]
    pairs: list[Pair]


def pair_bounds(
    d: np.ndarray, seat: int, k: int, structural: bool, *, alpha_lower: float, n_resamples: int,
    concentrated: Concentrated | None = None,
) -> Pair:  # fmt: skip
    """The bounds of one (seat, k): the t upper bound at ALPHA, the t lower bound at
    ``alpha_lower`` and the percentile-bootstrap upper bound at ALPHA. The t quantile is
    ``phase4b_gate``'s, so at least 11 seeds are needed.

    When every value of d_k is equal there is no bound and the item is inconclusive, unless d_k
    is structurally zero (bound exactly 0) or ``concentrated`` (its known bound, and the
    negative of it below, which can never read "against"). Only the bootstrap items, such as
    HS-4, return the constant as their bound."""
    if structural:  # gain 0 exactly
        return Pair(seat, k, 0.0, 0.0, None, 0.0, 0.0, 0.0, True, False)
    if concentrated is not None:
        b = concentrated.bound
        return Pair(seat, k, 0.0, 0.0, None, b, -b, b, False, False, concentrated=True)
    d = np.asarray(d, dtype=float)
    n = d.size
    mean = float(np.mean(d))
    if n < 2 or float(np.ptp(d)) == 0.0:
        return Pair(seat, k, mean, 0.0, None, None, None, None, False, True)
    sd = float(np.std(d, ddof=1))
    se = sd / math.sqrt(n)
    centred = d - mean
    skew = float(np.mean(centred**3) / np.mean(centred**2) ** 1.5)
    boot = pm.mean_ci(d, level=1.0 - 2.0 * ALPHA, n_resamples=n_resamples)
    return Pair(
        seat,
        k,
        mean,
        sd,
        skew,
        mean + gate.t_quantile(1.0 - ALPHA, n - 1) * se,
        mean - gate.t_quantile(1.0 - alpha_lower, n - 1) * se,
        boot.high,
        False,
        False,
    )


def read_gains(
    gains: np.ndarray,
    structural: np.ndarray,
    *,
    delta: float = DELTA,
    n_resamples: int = pm.BOOTSTRAP_RESAMPLES,
    concentrated: Sequence[Concentrated] = (),
) -> GainReading:
    """The three-way reading of one item. ``gains`` [seed, learner, 12]; the lower bounds are
    Bonferroni over the 12 x N pairs. "supports" needs every upper bound, t and bootstrap, at or
    below delta; "against" needs one valid lower bound above delta."""
    gains = np.asarray(gains, dtype=float)
    n_learners = gains.shape[1]
    alpha_lower = ALPHA / (NUM_STRATEGIES * n_learners)
    known = {(x.seat, x.k): x for x in concentrated}
    pairs = [
        pair_bounds(
            gains[:, i, k], i, k, bool(structural[i][k]),
            alpha_lower=alpha_lower, n_resamples=n_resamples, concentrated=known.get((i, k)),
        )
        for i in range(n_learners)
        for k in range(NUM_STRATEGIES)
    ]  # fmt: skip
    by_seat = [pairs[i * NUM_STRATEGIES : (i + 1) * NUM_STRATEGIES] for i in range(n_learners)]
    epsilon_by_seat = [
        None if any(p.upper is None for p in mine) else max(0.0, max(p.upper for p in mine))
        for mine in by_seat
    ]
    against = any(p.lower is not None and p.lower > delta for p in pairs)
    supports = all(
        p.upper is not None and p.upper <= delta and p.boot_upper <= delta for p in pairs
    )
    return GainReading(
        "against" if against else "supports" if supports else "inconclusive",
        None if None in epsilon_by_seat else max(epsilon_by_seat),
        any(p.lower is not None and p.lower > 0.0 for p in pairs),
        [max(p.mean for p in mine) for mine in by_seat],
        epsilon_by_seat,
        pairs,
    )


def uniform_gain(u: np.ndarray) -> np.ndarray:
    """D_i = max_k mean u_i(k) - (1/12) sum_k mean u_i(k), ``u`` [seed, learner, 12]."""
    means = np.mean(np.asarray(u, dtype=float), axis=0)
    return np.max(means, axis=1) - np.mean(means, axis=1)


def vacuous(gains: np.ndarray, delta: float = DELTA) -> bool:
    """Every seat's gain over uniform play is within delta, so uniform play would also pass."""
    return bool(np.all(np.asarray(gains) <= delta))


# ======================================================================================
# Check 4
# ======================================================================================


def gamma_counts(inventory: np.ndarray, price: np.ndarray) -> tuple[int, int, int]:
    """Concordant, discordant and tied dealer pairs over the steps of one side. Both arrays are
    [step, dealer]; a NaN price is a dealer not posting on the side."""
    concordant = discordant = tied = 0
    n = inventory.shape[1]
    for i in range(n):
        for j in range(i + 1, n):
            both = np.isfinite(price[:, i]) & np.isfinite(price[:, j])
            s = np.sign(inventory[both, i] - inventory[both, j]) * np.sign(
                price[both, i] - price[both, j]
            )
            concordant += int(np.sum(s > 0))
            discordant += int(np.sum(s < 0))
            tied += int(np.sum(s == 0))
    return concordant, discordant, tied


def gamma_value(concordant: int, discordant: int) -> float:
    """Goodman-Kruskal gamma, NaN when C + D = 0."""
    total = concordant + discordant
    return math.nan if total == 0 else (concordant - discordant) / total


def rank_share(
    inventory: np.ndarray, price: np.ndarray, *, largest: bool
) -> tuple[float, float, int]:
    """The rank-share form over one seed. ``largest``: the dealers with the largest inventory
    holding the best (lowest) ask; otherwise the shortest holding the best (highest) bid.
    Returns (sum of credits 1 / (m t), sum of 1 / n_posting, qualifying steps)."""
    posting = np.isfinite(price)
    n = posting.sum(axis=1)
    worst = -np.inf if largest else np.inf
    inv = np.where(posting, inventory, worst)
    extreme = inv.max(axis=1) if largest else inv.min(axis=1)
    tied = posting & (inv == extreme[:, None])
    t = tied.sum(axis=1)
    quote = np.where(posting, price, np.inf if largest else -np.inf)
    best = quote.min(axis=1) if largest else quote.max(axis=1)
    holders = posting & (quote == best[:, None])
    m = holders.sum(axis=1)
    ok = (n >= 2) & (t < n)  # not every posting dealer holds the same inventory
    credit = (tied & holders).sum(axis=1)[ok] / (m[ok] * t[ok])
    return float(np.sum(credit)), float(np.sum(1.0 / n[ok])), int(np.sum(ok))


@dataclass(frozen=True)
class GammaSide:
    eligible: int
    excluded: int  # seeds with C + D = 0
    evaluable: bool  # at least MIN_ELIGIBLE eligible seeds
    mean: float | None
    upper: float | None  # one-sided percentile bootstrap at ALPHA
    passes: bool


def gamma_side(
    values: np.ndarray,
    *,
    min_eligible: int = MIN_ELIGIBLE,
    n_resamples: int = pm.BOOTSTRAP_RESAMPLES,
) -> GammaSide:
    values = np.asarray(values, dtype=float)
    kept = values[np.isfinite(values)]
    excluded = values.size - kept.size
    evaluable = kept.size >= max(2, min_eligible)
    if kept.size < 2:
        mean = float(kept[0]) if kept.size else None
        return GammaSide(kept.size, excluded, False, mean, None, False)
    b = pm.mean_ci(kept, level=1.0 - 2.0 * ALPHA, n_resamples=n_resamples)
    return GammaSide(kept.size, excluded, evaluable, b.estimate, b.high, evaluable and b.high < 0.0)


# ======================================================================================
# Checks 5 and 6
# ======================================================================================


def per_seed_ratio(num: np.ndarray, den: np.ndarray) -> np.ndarray:
    """Ratio of sums within each seed; NaN where the denominator is 0 (no fill, no quote)."""
    num, den = np.asarray(num, dtype=float), np.asarray(den, dtype=float)
    return np.divide(num, den, out=np.full(num.shape, np.nan), where=den != 0.0)


def paired_differences(a: np.ndarray, b: np.ndarray) -> np.ndarray:
    """``a - b`` per seed over the seeds where both exist."""
    d = np.asarray(a, dtype=float) - np.asarray(b, dtype=float)
    return d[np.isfinite(d)]


def trend_reading(low: float, high: float) -> str:
    return "falls" if high < 0.0 else "rises" if low > 0.0 else "not resolved"


def benchmark_reading(low: float, high: float, benchmark: float = M0_BENCHMARK) -> str:
    if low > benchmark:
        return "above the competitive benchmark"
    return "at or below it" if high < benchmark else "not resolved"


def grid_masses(mix: Sequence[float]) -> dict[str, float]:
    """The mass of a mix on f = 1, on join and on behind (k = 4 p + 2 si + fi, ADR-011 s1)."""
    m = np.asarray(mix, dtype=float)
    k = np.arange(m.size)
    return {
        "f1": float(m[k % 2 == 1].sum()),
        "join": float(m[k // 4 == 1].sum()),
        "behind": float(m[k // 4 == 2].sum()),
    }


# ======================================================================================
# Checks 1 and 2
# ======================================================================================


@dataclass(frozen=True)
class RegretSeries:
    e_ok: np.ndarray  # non-voided episodes up to each episode
    scaled: np.ndarray  # max(0, max_k R_k) / e_ok in u_hat units
    raw: np.ndarray  # the same from the unscaled payoffs


def regret_series(
    u: np.ndarray, played: np.ndarray, voided: np.ndarray, scale: float
) -> RegretSeries:
    """``u`` [episode, k] unscaled, ``played`` and ``voided`` per episode. A voided episode
    updates nothing; before any update the regret is 0."""
    u = np.asarray(u, dtype=float)
    played = np.asarray(played, dtype=int)
    live = ~np.asarray(voided, dtype=bool)
    e_ok = np.cumsum(live)

    def series(values: np.ndarray) -> np.ndarray:
        step = values - np.take_along_axis(values, played[:, None], axis=1)
        total = np.cumsum(np.where(live[:, None], step, 0.0), axis=0)
        return np.maximum(0.0, total.max(axis=1)) / np.maximum(e_ok, 1)

    return RegretSeries(e_ok, series(np.clip(u / scale, -1.0, 1.0)), series(u))


def regret_bound(e_ok: float) -> float:
    """The expectation bound 2 sqrt(12 / T), reported and not gated."""
    return math.nan if e_ok <= 0 else REGRET_BOUND_FACTOR / math.sqrt(e_ok)


def epsilon_ratio(
    epsilon: float, u: np.ndarray, voided: np.ndarray, scale: float
) -> tuple[float, float | None]:
    """The range of the 12 mean counterfactual payoffs over the second half of the episodes, and
    epsilon over it; the ratio is None (undefined, never small) below RANGE_FLOOR x S."""
    half = len(u) // 2
    live = ~np.asarray(voided, dtype=bool)[half:]
    if not live.any():
        return math.nan, None
    means = np.mean(np.asarray(u, dtype=float)[half:][live], axis=0)
    spread = float(means.max() - means.min())
    return spread, None if spread < RANGE_FLOOR * scale else epsilon / spread


def average_mix(mixes: np.ndarray, voided: np.ndarray, e: int) -> np.ndarray:
    """The learner's average mix after ``e`` episodes: the mean of the mixes in force over the
    non-voided ones, uniform before any."""
    live = np.asarray(mixes, dtype=float)[:e][~np.asarray(voided, dtype=bool)[:e]]
    k = np.asarray(mixes).shape[1]
    return live.mean(axis=0) if len(live) else np.full(k, 1.0 / k)


def l1(a: np.ndarray, b: np.ndarray) -> float:
    return float(np.sum(np.abs(np.asarray(a) - np.asarray(b))))


def stability(mixes: np.ndarray, voided: np.ndarray, e: int) -> float:
    """Check 2: the L1 distance between the average mix at e and at e / 2."""
    return l1(average_mix(mixes, voided, e), average_mix(mixes, voided, e // 2))


def last_iterate_windows(mixes: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """The mean mix in force over the last 10 % of the episodes and over the previous 10 %."""
    mixes = np.asarray(mixes, dtype=float)
    w = max(1, len(mixes) // LAST_ITERATE_SHARE)
    last = mixes[-w:].mean(axis=0)
    previous = mixes[-2 * w : -w]
    return last, previous.mean(axis=0) if len(previous) else last


def thinned(n: int, points: int = TRAJECTORY_POINTS) -> np.ndarray:
    """At most ``points`` episode indices of 0..n-1, evenly spaced, the last included."""
    return np.unique(np.linspace(0, n - 1, min(n, points)).round().astype(int))
