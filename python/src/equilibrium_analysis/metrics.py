"""Metrics the project reports: Sharpe, drawdown, Calmar, spread, markout, bootstrap CIs.

Every function takes plain sequences or numpy arrays of numbers, returns a Python float (or a
small frozen dataclass) and raises ``ValueError`` with a clear message on input that has no
meaningful answer (empty, mismatched lengths, a horizon below 1, NaN or infinity).

Conventions (spec section 6, ADR-006, ADR-007):

* A *path* is a PnL series over time. A *sample* has one value per seed (one episode each).
* Prices and PnL are in ticks (or cash); nothing here annualises anything.
"""

from __future__ import annotations

import math
from collections.abc import Callable, Sequence
from dataclasses import dataclass

import numpy as np

# --------------------------------------------------------------------------------------
# Input checking
# --------------------------------------------------------------------------------------


def _as_finite_1d(values: Sequence[float] | np.ndarray, name: str) -> np.ndarray:
    """Convert to a 1-D float array and require every entry to be finite."""
    array = np.asarray(values, dtype=float)
    if array.ndim != 1:
        raise ValueError(f"{name} must be 1-D, got {array.ndim} dimensions")
    if not np.all(np.isfinite(array)):
        raise ValueError(f"{name} must contain only finite values")
    return array


# --------------------------------------------------------------------------------------
# Across-seed and path statistics
# --------------------------------------------------------------------------------------


def sharpe_across_seeds(pnl: Sequence[float] | np.ndarray) -> float:
    """Sharpe ratio across episodes: ``mean(pnl) / std(pnl, ddof=1)``.

    ``pnl`` holds one terminal PnL per seed. The ratio is not annualised. The standard
    deviation is the sample one (divide by n - 1), so at least 2 values are needed, and it
    must be non-zero.
    """
    values = _as_finite_1d(pnl, "pnl")
    if values.size < 2:
        raise ValueError(f"sharpe needs at least 2 values, got {values.size}")
    std = float(np.std(values, ddof=1))
    if std == 0.0:
        raise ValueError("sharpe is undefined: the standard deviation of pnl is 0")
    return float(np.mean(values)) / std


def max_drawdown(path: Sequence[float] | np.ndarray) -> float:
    """Largest fall of a PnL path below its running peak. Always >= 0.

    The running peak starts at 0, the PnL before the first step, so
    ``peak_t = max(0, path_0, ..., path_t)`` and the result is ``max_t (peak_t - path_t)``.
    This is the same definition as the C++ ``AgentSummary::max_drawdown_fund``.
    """
    values = _as_finite_1d(path, "path")
    if values.size == 0:
        raise ValueError("path is empty")
    peak = 0.0
    worst = 0.0
    for value in values:
        peak = max(peak, float(value))
        worst = max(worst, peak - float(value))
    return worst


def calmar(final_pnl: float, max_dd: float) -> float:
    """Calmar ratio: ``final_pnl / max_dd``; NaN when ``max_dd`` is 0.

    ``max_dd`` is a drawdown as returned by :func:`max_drawdown`, so a negative one is an
    error.
    """
    if not (math.isfinite(final_pnl) and math.isfinite(max_dd)):
        raise ValueError("final_pnl and max_dd must be finite")
    if max_dd < 0.0:
        raise ValueError(f"max_dd must be >= 0, got {max_dd}")
    if max_dd == 0.0:
        return math.nan
    return final_pnl / max_dd


# --------------------------------------------------------------------------------------
# Fill-based measures
# --------------------------------------------------------------------------------------


@dataclass(frozen=True)
class PassiveFill:
    """One fill seen from the passive (liquidity-providing) agent.

    ``side`` is "buy" if the passive agent bought (its resting bid was hit) and "sell" if it
    sold (its resting ask was lifted). ``step`` is the step the fill happened in.
    """

    step: int
    side: str
    price: float
    qty: float

    def __post_init__(self) -> None:
        if self.side not in ("buy", "sell"):
            raise ValueError(f"side must be 'buy' or 'sell', got {self.side!r}")
        if not self.qty > 0.0:
            raise ValueError(f"qty must be > 0, got {self.qty}")
        if self.step < 0:
            raise ValueError(f"step must be >= 0, got {self.step}")
        if not math.isfinite(self.price):
            raise ValueError("price must be finite")


def _sign(fill: PassiveFill) -> int:
    """+1 for a passive sell, -1 for a passive buy: the sign of what the provider gains
    when the price falls."""
    return 1 if fill.side == "sell" else -1


def _weighted_mean_over_fills(
    fills: Sequence[PassiveFill],
    ref: Sequence[float] | np.ndarray,
    horizon: int,
    per_fill_value: Callable[[PassiveFill, np.ndarray, int], float],
) -> float:
    """Quantity-weighted mean of ``per_fill_value`` over the fills that have a price at
    ``step + horizon``.

    ``per_fill_value(fill, ref, horizon)`` returns the value for one fill. A fill whose
    ``step + horizon`` is past the last index of ``ref`` is skipped.
    """
    if horizon < 1:
        raise ValueError(f"horizon must be >= 1, got {horizon}")
    prices = _as_finite_1d(ref, "ref")
    weighted_sum = 0.0
    total_qty = 0.0
    for fill in fills:
        if fill.step + horizon >= prices.size:
            continue
        weighted_sum += fill.qty * per_fill_value(fill, prices, horizon)
        total_qty += fill.qty
    if total_qty == 0.0:
        raise ValueError("no fills with step + horizon inside ref (no fills to average)")
    return weighted_sum / total_qty


def realised_spread(
    fills: Sequence[PassiveFill], ref: Sequence[float] | np.ndarray, horizon: int
) -> float:
    """What the liquidity provider earned per share once the price had ``horizon`` steps to move.

    Per fill at step t: ``d * (price - ref[t + horizon])`` with ``d = +1`` for a passive sell
    and ``-1`` for a passive buy. The result is the quantity-weighted mean over fills, in
    ticks per share. ``ref[t]`` is the reference price at the end of step t. Fills with
    ``t + horizon`` beyond the end of ``ref`` are skipped; if none remain, ``ValueError``.
    """

    def value(fill: PassiveFill, prices: np.ndarray, h: int) -> float:
        return _sign(fill) * (fill.price - float(prices[fill.step + h]))

    return _weighted_mean_over_fills(fills, ref, horizon, value)


def markout(fills: Sequence[PassiveFill], ref: Sequence[float] | np.ndarray, horizon: int) -> float:
    """Move of the reference price against the passive side, after ``horizon`` steps.

    Per fill at step t: ``d * (ref[t + horizon] - ref[t])`` with ``d = +1`` for a passive sell
    and ``-1`` for a passive buy. Positive means the price moved against the provider (it
    sold and the price rose, or it bought and the price fell). This is the "move against the
    passive side" of ADR-007 item 3, computed here per fill rather than per aggressor order.
    The result is the quantity-weighted mean over fills, in ticks per share. Fills with
    ``t + horizon`` beyond the end of ``ref`` are skipped; if none remain, ``ValueError``.
    """

    def value(fill: PassiveFill, prices: np.ndarray, h: int) -> float:
        return _sign(fill) * (float(prices[fill.step + h]) - float(prices[fill.step]))

    return _weighted_mean_over_fills(fills, ref, horizon, value)


# --------------------------------------------------------------------------------------
# Bootstrap (ADR-006)
# --------------------------------------------------------------------------------------


@dataclass(frozen=True)
class Interval:
    """A point estimate with a confidence interval at the stated ``level``."""

    estimate: float
    low: float
    high: float
    level: float


def bootstrap_ci(
    samples: Sequence[Sequence[float] | np.ndarray],
    statistic: Callable[..., float],
    *,
    n_resamples: int = 10_000,
    level: float = 0.95,
    seed: int,
) -> Interval:
    """Percentile bootstrap confidence interval over seed indices.

    ``samples`` is one or more equal-length 1-D arrays aligned by seed index (for a paired
    comparison, one array per arm). Each resample draws n indices with replacement *once*
    and applies them to every array, so pairs stay together. ``statistic`` is called as
    ``statistic(*resampled_arrays)`` on every resample, so a statistic across seeds such as
    Sharpe is recomputed inside each resample and not carried over from the original data.

    ``estimate`` is ``statistic`` on the original data. ``low`` and ``high`` are the
    ``(1 - level) / 2`` and ``(1 + level) / 2`` quantiles of the resampled statistics, using
    ``numpy.quantile`` with its default method (linear interpolation between order
    statistics). Randomness comes from ``numpy.random.default_rng(seed)``; ``seed`` is
    required so that every reported interval can be reproduced.

    A statistic that raises on a degenerate resample (for example Sharpe when every drawn
    seed is the same one) propagates that error.
    """
    if len(samples) == 0:
        raise ValueError("samples must contain at least one array")
    arrays = [_as_finite_1d(sample, f"samples[{i}]") for i, sample in enumerate(samples)]
    n = arrays[0].size
    if any(array.size != n for array in arrays):
        lengths = [array.size for array in arrays]
        raise ValueError(f"all samples must have the same length, got {lengths}")
    if n < 2:
        raise ValueError(f"bootstrap needs at least 2 observations, got {n}")
    if not 0.0 < level < 1.0:
        raise ValueError(f"level must be in (0, 1), got {level}")
    if n_resamples < 1:
        raise ValueError(f"n_resamples must be >= 1, got {n_resamples}")

    rng = np.random.default_rng(seed)
    estimate = float(statistic(*arrays))
    resampled = np.empty(n_resamples)
    for i in range(n_resamples):
        indices = rng.integers(0, n, size=n)
        resampled[i] = statistic(*(array[indices] for array in arrays))

    low, high = np.quantile(resampled, [(1.0 - level) / 2.0, (1.0 + level) / 2.0])
    return Interval(estimate=estimate, low=float(low), high=float(high), level=level)


def bootstrap_mean_ci(
    values: Sequence[float] | np.ndarray,
    *,
    seed: int,
    n_resamples: int = 10_000,
    level: float = 0.95,
) -> Interval:
    """Percentile bootstrap confidence interval for the mean of ``values``."""
    return bootstrap_ci([values], np.mean, n_resamples=n_resamples, level=level, seed=seed)
