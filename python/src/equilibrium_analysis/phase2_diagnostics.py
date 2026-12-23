"""Phase 2 exit diagnostics D0-D7 (a diagnostic, not a gate).

The expectations are fixed in ``.10x/decisions.md``, entry "2026-11-24 - Orchestrator: Phase 2
exit diagnostics, expectations stated before computing". This module only computes them.

Notation: t is the step, q_t the maker's inventory, V_t the fundamental, ref_t the reference
price, and dx_t = x_t - x_{t-1}. V_0 = ref_0 = ``config.market.opening_price_ticks`` from
``run_meta.json``.

Which price ``pnl_mid`` marks to: the reference price. ``deliverSnapshot`` in
``core/src/engine.cpp`` takes ``book.referencePrice()`` (line 352), computes
``pnl_mid = cash + inventory * reference`` (line 363) and writes the same value to the
snapshot's ``reference_price`` (line 375), which the runner writes as the ``reference_price``
column of ``market.csv`` (``apps/runner/output.cpp:137``). So ``ref`` below is that column, not
``mid``. ``pnl_fund`` marks to ``fundamental`` (engine.cpp:364), the ``fundamental`` column.

A seed with zero variance in either series of a correlation has no defined correlation; it is
excluded from that statistic and the count is printed. No value is filled in.
"""

from __future__ import annotations

import argparse
import math
import sys
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from equilibrium_analysis.metrics import bootstrap_mean_ci
from equilibrium_analysis.phase2_sanity import (
    BOOTSTRAP_LEVEL,
    BOOTSTRAP_RESAMPLES,
    BOOTSTRAP_SEED,
    InputError,
    SeedData,
    load_batch,
)

D1_TOLERANCE = 1e-6

AS_EXPECTED = "as expected"
NOT_AS_EXPECTED = "NOT as expected"
REPORT_ONLY = "report only"

CORR_IDS = ("D0", "D4", "D6", "D7")


@dataclass(frozen=True)
class Row:
    id: str
    statistic: str
    estimate: float | None
    low: float | None
    high: float | None
    expectation: str
    result: str
    excluded: int = 0
    note: str = ""


# --------------------------------------------------------------------------------------
# Per-seed quantities
# --------------------------------------------------------------------------------------


def _check_agent(seed: SeedData, agent: int) -> None:
    if not 0 <= agent < seed.n_accounts:
        raise InputError(f"seed {seed.seed}: agent {agent} is not an account")


def opening_price(seed: SeedData) -> float:
    try:
        return float(seed.meta["config"]["market"]["opening_price_ticks"])
    except (KeyError, TypeError, ValueError):
        raise InputError(f"seed {seed.seed}: no config.market.opening_price_ticks") from None


def _corr(x: np.ndarray, y: np.ndarray) -> float:
    if x.size < 2 or np.std(x) == 0.0 or np.std(y) == 0.0:
        return float("nan")
    return float(np.corrcoef(x, y)[0, 1])


def per_seed_corr(seeds: Sequence[SeedData], agent: int, which: str) -> np.ndarray:
    """Per-seed Pearson correlation for D0, D4, D6 or D7; NaN where undefined.

    Arrays are 0-based (index i is step i+1), dx[i] = x[i+1] - x[i] is the change into step i+2.

    * D0: corr(q_{t-1}, dref_t), t = 2..T.
    * D4: corr(dq_t, dV_t), t = 2..T.
    * D6: corr(q_{t-2}, dref_t), t = 3..T.
    * D7: corr(dq_{t-1}, dref_t), t = 3..T.
    """
    out = np.empty(len(seeds))
    for i, seed in enumerate(seeds):
        _check_agent(seed, agent)
        q = seed.inventory[:, agent].astype(float)
        dq = np.diff(q)
        dref = np.diff(seed.market["reference_price"])
        dv = np.diff(seed.market["fundamental"])
        if which == "D0":
            out[i] = _corr(q[:-1], dref)
        elif which == "D4":
            out[i] = _corr(dq, dv)
        elif which == "D6":
            out[i] = _corr(q[:-2], dref[1:])
        elif which == "D7":
            out[i] = _corr(dq[:-1], dref[1:])
        else:
            raise ValueError(which)
    return out


def terminal_terms(
    seeds: Sequence[SeedData], agent: int
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Per seed: q_T (V_T - V_0), -q_T (ref_T - ref_0), and pnl_fund_T - pnl_mid_T."""
    d2, d3, gap = [], [], []
    for seed in seeds:
        _check_agent(seed, agent)
        q_t = float(seed.inventory[-1, agent])
        v_t = float(seed.market["fundamental"][-1])
        ref_t = float(seed.market["reference_price"][-1])
        open_ = opening_price(seed)
        d2.append(q_t * (v_t - open_))
        d3.append(-q_t * (ref_t - open_))
        gap.append(float(seed.pnl_fund[-1, agent] - seed.pnl_mid[-1, agent]))
    return np.array(d2), np.array(d3), np.array(gap)


def d1_identity(seeds: Sequence[SeedData], agent: int) -> tuple[list[int], float]:
    """D1: seeds failing |pnl_fund_T - pnl_mid_T - q_T (V_T - ref_T)| <= 1e-6 max(1, |pnl_fund_T|).

    Returns (failing seed ids, worst relative error = residual / max(1, |pnl_fund_T|)).
    """
    failing: list[int] = []
    worst = 0.0
    for seed in seeds:
        _check_agent(seed, agent)
        q_t = float(seed.inventory[-1, agent])
        v_t = float(seed.market["fundamental"][-1])
        ref_t = float(seed.market["reference_price"][-1])
        pnl_fund = float(seed.pnl_fund[-1, agent])
        residual = abs(pnl_fund - float(seed.pnl_mid[-1, agent]) - q_t * (v_t - ref_t))
        # a NaN would compare False against the tolerance and pass
        relative = residual / max(1.0, abs(pnl_fund)) if math.isfinite(residual) else math.inf
        worst = max(worst, relative)
        if relative > D1_TOLERANCE:
            failing.append(seed.seed)
    return failing, worst


# --------------------------------------------------------------------------------------
# Rows
# --------------------------------------------------------------------------------------


def _mean_row(
    id_: str,
    statistic: str,
    values: np.ndarray,
    expectation: str,
    judge,
    n_resamples: int,
    note: str = "",
) -> Row:
    """Bootstrap the mean of the finite ``values``; ``judge(interval)`` gives pass/fail."""
    finite = values[np.isfinite(values)]
    excluded = int(values.size - finite.size)
    if finite.size < 2:
        verdict = REPORT_ONLY if judge is None else NOT_AS_EXPECTED
        why = f"fewer than 2 seeds with a defined value ({excluded} excluded)"
        return Row(id_, statistic, None, None, None, expectation, verdict, excluded, why)
    interval = bootstrap_mean_ci(
        finite, seed=BOOTSTRAP_SEED, n_resamples=n_resamples, level=BOOTSTRAP_LEVEL
    )
    if judge is None:
        verdict = REPORT_ONLY
    else:
        verdict = AS_EXPECTED if judge(interval) else NOT_AS_EXPECTED
    return Row(
        id_, statistic, interval.estimate, interval.low, interval.high, expectation, verdict,
        excluded, note,
    )  # fmt: skip


def run(
    seeds: Sequence[SeedData], agent: int = 1, *, n_resamples: int = BOOTSTRAP_RESAMPLES
) -> list[Row]:
    """Compute D0-D7 in order."""
    rows: list[Row] = []

    def covers_zero(iv) -> bool:
        return bool(iv.low <= 0.0 <= iv.high)

    corr = {k: per_seed_corr(seeds, agent, k) for k in CORR_IDS}
    rows.append(
        _mean_row(
            "D0", "mean corr(q_{t-1}, dref_t)", corr["D0"], "baseline (reported)", None, n_resamples
        )
    )

    failing, worst = d1_identity(seeds, agent)
    n = len(seeds)
    rows.append(
        Row(
            "D1",
            "seeds passing |pnl_fund - pnl_mid - q_T (V_T - ref_T)| <= 1e-6 max(1, |pnl_fund|)",
            float(n - len(failing)),
            None,
            None,
            f"all {n} seeds pass",
            AS_EXPECTED if not failing else NOT_AS_EXPECTED,
            0,
            f"{len(failing)} seeds fail (first {failing[:5]}); worst relative error {worst:.3g}",
        )
    )

    d2, d3, gap = terminal_terms(seeds, agent)
    rows.append(
        _mean_row("D2", "mean q_T (V_T - V_0)", d2, "95% CI covers 0", covers_zero, n_resamples)
    )
    gap_mean = float(np.mean(gap))
    rows.append(
        _mean_row(
            "D3",
            "mean -q_T (ref_T - ref_0)",
            d3,
            "positive, close to mean pnl_fund - pnl_mid",
            lambda iv: iv.estimate > 0.0,
            n_resamples,
            f"mean pnl_fund_T - pnl_mid_T = {gap_mean:.6g}",
        )
    )
    rows.append(
        _mean_row(
            "D4",
            "mean corr(dq_t, dV_t), t = 2..T",
            corr["D4"],
            "95% CI covers 0",
            covers_zero,
            n_resamples,
        )  # fmt: skip
    )
    pnl_fund_final = np.array([float(s.pnl_fund[-1, agent]) for s in seeds])
    rows.append(
        _mean_row("D5", "mean pnl_fund_T", pnl_fund_final, "report only", None, n_resamples)
    )
    rows.append(
        _mean_row(
            "D6",
            "mean corr(q_{t-2}, dref_t)",
            corr["D6"],
            "95% CI covers 0",
            covers_zero,
            n_resamples,
        )  # fmt: skip
    )
    rows.append(
        _mean_row(
            "D7",
            "mean corr(dq_{t-1}, dref_t)",
            corr["D7"],
            "95% CI above 0",
            lambda iv: iv.low > 0.0,
            n_resamples,
        )
    )
    return rows


# --------------------------------------------------------------------------------------
# Rendering
# --------------------------------------------------------------------------------------

_COLUMNS = ["id", "statistic", "estimate", "95% CI", "expectation", "result"]


def _fmt(value: float | None) -> str:
    return "-" if value is None else f"{value:.6g}"


def _table(rows: Sequence[Row]) -> list[list[str]]:
    out = []
    for r in rows:
        ci = "-" if r.low is None or r.high is None else f"[{_fmt(r.low)}, {_fmt(r.high)}]"
        extras = []
        if r.excluded:
            extras.append(f"{r.excluded} seed(s) excluded: undefined")
        if r.note:
            extras.append(r.note)
        statistic = r.statistic + (f" [{'; '.join(extras)}]" if extras else "")
        out.append([r.id, statistic, _fmt(r.estimate), ci, r.expectation, r.result])
    return out


def render_text(rows: Sequence[Row]) -> str:
    table = [_COLUMNS, *_table(rows)]
    widths = [max(len(line[i]) for line in table) for i in range(len(_COLUMNS))]
    lines = ["  ".join(c.ljust(w) for c, w in zip(line, widths, strict=True)) for line in table]
    return "\n".join(lines) + "\n"


def render_markdown(rows: Sequence[Row], n_seeds: int, agent: int) -> str:
    lines = [
        "# Phase 2 exit diagnostics",
        "",
        f"{n_seeds} seeds, agent {agent}. Diagnostic only, not a gate.",
        "",
        "| " + " | ".join(_COLUMNS) + " |",
        "|" + "---|" * len(_COLUMNS),
    ]
    for line in _table(rows):
        lines.append("| " + " | ".join(c.replace("|", "\\|") for c in line) + " |")
    return "\n".join(lines) + "\n"


# --------------------------------------------------------------------------------------
# Command line
# --------------------------------------------------------------------------------------


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="phase2_diagnostics", description=(__doc__ or "").split("\n")[0]
    )
    parser.add_argument("--maker", required=True, help="batch directory of config M")
    parser.add_argument("--report", help="also write the table as Markdown to this path")
    parser.add_argument("--agent", type=int, default=1, help="maker account id (default 1)")
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    """Exit 0 after printing the table (whatever the results); 2 on malformed input."""
    args = _parser().parse_args(argv)
    try:
        seeds = load_batch(args.maker)
        rows = run(seeds, args.agent)
    except InputError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    sys.stdout.write(render_text(rows))
    if args.report:
        Path(args.report).write_text(
            render_markdown(rows, len(seeds), args.agent), encoding="utf-8", newline="\n"
        )
    return 0


if __name__ == "__main__":
    sys.exit(main())
