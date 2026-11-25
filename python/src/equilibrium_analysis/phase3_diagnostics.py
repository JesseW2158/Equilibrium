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
        if first != header:
            raise InputError(f"{path}: header is {first}, expected {header}")
        for i, row in enumerate(reader):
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
        return float(meta["config"]["market"]["opening_price_ticks"])
    except (KeyError, TypeError, ValueError):
        raise InputError("run_meta.json has no config.market.opening_price_ticks") from None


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
# Input validation
# --------------------------------------------------------------------------------------


def input_problems(label: str, scan: Scan, settings: p3.Settings) -> list[str]:
    """Seeds 401-999, one clean commit and config, config F's seat layout."""
    return [f"batch {label}: {p}" for p in p3.explore_input_problems(scan, settings)]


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


def main(argv: Sequence[str] | None = None, *, settings: p3.Settings = REAL) -> int:
    """CLI entry. Exit 0 when the diagnostics ran; 2 on an input error."""
    args = _parser().parse_args(argv)
    try:
        batches: list[tuple[str, str]] = []
        for spec in args.batch:
            label, sep, path = spec.partition("=")
            if not sep or not label or not path:
                raise InputError(f"--batch {spec!r} is not LABEL=DIR")
            if any(label == known for known, _ in batches):
                raise InputError(f"duplicate batch label {label!r}")
            batches.append((label, path))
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
