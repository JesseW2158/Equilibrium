"""Phase 4a edge, inventory term, markout, decomposition, accounting ties and the seed-cluster
bootstrap (ADR-009 s1, s4, s6; ``.10x/sanity/phase-4a-thresholds.md``).

Conventions, all from ADR-009 s6:

* ``v`` is the fundamental path ``V_0 .. V_T`` (``V_0`` the opening price, ``V_t`` the
  ``fundamental`` of ``market.csv`` at step t, the value every fill of step t sees).
  ``ref`` is ``reference_price`` of ``market.csv``: ``ref[t - 1]`` is the reference at the end
  of step t (length T).
* A fill has sign ``s = +1`` if the agent bought and ``-1`` if it sold; the incoming account of
  a trade bought iff the aggressor is a buy, the resting account did the opposite.
* Edge ``E = sum s q (V_t - p)``; inventory term ``H = sum_t q_{t-1} (V_t - V_{t-1})`` with
  ``q_0 = 0``; ``E + H`` is the terminal ``pnl_fund``.
* Markout at horizon h is the qty-weighted ratio of sums ``sum s q (V_{t+h} - p) / sum q``;
  fills with ``t + h > T`` are dropped and counted.
* The bootstrap resamples seed indices (one cluster per seed), uses a fresh
  ``numpy.random.default_rng(20261113)`` per interval, 10,000 resamples, the equal-tailed
  percentile interval and ``numpy.quantile``'s default method (the ``metrics.bootstrap_ci``
  conventions). A ratio of sums is recomputed inside each resample; a difference between two
  units is recomputed on the same resampled indices. A resample whose statistic is undefined
  (a zero denominator) is dropped and counted, and the interval is unevaluable if more than 1%
  of the resamples are dropped.
"""

from __future__ import annotations

import math
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any

import numpy as np

from equilibrium_analysis.phase3_sanity import Trades

BOOTSTRAP_SEED = 20261113
BOOTSTRAP_RESAMPLES = 10_000
BOOTSTRAP_LEVEL = 0.95
MAX_DROPPED_FRACTION = 0.01
ACCT_REL_TOL = 1e-6
FAMILY_ALPHA = 0.05

# --------------------------------------------------------------------------------------
# Fills, edge, inventory term
# --------------------------------------------------------------------------------------


@dataclass(frozen=True)
class Fills:
    """One agent's fills in step order (arrays of equal length)."""

    step: np.ndarray  # int64
    price: np.ndarray  # float64
    qty: np.ndarray  # float64
    sign: np.ndarray  # float64, +1 bought / -1 sold


def agent_fills(trades: Trades, agent: int) -> Fills:
    """The fills of ``agent`` (as the incoming or the resting account) from one seed's trades."""
    incoming = trades.incoming == agent
    mask = incoming | (trades.resting == agent)
    bought = np.where(incoming, trades.buy, ~trades.buy)[mask]
    order = np.argsort(trades.step[mask], kind="stable")
    return Fills(
        step=trades.step[mask][order].astype(np.int64),
        price=trades.price[mask][order].astype(float),
        qty=trades.qty[mask][order].astype(float),
        sign=np.where(bought, 1.0, -1.0)[order],
    )


def v_path(opening: float, fundamental: np.ndarray) -> np.ndarray:
    """``V_0 .. V_T``: the opening price followed by the per-step fundamentals."""
    return np.concatenate([[float(opening)], np.asarray(fundamental, dtype=float)])


def _horizon(h: int) -> int:
    if h < 0:
        raise ValueError(f"horizon must be >= 0, got {h}")
    return int(h)


def _check_steps(f: Fills, last_step: int) -> None:
    if f.step.size and (f.step.min() < 1 or f.step.max() > last_step):
        raise ValueError(f"a fill step is outside 1..{last_step}")


def edge(f: Fills, v: np.ndarray) -> float:
    """``E = sum s q (V_t - p)`` over the fills."""
    _check_steps(f, v.size - 1)
    return float(np.sum(f.sign * f.qty * (v[f.step] - f.price)))


def inventory_term(inventory: np.ndarray, v: np.ndarray) -> float:
    """``H = sum_{t=1..T} q_{t-1} (V_t - V_{t-1})`` with ``q_0 = 0``; ``inventory`` is
    ``q_1 .. q_T`` (end of step)."""
    q = np.asarray(inventory, dtype=float)
    if q.size != v.size - 1:
        raise ValueError(f"inventory has {q.size} steps, v has {v.size - 1}")
    q_prev = np.concatenate([[0.0], q[:-1]])
    return float(np.sum(q_prev * np.diff(v)))


def terminal_pnl_from_fills(f: Fills, v: np.ndarray) -> float:
    """``sum over fills of q s (V_T - p)``: the terminal pnl_fund from the trade log alone."""
    _check_steps(f, v.size - 1)
    return float(np.sum(f.sign * f.qty * (v[-1] - f.price)))


# --------------------------------------------------------------------------------------
# Markout, post-fill move, decomposition
# --------------------------------------------------------------------------------------


@dataclass(frozen=True)
class Markout:
    """Numerator and denominator of a qty-weighted markout over the kept fills."""

    num: float
    den: float
    dropped_fills: int
    dropped_qty: float

    @property
    def value(self) -> float:
        """``num / den``, NaN when no fill is kept."""
        return math.nan if self.den == 0.0 else self.num / self.den


def markout_parts(f: Fills, v: np.ndarray, h: int) -> Markout:
    """``num = sum s q (V_{t+h} - p)``, ``den = sum q`` over fills with ``t + h <= T``."""
    h = _horizon(h)
    _check_steps(f, v.size - 1)
    keep = f.step + h <= v.size - 1
    s, q, p, t = f.sign[keep], f.qty[keep], f.price[keep], f.step[keep]
    return Markout(
        num=float(np.sum(s * q * (v[t + h] - p))),
        den=float(np.sum(q)),
        dropped_fills=int(np.sum(~keep)),
        dropped_qty=float(np.sum(f.qty[~keep])),
    )


def post_fill_move(f: Fills, v: np.ndarray, h: int) -> tuple[float, int]:
    """The LOOK statistic ``sum s q (V_{t+h} - V_t)`` over fills with ``t + h <= T`` (expected 0),
    and the number of fills dropped for ``t + h > T``."""
    h = _horizon(h)
    _check_steps(f, v.size - 1)
    keep = f.step + h <= v.size - 1
    s, q, t = f.sign[keep], f.qty[keep], f.step[keep]
    return float(np.sum(s * q * (v[t + h] - v[t]))), int(np.sum(~keep))


def ref_markout_parts(f: Fills, ref: np.ndarray, h: int) -> Markout:
    """Reference-price markout ``sum s q (ref_{t+h} - p)`` (``ref_t`` = ``ref[t - 1]``)."""
    h = _horizon(h)
    _check_steps(f, ref.size)
    keep = f.step + h <= ref.size
    s, q, p, t = f.sign[keep], f.qty[keep], f.price[keep], f.step[keep]
    return Markout(
        num=float(np.sum(s * q * (ref[t + h - 1] - p))),
        den=float(np.sum(q)),
        dropped_fills=int(np.sum(~keep)),
        dropped_qty=float(np.sum(f.qty[~keep])),
    )


@dataclass(frozen=True)
class Decomposition:
    """``E = spread + adverse`` with ``c_t`` the reference at the end of step t - 1."""

    spread: float  # sum s q (c_t - p)
    adverse: float  # sum s q (V_t - c_t)
    den: float  # sum q


def decomposition_parts(f: Fills, v: np.ndarray, ref: np.ndarray, opening: float) -> Decomposition:
    """``s (V_t - p) = s (c_t - p) + s (V_t - c_t)``, ``c_1`` the opening price and ``c_t`` for
    t > 1 the reference price at the end of step t - 1 (ADR-009 s6, an approximation)."""
    _check_steps(f, v.size - 1)
    if ref.size != v.size - 1:
        raise ValueError(f"ref has {ref.size} steps, v has {v.size - 1}")
    c = np.concatenate([[float(opening)], np.asarray(ref, dtype=float)[:-1]])
    ct = c[f.step - 1]
    return Decomposition(
        spread=float(np.sum(f.sign * f.qty * (ct - f.price))),
        adverse=float(np.sum(f.sign * f.qty * (v[f.step] - ct))),
        den=float(np.sum(f.qty)),
    )


# --------------------------------------------------------------------------------------
# Accounting ties (thresholds file, "Tolerance for accounting ties")
# --------------------------------------------------------------------------------------


def _scale(final_cash: float, q_v: float, e: float, h: float) -> float:
    return abs(final_cash) + abs(q_v) + abs(e) + abs(h)


def acct_tolerance(final_cash: float, q_v: float, e: float, h: float) -> float:
    """``1e-6 * max(1, |final_cash| + |q_T V_T| + |E| + |H|)``."""
    return ACCT_REL_TOL * max(1.0, _scale(final_cash, q_v, e, h))


def acct_account_ok(
    lhs: float, rhs: float, final_cash: float, q_v: float, e: float, h: float
) -> bool:
    # an infinite term would make the tolerance infinite, and inf <= inf is true
    if not math.isfinite(_scale(final_cash, q_v, e, h)):
        return False
    return abs(lhs - rhs) <= acct_tolerance(final_cash, q_v, e, h)


def acct_sum_ok(values: np.ndarray, terms: np.ndarray) -> bool:
    """``|sum values| <= 1e-6 * max(1, sum terms)``, ``terms`` the per-account scales
    ``|final_cash| + |q_T V_T| + |E| + |H|``."""
    total = float(np.sum(terms))
    if not math.isfinite(total):
        return False
    return abs(float(np.sum(values))) <= ACCT_REL_TOL * max(1.0, total)


def account_set_problem(rows: Sequence[Mapping[str, float]], meta: Mapping[str, Any]) -> str | None:
    """None when ``rows`` (one seed of ``summary.csv``) is exactly one row for each account
    ``0..len(seats)`` of ``run_meta.json``, else what is wrong."""
    seats = meta.get("seats")
    if not isinstance(seats, list):
        return "run_meta.json has no seats list"
    got = sorted(float(r["agent"]) for r in rows)
    if got == list(range(len(seats) + 1)):
        return None
    found = ", ".join(f"{a:g}" for a in got) or "none"
    return f"summary rows for accounts {found}, not exactly one for each of 0..{len(seats)}"


def acct_problems_summary(rows: Sequence[Mapping[str, float]], seed: int) -> list[str]:
    """ACCT's runner parts for one seed's ``summary.csv`` rows (one per account): per account
    ``edge_fund + inventory_fund = final_pnl_fund``, and the sums of ``edge_fund`` and of
    ``inventory_fund`` over accounts are 0, each within the tolerance.

    ``summary.csv`` has no V_T, so ``q_T V_T`` is ``final_pnl_fund - final_cash`` (the definition
    ``pnl_fund = cash + inventory * fundamental`` in ``core/src/engine.cpp``).
    """
    problems: list[str] = []
    terms: list[float] = []
    for r in rows:
        cash, pnl = float(r["final_cash"]), float(r["final_pnl_fund"])
        e, h = float(r["edge_fund"]), float(r["inventory_fund"])
        q_v = pnl - cash
        terms.append(_scale(cash, q_v, e, h))
        if not acct_account_ok(e + h, pnl, cash, q_v, e, h):
            problems.append(
                f"seed {seed} agent {int(r['agent'])}: edge_fund + inventory_fund = {e + h:.9g} "
                f"!= final_pnl_fund {pnl:.9g}"
            )
    weights = np.array(terms)
    for column, label in (("edge_fund", "edge_fund"), ("inventory_fund", "inventory_fund")):
        values = np.array([float(r[column]) for r in rows])
        if not acct_sum_ok(values, weights):
            problems.append(
                f"seed {seed}: sum of {label} over accounts is {float(np.sum(values)):.9g}, not 0"
            )
    return problems


def acct_problems_full(
    f: Fills,
    v: np.ndarray,
    inventory: np.ndarray,
    *,
    final_cash: float,
    final_pnl_fund: float,
    runner_edge: float,
    runner_inventory: float,
    label: str,
) -> list[str]:
    """ACCT's full-log parts for one account: the runner's ``edge_fund`` and ``inventory_fund``
    equal the Python E and H from the logs, and ``sum q s (V_T - p)`` equals ``final_pnl_fund``."""
    e, h = edge(f, v), inventory_term(inventory, v)
    q_v = float(inventory[-1]) * float(v[-1])
    problems: list[str] = []
    if not acct_account_ok(runner_edge, e, final_cash, q_v, e, h):
        problems.append(f"{label}: runner edge_fund {runner_edge:.9g} != Python E {e:.9g}")
    if not acct_account_ok(runner_inventory, h, final_cash, q_v, e, h):
        problems.append(
            f"{label}: runner inventory_fund {runner_inventory:.9g} != Python H {h:.9g}"
        )
    terminal = terminal_pnl_from_fills(f, v)
    if not acct_account_ok(terminal, final_pnl_fund, final_cash, q_v, e, h):
        problems.append(
            f"{label}: sum q s (V_T - p) = {terminal:.9g} != final_pnl_fund {final_pnl_fund:.9g}"
        )
    return problems


# --------------------------------------------------------------------------------------
# Seed-cluster bootstrap
# --------------------------------------------------------------------------------------


@dataclass(frozen=True)
class Boot:
    """A point estimate with an equal-tailed percentile interval at ``level``.

    ``dropped`` counts resamples whose statistic was undefined (NaN). ``unevaluable`` is set when
    the estimate is undefined or ``dropped`` exceeds ``max_dropped_fraction`` of the resamples;
    ``low`` and ``high`` are then NaN.
    """

    estimate: float
    low: float
    high: float
    level: float
    n_resamples: int
    dropped: int
    unevaluable: bool


def bonferroni_level(k: int) -> float:
    """Level of each interval of a family of k: ``1 - 0.05 / k``."""
    if k < 1:
        raise ValueError(f"family size must be >= 1, got {k}")
    return 1.0 - FAMILY_ALPHA / k


def _array(values: Sequence[float] | np.ndarray, name: str) -> np.ndarray:
    a = np.asarray(values, dtype=float)
    if a.ndim != 1:
        raise ValueError(f"{name} must be 1-D")
    if not np.all(np.isfinite(a)):
        raise ValueError(f"{name} must contain only finite values")
    return a


def cluster_bootstrap(
    arrays: Sequence[Sequence[float] | np.ndarray],
    statistic: Callable[..., float],
    *,
    level: float = BOOTSTRAP_LEVEL,
    n_resamples: int = BOOTSTRAP_RESAMPLES,
    seed: int = BOOTSTRAP_SEED,
    max_dropped_fraction: float = MAX_DROPPED_FRACTION,
) -> Boot:
    """Percentile bootstrap over seed indices. ``arrays`` are aligned per seed; every resample
    draws n indices once and applies them to every array, then calls ``statistic(*resampled)``.
    A NaN statistic is a dropped resample; an infinite one makes the result unevaluable."""
    if len(arrays) == 0:
        raise ValueError("arrays must contain at least one array")
    data = [_array(a, f"arrays[{i}]") for i, a in enumerate(arrays)]
    n = data[0].size
    if any(a.size != n for a in data):
        raise ValueError(f"all arrays must have the same length, got {[a.size for a in data]}")
    if n < 2:
        raise ValueError(f"bootstrap needs at least 2 seeds, got {n}")
    if not 0.0 < level < 1.0:
        raise ValueError(f"level must be in (0, 1), got {level}")
    if n_resamples < 1:
        raise ValueError(f"n_resamples must be >= 1, got {n_resamples}")
    estimate = float(statistic(*data))
    rng = np.random.default_rng(seed)
    values = np.empty(n_resamples)
    for i in range(n_resamples):
        idx = rng.integers(0, n, size=n)
        values[i] = statistic(*(a[idx] for a in data))
    ok = values[~np.isnan(values)]
    dropped = n_resamples - int(ok.size)
    unevaluable = bool(
        not math.isfinite(estimate)
        or ok.size == 0
        or np.isinf(ok).any()
        or dropped > max_dropped_fraction * n_resamples
    )
    if unevaluable:
        low = high = math.nan
    else:
        low, high = (float(x) for x in np.quantile(ok, [(1.0 - level) / 2.0, (1.0 + level) / 2.0]))
    return Boot(estimate, low, high, level, n_resamples, dropped, unevaluable)


def ratio_of_sums(num: np.ndarray, den: np.ndarray) -> float:
    """``sum(num) / sum(den)``, NaN when the denominator is 0."""
    d = float(np.sum(den))
    return math.nan if d == 0.0 else float(np.sum(num)) / d


def mean_ci(values: Sequence[float] | np.ndarray, **kw) -> Boot:
    return cluster_bootstrap([values], lambda x: float(np.mean(x)), **kw)


def mean_diff_ci(a: Sequence[float] | np.ndarray, b: Sequence[float] | np.ndarray, **kw) -> Boot:
    """Paired difference ``mean(a) - mean(b)`` on the same resampled seeds."""
    return cluster_bootstrap([a, b], lambda x, y: float(np.mean(x)) - float(np.mean(y)), **kw)


def pooled_ratio_ci(
    num: Sequence[float] | np.ndarray, den: Sequence[float] | np.ndarray, **kw
) -> Boot:
    """Pooled ratio of sums over seeds, recomputed in every resample."""
    return cluster_bootstrap([num, den], ratio_of_sums, **kw)


def pooled_ratio_diff_ci(
    num_a: Sequence[float] | np.ndarray,
    den_a: Sequence[float] | np.ndarray,
    num_b: Sequence[float] | np.ndarray,
    den_b: Sequence[float] | np.ndarray,
    **kw,
) -> Boot:
    """Difference of two pooled ratios of sums, both recomputed on the same resampled seeds. A
    resample where either denominator is 0 is dropped."""

    def stat(na: np.ndarray, da: np.ndarray, nb: np.ndarray, db: np.ndarray) -> float:
        return ratio_of_sums(na, da) - ratio_of_sums(nb, db)

    return cluster_bootstrap([num_a, den_a, num_b, den_b], stat, **kw)
