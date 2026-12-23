"""Phase 3 exploration diagnostics D1 and D3, from runner output.

The pre-registration is the last entry of ``.10x/decisions.md`` ("diagnostics D1, D3 and step-3
grid written before either runs"); this module only computes what it says.

* D1: over steps 1,001-10,000 of each config-F batch, the end-of-step snapshots with a missing
  bid or ask side ("one-sided"; both missing counts as one-sided and as both sides emptied),
  split by regime; the share of one-sided steps in which an informed seat was the incoming
  agent of a BUY (missing ask) or SELL (missing bid) that step ("informed-take share"; with
  both sides missing, a buy or a sell by an informed seat counts); and the run lengths of
  consecutive one-sided steps (within a seed, in the window).
* D3: per seed, Y = sum of the informed seats' inventory at the final step and
  X = V_T - V_0; OLS of Y on X over seeds; the implied 95th percentile of required aggregate
  |inventory|, ``|slope| * 1.96 * sd(X)`` (sample sd) at 10,000 steps and times sqrt(5) at
  50,000.

Guard (mirrors the explore mode of ``phase3_sanity``): this module reads no maker inventory,
cash, PnL or fill count, and uses no function that does. It reads ``agents.csv`` only for the
informed seats' rows and ``trades.csv`` only for rows whose incoming agent is an informed seat;
every other row is skipped before any of its fields is parsed. A test enforces it.

DX-1, DX-2, DX-3 (pre-registered in the last entry of ``.10x/decisions.md``, "Phase 3 exit
review"; report-only, no gate role) are the subcommands ``dx1``, ``dx2`` and ``dx3``:

* DX-1 (P-on batch, seeds 50,100-50,299): per seed, whether the informed seat's |inventory|
  reached ``inventory_cap`` in steps 1,001-10,000, its cap share in windows A and B, and ANCHOR
  d = ln(mean |ref - V| in B / the same in A); mean d with the Phase 3 percentile bootstrap for
  never-capped and capped seeds separately; mean |ref - V| at the cap against off it.
* DX-2 (config-F exploration batch): D1 plus, for each one-sided step, the class of the incoming
  agent of the last trade that took the emptied side (a missing ask: the last BUY; a missing
  bid: the last SELL; both missing: the last trade of either side).
* DX-3 (config-F batch, seeds 50,100-50,299): per seed mean |ref - V| over steps 1,001-10,000
  by regime, then the mean over seeds with the same bootstrap.

DX-1 and DX-3 read ``market.csv`` (reference price, fundamental, regime) and, for DX-1, the
informed seat's inventory rows of ``agents.csv`` only. DX-2 reads the step, aggressor and
incoming agent of ``trades.csv`` only. None reads a maker field.

``Settings`` is overridden only by the unit tests; the command line uses ``REAL``.
"""

from __future__ import annotations

import argparse
import csv
import math
import sys
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np

from equilibrium_analysis import phase2_long_horizon as lh
from equilibrium_analysis import phase2_sanity as ps
from equilibrium_analysis import phase3_sanity as p3
from equilibrium_analysis.phase2_sanity import InputError

REAL = p3.REAL
Scan = p3.Scan

TAKE_SHARE_EXPECTED = 0.70  # D1 expectation: informed-take share >= this
STOP_SHARE = 0.50  # stop rule: a batch counts when its pooled informed-take share is below this
R2_EXPECTED = 0.5  # D3 expectation
Z95 = 1.96
SCALE_50K = math.sqrt(5.0)  # 50,000 / 10,000 steps, sqrt scaling
REGIMES = ("quiet", "stressed")
DX1_NEVER_UPPER = 0.15  # DX-1 expectation: never-capped CI upper end <= this
DX1_ESCALATE = 0.4  # DX-1: never-capped mean d >= this is escalated to the advisor
NOISE_AGENT = 0
ATTR_CLASSES = ("noise", "institutional", "informed", "none", "other")


# --------------------------------------------------------------------------------------
# Results
# --------------------------------------------------------------------------------------


@dataclass(frozen=True)
class RegimeStats:
    steps: int
    one_sided: int
    takes: int

    @property
    def rate(self) -> float:
        return self.one_sided / self.steps if self.steps else math.nan

    @property
    def take_share(self) -> float:
        return self.takes / self.one_sided if self.one_sided else math.nan


@dataclass(frozen=True)
class D1Result:
    regimes: dict[str, RegimeStats]
    both_missing: int
    runs: list[int]

    @property
    def steps(self) -> int:
        return sum(r.steps for r in self.regimes.values())

    @property
    def one_sided(self) -> int:
        return sum(r.one_sided for r in self.regimes.values())

    @property
    def takes(self) -> int:
        return sum(r.takes for r in self.regimes.values())

    @property
    def take_share(self) -> float:
        return self.takes / self.one_sided if self.one_sided else math.nan

    @property
    def run_mean(self) -> float:
        return float(np.mean(self.runs)) if self.runs else math.nan

    @property
    def run_median(self) -> float:
        return float(np.median(self.runs)) if self.runs else math.nan

    @property
    def run_p90(self) -> float:
        # numpy's default (linear interpolation between order statistics)
        return float(np.percentile(self.runs, 90)) if self.runs else math.nan

    @property
    def run_max(self) -> float:
        return float(max(self.runs)) if self.runs else math.nan


@dataclass(frozen=True)
class D3Result:
    n: int
    slope: float
    intercept: float
    r2: float
    q95_10k: float
    q95_50k: float


@dataclass(frozen=True)
class SeedCap:
    """DX-1, one seed."""

    seed: int
    capped: bool
    cap_share_a: float
    cap_share_b: float
    err_a: float  # mean |ref - V|, window A
    err_b: float  # mean |ref - V|, window B


@dataclass(frozen=True)
class GroupCI:
    """Mean of a per-seed statistic over n seeds with its percentile-bootstrap interval."""

    n: int
    estimate: float
    low: float
    high: float


@dataclass(frozen=True)
class Dx1Result:
    seeds: list[SeedCap]
    never: GroupCI  # ANCHOR d, never-capped seeds
    capped: GroupCI  # ANCHOR d, capped seeds
    at_cap_steps: int
    at_cap_sum: float
    off_cap_steps: int
    off_cap_sum: float

    @property
    def mean_err_at_cap(self) -> float:
        return self.at_cap_sum / self.at_cap_steps if self.at_cap_steps else math.nan

    @property
    def mean_err_off_cap(self) -> float:
        return self.off_cap_sum / self.off_cap_steps if self.off_cap_steps else math.nan

    @property
    def never_upper_ok(self) -> bool | None:
        """Never-capped CI upper end <= 0.15; None with no never-capped seed."""
        return bool(self.never.high <= DX1_NEVER_UPPER) if self.never.n else None

    @property
    def escalate(self) -> bool:
        return dx1_escalate(self.never.estimate)


@dataclass(frozen=True)
class Dx2Result:
    label: str
    d1: D1Result
    attribution: dict[str, dict[str, int]]  # regime -> class -> one-sided steps

    @property
    def pooled(self) -> dict[str, int]:
        return {c: sum(self.attribution[r][c] for r in REGIMES) for c in ATTR_CLASSES}


@dataclass(frozen=True)
class Dx3Result:
    quiet: GroupCI
    stressed: GroupCI
    all: GroupCI


@dataclass(frozen=True)
class BatchResult:
    label: str
    d1: D1Result
    d3: D3Result


# --------------------------------------------------------------------------------------
# Loading: only what the two diagnostics need
# --------------------------------------------------------------------------------------


def _open_rows(path: Path, header: list[str]):
    try:
        handle = path.open(newline="", encoding="utf-8")
    except OSError as exc:
        raise InputError(f"cannot read {path}: {exc}") from None
    with handle:
        reader = csv.reader(handle)
        first = next(reader, None)
        legacy = header is ps.MARKET_HEADER and first == ps.MARKET_HEADER_LEGACY
        if first != header and not legacy:
            raise InputError(f"{path}: header is {first}, expected {header}")
        for i, row in enumerate(reader):
            if legacy and len(row) == len(header) - 1:
                row = [*row, ""]
            if len(row) != len(header):
                raise InputError(
                    f"{path} line {i + 2}: expected {len(header)} fields, got {len(row)}"
                )
            yield row


def _int(text: str, path: Path, what: str) -> int:
    try:
        return int(text)
    except ValueError:
        raise InputError(f"{path}: bad {what} {text!r}") from None


@dataclass
class _Market:
    fundamental_last: float
    regime_stressed: np.ndarray  # bool, one per step
    bid_missing: np.ndarray
    ask_missing: np.ndarray


def _load_market(path: Path, steps: int) -> _Market:
    header = ps.MARKET_HEADER
    i_step, i_v, i_reg = header.index("step"), header.index("fundamental"), header.index("regime")
    i_bid, i_ask = header.index("best_bid"), header.index("best_ask")
    stressed, bid_m, ask_m = [], [], []
    last = math.nan
    n = 0
    for row in _open_rows(path, header):
        n += 1
        if _int(row[i_step], path, "step") != n:
            raise InputError(f"{path}: steps are not 1..N contiguous (line {n + 1})")
        if row[i_reg] not in REGIMES:
            raise InputError(f"{path}: unknown regime {row[i_reg]!r}")
        stressed.append(row[i_reg] == "stressed")
        bid_m.append(row[i_bid] == "")
        ask_m.append(row[i_ask] == "")
        try:
            last = float(row[i_v])
        except ValueError:
            raise InputError(f"{path}: bad fundamental {row[i_v]!r}") from None
        if not math.isfinite(last):
            raise InputError(f"{path} line {n + 1}: fundamental {row[i_v]!r} is not finite")
    if n != steps:
        raise InputError(f"{path}: {n} steps, expected {steps}")
    return _Market(
        last,
        np.array(stressed, dtype=bool),
        np.array(bid_m, dtype=bool),
        np.array(ask_m, dtype=bool),
    )


def _load_final_inventory(path: Path, steps: int, informed_ids: set[int]) -> int:
    """Sum of the informed seats' inventory at the final step. Other rows are skipped on the
    agent column alone."""
    header = ps.AGENTS_HEADER
    i_step, i_agent, i_inv = header.index("step"), header.index("agent"), header.index("inventory")
    wanted = {str(a) for a in informed_ids}
    total, found = 0, set()
    for row in _open_rows(path, header):
        if row[i_agent] not in wanted:
            continue
        if _int(row[i_step], path, "step") != steps:
            continue
        if row[i_agent] in found:
            raise InputError(f"{path}: two final-step rows for informed account {row[i_agent]}")
        found.add(row[i_agent])
        total += _int(row[i_inv], path, "inventory")
    if found != wanted:
        raise InputError(
            f"{path}: no final-step row for informed accounts {sorted(wanted - found)}"
        )
    return total


def _load_informed_trades(
    path: Path, steps: int, informed_ids: set[int]
) -> tuple[np.ndarray, np.ndarray]:
    """Boolean per step: an informed seat was the incoming agent of a buy / of a sell."""
    header = p3.TRADES_HEADER
    i_step, i_aggr, i_inc = (header.index(c) for c in ("step", "aggressor", "incoming_agent"))
    wanted = {str(a) for a in informed_ids}
    buy = np.zeros(steps, dtype=bool)
    sell = np.zeros(steps, dtype=bool)
    for row in _open_rows(path, header):
        if row[i_inc] not in wanted:
            continue
        step = _int(row[i_step], path, "step")
        if not 1 <= step <= steps:
            raise InputError(f"{path}: trade at step {step} outside 1..{steps}")
        if row[i_aggr] == "buy":
            buy[step - 1] = True
        elif row[i_aggr] == "sell":
            sell[step - 1] = True
        else:
            raise InputError(f"{path}: unknown aggressor {row[i_aggr]!r}")
    return buy, sell


def _informed_ids(meta: dict[str, Any]) -> set[int]:
    return {s.agent for s in p3.seats_of(meta) if s.type == p3.INFORMED_TYPE}


def _opening(meta: dict[str, Any]) -> float:
    try:
        value = float(meta["config"]["market"]["opening_price_ticks"])
    except (KeyError, TypeError, ValueError):
        raise InputError("run_meta.json has no config.market.opening_price_ticks") from None
    if not math.isfinite(value):
        raise InputError(f"config.market.opening_price_ticks {value} is not finite")
    return value


def scan_batch(path: str | Path) -> Scan:
    """(seed, directory, run_meta) for every seed directory; tables unread."""
    return lh._scan(path)


# --------------------------------------------------------------------------------------
# Computation
# --------------------------------------------------------------------------------------


def _runs(flags: np.ndarray) -> list[int]:
    """Lengths of the maximal runs of True."""
    out, length = [], 0
    for f in flags:
        if f:
            length += 1
        elif length:
            out.append(length)
            length = 0
    if length:
        out.append(length)
    return out


def ols(x: np.ndarray, y: np.ndarray) -> tuple[float, float, float]:
    """(slope, intercept, R^2) of the least-squares line of y on x; R^2 is nan if y is constant."""
    if len(x) < 2:
        raise InputError("D3 needs at least 2 seeds")
    dx = x - x.mean()
    sxx = float(dx @ dx)
    if sxx == 0.0:
        raise InputError("D3: V_T - V_0 is the same in every seed; the regression is undefined")
    dy = y - y.mean()
    sxy = float(dx @ dy)
    syy = float(dy @ dy)
    slope = sxy / sxx
    intercept = float(y.mean()) - slope * float(x.mean())
    r2 = sxy * sxy / (sxx * syy) if syy > 0.0 else math.nan
    return slope, intercept, r2


def d3_from(x: Sequence[float], y: Sequence[float]) -> D3Result:
    xs, ys = np.asarray(x, dtype=float), np.asarray(y, dtype=float)
    slope, intercept, r2 = ols(xs, ys)
    q10 = abs(slope) * Z95 * float(np.std(xs, ddof=1))
    return D3Result(len(xs), slope, intercept, r2, q10, q10 * SCALE_50K)


def analyze_batch(label: str, scan: Scan, settings: p3.Settings = REAL) -> BatchResult:
    lo, hi = settings.window_full
    steps = settings.steps
    if not 1 <= lo <= hi <= steps:
        raise InputError(f"window {lo}-{hi} is not inside 1..{steps}")
    window = slice(lo - 1, hi)
    counts = {r: [0, 0, 0] for r in REGIMES}  # steps, one-sided, takes
    both = 0
    runs: list[int] = []
    xs: list[float] = []
    ys: list[float] = []
    for _, directory, meta in scan:
        ids = _informed_ids(meta)
        market = _load_market(directory / "market.csv", steps)
        buy, sell = _load_informed_trades(directory / "trades.csv", steps, ids)
        ask_m, bid_m = market.ask_missing[window], market.bid_missing[window]
        one_sided = ask_m | bid_m
        take = one_sided & ((ask_m & buy[window]) | (bid_m & sell[window]))
        stressed = market.regime_stressed[window]
        for name, mask in (("quiet", ~stressed), ("stressed", stressed)):
            counts[name][0] += int(mask.sum())
            counts[name][1] += int((one_sided & mask).sum())
            counts[name][2] += int((take & mask).sum())
        both += int((ask_m & bid_m).sum())
        runs += _runs(one_sided)
        ys.append(float(_load_final_inventory(directory / "agents.csv", steps, ids)))
        xs.append(market.fundamental_last - _opening(meta))
    d1 = D1Result({r: RegimeStats(*counts[r]) for r in REGIMES}, both, runs)
    return BatchResult(label, d1, d3_from(xs, ys))


def d1_expectations(d1: D1Result) -> tuple[bool, bool]:
    """(take share >= 0.70, stressed one-sided rate > quiet one-sided rate)."""
    share_ok = d1.take_share >= TAKE_SHARE_EXPECTED
    quiet, stressed = d1.regimes["quiet"].rate, d1.regimes["stressed"].rate
    return bool(share_ok), bool(stressed > quiet)


def stop_rule(shares: Sequence[float]) -> tuple[int, bool]:
    """(batches with a pooled take share < 0.50, whether the stop rule fires).

    Fires when that count is more than half of the batches (exactly half does not fire). A batch
    with no one-sided step has no share and is not counted."""
    count = sum(1 for s in shares if s < STOP_SHARE)
    return count, 2 * count > len(shares)


# --------------------------------------------------------------------------------------
# DX-1, DX-2, DX-3
# --------------------------------------------------------------------------------------


def _load_ref_error(path: Path, steps: int) -> tuple[np.ndarray, np.ndarray]:
    """(|reference price - fundamental| per step, stressed flag per step) from market.csv."""
    header = ps.MARKET_HEADER
    i_step, i_v, i_reg = header.index("step"), header.index("fundamental"), header.index("regime")
    i_ref = header.index("reference_price")
    err: list[float] = []
    stressed: list[bool] = []
    for n, row in enumerate(_open_rows(path, header), start=1):
        if _int(row[i_step], path, "step") != n:
            raise InputError(f"{path}: steps are not 1..N contiguous (line {n + 1})")
        if row[i_reg] not in REGIMES:
            raise InputError(f"{path}: unknown regime {row[i_reg]!r}")
        try:
            err.append(abs(float(row[i_ref]) - float(row[i_v])))
        except ValueError:
            raise InputError(f"{path} line {n + 1}: bad reference price or fundamental") from None
        if not math.isfinite(err[-1]):
            raise InputError(f"{path} line {n + 1}: reference price or fundamental is not finite")
        stressed.append(row[i_reg] == "stressed")
    if len(err) != steps:
        raise InputError(f"{path}: {len(err)} steps, expected {steps}")
    return np.array(err), np.array(stressed, dtype=bool)


def _load_seat_inventory(path: Path, steps: int, agent: int) -> np.ndarray:
    """One informed seat's inventory at the end of every step; other rows are skipped on the
    agent column alone."""
    header = ps.AGENTS_HEADER
    i_step, i_agent, i_inv = header.index("step"), header.index("agent"), header.index("inventory")
    wanted = str(agent)
    inv = np.zeros(steps, dtype=np.int64)
    seen = np.zeros(steps, dtype=bool)
    for row in _open_rows(path, header):
        if row[i_agent] != wanted:
            continue
        step = _int(row[i_step], path, "step")
        if not 1 <= step <= steps or seen[step - 1]:
            raise InputError(f"{path}: bad or repeated step {step} for account {agent}")
        inv[step - 1] = _int(row[i_inv], path, "inventory")
        seen[step - 1] = True
    if not seen.all():
        raise InputError(f"{path}: account {agent} is missing {int((~seen).sum())} step rows")
    return inv


def _load_last_takers(path: Path, steps: int) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Per step, the incoming agent of the last BUY, the last SELL and the last trade of either
    side (-1: none). Only the step, aggressor and incoming-agent fields are parsed."""
    header = p3.TRADES_HEADER
    i_step, i_aggr, i_inc = (header.index(c) for c in ("step", "aggressor", "incoming_agent"))
    last_buy = np.full(steps, -1, dtype=np.int64)
    last_sell = np.full(steps, -1, dtype=np.int64)
    last_any = np.full(steps, -1, dtype=np.int64)
    for row in _open_rows(path, header):
        step = _int(row[i_step], path, "step")
        if not 1 <= step <= steps:
            raise InputError(f"{path}: trade at step {step} outside 1..{steps}")
        agent = _int(row[i_inc], path, "incoming agent")
        if row[i_aggr] == "buy":
            last_buy[step - 1] = agent
        elif row[i_aggr] == "sell":
            last_sell[step - 1] = agent
        else:
            raise InputError(f"{path}: unknown aggressor {row[i_aggr]!r}")
        last_any[step - 1] = agent
    return last_buy, last_sell, last_any


def _window(bounds: tuple[int, int], steps: int) -> slice:
    lo, hi = bounds
    if not 1 <= lo <= hi <= steps:
        raise InputError(f"window {lo}-{hi} is not inside 1..{steps}")
    return slice(lo - 1, hi)


def _group_ci(values: Sequence[float], settings: p3.Settings) -> GroupCI:
    if not len(values):
        return GroupCI(0, math.nan, math.nan, math.nan)
    interval = p3._boot_mean(np.array(values, dtype=float), settings)
    return GroupCI(len(values), interval.estimate, interval.low, interval.high)


def dx1_escalate(never_capped_mean_d: float) -> bool:
    return bool(never_capped_mean_d >= DX1_ESCALATE)


def _anchor_d(seeds: Sequence[SeedCap]) -> list[float]:
    """d = ln(mean |ref - V| in B / in A) per seed (the ANCHOR definition of phase3_sanity)."""
    if not seeds:
        return []
    d, why = p3._paired_log_ratio([s.err_b for s in seeds], [s.err_a for s in seeds])
    if d is None:
        raise InputError(f"DX-1: {why}")
    return [float(x) for x in d]


def analyze_dx1(scan: Scan, settings: p3.Settings = REAL) -> Dx1Result:
    steps = settings.steps
    full = _window(settings.window_full, steps)
    win_a, win_b = _window(settings.window_a, steps), _window(settings.window_b, steps)
    seeds: list[SeedCap] = []
    n_on, sum_on, n_off, sum_off = 0, 0.0, 0, 0.0
    for seed, directory, meta in scan:
        ids = sorted(_informed_ids(meta))
        if len(ids) != 1:
            raise InputError(f"seed {seed}: DX-1 needs exactly one informed seat, found {len(ids)}")
        seat = next(s for s in p3.seats_of(meta) if s.agent == ids[0])
        try:
            cap = int(seat.cfg["inventory_cap"])
        except (KeyError, TypeError, ValueError):
            raise InputError(f"seed {seed}: informed seat has no inventory_cap") from None
        err, _ = _load_ref_error(directory / "market.csv", steps)
        at_cap = np.abs(_load_seat_inventory(directory / "agents.csv", steps, ids[0])) >= cap
        seeds.append(
            SeedCap(
                seed,
                bool(at_cap[full].any()),
                float(at_cap[win_a].mean()),
                float(at_cap[win_b].mean()),
                float(err[win_a].mean()),
                float(err[win_b].mean()),
            )
        )
        on = at_cap[full]
        n_on += int(on.sum())
        sum_on += float(err[full][on].sum())
        n_off += int((~on).sum())
        sum_off += float(err[full][~on].sum())
    never = [s for s in seeds if not s.capped]
    capped = [s for s in seeds if s.capped]
    return Dx1Result(
        seeds,
        _group_ci(_anchor_d(never), settings),
        _group_ci(_anchor_d(capped), settings),
        n_on,
        sum_on,
        n_off,
        sum_off,
    )


def analyze_dx2(label: str, scan: Scan, settings: p3.Settings = REAL) -> Dx2Result:
    """D1 (unchanged) plus the class of the last taker of the emptied side in each one-sided
    step: noise (account 0), institutional seat, informed seat, other (e.g. a maker), none."""
    d1 = analyze_batch(label, scan, settings).d1
    steps = settings.steps
    full = _window(settings.window_full, steps)
    counts = {r: {c: 0 for c in ATTR_CLASSES} for r in REGIMES}
    for _, directory, meta in scan:
        seats = p3.seats_of(meta)
        informed_ids = {s.agent for s in seats if s.type == p3.INFORMED_TYPE}
        inst_ids = {s.agent for s in seats if s.type == p3.INSTITUTIONAL_TYPE}
        market = _load_market(directory / "market.csv", steps)
        last_buy, last_sell, last_any = _load_last_takers(directory / "trades.csv", steps)
        for i in range(full.start, full.stop):
            ask_m, bid_m = bool(market.ask_missing[i]), bool(market.bid_missing[i])
            if not (ask_m or bid_m):
                continue
            if ask_m and bid_m:
                agent = int(last_any[i])
            else:
                agent = int(last_buy[i] if ask_m else last_sell[i])
            if agent < 0:
                cls = "none"
            elif agent == NOISE_AGENT:
                cls = "noise"
            elif agent in inst_ids:
                cls = "institutional"
            elif agent in informed_ids:
                cls = "informed"
            else:
                cls = "other"
            counts["stressed" if market.regime_stressed[i] else "quiet"][cls] += 1
    return Dx2Result(label, d1, counts)


def analyze_dx3(scan: Scan, settings: p3.Settings = REAL) -> Dx3Result:
    steps = settings.steps
    full = _window(settings.window_full, steps)
    values: dict[str, list[float]] = {"quiet": [], "stressed": [], "all": []}
    for _, directory, _ in scan:
        err, stressed = _load_ref_error(directory / "market.csv", steps)
        err, stressed = err[full], stressed[full]
        values["all"].append(float(err.mean()))
        for name, mask in (("quiet", ~stressed), ("stressed", stressed)):
            if mask.any():
                values[name].append(float(err[mask].mean()))
    return Dx3Result(*(_group_ci(values[k], settings) for k in ("quiet", "stressed", "all")))


# --------------------------------------------------------------------------------------
# Input validation
# --------------------------------------------------------------------------------------


def input_problems(label: str, scan: Scan, settings: p3.Settings) -> list[str]:
    """Seeds 401-900, one clean commit and config, config F's seat layout."""
    return [f"batch {label}: {p}" for p in p3.explore_input_problems(scan, settings)]


def gate_block_problems(label: str, scan: Scan, settings: p3.Settings) -> list[str]:
    """DX-1 (label "P-on") and DX-3 (label "F"): exactly the attempt block 50,100-50,299, one
    clean commit and config, and the layout of that config."""
    block = settings.attempt_seeds if settings.attempt_seeds is not None else p3.ATTEMPT_SEEDS
    problems = p3.seed_set_problems(label, [s for s, _, _ in scan], block)
    problems += p3._batch_problems(label, scan, settings, count=len(block))
    seen: set[str] = set()
    for _, _, meta in scan:
        for p in p3.layout_problems(label, meta):
            if p not in seen:
                seen.add(p)
                problems.append(p)
    return problems


# --------------------------------------------------------------------------------------
# Report
# --------------------------------------------------------------------------------------


def _f(value: float, digits: int = 4) -> str:
    return "n/a" if math.isnan(value) else f"{value:.{digits}f}"


def _yn(flag: bool) -> str:
    return "yes" if flag else "NO"


def render_markdown(results: Sequence[BatchResult]) -> str:
    lines = ["# Phase 3 diagnostics D1 and D3", ""]
    lines += [
        "## D1: one-sided end-of-step snapshots, steps 1,001-10,000",
        "",
        "| batch | regime | steps | one-sided steps | one-sided rate | informed-take share |",
        "|---|---|---|---|---|---|",
    ]
    for r in results:
        rows = [(name, r.d1.regimes[name]) for name in REGIMES]
        rows.append(("all", RegimeStats(r.d1.steps, r.d1.one_sided, r.d1.takes)))
        for name, s in rows:
            share = f"{_f(s.take_share)} ({s.takes}/{s.one_sided})"
            lines.append(
                f"| {r.label} | {name} | {s.steps} | {s.one_sided} | {_f(s.rate)} | {share} |"
            )
    lines += [
        "",
        "Run lengths of consecutive one-sided steps (pooled over seeds).",
        "",
        "| batch | runs | mean | median | p90 | max | both-sides-missing steps |",
        "|---|---|---|---|---|---|---|",
    ]
    for r in results:
        d1 = r.d1
        lines.append(
            f"| {r.label} | {len(d1.runs)} | {_f(d1.run_mean, 2)} | {_f(d1.run_median, 1)} | "
            f"{_f(d1.run_p90, 1)} | {_f(d1.run_max, 0)} | {d1.both_missing} |"
        )
    lines += [
        "",
        "## D3: sum of informed inventories at T on V_T - V_0 (OLS over seeds)",
        "",
        "| batch | n seeds | slope | intercept | R^2 | q95 at 10k | q95 at 50k |",
        "|---|---|---|---|---|---|---|",
    ]
    for r in results:
        t = r.d3
        lines.append(
            f"| {r.label} | {t.n} | {_f(t.slope)} | {_f(t.intercept)} | {_f(t.r2)} | "
            f"{_f(t.q95_10k, 1)} | {_f(t.q95_50k, 1)} |"
        )
    lines += [
        "",
        "## Expectations (reported, not gating)",
        "",
        "| batch | take share >= 0.70 | stressed rate > quiet rate | D3 R^2 >= 0.5 |",
        "|---|---|---|---|",
    ]
    for r in results:
        share_ok, rate_ok = d1_expectations(r.d1)
        lines.append(
            f"| {r.label} | {_yn(share_ok)} | {_yn(rate_ok)} | {_yn(r.d3.r2 >= R2_EXPECTED)} |"
        )
    count, fires = stop_rule([r.d1.take_share for r in results])
    verdict = "STOP RULE FIRES" if fires else "STOP RULE DOES NOT FIRE"
    lines += [
        "",
        f"Batches with pooled informed-take share < {STOP_SHARE:.2f}: {count} of "
        f"{len(results)} batches. {verdict}",
        "",
    ]
    return "\n".join(lines)


def _ci_cells(g: GroupCI) -> str:
    return f"{_f(g.estimate)} | [{_f(g.low)}, {_f(g.high)}]"


def render_dx1(r: Dx1Result) -> str:
    lines = ["# DX-1: informed-seat cap and ANCHOR d, P-on batch", ""]
    lines += [
        "Steps 1,001-10,000; window A = 1,001-4,000, window B = 7,001-10,000. A seed is capped "
        "if the informed |inventory| >= inventory_cap at any step 1,001-10,000.",
        "",
        "| group | n seeds | mean cap share A | mean cap share B | mean d | 95% CI |",
        "|---|---|---|---|---|---|",
    ]
    for name, group, g in (
        ("never capped", [s for s in r.seeds if not s.capped], r.never),
        ("capped", [s for s in r.seeds if s.capped], r.capped),
        ("all", r.seeds, None),
    ):
        a = float(np.mean([s.cap_share_a for s in group])) if group else math.nan
        b = float(np.mean([s.cap_share_b for s in group])) if group else math.nan
        tail = _ci_cells(g) if g is not None else "n/a | n/a"
        lines.append(f"| {name} | {len(group)} | {_f(a)} | {_f(b)} | {tail} |")
    lines += [
        "",
        "Mean |ref - V| (ticks) over steps 1,001-10,000 pooled over seeds.",
        "",
        "| informed seat | steps | mean abs(ref - V) |",
        "|---|---|---|",
        f"| at the cap | {r.at_cap_steps} | {_f(r.mean_err_at_cap, 2)} |",
        f"| not at the cap | {r.off_cap_steps} | {_f(r.mean_err_off_cap, 2)} |",
        "",
    ]
    ok = r.never_upper_ok
    ok_text = "n/a (no never-capped seed)" if ok is None else _yn(ok).lower()
    lines += [
        f"Expectation, never-capped CI upper end <= 0.15: {ok_text}",
        f"ESCALATE: {'YES (never-capped mean d >= 0.4)' if r.escalate else 'no'}",
        "",
    ]
    if len(r.seeds) <= 30:
        lines += [
            "| seed | capped | cap share A | cap share B | mean err A | mean err B |",
            "|---|---|---|---|---|---|",
        ]
        for s in r.seeds:
            lines.append(
                f"| {s.seed} | {'yes' if s.capped else 'no'} | {_f(s.cap_share_a)} | "
                f"{_f(s.cap_share_b)} | {_f(s.err_a, 2)} | {_f(s.err_b, 2)} |"
            )
        lines.append("")
    return "\n".join(lines)


def render_dx2(results: Sequence[Dx2Result]) -> str:
    lines = ["# DX-2: one-sided steps and who last took the emptied side", ""]
    lines += [
        "Steps 1,001-10,000. For a missing ask the last BUY of the step, for a missing bid the "
        "last SELL, with both missing the last trade of either side; classified by the incoming "
        "agent: noise (account 0), institutional seat, informed seat, other (a maker), none (no "
        "such trade that step).",
        "",
        "## D1",
        "",
        "| batch | regime | steps | one-sided steps | one-sided rate | informed-take share |",
        "|---|---|---|---|---|---|",
    ]
    for r in results:
        rows = [(name, r.d1.regimes[name]) for name in REGIMES]
        rows.append(("all", RegimeStats(r.d1.steps, r.d1.one_sided, r.d1.takes)))
        for name, s in rows:
            share = f"{_f(s.take_share)} ({s.takes}/{s.one_sided})"
            lines.append(
                f"| {r.label} | {name} | {s.steps} | {s.one_sided} | {_f(s.rate)} | {share} |"
            )
    lines += [
        "",
        "## Last taker of the emptied side, count (share of one-sided steps)",
        "",
        "| batch | regime | one-sided steps | " + " | ".join(ATTR_CLASSES) + " |",
        "|---|---|---|" + "---|" * len(ATTR_CLASSES),
    ]
    for r in results:
        attr_rows = [(name, r.attribution[name]) for name in REGIMES] + [("all", r.pooled)]
        for name, counts in attr_rows:
            total = sum(counts.values())
            cells = " | ".join(
                f"{counts[c]} ({_f(counts[c] / total if total else math.nan)})"
                for c in ATTR_CLASSES
            )
            lines.append(f"| {r.label} | {name} | {total} | {cells} |")
    lines.append("")
    return "\n".join(lines)


def render_dx3(r: Dx3Result) -> str:
    lines = ["# DX-3: mean |ref - V| by regime, config F", ""]
    lines += [
        "Per seed the mean of |reference price - fundamental| (ticks) over the seed's steps "
        "1,001-10,000 in the regime, then the mean over seeds; a seed with no step in a regime "
        "is skipped there (n seeds shows how many were used).",
        "",
        "| regime | n seeds | mean | 95% CI |",
        "|---|---|---|---|",
    ]
    for name, g in (("quiet", r.quiet), ("stressed", r.stressed), ("all", r.all)):
        lines.append(f"| {name} | {g.n} | {_ci_cells(g)} |")
    lines.append("")
    return "\n".join(lines)


# --------------------------------------------------------------------------------------
# Command line
# --------------------------------------------------------------------------------------


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="phase3_diagnostics", description=__doc__.split("\n")[0])
    parser.add_argument(
        "--batch",
        action="append",
        required=True,
        metavar="LABEL=DIR",
        help="one config-F batch directory (repeatable)",
    )
    parser.add_argument("--out", help="also write the result as Markdown to this path")
    return parser


def _dx_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="phase3_diagnostics")
    sub = parser.add_subparsers(dest="command", required=True)
    sp1 = sub.add_parser("dx1", help="DX-1 on the attempt P-on batch")
    sp1.add_argument("--pon", required=True, metavar="DIR")
    sp2 = sub.add_parser("dx2", help="DX-2 on config-F exploration batches")
    sp2.add_argument("--batch", action="append", required=True, metavar="LABEL=DIR")
    sp3 = sub.add_parser("dx3", help="DX-3 on the attempt F batch")
    sp3.add_argument("--f", required=True, metavar="DIR")
    for sp in (sp1, sp2, sp3):
        sp.add_argument("--out", help="also write the result as Markdown to this path")
    return parser


def _split_batches(specs: Sequence[str]) -> list[tuple[str, str]]:
    batches: list[tuple[str, str]] = []
    for spec in specs:
        label, sep, path = spec.partition("=")
        if not sep or not label or not path:
            raise InputError(f"--batch {spec!r} is not LABEL=DIR")
        if any(label == known for known, _ in batches):
            raise InputError(f"duplicate batch label {label!r}")
        batches.append((label, path))
    return batches


def _run_dx(args: argparse.Namespace, settings: p3.Settings) -> str:
    if args.command in ("dx1", "dx3"):
        label, path = ("P-on", args.pon) if args.command == "dx1" else ("F", args.f)
        scan = scan_batch(path)
        problems = gate_block_problems(label, scan, settings)
        if problems:
            raise InputError("; ".join(problems))
        if args.command == "dx1":
            return render_dx1(analyze_dx1(scan, settings))
        return render_dx3(analyze_dx3(scan, settings))
    results = []
    for label, path in _split_batches(args.batch):
        scan = scan_batch(path)
        problems = input_problems(label, scan, settings)
        if problems:
            raise InputError("; ".join(problems))
        results.append(analyze_dx2(label, scan, settings))
    return render_dx2(results)


def main(argv: Sequence[str] | None = None, *, settings: p3.Settings = REAL) -> int:
    """CLI entry. Exit 0 when the diagnostics ran; 2 on an input error. ``dx1``, ``dx2`` and
    ``dx3`` are subcommands; without one, the D1 and D3 diagnostics run as before."""
    argv_list = list(sys.argv[1:] if argv is None else argv)
    if argv_list and argv_list[0] in ("dx1", "dx2", "dx3"):
        dx_args = _dx_parser().parse_args(argv_list)
        try:
            dx_text = _run_dx(dx_args, settings)
        except InputError as exc:
            print(f"error: {exc}", file=sys.stderr)
            return 2
        sys.stdout.write(dx_text)
        if dx_args.out:
            Path(dx_args.out).write_text(dx_text, encoding="utf-8", newline="\n")
        return 0
    args = _parser().parse_args(argv_list)
    try:
        batches = _split_batches(args.batch)
        results = []
        for label, path in batches:
            scan = scan_batch(path)
            problems = input_problems(label, scan, settings)
            if problems:
                raise InputError("; ".join(problems))
            results.append(analyze_batch(label, scan, settings))
    except InputError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    text = render_markdown(results)
    sys.stdout.write(text)
    if args.out:
        Path(args.out).write_text(text, encoding="utf-8", newline="\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
