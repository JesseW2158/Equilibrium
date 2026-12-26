"""Phase 5 stylized facts (.10x/sanity/phase-5-definitions.md): excess kurtosis, volatility
clustering and trade-price autocorrelation, the price beside the fundamental V on the same seeds.
Descriptive: no gate and no threshold.

Each seed is reduced to sufficient statistics (counts and sums). A statistic pools them over
seeds and takes the ratio last, and the bootstrap resamples seeds and recomputes the whole
statistic.

Input is the runner's batch layout, ``<dir>/seed_<n>/market.csv`` and ``trades.csv``. Usage:
``python -m equilibrium_analysis.stylized_facts --batch N4=DIR --batch FF=DIR --seeds a..b
--out DIR [--headline NAME] [--not-anchored NAME]``.
"""

from __future__ import annotations

import argparse
import csv
import json
import math
import re
import sys
from collections.abc import Callable, Mapping, Sequence
from dataclasses import asdict, dataclass
from pathlib import Path

import numpy as np

from equilibrium_analysis import phase2_sanity as ps
from equilibrium_analysis import phase3_sanity as p3
from equilibrium_analysis import seeds as seedrange
from equilibrium_analysis.metrics import bootstrap_ci
from equilibrium_analysis.phase2_sanity import InputError

WINDOW = ps.WINDOW_FULL
HEADLINE = "N4"
SCALES = (1, 10, 100)
VC_LAGS = (1, 10, 50, 100)
WITHIN_LAGS = (1, 10)
REGIMES = ("quiet", "stressed")
SETTLED_STEPS = 20  # the longest informed lag
SENSITIVITY_STEPS = 100  # quiet regime only

# The words for an interval above 0, below 0 and neither.
SIGN_WORDS = ("above 0", "below 0", "not distinguished from 0")
AGAINST_WORDS = ("larger than V's", "smaller than V's", "not distinguished from V's")
NOT_REPORTED = "not reported"
CONFOUND_NOTE = (
    "A confound in the rows that pool seeds. Each seed draws its own strategy profile, so the "
    "price's variance can differ between seeds. Pooling alone then puts K and VC above 0, at "
    "every lag, with nothing inside any run. The own-mean and own-variance rows remove this. A "
    "within-regime row is called clustering, or fat tails, inside a run only if its own-seed "
    "version is also above 0 and larger than V's. The unconditional K and VC rows have no such "
    "check, so there the price can exceed V for this reason alone."
)

# One seed's sufficient statistics, by (series, key); the series are price, v and v_rounded.
SeedSums = dict[tuple[str, str], np.ndarray]


# --------------------------------------------------------------------------------------
# Series of one seed
# --------------------------------------------------------------------------------------


def window_values(series: np.ndarray, window: tuple[int, int]) -> np.ndarray:
    """The entries of a per-step series (index 0 is step 1) for steps first - 1 to last."""
    first, last = window
    if not 2 <= first <= last <= len(series):
        raise ValueError(f"window {first}..{last} does not fit {len(series)} steps")
    return series[first - 2 : last]


def log_returns(prices: Sequence[float] | np.ndarray, h: int = 1) -> np.ndarray:
    """ln(price at the end of a block / price at its start) over non-overlapping blocks of h
    steps, the first block starting at ``prices[0]``; a partial block at the end is dropped."""
    array = np.asarray(prices, dtype=float)
    if array.ndim != 1 or not np.all(np.isfinite(array) & (array > 0.0)):
        raise ValueError("prices must be 1-D, finite and positive")
    if h < 1:
        raise ValueError(f"h must be >= 1, got {h}")
    ends = array[::h]
    return np.log(ends[1:] / ends[:-1])


def step_last_prices(steps: np.ndarray, prices: np.ndarray) -> np.ndarray:
    """The last fill price of each step that has a fill; ``steps`` is in file order."""
    if len(steps) == 0:
        return prices[:0]
    return prices[np.append(steps[1:] != steps[:-1], True)]


def settled_steps(regime: np.ndarray, length: int = SETTLED_STEPS) -> tuple[np.ndarray, np.ndarray]:
    """(mask, spell) per step: the mask is True where the regimes of steps t - length to t are all
    equal (and all in the series); spell numbers the runs of one regime."""
    index = np.arange(len(regime))
    switch = np.ones(len(regime), dtype=bool)
    switch[1:] = regime[1:] != regime[:-1]
    start = np.maximum.accumulate(np.where(switch, index, 0))
    return index - start >= length, np.cumsum(switch) - 1


# --------------------------------------------------------------------------------------
# Sufficient statistics
# --------------------------------------------------------------------------------------


def _moments(returns: np.ndarray) -> np.ndarray:
    """(n, sum r^2, sum r^4)."""
    squares = returns**2
    return np.array([returns.size, squares.sum(), (squares**2).sum()])


def lag_sums(
    x: np.ndarray, lag: int, mask: np.ndarray | None = None, spell: np.ndarray | None = None
) -> np.ndarray:
    """(n, sum x, sum x^2, pairs, sum x_t x_(t+lag), sum x_t, sum x_(t+lag)) of one seed. The
    first three are over the terms in ``mask``, the rest over the pairs with both ends in the
    mask and, with ``spell``, in one spell."""
    mask = np.ones(x.size, dtype=bool) if mask is None else mask
    pair = mask[:-lag] & mask[lag:]
    if spell is not None:
        pair &= spell[:-lag] == spell[lag:]
    lead, lagged = x[:-lag][pair], x[lag:][pair]
    terms = x[mask]
    return np.array(
        [
            terms.size,
            terms.sum(),
            (terms**2).sum(),
            lead.size,
            (lead * lagged).sum(),
            lead.sum(),
            lagged.sum(),
        ]
    )


def _own_mean(x: np.ndarray, mask: np.ndarray) -> np.ndarray:
    """x less the seed's own mean over the mask; exactly 0 where x is constant there."""
    terms = x[mask]
    if terms.size == 0 or np.ptp(terms) <= 1e-9 * np.abs(terms).max():
        return np.zeros_like(x)
    return x - terms.mean()


def _path_sums(
    prices: np.ndarray, regime: np.ndarray, settled: np.ndarray, long: np.ndarray, spell: np.ndarray
) -> dict[str, np.ndarray]:
    """The sums of one per-step series cut to the window; the other arrays have one entry per
    one-step return."""
    returns = log_returns(prices)
    squares = returns**2
    out = {f"M-{h}": _moments(log_returns(prices, h)) for h in SCALES}
    out |= {f"A-VC-{lag}": lag_sums(squares, lag) for lag in VC_LAGS}
    out["A-AC-1"] = lag_sums(returns, 1)
    for name in REGIMES:
        mask = settled & (regime == name)
        out[f"W-K-{name}"] = _moments(returns[mask])
        for lag in WITHIN_LAGS:
            out[f"A-W-VC-{lag}-{name}"] = lag_sums(squares, lag, mask, spell)
            own = _own_mean(squares, mask)
            out[f"A-OWN-VC-{lag}-{name}"] = lag_sums(own, lag, mask, spell)
    mask = long & (regime == "quiet")
    out["W-K-quiet-100"] = _moments(returns[mask])
    out["A-W-VC-1-quiet-100"] = lag_sums(squares, 1, mask, spell)
    out["ZERO"] = np.array([returns.size, np.count_nonzero(returns == 0.0)], dtype=float)
    return out


def seed_sums(
    *,
    fundamental: np.ndarray,
    regime: np.ndarray,
    reference_price: np.ndarray,
    one_sided: np.ndarray,
    trade_step: np.ndarray,
    trade_price: np.ndarray,
    window: tuple[int, int] = WINDOW,
) -> SeedSums:
    """The sufficient statistics of one seed. The market arrays have one entry per step from step
    1; the trade arrays one per fill, in file order. Returns cover the window's steps, the first
    from the price at the end of step first - 1. The trade series use the window's fills only."""
    settled, spell = settled_steps(regime)
    long, _ = settled_steps(regime, SENSITIVITY_STEPS)
    cut = [window_values(a, window)[1:] for a in (regime, settled, long, spell)]
    out: SeedSums = {}
    for series, values in (("price", reference_price), ("v", fundamental)):
        sums = _path_sums(window_values(values, window), *cut)
        out |= {(series, key): value for key, value in sums.items()}
    rounded = np.round(window_values(fundamental, window) * 2.0) / 2.0
    out["v_rounded", "M-1"] = _moments(log_returns(rounded))
    out["v_rounded", "ZERO"] = np.array(
        [rounded.size - 1, np.count_nonzero(np.diff(rounded) == 0.0)], dtype=float
    )

    empty = window_values(one_sided, window)
    out["price", "ONE-SIDED"] = np.array([empty.size - 1, empty[1:].sum()], dtype=float)
    returns = log_returns(window_values(reference_price, window))
    out["price", "TWO-SIDED"] = _moments(returns[~(empty[:-1] | empty[1:])])

    keep = (trade_step >= window[0]) & (trade_step <= window[1])
    steps, fills = trade_step[keep], trade_price[keep]
    out["price", "A-TR-FILL"] = lag_sums(log_returns(fills), 1)
    out["price", "A-TR-STEP"] = lag_sums(log_returns(step_last_prices(steps, fills)), 1)
    return out


# --------------------------------------------------------------------------------------
# Reading one seed
# --------------------------------------------------------------------------------------


def _require_whole(path: Path) -> None:
    """The file can be read and ends with a newline, as every line the runner writes does."""
    try:
        with path.open("rb") as handle:
            end = handle.seek(0, 2)
            handle.seek(max(end - 1, 0))
            last = handle.read(1)
    except OSError as exc:
        raise InputError(f"cannot read {path}: {exc}") from None
    if last != b"\n":
        raise InputError(f"{path}: truncated: the file does not end with a newline")


def _has_quote(text: str) -> bool:
    """A best price is an integer, or empty when its side of the book is."""
    if text == "":
        return False
    int(text)
    return True


def _load_market(path: Path, window: tuple[int, int]) -> dict[str, np.ndarray]:
    _require_whole(path)
    rows = ps._read_table(path, ps.MARKET_HEADER)

    def column(name, convert) -> np.ndarray:
        return np.array(ps._column(rows, ps.MARKET_HEADER, name, convert, path))

    n = len(rows)
    if not np.array_equal(column("step", int), np.arange(1, n + 1)):
        raise InputError(f"{path}: steps are not 1..{n} contiguous")
    if n < window[1]:
        raise InputError(f"{path}: truncated: {n} steps, the window ends at step {window[1]}")
    regime = column("regime", str)
    if not np.isin(regime, REGIMES).all():
        raise InputError(f"{path}: unknown regime values")
    out = {
        "regime": regime,
        "trades": column("trades", int),
        "one_sided": ~(column("best_bid", _has_quote) & column("best_ask", _has_quote)),
    }
    for name in ("fundamental", "reference_price"):
        values = column(name, ps._float_or_nan)
        if not np.all(np.isfinite(values) & (values > 0.0)):
            raise InputError(f"{path}: column {name!r} has a missing, non-finite or <= 0 value")
        out[name] = values
    return out


def _load_trades(path: Path, per_step: np.ndarray) -> p3.Trades:
    """trades.csv, holding in each step the number of trades market.csv counts for it."""
    _require_whole(path)
    trades = p3.load_trades(path)
    n = per_step.size
    step = trades.step
    if step.size and (step[0] < 1 or step[-1] > n or np.any(np.diff(step) < 0)):
        raise InputError(f"{path}: the step column is not in order within 1..{n}")
    if not np.all(trades.price > 0.0):
        raise InputError(f"{path}: column 'price' has a value <= 0")
    if not np.array_equal(np.bincount(step, minlength=n + 1)[1:], per_step):
        raise InputError(
            f"{path}: truncated or altered: the trades per step differ from market.csv's"
        )
    return trades


def seed_sums_of(directory: str | Path, window: tuple[int, int] = WINDOW) -> SeedSums:
    """Read one ``seed_<n>`` directory and reduce it. Raises ``InputError``, naming the file, on
    a missing, truncated or non-finite input."""
    path = Path(directory) / "market.csv"
    try:
        market = _load_market(path, window)
        path = Path(directory) / "trades.csv"
        trades = _load_trades(path, market["trades"])
    except InputError:
        raise
    except (ValueError, OverflowError, csv.Error) as exc:
        raise InputError(f"{path}: {exc}") from None
    return seed_sums(
        fundamental=market["fundamental"],
        regime=market["regime"],
        reference_price=market["reference_price"],
        one_sided=market["one_sided"],
        trade_step=trades.step,
        trade_price=trades.price,
        window=window,
    )


# --------------------------------------------------------------------------------------
# Pooled statistics. Each takes per-seed columns and returns NaN when it is not defined.
# --------------------------------------------------------------------------------------


def pooled_kurtosis(n: np.ndarray, s2: np.ndarray, s4: np.ndarray) -> float:
    """Excess kurtosis about zero, the moments pooled by observation over seeds."""
    total, sum2 = n.sum(), s2.sum()
    if total == 0 or sum2 == 0:
        return math.nan
    return float((s4.sum() / total) / (sum2 / total) ** 2 - 3.0)


def own_variance_kurtosis(n: np.ndarray, s2: np.ndarray, s4: np.ndarray) -> float:
    """``pooled_kurtosis`` with each seed's terms first scaled to a mean square of 1."""
    use = s2 > 0
    if not use.any():
        return math.nan
    return float((n[use] ** 2 * s4[use] / s2[use] ** 2).sum() / n[use].sum() - 3.0)


def pooled_autocorrelation(
    n: np.ndarray,
    sx: np.ndarray,
    sxx: np.ndarray,
    pairs: np.ndarray,
    pxy: np.ndarray,
    px: np.ndarray,
    py: np.ndarray,
) -> float:
    """Mean lag product over mean square, about the one mean of the terms of these seeds."""
    total, total_pairs = n.sum(), pairs.sum()
    if total == 0 or total_pairs == 0:
        return math.nan
    mean = sx.sum() / total
    square = sxx.sum() / total
    variance = square - mean**2
    if variance <= 1e-12 * square:  # constant up to rounding
        return math.nan
    product = (pxy.sum() - mean * (px.sum() + py.sum())) / total_pairs + mean**2
    return float(product / variance)


def _share(n: np.ndarray, count: np.ndarray) -> float:
    total = n.sum()
    return float(count.sum() / total) if total else math.nan


def _median_kurtosis(n: np.ndarray, s2: np.ndarray, s4: np.ndarray) -> float:
    use = s2 > 0
    if not use.any():
        return math.nan
    return float(np.median(n[use] * s4[use] / s2[use] ** 2) - 3.0)


def _largest_share(n: np.ndarray, s2: np.ndarray, s4: np.ndarray) -> float:
    total = s4.sum()
    return float(s4.max() / total) if total > 0 else math.nan


def _kurtosis_drop(*columns: np.ndarray) -> float:
    return pooled_kurtosis(*columns[:3]) - pooled_kurtosis(*columns[3:])


@dataclass(frozen=True)
class _Spec:
    statistic: str
    function: Callable[..., float]
    keys: tuple[str, ...]
    control: str | None = "v"  # the series beside the price
    interval: bool = True  # a bootstrap says nothing about a largest share


def _specs() -> list[_Spec]:
    """The rows, in report order."""
    k, ac = pooled_kurtosis, pooled_autocorrelation
    within = [(lag, name) for lag in WITHIN_LAGS for name in REGIMES]
    return [
        _Spec("K-1", k, ("M-1",)),
        _Spec("K-1 (V rounded)", k, ("M-1",), "v_rounded"),
        _Spec("K-10", k, ("M-10",)),
        _Spec("K-100", k, ("M-100",)),
        _Spec("K-1 minus K-10", _kurtosis_drop, ("M-1", "M-10")),
        _Spec("K-10 minus K-100", _kurtosis_drop, ("M-10", "M-100")),
        *(_Spec(f"VC-{lag}", ac, (f"A-VC-{lag}",)) for lag in VC_LAGS),
        *(_Spec(f"W-K-1-{name}", k, (f"W-K-{name}",)) for name in REGIMES),
        *(_Spec(f"W-VC-{lag}-{name}", ac, (f"A-W-VC-{lag}-{name}",)) for lag, name in within),
        _Spec("W-K-1-quiet-100", k, ("W-K-quiet-100",)),
        _Spec("W-VC-1-quiet-100", ac, ("A-W-VC-1-quiet-100",)),
        *(_Spec(f"W-K-1-{name}-own", own_variance_kurtosis, (f"W-K-{name}",)) for name in REGIMES),
        *(_Spec(f"W-VC-{lag}-{name}-own", ac, (f"A-OWN-VC-{lag}-{name}",)) for lag, name in within),
        _Spec("AC-1", ac, ("A-AC-1",)),
        _Spec("TR-FILL", ac, ("A-TR-FILL",), None),
        _Spec("TR-STEP", ac, ("A-TR-STEP",), None),
        _Spec("ZERO (V rounded)", _share, ("ZERO",), "v_rounded"),
        _Spec("ONE-SIDED", _share, ("ONE-SIDED",), None),
        _Spec("K-1 two-sided", k, ("TWO-SIDED",), None),
        _Spec("Median per-seed K-1", _median_kurtosis, ("M-1",)),
        _Spec("Largest seed's share of m4", _largest_share, ("M-1",), interval=False),
    ]


# --------------------------------------------------------------------------------------
# Over seeds
# --------------------------------------------------------------------------------------


@dataclass(frozen=True)
class Estimate:
    """One pooled quantity. ``seeds`` counts those that contribute; value, low and high are None
    when it is not reported (low and high also where there is no interval)."""

    seeds: int
    value: float | None
    low: float | None
    high: float | None
    word: str | None


@dataclass(frozen=True)
class Row:
    """One statistic. control and difference (price minus control) are None where there is no V
    series beside the price."""

    statistic: str
    price: Estimate
    control: Estimate | None
    difference: Estimate | None


def _estimate(
    function: Callable[..., float],
    columns: list[np.ndarray],
    seeds: int,
    words: tuple[str, str, str],
    spec: _Spec,
    n_resamples: int,
) -> Estimate:
    """The statistic on all seeds, its bootstrap over seeds and the word for the interval. A
    resample with no terms leaves no interval, and the quantity is then not reported."""
    missing = Estimate(seeds, None, None, None, NOT_REPORTED)
    value = function(*columns)
    if not math.isfinite(value):
        return missing
    if not spec.interval:
        return Estimate(seeds, value, None, None, None)
    if len(columns[0]) < 2:
        return missing
    ci = bootstrap_ci(
        columns,
        function,
        seed=ps.BOOTSTRAP_SEED,
        n_resamples=n_resamples,
        level=ps.BOOTSTRAP_LEVEL,
    )
    if not (math.isfinite(ci.low) and math.isfinite(ci.high)):
        return missing
    word = words[0] if ci.low > 0.0 else words[1] if ci.high < 0.0 else words[2]
    return Estimate(seeds, value, ci.low, ci.high, word)


def _columns(seeds: Sequence[SeedSums], series: str, keys: tuple[str, ...]) -> list[np.ndarray]:
    return [column for key in keys for column in np.array([s[series, key] for s in seeds]).T]


def _contributing(seeds: Sequence[SeedSums], series: str, keys: tuple[str, ...]) -> int:
    return sum(any(s[series, key][0] > 0 for key in keys) for s in seeds)


def aggregate(seeds: Sequence[SeedSums], *, n_resamples: int = ps.BOOTSTRAP_RESAMPLES) -> list[Row]:
    """One row per statistic. Price and control use the same resampled seeds, so their
    difference is paired."""
    if not seeds:
        raise ValueError("no seeds to aggregate")
    rows = []
    for spec in _specs():
        price_columns = _columns(seeds, "price", spec.keys)
        count = _contributing(seeds, "price", spec.keys)
        price = _estimate(spec.function, price_columns, count, SIGN_WORDS, spec, n_resamples)
        control = difference = None
        if spec.control is not None:
            columns = _columns(seeds, spec.control, spec.keys)
            control_count = _contributing(seeds, spec.control, spec.keys)
            control = _estimate(
                spec.function, columns, control_count, SIGN_WORDS, spec, n_resamples
            )
            split = len(columns)

            def paired(*both, function=spec.function, split=split):
                return function(*both[:split]) - function(*both[split:])

            difference = _estimate(
                paired,
                price_columns + columns,
                min(count, control_count),
                AGAINST_WORDS,
                spec,
                n_resamples,
            )
        rows.append(Row(spec.statistic, price, control, difference))
    return rows


# --------------------------------------------------------------------------------------
# Report and command line
# --------------------------------------------------------------------------------------


def _cell(estimate: Mapping | None) -> str:
    if estimate is None:
        return "-"
    parts = []
    if estimate["value"] is not None:
        parts.append(f"{estimate['value']:.4g}")
    if estimate["low"] is not None:
        parts.append(f"[{estimate['low']:.4g}, {estimate['high']:.4g}]")
    text = " ".join(parts)
    if estimate["word"] is not None:
        text = f"{text}, {estimate['word']}" if text else estimate["word"]
    return f"{text} ({estimate['seeds']} seeds)"


def _table(batches: Sequence[Mapping], *, with_batch: bool) -> list[str]:
    head = ["Batch"] if with_batch else []
    head += ["Statistic", "Price", "V", "Price - V"]
    lines = ["| " + " | ".join(head) + " |", "|" + "---|" * len(head)]
    for batch in batches:
        label = batch["name"] + ("" if batch["anchored"] else " (not anchored)")
        for row in batch["rows"]:
            cells = [label] if with_batch else []
            cells += [row["statistic"]]
            cells += [_cell(row[key]) for key in ("price", "control", "difference")]
            lines.append("| " + " | ".join(cells) + " |")
    return lines


def render_markdown(document: Mapping) -> str:
    first, last = document["window"]
    low, high = document["seeds"]
    head = next(b for b in document["batches"] if b["name"] == document["headline"])
    others = [b for b in document["batches"] if b is not head]
    label = head["name"] + ("" if head["anchored"] else " (not anchored)")
    lines = [
        "# Phase 5: stylized facts",
        "",
        f"Seeds {low}..{high}, steps {first} to {last}, base price at the end of step "
        f"{first - 1}. Each cell: the pooled value, its {document['level']:.0%} bootstrap "
        f"interval over seeds ({document['n_resamples']} resamples, seed "
        f"{document['bootstrap_seed']}), the word for that interval and the seeds that "
        "contribute. A re-read of seeds already used: it feeds no gate and no parameter. "
        "Descriptive, with no multiplicity correction. Expected, stated in advance: TR-STEP "
        "below 0 (bid-ask bounce).",
        "",
        "A difference says that the price has more or less of the property than V. It does not "
        "identify a cause: lag behind V, the half-tick grid, noise in the mid and steps with an "
        "empty side all enter it.",
        "",
        f"## Headline: {label}",
        "",
        f"Input: `{head['directory']}`",
        "",
        CONFOUND_NOTE,
        "",
        *_table([head], with_batch=False),
    ]
    if others:
        lines += [
            "",
            "## Appendix",
            "",
            *(f"Input of {b['name']}: `{b['directory']}`" for b in others),
            "",
            CONFOUND_NOTE,
            "",
            *_table(others, with_batch=True),
        ]
    return "\n".join(lines) + "\n"


def _parse_batches(specs: Sequence[str]) -> dict[str, Path]:
    out: dict[str, Path] = {}
    for spec in specs:
        name, _, directory = spec.partition("=")
        if not name or not directory:
            raise InputError(f"--batch must be NAME=DIR, got {spec!r}")
        if name in out:
            raise InputError(f"--batch {name} is given twice")
        out[name] = Path(directory)
    return out


def _parse_seeds(text: str) -> tuple[int, int]:
    match = re.fullmatch(r"(\d+)\.\.(\d+)", text)
    if match is None or int(match[1]) > int(match[2]):
        raise InputError(f"--seeds must look like a..b with a <= b, got {text!r}")
    low, high = int(match[1]), int(match[2])
    if seedrange.is_test(high):
        raise InputError(f"--seeds {text} includes a test seed (>= {seedrange.TEST_FROM})")
    return low, high


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="stylized_facts", description="Phase 5 stylized facts.")
    parser.add_argument("--batch", action="append", required=True, metavar="NAME=DIR")
    parser.add_argument("--seeds", required=True, metavar="a..b")
    parser.add_argument("--out", required=True, type=Path, help="a new directory")
    parser.add_argument("--headline", default=HEADLINE, metavar="NAME", help="its own table")
    parser.add_argument(
        "--not-anchored", action="append", default=[], metavar="NAME", help="failed 4c's ANCHOR"
    )
    return parser


def main(
    argv: Sequence[str] | None = None,
    *,
    window: tuple[int, int] = WINDOW,
    n_resamples: int = ps.BOOTSTRAP_RESAMPLES,
) -> int:
    """CLI entry. Exit 0: the report is written; 2: a refused argument or input, nothing written.

    ``window`` and ``n_resamples`` are overridden only by the unit tests.
    """
    args = _parser().parse_args(argv)
    try:
        if args.out.exists():
            raise InputError(f"the output path {args.out} already exists")
        batches = _parse_batches(args.batch)
        if args.headline not in batches:
            raise InputError(f"the headline {args.headline} is not one of the batches")
        for name in args.not_anchored:
            if name not in batches:
                raise InputError(f"--not-anchored {name} is not one of the batches")
        low, high = _parse_seeds(args.seeds)
        document = {
            "window": list(window),
            "seeds": [low, high],
            "n_resamples": n_resamples,
            "bootstrap_seed": ps.BOOTSTRAP_SEED,
            "level": ps.BOOTSTRAP_LEVEL,
            "headline": args.headline,
            "batches": [],
        }
        for name, directory in batches.items():
            seeds = [
                seed_sums_of(directory / f"seed_{seed}", window) for seed in range(low, high + 1)
            ]
            document["batches"].append(
                {
                    "name": name,
                    "directory": str(directory),
                    "anchored": name not in args.not_anchored,
                    "rows": [asdict(row) for row in aggregate(seeds, n_resamples=n_resamples)],
                }
            )
        args.out.mkdir(parents=True)
        for filename, text in (
            ("stylized_facts.json", json.dumps(document, indent=2, allow_nan=False) + "\n"),
            ("stylized_facts.md", render_markdown(document)),
        ):
            (args.out / filename).write_text(text, encoding="utf-8", newline="\n")
    except (InputError, OSError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
