"""Phase 2 sanity checks, evaluated from runner output.

The specification is ``.10x/sanity/phase-2-thresholds.md``; every check id (CONS, MK4, ST1,
ST2, ST3, ACT, MK1, MK1b, MK2, MK3) below is defined there and nowhere else. This module only
computes them. The thresholds, windows, bootstrap rule and seed are fixed constants here and
must never be edited after a run on a reserved block (hard rules 6 and 7, ADR-006).

Input is the runner's batch layout: ``<dir>/seed_<n>/run_meta.json`` plus, under ``--log full``,
``market.csv`` and ``agents.csv`` (``trades.csv`` is not needed).

Two entry points share the loaders:

* ``gate``: the full evaluation, config N (noise only) and config M (one maker).
* ``explore``: stationarity only (ST1, ST2, ST3, CONS, MK4, trades per step). It calls only the
  market-level functions, so it cannot print anything about the maker's PnL, fills or
  inventory (exploration never looks at maker PnL).

``Settings`` carries the numbers that are constants in the real gate (step count, windows,
minimum seed count, number of bootstrap resamples, minimum mean maker fills). The real values
are ``REAL``. Overriding ``Settings`` exists ONLY so the unit tests can run on tiny synthetic
inputs; the command line always uses ``REAL``.
"""

from __future__ import annotations

import argparse
import csv
import json
import math
import sys
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import numpy as np

from equilibrium_analysis import seeds as seedrange
from equilibrium_analysis.metrics import Interval, bootstrap_ci, bootstrap_mean_ci

# --------------------------------------------------------------------------------------
# Constants fixed by the thresholds file
# --------------------------------------------------------------------------------------

BOOTSTRAP_SEED = 20261113
BOOTSTRAP_LEVEL = 0.95
BOOTSTRAP_RESAMPLES = 10_000
STEPS = 10_000
WINDOW_A = (1_001, 4_000)  # inclusive step numbers
WINDOW_B = (7_001, 10_000)
WINDOW_FULL = (1_001, 10_000)  # burn-in (steps 1 to 1,000) excluded
MIN_SEEDS = 100
ST_BAND = 0.05  # ST1, ST2: 95% CI of mean d inside [-0.05, +0.05]
ST3_POOLED_MIN = 0.99
ST3_SEED_MIN = 0.95
ACT_MEAN_FILLS_MIN = 500.0
MK3_BAND = 0.25  # MK3: 95% CI of mean(I)/mean(S) inside [-0.25, +0.25]
MK2_MARGIN = 0.5  # MK2 bound is half_spread_ticks + 0.5
EXPLORE_TRADES_TARGET = 0.2  # exploration target for config N (trades per step)
EXPLORE_SEED_RANGE = (1, 999)  # exploration uses seeds 1 to 999 only
GATE_BLOCK = (50_000, 50_099)  # the seed block of the gate (attempt 1)


@dataclass(frozen=True)
class Settings:
    """Gate constants. ``REAL`` holds the real ones; other values are for unit tests only."""

    steps: int = STEPS
    window_a: tuple[int, int] = WINDOW_A
    window_b: tuple[int, int] = WINDOW_B
    window_full: tuple[int, int] = WINDOW_FULL
    min_seeds: int = MIN_SEEDS
    n_resamples: int = BOOTSTRAP_RESAMPLES
    act_mean_fills_min: float = ACT_MEAN_FILLS_MIN
    gate_block: tuple[int, int] = GATE_BLOCK


REAL = Settings()


class InputError(ValueError):
    """The runner output is missing, malformed or inconsistent (CLI exit code 2)."""


# --------------------------------------------------------------------------------------
# Loaders
# --------------------------------------------------------------------------------------

MARKET_HEADER = [
    "step",
    "fundamental",
    "regime",
    "best_bid",
    "best_ask",
    "mid",
    "spread",
    "reference_price",
    "bid_depth",
    "ask_depth",
    "trades",
    "volume",
    "pre_arrival_ref",
]
# market.csv written before ADR-010 has no pre_arrival_ref column. Readers accept it and fill
# the column with "" (NaN where read as a float): data from earlier phases stays loadable.
MARKET_HEADER_LEGACY = MARKET_HEADER[:-1]
AGENTS_HEADER = ["step", "agent", "inventory", "cash", "pnl_mid", "pnl_fund", "volume", "fills"]
META_KEYS = [
    "seed",
    "steps_requested",
    "steps_completed",
    "status",
    "config",
    "config_hash",
    "git_commit",
    "seats",
    "stats",
]
STAT_KEYS = ["trades", "rejected_orders", "rejected_cancels", "maker_marketable"]
MAKER_TYPE = "fixed_spread_maker"


@dataclass
class SeedData:
    """One seed's end-of-step snapshots. Account arrays have shape (steps, accounts)."""

    seed: int
    meta: dict[str, Any]
    market: dict[str, np.ndarray]  # one array per market.csv column, 'regime' as str
    inventory: np.ndarray  # int64
    cash: np.ndarray  # int64
    pnl_mid: np.ndarray
    pnl_fund: np.ndarray
    volume: np.ndarray  # cumulative, int64
    fills: np.ndarray  # cumulative, int64
    path: str = ""

    @property
    def n_steps(self) -> int:
        return int(self.inventory.shape[0])

    @property
    def n_accounts(self) -> int:
        return int(self.inventory.shape[1])


def _read_table(path: Path, header: list[str]) -> list[list[str]]:
    try:
        handle = path.open(newline="", encoding="utf-8")
    except OSError as exc:
        raise InputError(f"cannot read {path}: {exc}") from None
    with handle:
        reader = csv.reader(handle)
        first = next(reader, None)
        legacy = header is MARKET_HEADER and first == MARKET_HEADER_LEGACY
        if first != header and not legacy:
            raise InputError(f"{path}: header is {first}, expected {header}")
        rows = list(reader)
        if legacy:
            rows = [[*row, ""] if len(row) == len(header) - 1 else row for row in rows]
    for i, row in enumerate(rows):
        if len(row) != len(header):
            raise InputError(f"{path} line {i + 2}: expected {len(header)} fields, got {len(row)}")
    if not rows:
        raise InputError(f"{path}: no data rows")
    return rows


def _column(
    rows: list[list[str]], header: list[str], name: str, convert: Callable[[str], Any], path: Path
) -> list[Any]:
    index = header.index(name)
    try:
        return [convert(row[index]) for row in rows]
    except ValueError as exc:
        raise InputError(f"{path}: bad value in column {name!r}: {exc}") from None


def _float_or_nan(text: str) -> float:
    return math.nan if text == "" else float(text)


def _load_meta(directory: Path) -> dict[str, Any]:
    path = directory / "run_meta.json"
    try:
        meta = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise InputError(f"cannot read {path}: {exc}") from None
    if not isinstance(meta, dict):
        raise InputError(f"{path}: not a JSON object")
    missing = [key for key in META_KEYS if key not in meta]
    if missing:
        raise InputError(f"{path}: missing keys {missing}")
    missing_stats = [key for key in STAT_KEYS if key not in meta["stats"]]
    if missing_stats:
        raise InputError(f"{path}: stats is missing {missing_stats}")
    return meta


def load_seed_dir(directory: str | Path) -> SeedData:
    """Read one ``seed_<n>`` directory and validate its shape.

    Raises ``InputError`` unless: both headers are exactly the runner's; ``market.csv`` has
    steps 1..T contiguous with T == ``steps_completed``; ``agents.csv`` has, for every step,
    every account 0..A-1 in order (A = 1 + number of seats).
    """
    directory = Path(directory)
    meta = _load_meta(directory)
    market_path = directory / "market.csv"
    agents_path = directory / "agents.csv"

    rows = _read_table(market_path, MARKET_HEADER)
    market: dict[str, np.ndarray] = {}
    for name in MARKET_HEADER:
        if name == "step":
            market[name] = np.array(
                _column(rows, MARKET_HEADER, name, int, market_path), dtype=np.int64
            )
        elif name == "regime":
            regime = _column(rows, MARKET_HEADER, name, str, market_path)
            bad = sorted({r for r in regime if r not in ("quiet", "stressed")})
            if bad:
                raise InputError(f"{market_path}: unknown regime values {bad}")
            market[name] = np.array(regime)
        else:
            market[name] = np.array(
                _column(rows, MARKET_HEADER, name, _float_or_nan, market_path), dtype=float
            )
    n_steps = len(rows)
    if not np.array_equal(market["step"], np.arange(1, n_steps + 1)):
        raise InputError(f"{market_path}: steps are not 1..{n_steps} contiguous")
    if n_steps != meta["steps_completed"]:
        raise InputError(
            f"{market_path}: {n_steps} steps but run_meta says steps_completed="
            f"{meta['steps_completed']}"
        )
    for name in ("fundamental", "reference_price", "bid_depth", "ask_depth", "trades"):
        if not np.all(np.isfinite(market[name])):
            raise InputError(f"{market_path}: column {name!r} has a missing or non-finite value")

    arows = _read_table(agents_path, AGENTS_HEADER)
    n_accounts = 1 + len(meta["seats"])
    step = np.array(_column(arows, AGENTS_HEADER, "step", int, agents_path), dtype=np.int64)
    agent = np.array(_column(arows, AGENTS_HEADER, "agent", int, agents_path), dtype=np.int64)
    expected_rows = n_steps * n_accounts
    if len(arows) != expected_rows:
        raise InputError(
            f"{agents_path}: expected {expected_rows} rows ({n_steps} steps x {n_accounts} "
            f"accounts), found {len(arows)}: a step or an account is missing"
        )
    expected_step = np.repeat(np.arange(1, n_steps + 1), n_accounts)
    expected_agent = np.tile(np.arange(n_accounts), n_steps)
    wrong = np.nonzero((step != expected_step) | (agent != expected_agent))[0]
    if wrong.size:
        i = int(wrong[0])
        raise InputError(
            f"{agents_path} line {i + 2}: expected step {expected_step[i]} account "
            f"{expected_agent[i]}, found step {step[i]} account {agent[i]}"
        )

    def int_col(name: str) -> np.ndarray:
        values = _column(arows, AGENTS_HEADER, name, int, agents_path)
        return np.array(values, dtype=np.int64).reshape(n_steps, n_accounts)

    def float_col(name: str) -> np.ndarray:
        values = _column(arows, AGENTS_HEADER, name, float, agents_path)
        return np.array(values, dtype=float).reshape(n_steps, n_accounts)

    return SeedData(
        seed=int(meta["seed"]),
        meta=meta,
        market=market,
        inventory=int_col("inventory"),
        cash=int_col("cash"),
        pnl_mid=float_col("pnl_mid"),
        pnl_fund=float_col("pnl_fund"),
        volume=int_col("volume"),
        fills=int_col("fills"),
        path=str(directory),
    )


def _check_explore_seeds(seeds: Iterable[int]) -> None:
    low, high = EXPLORE_SEED_RANGE
    outside = sorted({x for x in seeds if not low <= x <= high})
    if outside:
        raise InputError(f"explore uses seeds {low}-{high} only; found {outside[:5]}")


def load_batch(directory: str | Path, *, explore: bool = False) -> list[SeedData]:
    """Load every ``seed_<n>`` directory under ``directory``, sorted by seed.

    With ``explore``, a seed outside the exploration range is refused from its directory name
    and its ``run_meta.json``, before any log of the batch is read."""
    root = Path(directory)
    if not root.is_dir():
        raise InputError(f"{root} is not a directory")
    seed_dirs = sorted(p for p in root.iterdir() if p.is_dir() and p.name.startswith("seed_"))
    if not seed_dirs:
        raise InputError(f"{root}: no seed_<n> directories found")
    named_dirs: list[tuple[int, Path]] = []
    for seed_dir in seed_dirs:
        try:
            named_dirs.append((int(seed_dir.name[len("seed_") :]), seed_dir))
        except ValueError:
            raise InputError(f"{seed_dir}: directory name is not seed_<integer>") from None
    if explore:
        _check_explore_seeds(named for named, _ in named_dirs)
        _check_explore_seeds(_load_meta(seed_dir)["seed"] for _, seed_dir in named_dirs)
    seeds: list[SeedData] = []
    for named, seed_dir in named_dirs:
        data = load_seed_dir(seed_dir)
        if data.seed != named:
            raise InputError(f"{seed_dir}: run_meta.json says seed {data.seed}")
        seeds.append(data)
    seeds.sort(key=lambda s: s.seed)
    ids = [s.seed for s in seeds]
    if len(set(ids)) != len(ids):
        raise InputError(f"{root}: duplicate seeds")
    return seeds


def maker_agent(seed: SeedData) -> int:
    """Agent id of the one ``fixed_spread_maker`` seat; ``InputError`` unless exactly one."""
    makers = [s for s in seed.meta["seats"] if s.get("type") == MAKER_TYPE]
    if len(makers) != 1:
        raise InputError(
            f"seed {seed.seed}: expected exactly one {MAKER_TYPE} seat, found {len(makers)}"
        )
    agent = int(makers[0]["agent"])
    account = seed.meta["seats"].index(makers[0]) + 1  # seat i holds account i + 1
    if agent != account:
        raise InputError(
            f"seed {seed.seed}: maker agent {agent} is not the account of its seat, {account}"
        )
    return agent


def maker_half_spread_ticks(seeds: Sequence[SeedData]) -> float:
    """``half_spread_ticks`` of the maker seat's config (agent ``a`` is ``config.seats[a-1]``)."""
    values = set()
    for seed in seeds:
        agent = maker_agent(seed)
        try:
            values.add(float(seed.meta["config"]["seats"][agent - 1]["half_spread_ticks"]))
        except (KeyError, IndexError, TypeError):
            raise InputError(
                f"seed {seed.seed}: no half_spread_ticks in the maker seat config"
            ) from None
    if len(values) != 1:
        raise InputError(f"half_spread_ticks differs between seeds: {sorted(values)}")
    return values.pop()


# --------------------------------------------------------------------------------------
# Results
# --------------------------------------------------------------------------------------


@dataclass(frozen=True)
class CheckResult:
    """One check or reported number.

    ``passed`` is None for numbers reported with no threshold. ``in_gate`` says whether the
    check counts toward the gate verdict (MK1 and the reported-only numbers do not).
    """

    id: str
    config: str  # "N", "M" or "" (both / not applicable)
    statistic: str
    estimate: float | None
    low: float | None
    high: float | None
    threshold: str
    passed: bool | None
    in_gate: bool = False
    note: str = ""
    detail: dict[str, Any] = field(default_factory=dict)


def _interval_fields(interval: Interval | None) -> tuple[float | None, float | None, float | None]:
    if interval is None:
        return None, None, None
    return interval.estimate, interval.low, interval.high


def gate_passed(results: Sequence[CheckResult]) -> bool:
    """The gate passes iff every ``in_gate`` check passed (reported-only ones are ignored)."""
    return all(r.passed is True for r in results if r.in_gate)


def _bootstrap_mean(values: np.ndarray, settings: Settings) -> Interval:
    return bootstrap_mean_ci(
        values, seed=BOOTSTRAP_SEED, n_resamples=settings.n_resamples, level=BOOTSTRAP_LEVEL
    )


def _bootstrap_ratio(
    numerator: np.ndarray, denominator: np.ndarray, settings: Settings
) -> Interval:
    """CI of mean(numerator) / mean(denominator), recomputed in every resample."""

    def ratio(num: np.ndarray, den: np.ndarray) -> float:
        d = float(np.mean(den))
        return math.nan if d == 0.0 else float(np.mean(num)) / d

    return bootstrap_ci(
        [numerator, denominator],
        ratio,
        n_resamples=settings.n_resamples,
        level=BOOTSTRAP_LEVEL,
        seed=BOOTSTRAP_SEED,
    )


def _unevaluable(id_: str, config: str, statistic: str, threshold: str, why: str) -> CheckResult:
    return CheckResult(
        id_,
        config,
        statistic,
        None,
        None,
        None,
        threshold,
        False,
        True,
        note=f"not evaluable: {why}",
    )


# --------------------------------------------------------------------------------------
# Market-level checks (these are the only ones `explore` may call)
# --------------------------------------------------------------------------------------


def _window(bounds: tuple[int, int]) -> slice:
    """Array slice for the inclusive 1-based step range ``bounds``."""
    return slice(bounds[0] - 1, bounds[1])


def _require_steps(seeds: Sequence[SeedData], settings: Settings) -> None:
    for seed in seeds:
        if seed.n_steps != settings.steps:
            raise InputError(
                f"seed {seed.seed}: {seed.n_steps} steps; the windows apply only to "
                f"T = {settings.steps}"
            )


def _both_sides(seed: SeedData) -> np.ndarray:
    return np.isfinite(seed.market["best_bid"]) & np.isfinite(seed.market["best_ask"])


def check_cons(seeds: Sequence[SeedData], config: str) -> CheckResult:
    """CONS: inventories and cash each sum to 0 over all accounts, every step of every seed."""
    bad: list[tuple[int, int]] = []
    for seed in seeds:
        broken = np.nonzero((seed.inventory.sum(axis=1) != 0) | (seed.cash.sum(axis=1) != 0))[0]
        bad.extend((seed.seed, int(t) + 1) for t in broken)
    note = "" if not bad else f"{len(bad)} (seed, step) pairs violate; first {bad[:5]}"
    return CheckResult(
        "CONS",
        config,
        "inventories and cash sum to 0 over all accounts at every step",
        float(len(bad)),
        None,
        None,
        "0 violations in every seed and step",
        not bad,
        True,
        note,
        {"violations": bad},
    )


def check_mk4(seeds: Sequence[SeedData], config: str) -> CheckResult:
    """MK4: status running, steps_completed == steps_requested, expected-zero counters all 0."""
    problems: list[str] = []
    for seed in seeds:
        meta = seed.meta
        if meta["status"] != "running":
            problems.append(f"seed {seed.seed}: status {meta['status']!r}")
        if meta["steps_completed"] != meta["steps_requested"]:
            problems.append(
                f"seed {seed.seed}: steps_completed {meta['steps_completed']} "
                f"< steps_requested {meta['steps_requested']}"
            )
        for key in ("maker_marketable", "rejected_orders", "rejected_cancels"):
            if meta["stats"][key] != 0:
                problems.append(f"seed {seed.seed}: {key} = {meta['stats'][key]}")
    return CheckResult(
        "MK4",
        config,
        "status, steps completed and expected-zero counters (maker_marketable, "
        "rejected_orders, rejected_cancels)",
        float(len(problems)),
        None,
        None,
        "status running, all steps completed and all counters 0 in every seed",
        not problems,
        True,
        "; ".join(problems[:5]),
        {"problems": problems},
    )


def _log_ratio_check(
    id_: str,
    description: str,
    seeds: Sequence[SeedData],
    config: str,
    settings: Settings,
    per_seed_mean: Callable[[SeedData, slice], float],
) -> CheckResult:
    _require_steps(seeds, settings)
    threshold = f"95% CI of mean d inside [-{ST_BAND}, +{ST_BAND}]"
    slice_a, slice_b = _window(settings.window_a), _window(settings.window_b)
    d = np.empty(len(seeds))
    for i, seed in enumerate(seeds):
        mean_a, mean_b = per_seed_mean(seed, slice_a), per_seed_mean(seed, slice_b)
        if not (mean_a > 0.0 and mean_b > 0.0):
            return _unevaluable(
                id_, config, description, threshold, f"seed {seed.seed} has no usable window mean"
            )
        d[i] = math.log(mean_b / mean_a)
    interval = _bootstrap_mean(d, settings)
    passed = bool(interval.low >= -ST_BAND and interval.high <= ST_BAND)
    return CheckResult(
        id_,
        config,
        description,
        interval.estimate,
        interval.low,
        interval.high,
        threshold,
        passed,
        True,
        detail={"d": d.tolist()},
    )


def check_st1(seeds: Sequence[SeedData], config: str, settings: Settings = REAL) -> CheckResult:
    """ST1: ln(mean spread in B / mean spread in A), spread over steps with both sides."""

    def mean_spread(seed: SeedData, window: slice) -> float:
        both = _both_sides(seed)[window]
        spread = (seed.market["best_ask"] - seed.market["best_bid"])[window]
        return float(np.mean(spread[both])) if both.any() else math.nan

    return _log_ratio_check(
        "ST1",
        "mean over seeds of d = ln(mean spread B / mean spread A)",
        seeds,
        config,
        settings,
        mean_spread,
    )


def check_st2(seeds: Sequence[SeedData], config: str, settings: Settings = REAL) -> CheckResult:
    """ST2: ln(mean depth in B / mean depth in A), depth = bid_depth + ask_depth, every step."""

    def mean_depth(seed: SeedData, window: slice) -> float:
        depth = (seed.market["bid_depth"] + seed.market["ask_depth"])[window]
        return float(np.mean(depth))

    return _log_ratio_check(
        "ST2",
        "mean over seeds of d = ln(mean depth B / mean depth A)",
        seeds,
        config,
        settings,
        mean_depth,
    )


def check_st3(seeds: Sequence[SeedData], config: str, settings: Settings = REAL) -> CheckResult:
    """ST3: share of steps in the full window with both sides present."""
    _require_steps(seeds, settings)
    window = _window(settings.window_full)
    shares = np.array([float(np.mean(_both_sides(s)[window])) for s in seeds])
    return st3_from_shares(shares, [s.seed for s in seeds], config)


def st3_from_shares(shares: np.ndarray, seeds: Sequence[int], config: str) -> CheckResult:
    """ST3 from each seed's share of the full window's steps with both sides present."""
    pooled = float(np.mean(shares))  # every seed has the same number of steps
    worst = int(np.argmin(shares))
    passed = bool(pooled >= ST3_POOLED_MIN and np.all(shares >= ST3_SEED_MIN))
    return CheckResult(
        "ST3",
        config,
        "share of steps with both sides present (pooled; worst seed in note)",
        pooled,
        None,
        None,
        f"pooled >= {ST3_POOLED_MIN} and every seed >= {ST3_SEED_MIN}",
        passed,
        True,
        f"worst seed {seeds[worst]}: {shares[worst]:.4f}",
        {"shares": shares.tolist(), "seeds": list(seeds)},
    )


def _per_seed_window_mean(
    seeds: Sequence[SeedData], settings: Settings, fn: Callable[[SeedData, slice], float]
) -> np.ndarray:
    _require_steps(seeds, settings)
    window = _window(settings.window_full)
    return np.array([fn(seed, window) for seed in seeds])


def report_market_means(
    seeds: Sequence[SeedData],
    config: str,
    settings: Settings = REAL,
    *,
    trades_target: bool = False,
) -> list[CheckResult]:
    """Mean spread, depth per side and trades per step over the full window (no gate role).

    With ``trades_target`` the trades-per-step line is checked against the exploration target.
    """

    def mean_spread(seed: SeedData, window: slice) -> float:
        both = _both_sides(seed)[window]
        spread = (seed.market["best_ask"] - seed.market["best_bid"])[window]
        return float(np.mean(spread[both])) if both.any() else math.nan

    rows = [
        ("mean spread (both sides present)", mean_spread),
        ("mean bid depth", lambda s, w: float(np.mean(s.market["bid_depth"][w]))),
        ("mean ask depth", lambda s, w: float(np.mean(s.market["ask_depth"][w]))),
    ]
    out: list[CheckResult] = []
    for name, fn in rows:
        values = _per_seed_window_mean(seeds, settings, fn)
        out.append(
            CheckResult(
                "REP", config, f"{name}, steps {settings.window_full[0]}-{settings.window_full[1]}",
                float(np.nanmean(values)) if np.isfinite(values).any() else None,
                None, None, "none (reported)", None,
            )
        )  # fmt: skip
    trades = _per_seed_window_mean(
        seeds, settings, lambda s, w: float(np.mean(s.market["trades"][w]))
    )
    estimate = float(np.mean(trades))
    out.append(
        CheckResult(
            "TRD",
            config,
            f"trades per step, steps {settings.window_full[0]}-{settings.window_full[1]}",
            estimate,
            None,
            None,
            f">= {EXPLORE_TRADES_TARGET} (exploration target)"
            if trades_target
            else "none (reported)",
            bool(estimate >= EXPLORE_TRADES_TARGET) if trades_target else None,
        )
    )
    return out


# --------------------------------------------------------------------------------------
# Maker-level checks (config M; `explore` never reaches these)
# --------------------------------------------------------------------------------------


@dataclass(frozen=True)
class Decomposition:
    """Per-seed maker quantities. ``inventory_component + spread_component == pnl_mid_final``."""

    inventory_component: float  # I
    spread_component: float  # S
    pnl_mid_final: float
    pnl_fund_final: float
    inventory_final: int
    volume_final: int
    fills_final: int
    correlation: float  # Pearson of q_{t-1} with ref_t - ref_{t-1}; NaN if either is constant


def decompose(seed: SeedData) -> Decomposition:
    """I = sum_{t=2..T} q_{t-1} (ref_t - ref_{t-1}); S = pnl_mid_T - I (an exact identity)."""
    agent = maker_agent(seed)
    q = seed.inventory[:, agent].astype(float)
    ref = seed.market["reference_price"]
    dref = np.diff(ref)
    q_prev = q[:-1]
    inventory_component = float(np.sum(q_prev * dref))
    pnl_final = float(seed.pnl_mid[-1, agent])
    if q_prev.size >= 2 and np.std(q_prev) > 0.0 and np.std(dref) > 0.0:
        correlation = float(np.corrcoef(q_prev, dref)[0, 1])
    else:
        correlation = math.nan
    return Decomposition(
        inventory_component=inventory_component,
        spread_component=pnl_final - inventory_component,
        pnl_mid_final=pnl_final,
        pnl_fund_final=float(seed.pnl_fund[-1, agent]),
        inventory_final=int(seed.inventory[-1, agent]),
        volume_final=int(seed.volume[-1, agent]),
        fills_final=int(seed.fills[-1, agent]),
        correlation=correlation,
    )


def check_act(seeds: Sequence[SeedData], settings: Settings = REAL) -> CheckResult:
    """ACT: every seed fills at least once and moves its inventory in the full window; mean
    final fills >= ``settings.act_mean_fills_min``. A failing seed is a failure, never dropped."""
    _require_steps(seeds, settings)
    window = _window(settings.window_full)
    failing: list[str] = []
    fills = []
    for seed in seeds:
        agent = maker_agent(seed)
        final_fills = int(seed.fills[-1, agent])
        fills.append(final_fills)
        if final_fills <= 0:
            failing.append(f"seed {seed.seed}: no fills")
        if np.ptp(seed.inventory[window, agent]) == 0:
            failing.append(f"seed {seed.seed}: inventory constant over the window")
    mean_fills = float(np.mean(fills))
    if mean_fills < settings.act_mean_fills_min:
        failing.append(f"mean fills {mean_fills:.1f} < {settings.act_mean_fills_min}")
    return CheckResult(
        "ACT",
        "M",
        "maker fills and inventory movement (mean final fills per seed)",
        mean_fills,
        None,
        None,
        f"every seed: >= 1 fill and non-constant inventory; mean fills >= "
        f"{settings.act_mean_fills_min:g}",
        not failing,
        True,
        "; ".join(failing[:5]),
        {"failing": failing},
    )


def check_mk1(seeds: Sequence[SeedData], settings: Settings = REAL) -> CheckResult:
    """MK1 (reported, NOT in the gate): 95% CI of mean terminal pnl_mid strictly above 0."""
    pnl = np.array([decompose(s).pnl_mid_final for s in seeds])
    interval = _bootstrap_mean(pnl, settings)
    return CheckResult(
        "MK1",
        "M",
        "mean terminal maker pnl_mid (reported only, not part of the gate)",
        *_interval_fields(interval),
        "95% CI strictly above 0",
        bool(interval.low > 0.0),
        False,
    )


def check_mk1b(seeds: Sequence[SeedData], settings: Settings = REAL) -> CheckResult:
    """MK1b: 95% CI of mean S strictly above 0."""
    s_values = np.array([decompose(s).spread_component for s in seeds])
    interval = _bootstrap_mean(s_values, settings)
    return CheckResult(
        "MK1b",
        "M",
        "mean spread component S = pnl_mid_T - I",
        *_interval_fields(interval),
        "95% CI strictly above 0",
        bool(interval.low > 0.0),
        True,
    )


def check_mk2(seeds: Sequence[SeedData], settings: Settings = REAL) -> CheckResult:
    """MK2: mean(pnl_mid_T) / mean(maker volume) <= half_spread_ticks + 0.5 (upper CI end)."""
    bound = maker_half_spread_ticks(seeds) + MK2_MARGIN
    parts = [decompose(s) for s in seeds]
    pnl = np.array([p.pnl_mid_final for p in parts])
    volume = np.array([float(p.volume_final) for p in parts])
    threshold = f"upper end of 95% CI <= half_spread_ticks + 0.5 = {bound:g}"
    description = "mean(pnl_mid_T) / mean(maker volume), ticks per share traded"
    if float(np.mean(volume)) == 0.0:
        return _unevaluable("MK2", "M", description, threshold, "mean maker volume is 0")
    interval = _bootstrap_ratio(pnl, volume, settings)
    return CheckResult(
        "MK2",
        "M",
        description,
        *_interval_fields(interval),
        threshold,
        bool(interval.high <= bound),
        True,
    )


def check_mk3(seeds: Sequence[SeedData], settings: Settings = REAL) -> CheckResult:
    """MK3: mean(I) / mean(S) has its 95% CI inside [-0.25, +0.25]; mean S <= 0 fails."""
    parts = [decompose(s) for s in seeds]
    inv = np.array([p.inventory_component for p in parts])
    spr = np.array([p.spread_component for p in parts])
    threshold = f"95% CI inside [-{MK3_BAND}, +{MK3_BAND}]; mean S <= 0 fails"
    description = "mean(I) / mean(S)"
    if float(np.mean(spr)) <= 0.0:
        return CheckResult(
            "MK3",
            "M",
            description,
            None,
            None,
            None,
            threshold,
            False,
            True,
            note=f"not interpretable: mean S = {float(np.mean(spr)):.6g} <= 0",
        )
    interval = _bootstrap_ratio(inv, spr, settings)
    passed = bool(
        math.isfinite(interval.low)
        and math.isfinite(interval.high)
        and interval.low >= -MK3_BAND
        and interval.high <= MK3_BAND
    )
    return CheckResult(
        "MK3", "M", description, *_interval_fields(interval), threshold, passed, True
    )


def report_maker(seeds: Sequence[SeedData], settings: Settings = REAL) -> list[CheckResult]:
    """Maker numbers reported with no threshold."""
    parts = [decompose(s) for s in seeds]
    none = "none (reported)"

    def mean_row(name: str, values: np.ndarray, with_ci: bool) -> CheckResult:
        interval = _bootstrap_mean(values, settings) if with_ci else None
        if interval is None:
            return CheckResult("REP", "M", name, float(np.mean(values)), None, None, none, None)
        return CheckResult("REP", "M", name, *_interval_fields(interval), none, None)

    corr = np.array([p.correlation for p in parts])
    finite = corr[np.isfinite(corr)]
    undefined = int(corr.size - finite.size)
    if finite.size >= 2:
        corr_row = CheckResult(
            "REP",
            "M",
            "mean per-seed Pearson corr of q_{t-1} with ref_t - ref_{t-1}",
            *_interval_fields(_bootstrap_mean(finite, settings)),
            none,
            None,
            note=f"{undefined} seed(s) with undefined correlation excluded" if undefined else "",
            detail={"undefined": undefined},
        )
    else:
        corr_row = CheckResult(
            "REP",
            "M",
            "mean per-seed Pearson corr of q_{t-1} with ref_t - ref_{t-1}",
            None,
            None,
            None,
            none,
            None,
            note=f"fewer than 2 seeds with a defined correlation ({undefined} undefined)",
        )
    return [
        mean_row("mean S (spread component)", np.array([p.spread_component for p in parts]), True),
        mean_row(
            "mean I (inventory component)", np.array([p.inventory_component for p in parts]), True
        ),
        corr_row,
        mean_row(
            "mean terminal maker inventory",
            np.array([float(p.inventory_final) for p in parts]),
            False,
        ),
        mean_row("mean maker volume", np.array([float(p.volume_final) for p in parts]), False),
        mean_row("mean maker fills", np.array([float(p.fills_final) for p in parts]), False),
        mean_row(
            "mean terminal maker pnl_fund", np.array([p.pnl_fund_final for p in parts]), False
        ),
    ]


# --------------------------------------------------------------------------------------
# Batch validation
# --------------------------------------------------------------------------------------


def batch_problems(
    seeds: Sequence[SeedData], label: str, settings: Settings, *, expect_maker: bool, count: bool
) -> list[str]:
    """Consistency problems of one config's batch. The gate raises on any; explore warns."""
    problems: list[str] = []
    if count and len(seeds) < settings.min_seeds:
        problems.append(
            f"config {label}: {len(seeds)} seeds, the gate needs at least {settings.min_seeds}"
        )
    hashes = sorted({str(s.meta["config_hash"]) for s in seeds})
    if len(hashes) != 1:
        problems.append(f"config {label}: seeds have different config_hash values {hashes}")
    commits = sorted({str(s.meta["git_commit"]) for s in seeds})
    if len(commits) != 1:
        problems.append(f"config {label}: seeds have different git_commit values {commits}")
    for commit in commits:
        if commit.endswith("-dirty"):
            problems.append(f"config {label}: git_commit {commit!r} is a dirty build")
    for seed in seeds:
        makers = [x for x in seed.meta["seats"] if x.get("type") == MAKER_TYPE]
        if len(seed.meta["seats"]) != (1 if expect_maker else 0) or len(makers) != int(
            expect_maker
        ):
            problems.append(
                f"config {label}: seed {seed.seed} seats are not "
                f"{'exactly one ' + MAKER_TYPE if expect_maker else 'empty'}"
            )
            break
    if any(s.meta["steps_requested"] != settings.steps for s in seeds):
        problems.append(f"config {label}: steps_requested is not {settings.steps} in every seed")
    return problems


def commit_problems(commits: Iterable[str]) -> list[str]:
    """One attempt, one clean build: every run of every config from the same commit."""
    got = sorted(set(commits))
    problems = [] if len(got) == 1 else [f"the runs have different git_commit values {got}"]
    problems += [
        f"git_commit {c!r} is not a clean build (empty, unknown or dirty)"
        for c in got
        if c in ("", "unknown") or c.endswith("-dirty")
    ]
    return problems


# --------------------------------------------------------------------------------------
# Reports
# --------------------------------------------------------------------------------------


@dataclass
class Report:
    mode: str  # "gate" or "explore"
    results: list[CheckResult]
    passed: bool | None  # None for explore (no verdict)
    seeds: dict[str, list[int]]
    hashes: dict[str, list[str]]
    commits: dict[str, list[str]]
    warnings: list[str] = field(default_factory=list)


def _market_results(
    seeds: Sequence[SeedData], label: str, settings: Settings, *, explore: bool
) -> list[CheckResult]:
    """CONS, MK4, ST1-ST3 and the market means for one config. Uses no maker data."""
    out = [check_cons(seeds, label), check_mk4(seeds, label)]
    incomplete = [s.seed for s in seeds if s.n_steps != settings.steps]
    if incomplete:
        for id_ in ("ST1", "ST2", "ST3"):
            out.append(
                _unevaluable(
                    id_, label, "stationarity", "see thresholds file",
                    f"seeds {incomplete[:5]} did not complete {settings.steps} steps",
                )
            )  # fmt: skip
        return out
    out += [check_st1(seeds, label, settings), check_st2(seeds, label, settings)]
    out.append(check_st3(seeds, label, settings))
    out += report_market_means(seeds, label, settings, trades_target=explore and label == "N")
    return out


def _summaries(
    batches: dict[str, list[SeedData]],
) -> tuple[dict[str, list[int]], dict[str, list[str]], dict[str, list[str]]]:
    seeds = {k: [s.seed for s in v] for k, v in batches.items()}
    hashes = {k: sorted({str(s.meta["config_hash"]) for s in v}) for k, v in batches.items()}
    commits = {k: sorted({str(s.meta["git_commit"]) for s in v}) for k, v in batches.items()}
    return seeds, hashes, commits


def run_gate(
    noise: Sequence[SeedData], maker: Sequence[SeedData], settings: Settings = REAL
) -> Report:
    """Evaluate the whole gate. Raises ``InputError`` on a batch that cannot be evaluated."""
    problems = batch_problems(noise, "N", settings, expect_maker=False, count=True)
    problems += batch_problems(maker, "M", settings, expect_maker=True, count=True)
    if [s.seed for s in noise] != [s.seed for s in maker]:
        problems.append("configs N and M do not have the same seed set")
    runs = [*noise, *maker]
    used = sorted({s.seed for s in runs})
    low, high = settings.gate_block
    test = [x for x in used if seedrange.is_test(x)]
    if test:
        problems.append(f"a test seed is never used: {test[:5]}")
    outside = [x for x in used if not low <= x <= high]
    if outside:
        problems.append(f"the gate uses seeds {low}-{high} only; found {outside[:5]}")
    problems += commit_problems(str(s.meta["git_commit"]) for s in runs)
    if problems:
        raise InputError("; ".join(problems))
    results = []
    per_config = {"N": _market_results(noise, "N", settings, explore=False)}
    per_config["M"] = _market_results(maker, "M", settings, explore=False)
    # Order: integrity first, then stationarity, then the maker, then reported numbers.
    for id_ in ("CONS", "MK4", "ST1", "ST2", "ST3"):
        for label in ("N", "M"):
            results += [r for r in per_config[label] if r.id == id_]
    if all(s.n_steps == settings.steps for s in maker):
        results += [
            check_act(maker, settings),
            check_mk1(maker, settings),
            check_mk1b(maker, settings),
            check_mk2(maker, settings),
            check_mk3(maker, settings),
        ]
        results += report_maker(maker, settings)
    else:
        for id_ in ("ACT", "MK1b", "MK2", "MK3"):
            results.append(
                _unevaluable(id_, "M", "maker check", "see thresholds file", "incomplete run")
            )
    for label in ("N", "M"):
        results += [r for r in per_config[label] if r.id in ("REP", "TRD")]
    seeds, hashes, commits = _summaries({"N": list(noise), "M": list(maker)})
    return Report("gate", results, gate_passed(results), seeds, hashes, commits)


def run_explore(
    noise: Sequence[SeedData], maker: Sequence[SeedData] | None, settings: Settings = REAL
) -> Report:
    """Stationarity-only report. Calls market-level functions only; no maker numbers."""
    batches = {"N": list(noise)}
    if maker is not None:
        batches["M"] = list(maker)
    for label, batch in batches.items():
        _check_explore_seeds(s.seed for s in batch)
        if len(batch) < 2:
            raise InputError(f"explore needs at least 2 seeds; config {label} has {len(batch)}")
    warnings: list[str] = []
    results: list[CheckResult] = []
    for label, batch in batches.items():
        warnings += batch_problems(batch, label, settings, expect_maker=label == "M", count=False)
        results += _market_results(batch, label, settings, explore=True)
    seeds, hashes, commits = _summaries(batches)
    return Report("explore", results, None, seeds, hashes, commits, warnings)


# --------------------------------------------------------------------------------------
# Rendering
# --------------------------------------------------------------------------------------


def _fmt(value: float | None) -> str:
    return "-" if value is None else f"{value:.6g}"


def _ci(result: CheckResult) -> str:
    if result.low is None or result.high is None:
        return "-"
    return f"[{_fmt(result.low)}, {_fmt(result.high)}]"


def _verdict(result: CheckResult) -> str:
    if result.passed is None:
        return "info"
    word = "PASS" if result.passed else "FAIL"
    return word if result.in_gate or result.id != "MK1" else f"{word} (not gated)"


def _rows(report: Report) -> list[list[str]]:
    rows = []
    for r in report.results:
        statistic = r.statistic + (f" [{r.note}]" if r.note else "")
        rows.append(
            [r.id, r.config or "-", statistic, _fmt(r.estimate), _ci(r), r.threshold, _verdict(r)]
        )
    return rows


_COLUMNS = ["check", "cfg", "statistic", "estimate", "95% CI", "threshold", "result"]


def _footer(report: Report) -> list[str]:
    lines = []
    for label in report.seeds:
        seeds = report.seeds[label]
        shown = f"{seeds[0]}..{seeds[-1]}" if seeds else "none"
        lines.append(f"config {label}: {len(seeds)} seeds ({shown})")
        lines.append(f"config {label} config_hash: {', '.join(report.hashes[label])}")
        lines.append(f"config {label} git_commit: {', '.join(report.commits[label])}")
    return lines


def render_text(report: Report) -> str:
    rows = [_COLUMNS, *_rows(report)]
    widths = [max(len(row[i]) for row in rows) for i in range(len(_COLUMNS))]
    lines = ["  ".join(cell.ljust(w) for cell, w in zip(row, widths, strict=True)) for row in rows]
    lines.append("")
    lines += _footer(report)
    lines += [f"WARNING: {w}" for w in report.warnings]
    if report.passed is not None:
        lines.append("")
        lines.append(f"GATE: {'PASS' if report.passed else 'FAIL'}")
    return "\n".join(lines) + "\n"


def render_markdown(report: Report) -> str:
    title = "Phase 2 sanity gate" if report.mode == "gate" else "Phase 2 stationarity exploration"
    lines = [f"# {title}", ""]
    lines.append("| " + " | ".join(_COLUMNS) + " |")
    lines.append("|" + "---|" * len(_COLUMNS))
    for row in _rows(report):
        lines.append("| " + " | ".join(cell.replace("|", "\\|") for cell in row) + " |")
    lines.append("")
    lines += [f"- {line}" for line in _footer(report)]
    lines += [f"- WARNING: {w}" for w in report.warnings]
    if report.passed is not None:
        lines += ["", f"**Gate: {'PASS' if report.passed else 'FAIL'}**"]
    return "\n".join(lines) + "\n"


# --------------------------------------------------------------------------------------
# Command line
# --------------------------------------------------------------------------------------


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="phase2_sanity", description=__doc__.split("\n")[0])
    sub = parser.add_subparsers(dest="command", required=True)
    gate = sub.add_parser("gate", help="evaluate the full Phase 2 gate")
    gate.add_argument("--noise", required=True, help="batch directory of config N")
    gate.add_argument("--maker", required=True, help="batch directory of config M")
    gate.add_argument("--report", help="also write the result as Markdown to this path")
    explore = sub.add_parser("explore", help="stationarity only; seeds 1-999")
    explore.add_argument("--noise", required=True, help="batch directory of config N")
    explore.add_argument("--maker", help="batch directory of config M (market-level checks only)")
    return parser


def main(argv: Sequence[str] | None = None, *, settings: Settings = REAL) -> int:
    """CLI entry. Exit 0: gate passes (or explore ran); 1: gate fails; 2: input error.

    ``settings`` is overridden only by the unit tests; the command line uses ``REAL``.
    """
    args = _parser().parse_args(argv)
    try:
        if args.command == "gate":
            report = run_gate(load_batch(args.noise), load_batch(args.maker), settings)
        else:
            noise = load_batch(args.noise, explore=True)
            maker = load_batch(args.maker, explore=True) if args.maker else None
            report = run_explore(noise, maker, settings)
    except InputError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    sys.stdout.write(render_text(report))
    if args.command == "gate":
        if args.report:
            Path(args.report).write_text(render_markdown(report), encoding="utf-8", newline="\n")
        return 0 if report.passed else 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
