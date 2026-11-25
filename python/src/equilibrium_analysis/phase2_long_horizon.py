"""Phase 2 long-horizon spread drift diagnostic (ST1-LH), evaluated from runner output.

The specification is ``.10x/sanity/phase-2-st1-long-horizon.md``; every id (LH1-LH5, INT,
ST3-LH) and every number below is defined there and nowhere else. This module only computes
them. The windows, band, bootstrap rule and seed are fixed constants and must never be edited
after a run (hard rules 6 and 7, ADR-006).

Input is the runner's batch layout (see ``phase2_sanity``): ``<dir>/seed_<n>/run_meta.json``,
``market.csv`` and ``agents.csv``. ``agents.csv`` is read only through ``phase2_sanity.check_cons``
(CONS). No maker quantity (PnL, fills, inventory as a result) is computed: this module calls no
maker function of ``phase2_sanity``, and a test enforces it.

Memory: each seed is loaded, reduced to a ``SeedSummary`` (16 window means per quantity, a few
scalars, the run metadata) and released before the next one is read, so the command line holds
one seed's tables at a time, never 100 seeds x 2 configs.

``Settings`` carries the numbers that are constants in the real run. ``REAL`` holds them.
Overriding ``Settings`` exists ONLY so the unit tests can run on tiny synthetic inputs; the
command line always uses ``REAL``.
"""

from __future__ import annotations

import argparse
import math
import sys
from collections.abc import Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import numpy as np

from equilibrium_analysis import phase2_sanity as ps
from equilibrium_analysis.metrics import Interval, bootstrap_mean_ci
from equilibrium_analysis.phase2_sanity import CheckResult, InputError, SeedData

# --------------------------------------------------------------------------------------
# Constants fixed by the spec
# --------------------------------------------------------------------------------------

BOOTSTRAP_SEED = 20261113
BOOTSTRAP_LEVEL = 0.95
BOOTSTRAP_RESAMPLES = 10_000
STEPS = 50_000
BURN_IN = 2_000  # steps 1 to 2,000 excluded
N_WINDOWS = 16
WINDOW_LEN = 3_000
RATE_STEPS = 10_000  # r is a rate per 10,000 steps
BAND = 0.01  # r in [-0.01, +0.01] per 10,000 steps
WINDOW_A = (1_001, 4_000)  # LH4: ST1's windows, same runs
WINDOW_B = (7_001, 10_000)
MIN_SEEDS = 100
SEED_RANGE = (1, 999)  # exploration range (ADR-006); 301-400 and 401-500 are inside it
PROJECTION_STEPS = 100_000

NO_DRIFT = "no material drift"
MATERIAL = "material drift"
INCONCLUSIVE = "inconclusive"
_SEVERITY = {NO_DRIFT: 0, INCONCLUSIVE: 1, MATERIAL: 2}


@dataclass(frozen=True)
class Settings:
    """Run constants. ``REAL`` holds the real ones; other values are for unit tests only."""

    steps: int = STEPS
    burn_in: int = BURN_IN
    n_windows: int = N_WINDOWS
    window_len: int = WINDOW_LEN
    rate_steps: int = RATE_STEPS
    band: float = BAND
    window_a: tuple[int, int] = WINDOW_A
    window_b: tuple[int, int] = WINDOW_B
    min_seeds: int = MIN_SEEDS
    n_resamples: int = BOOTSTRAP_RESAMPLES


REAL = Settings()


# --------------------------------------------------------------------------------------
# Windows and per-seed statistics (pure functions)
# --------------------------------------------------------------------------------------


def window_bounds(s: Settings = REAL) -> list[tuple[int, int]]:
    """Inclusive 1-based step ranges of the windows: ``burn_in + 1 + len * k`` and ``len`` long."""
    out = []
    for k in range(s.n_windows):
        start = s.burn_in + 1 + s.window_len * k
        out.append((start, start + s.window_len - 1))
    return out


def _slice(bounds: tuple[int, int]) -> slice:
    return slice(bounds[0] - 1, bounds[1])


def _mean_spread(seed: SeedData, window: slice) -> float:
    """Mean of best_ask - best_bid over the steps of ``window`` with both sides present."""
    both = ps._both_sides(seed)[window]
    spread = (seed.market["best_ask"] - seed.market["best_bid"])[window]
    return float(np.mean(spread[both])) if both.any() else math.nan


def _mean_depth(seed: SeedData, window: slice) -> float:
    """Mean of bid_depth + ask_depth over every step of ``window``."""
    return float(np.mean((seed.market["bid_depth"] + seed.market["ask_depth"])[window]))


def window_spread_means(seed: SeedData, s: Settings = REAL) -> np.ndarray:
    """Mean spread per window (NaN where a window has no step with both sides present)."""
    return np.array([_mean_spread(seed, _slice(b)) for b in window_bounds(s)])


def window_depth_means(seed: SeedData, s: Settings = REAL) -> np.ndarray:
    return np.array([_mean_depth(seed, _slice(b)) for b in window_bounds(s)])


def ols_slope(y: np.ndarray) -> float:
    """Ordinary least-squares slope of ``y`` on ``0..len(y)-1``."""
    x = np.arange(len(y), dtype=float)
    xc = x - x.mean()
    return float(np.sum(xc * (y - np.mean(y))) / np.sum(xc * xc))


def rate(b: float, s: Settings = REAL) -> float:
    """Convert a slope per window to a rate per ``rate_steps`` steps: ``b * 10,000 / 3,000``."""
    return b * s.rate_steps / s.window_len


def log_slope_rate(means: np.ndarray, s: Settings) -> float:
    """``rate`` of the OLS slope of ln(window mean) on k; NaN if any mean is unusable."""
    if len(means) < 2 or not np.all(np.isfinite(means)) or not np.all(means > 0.0):
        return math.nan
    return rate(ols_slope(np.log(means)), s)


@dataclass
class SeedSummary:
    """Everything the statistics need from one seed; the large tables are not kept."""

    seed: int
    meta: dict[str, Any]
    n_steps: int
    spread_means: np.ndarray  # (n_windows,), NaN where unevaluable
    depth_means: np.ndarray
    lh4_a: float  # mean spread in window A and B (NaN if none)
    lh4_b: float
    st3_share: float  # share of steps burn_in+1..steps with both sides present
    cons_violations: list[tuple[int, int]]
    mk4_problems: list[str]
    spread_rate: float = math.nan
    depth_rate: float = math.nan


def summarize(seed: SeedData, label: str, s: Settings = REAL) -> SeedSummary:
    """Reduce one seed. ``agents.csv`` data reach only ``check_cons``."""
    cons = ps.check_cons([seed], label)
    mk4 = ps.check_mk4([seed], label)
    complete = seed.n_steps == s.steps
    nan_windows = np.full(s.n_windows, math.nan)
    if complete:
        spread_means = window_spread_means(seed, s)
        depth_means = window_depth_means(seed, s)
        a, b = _mean_spread(seed, _slice(s.window_a)), _mean_spread(seed, _slice(s.window_b))
        st3 = float(np.mean(ps._both_sides(seed)[s.burn_in :]))
    else:
        spread_means, depth_means, a, b, st3 = (
            nan_windows,
            nan_windows.copy(),
            math.nan,
            math.nan,
            0.0,
        )
    problems = list(mk4.detail["problems"])
    if not complete:
        problems.append(f"seed {seed.seed}: {seed.n_steps} steps, the windows need {s.steps}")
    return SeedSummary(
        seed=seed.seed,
        meta=seed.meta,
        n_steps=seed.n_steps,
        spread_means=spread_means,
        depth_means=depth_means,
        lh4_a=a,
        lh4_b=b,
        st3_share=st3,
        cons_violations=list(cons.detail["violations"]),
        mk4_problems=problems,
        spread_rate=log_slope_rate(spread_means, s),
        depth_rate=log_slope_rate(depth_means, s),
    )


# --------------------------------------------------------------------------------------
# Statistics over seeds
# --------------------------------------------------------------------------------------


@dataclass(frozen=True)
class Stat:
    """One reported number. ``classification`` is set only for the LH1/LH2 cells."""

    id: str
    config: str
    label: str
    estimate: float | None
    low: float | None
    high: float | None
    n_seeds: int
    n_unevaluable: int = 0
    classification: str = ""
    note: str = ""


def _bootstrap(values: np.ndarray, s: Settings) -> Interval:
    return bootstrap_mean_ci(
        values, seed=BOOTSTRAP_SEED, n_resamples=s.n_resamples, level=BOOTSTRAP_LEVEL
    )


def _mean_rate_stat(
    id_: str, config: str, label: str, rates: np.ndarray, s: Settings, note: str = ""
) -> Stat:
    """Bootstrap mean of per-seed rates. Any unevaluable seed: no estimate, never dropped."""
    bad = int(np.sum(~np.isfinite(rates)))
    if bad:
        extra = f"{bad} seed(s) unevaluable: no CI computed, none dropped or imputed"
        return Stat(
            id_, config, label, None, None, None, len(rates), bad, note=f"{note} {extra}".strip()
        )
    interval = _bootstrap(rates, s)
    return Stat(
        id_, config, label, interval.estimate, interval.low, interval.high, len(rates), 0, note=note
    )


def classify_cell(
    interval: Interval | None, band: float, *, unevaluable: int, st3_failed: bool
) -> str:
    """Classify one cell. An unevaluable seed or a missing CI is inconclusive. A CI entirely
    outside the band is material drift even when ST3-LH fails (a draining book must not soften
    a material finding). An ST3-LH failure only stops the cell reading "no material drift":
    it is then inconclusive."""
    if unevaluable > 0 or interval is None:
        return INCONCLUSIVE
    if not (math.isfinite(interval.low) and math.isfinite(interval.high)):
        return INCONCLUSIVE
    if interval.low > band or interval.high < -band:
        return MATERIAL
    if st3_failed:
        return INCONCLUSIVE
    if interval.low >= -band and interval.high <= band:
        return NO_DRIFT
    return INCONCLUSIVE


def overall_reading(classes: Sequence[str]) -> str:
    """Worst cell: material drift > inconclusive > no material drift."""
    return max(classes, key=lambda c: _SEVERITY[c])


def lh_cell(
    id_: str, config: str, summaries: Sequence[SeedSummary], s: Settings, *, st3_failed: bool
) -> Stat:
    """LH1 (spread) or LH2 (depth) for one config, classified."""
    attr, what = ("spread_rate", "spread") if id_ == "LH1" else ("depth_rate", "depth")
    rates = np.array([getattr(x, attr) for x in summaries])
    stat = _mean_rate_stat(
        id_, config, f"mean r of ln({what}) per {s.rate_steps:,} steps", rates, s
    )
    interval = (
        None
        if stat.estimate is None
        else Interval(stat.estimate, stat.low, stat.high, BOOTSTRAP_LEVEL)
    )
    classification = classify_cell(
        interval, s.band, unevaluable=stat.n_unevaluable, st3_failed=st3_failed
    )
    notes = [stat.note] if stat.note else []
    if stat.n_unevaluable:
        notes[0:1] = [
            f"{stat.n_unevaluable} of {stat.n_seeds} seeds unevaluable (window without data)"
        ]
    if st3_failed:
        notes.append(f"ST3-LH fails in config {config}: cannot read 'no material drift'")
    return Stat(
        id_,
        config,
        stat.label,
        stat.estimate,
        stat.low,
        stat.high,
        stat.n_seeds,
        stat.n_unevaluable,
        classification,
        "; ".join(notes),
    )


def lh3_cells(config: str, summaries: Sequence[SeedSummary], s: Settings) -> tuple[Stat, Stat]:
    """LH3: the spread slope fitted on the first and on the second half of the windows."""
    h = s.n_windows // 2
    out = []
    for name, sel in (("first half", slice(0, h)), ("second half", slice(h, s.n_windows))):
        rates = np.array([log_slope_rate(x.spread_means[sel], s) for x in summaries])
        out.append(
            _mean_rate_stat(
                "LH3", config, f"spread r, windows {sel.start}-{sel.stop - 1} ({name})", rates, s
            )
        )
    return out[0], out[1]


def lh4_stat(config: str, summaries: Sequence[SeedSummary], s: Settings) -> Stat:
    """LH4: ST1's d = ln(mean spread B / mean spread A), same bootstrap as ``check_st1``."""
    label = "mean d = ln(mean spread 7,001-10,000 / mean spread 1,001-4,000)"
    if (s.window_a, s.window_b) != (WINDOW_A, WINDOW_B):
        label = f"mean d = ln(mean spread {s.window_b} / mean spread {s.window_a})"
    a = np.array([x.lh4_a for x in summaries])
    b = np.array([x.lh4_b for x in summaries])
    bad = int(np.sum(~((a > 0.0) & (b > 0.0))))
    if bad:
        return Stat(
            "LH4", config, label, None, None, None, len(a), bad, note=f"{bad} seed(s) unusable"
        )
    interval = _bootstrap(np.log(b / a), s)
    return Stat("LH4", config, label, interval.estimate, interval.low, interval.high, len(a))


def lh5_means(summaries: Sequence[SeedSummary]) -> tuple[np.ndarray, np.ndarray]:
    """LH5: pooled (over seeds) mean spread and mean depth per window. Spread ignores NaN."""
    spread = np.vstack([x.spread_means for x in summaries])
    depth = np.vstack([x.depth_means for x in summaries])
    with np.errstate(all="ignore"):
        return np.nanmean(spread, axis=0), np.mean(depth, axis=0)


def check_st3_lh(summaries: Sequence[SeedSummary], config: str) -> CheckResult:
    """ST3-LH: share of steps burn_in+1..steps with both sides (pooled >= 0.99, seeds >= 0.95)."""
    shares = np.array([x.st3_share for x in summaries])
    pooled = float(np.mean(shares))
    worst = int(np.argmin(shares))
    passed = bool(pooled >= ps.ST3_POOLED_MIN and np.all(shares >= ps.ST3_SEED_MIN))
    return CheckResult(
        "ST3-LH",
        config,
        "share of steps with both sides present after burn-in (pooled; worst seed in note)",
        pooled,
        None,
        None,
        f"pooled >= {ps.ST3_POOLED_MIN} and every seed >= {ps.ST3_SEED_MIN}",
        passed,
        False,
        f"worst seed {summaries[worst].seed}: {shares[worst]:.4f}",
    )


def _integrity(summaries: Sequence[SeedSummary], config: str) -> list[CheckResult]:
    bad = [pair for x in summaries for pair in x.cons_violations]
    cons = CheckResult(
        "CONS",
        config,
        "inventories and cash sum to 0 over all accounts at every step",
        float(len(bad)),
        None,
        None,
        "0 violations in every seed and step",
        not bad,
        True,
        "" if not bad else f"{len(bad)} (seed, step) pairs violate; first {bad[:5]}",
    )
    problems = [p for x in summaries for p in x.mk4_problems]
    mk4 = CheckResult(
        "MK4",
        config,
        "status, steps completed and expected-zero counters",
        float(len(problems)),
        None,
        None,
        "status running, all steps completed and all counters 0 in every seed",
        not problems,
        True,
        "; ".join(problems[:5]),
    )
    return [cons, mk4]


# --------------------------------------------------------------------------------------
# Input validation
# --------------------------------------------------------------------------------------


def _stub(seed: int, meta: dict[str, Any]) -> SeedData:
    """Metadata-only stand-in so ``batch_problems`` can check a batch without its tables."""
    empty = np.zeros((0, 0), dtype=np.int64)
    return SeedData(
        seed, meta, {}, empty, empty, empty.astype(float), empty.astype(float), empty, empty
    )


def check_inputs(
    noise: Sequence[tuple[int, dict[str, Any]]],
    maker: Sequence[tuple[int, dict[str, Any]]],
    s: Settings,
) -> None:
    """Raise ``InputError`` unless both batches are usable. Arguments are (seed, meta) pairs."""
    problems: list[str] = []
    low, high = SEED_RANGE
    used = [seed for seed, _ in noise] + [seed for seed, _ in maker]
    outside = sorted({x for x in used if not low <= x <= high})
    if outside:
        problems.append(f"seeds must be in {low}-{high}; found {outside[:5]}")
    gate = ps.Settings(steps=s.steps, min_seeds=s.min_seeds)
    for label, batch, expect_maker in (("N", noise, False), ("M", maker, True)):
        stubs = [_stub(seed, meta) for seed, meta in batch]
        problems += ps.batch_problems(stubs, label, gate, expect_maker=expect_maker, count=True)
    if sorted(x for x, _ in noise) != sorted(x for x, _ in maker):
        problems.append("configs N and M do not have the same seed set")
    if problems:
        raise InputError("; ".join(problems))


# --------------------------------------------------------------------------------------
# The whole evaluation
# --------------------------------------------------------------------------------------


@dataclass
class LHReport:
    valid: bool
    reading: str | None  # None when the run is invalid
    cells: list[Stat]  # LH1 and LH2, N then M
    integrity: list[CheckResult]  # CONS, MK4, ST3-LH per config
    lh3: list[Stat]
    lh4: list[Stat]
    lh5: dict[str, tuple[list[float], list[float]]]
    seeds: dict[str, list[int]]
    hashes: dict[str, list[str]]
    commits: dict[str, list[str]]
    settings: Settings = REAL
    notes: list[str] = field(default_factory=list)


def evaluate(
    noise: Sequence[SeedSummary], maker: Sequence[SeedSummary], s: Settings = REAL
) -> LHReport:
    """Evaluate the diagnostic from per-seed summaries. Raises ``InputError`` on bad input."""
    noise = sorted(noise, key=lambda x: x.seed)
    maker = sorted(maker, key=lambda x: x.seed)
    check_inputs([(x.seed, x.meta) for x in noise], [(x.seed, x.meta) for x in maker], s)
    batches = {"N": noise, "M": maker}
    integrity: list[CheckResult] = []
    for label, batch in batches.items():
        integrity += _integrity(batch, label)
    valid = all(r.passed for r in integrity)
    st3 = {label: check_st3_lh(batch, label) for label, batch in batches.items()}
    integrity += list(st3.values())

    cells: list[Stat] = []
    lh3: list[Stat] = []
    lh4: list[Stat] = []
    lh5: dict[str, tuple[list[float], list[float]]] = {}
    for id_ in ("LH1", "LH2"):
        for label, batch in batches.items():
            cells.append(lh_cell(id_, label, batch, s, st3_failed=not st3[label].passed))
    for label, batch in batches.items():
        lh3 += list(lh3_cells(label, batch, s))
        lh4.append(lh4_stat(label, batch, s))
        spread, depth = lh5_means(batch)
        lh5[label] = (spread.tolist(), depth.tolist())

    notes = _notes(cells, lh3, lh4, s)
    reading = overall_reading([c.classification for c in cells]) if valid else None
    return LHReport(
        valid,
        reading,
        cells,
        integrity,
        lh3,
        lh4,
        lh5,
        {k: [x.seed for x in v] for k, v in batches.items()},
        {k: sorted({str(x.meta["config_hash"]) for x in v}) for k, v in batches.items()},
        {k: sorted({str(x.meta["git_commit"]) for x in v}) for k, v in batches.items()},
        s,
        notes,
    )


def _excludes_zero(stat: Stat) -> bool:
    return stat.low is not None and stat.high is not None and (stat.low > 0.0 or stat.high < 0.0)


def _notes(cells: list[Stat], lh3: list[Stat], lh4: list[Stat], s: Settings) -> list[str]:
    """Mechanical annotations the spec prescribes. They never change the reading."""
    notes = []
    for c in cells:
        if c.classification == NO_DRIFT and _excludes_zero(c):
            projected = _projection(c.estimate, s)
            notes.append(
                f"{c.id} {c.config}: detectable but small drift, r = {c.estimate:+.5f} per "
                f"{s.rate_steps:,} steps, projected {projected:+.1%} over {PROJECTION_STEPS:,} "
                f"steps (limitations list)"
            )
    for first, second in zip(lh3[0::2], lh3[1::2], strict=True):
        if (
            _excludes_zero(first)
            and second.low is not None
            and second.low >= -s.band
            and second.high <= s.band
        ):
            notes.append(
                f"LH3 {first.config}: first-half CI excludes 0 and second-half CI is inside the "
                f"band: points to a slow transient; the burn-in of later phases' checks is "
                f"revisited then, not here"
            )
    lh1 = {c.config: c for c in cells if c.id == "LH1"}
    for d in lh4:
        if _excludes_zero(d) and lh1[d.config].classification == NO_DRIFT:
            notes.append(
                f"LH4 {d.config}: the attempt-1 shift replicates but does not persist "
                f"(transient or window-A effect)"
            )
    return notes


def run_lh(noise: Sequence[SeedData], maker: Sequence[SeedData], s: Settings = REAL) -> LHReport:
    """Evaluate from loaded seeds (tests; the command line streams one seed at a time)."""
    return evaluate([summarize(x, "N", s) for x in noise], [summarize(x, "M", s) for x in maker], s)


# --------------------------------------------------------------------------------------
# Streaming loader
# --------------------------------------------------------------------------------------


def _scan(directory: str | Path) -> list[tuple[int, Path, dict[str, Any]]]:
    """(seed, directory, run_meta) for every ``seed_<n>`` under ``directory``; tables unread."""
    root = Path(directory)
    if not root.is_dir():
        raise InputError(f"{root} is not a directory")
    dirs = sorted(p for p in root.iterdir() if p.is_dir() and p.name.startswith("seed_"))
    if not dirs:
        raise InputError(f"{root}: no seed_<n> directories found")
    out = []
    for d in dirs:
        try:
            named = int(d.name[len("seed_") :])
        except ValueError:
            raise InputError(f"{d}: directory name is not seed_<integer>") from None
        meta = ps._load_meta(d)
        if meta["seed"] != named:
            raise InputError(f"{d}: run_meta.json says seed {meta['seed']}")
        out.append((named, d, meta))
    out.sort(key=lambda t: t[0])
    if len({t[0] for t in out}) != len(out):
        raise InputError(f"{root}: duplicate seeds")
    return out


def _stream(
    scan: list[tuple[int, Path, dict[str, Any]]], label: str, s: Settings
) -> list[SeedSummary]:
    summaries = []
    for _, directory, _ in scan:
        data = ps.load_seed_dir(directory)  # released after this iteration
        summaries.append(summarize(data, label, s))
    return summaries


def run_directories(noise_dir: str | Path, maker_dir: str | Path, s: Settings = REAL) -> LHReport:
    n_scan, m_scan = _scan(noise_dir), _scan(maker_dir)
    check_inputs([(a, m) for a, _, m in n_scan], [(a, m) for a, _, m in m_scan], s)
    return evaluate(_stream(n_scan, "N", s), _stream(m_scan, "M", s), s)


# --------------------------------------------------------------------------------------
# Rendering
# --------------------------------------------------------------------------------------


def _projection(estimate: float, s: Settings) -> float:
    """Relative change over 100,000 steps implied by a log-rate ``estimate`` (inf if huge)."""
    exponent = estimate * PROJECTION_STEPS / s.rate_steps
    return math.expm1(exponent) if exponent < 700.0 else math.inf


def _fmt(value: float | None) -> str:
    return "-" if value is None else f"{value:.6g}"


def _ci(stat: Stat) -> str:
    if stat.low is None or stat.high is None:
        return "-"
    return f"[{_fmt(stat.low)}, {_fmt(stat.high)}]"


def _table(header: list[str], rows: list[list[str]]) -> list[str]:
    lines = ["| " + " | ".join(header) + " |", "|" + "---|" * len(header)]
    lines += ["| " + " | ".join(c.replace("|", "\\|") for c in row) + " |" for row in rows]
    return lines


def render_markdown(report: LHReport) -> str:
    s = report.settings
    lines = ["# Phase 2 long-horizon spread drift (ST1-LH)", ""]
    if report.valid:
        lines += [f"**Reading: {report.reading}** (worst of the four cells)", ""]
    else:
        lines += [
            "**Run INVALID: CONS or MK4 failed, so there is no reading.** A failure means a bug; "
            "it is fixed and recorded and the run is repeated on the same seeds (see the spec).",
            "",
        ]
    lines += [
        f"Band: r in [-{s.band:g}, +{s.band:g}] per {s.rate_steps:,} steps. "
        f"{s.n_windows} windows of {s.window_len:,} steps, steps {window_bounds(s)[0][0]:,}-"
        f"{window_bounds(s)[-1][1]:,} (burn-in 1-{s.burn_in:,} excluded).",
        "",
        "## LH1 and LH2 (the reading)",
        "",
    ]
    rows = []
    for c in report.cells:
        projection = "-"
        if c.estimate is not None:
            projection = f"{_projection(c.estimate, s):+.1%}"
        rows.append(
            [c.id, c.config, c.label, _fmt(c.estimate), _ci(c), f"{c.n_unevaluable}/{c.n_seeds}",
             projection, c.classification + (f" [{c.note}]" if c.note else "")]
        )  # fmt: skip
    lines += _table(
        ["id", "cfg", "statistic", "mean r", "95% CI", "unevaluable", "change over 100,000 steps",
         "cell reading"],
        rows,
    )  # fmt: skip
    lines += ["", "## Integrity (INT) and ST3-LH", ""]
    lines += _table(
        ["check", "cfg", "statistic", "estimate", "threshold", "result"],
        [
            [r.id, r.config, r.statistic + (f" [{r.note}]" if r.note else ""), _fmt(r.estimate),
             r.threshold, "PASS" if r.passed else "FAIL"]
            for r in report.integrity
        ],
    )  # fmt: skip
    lines += ["", "## LH3 (reported: spread slope by half)", ""]
    lines += _table(
        ["cfg", "statistic", "mean r", "95% CI", "note"],
        [[x.config, x.label, _fmt(x.estimate), _ci(x), x.note] for x in report.lh3],
    )
    lines += ["", "## LH4 (reported: attempt-1 shift on these seeds)", ""]
    lines += _table(
        ["cfg", "statistic", "mean d", "95% CI", "note"],
        [[x.config, x.label, _fmt(x.estimate), _ci(x), x.note] for x in report.lh4],
    )
    lines += ["", "## LH5 (reported: pooled mean per window)", ""]
    bounds = window_bounds(s)
    rows = []
    for k, (a, b) in enumerate(bounds):
        row = [str(k), f"{a}-{b}"]
        for label in report.lh5:
            spread, depth = report.lh5[label]
            row += [_fmt(spread[k]), _fmt(depth[k])]
        rows.append(row)
    header = ["k", "steps"]
    for label in report.lh5:
        header += [f"{label} spread", f"{label} depth"]
    lines += _table(header, rows)
    if report.notes:
        lines += ["", "## Notes", ""] + [f"- {n}" for n in report.notes]
    lines += ["", "## Inputs", ""]
    for label in report.seeds:
        seeds = report.seeds[label]
        shown = f"{seeds[0]}..{seeds[-1]}" if seeds else "none"
        lines.append(f"- config {label}: {len(seeds)} seeds ({shown})")
        lines.append(f"- config {label} config_hash: {', '.join(report.hashes[label])}")
        lines.append(f"- config {label} git_commit: {', '.join(report.commits[label])}")
    return "\n".join(lines) + "\n"


# --------------------------------------------------------------------------------------
# Command line
# --------------------------------------------------------------------------------------


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="phase2_long_horizon", description=__doc__.split("\n")[0])
    parser.add_argument("--noise", required=True, help="batch directory of config N")
    parser.add_argument("--maker", required=True, help="batch directory of config M")
    parser.add_argument("--out", help="also write the report as Markdown to this path")
    return parser


def main(argv: Sequence[str] | None = None, *, settings: Settings = REAL) -> int:
    """CLI entry. Exit 0 whatever the reading (it is in the report); 2: input error.

    ``settings`` is overridden only by the unit tests; the command line uses ``REAL``.
    """
    args = _parser().parse_args(argv)
    try:
        report = run_directories(args.noise, args.maker, settings)
    except InputError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    text = render_markdown(report)
    sys.stdout.write(text)
    if args.out:
        Path(args.out).write_text(text, encoding="utf-8", newline="\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
