"""Phase 4c evaluation analysis: checks 1 to 6, the population items, integrity, LOOK and the
rehearsal (ADR-011 s5-s9; the thresholds file ``.10x/sanity/phase-4c-thresholds.md``).

Commands:

* ``attempt``: checks 3 to 6 and the population items from one evaluate run and the deviations
  runs of each population. Integrity, LOOK and the too-good triggers are computed and written
  first (``integrity.json``). If one of them holds the attempt for the advisor and it is not
  void, that is all: no gated number is computed. ``--release``, naming the advisor's decision,
  and ``--held-run``, the output directory of that held run, continue (on a new output directory)
  with everything else (``report.json``, ``report.md``), if the integrity section is the same.
  ``--expect-analysis-commit`` names the commit whose ``python/`` must be running.
  ``--rehearsal`` runs the whole analysis on plumbing runs of the synthetic inputs and writes
  completion, integrity counts and timings only.
* ``learning``: checks 1 and 2 from the learning runs' files (training diagnostics).

Exit codes: 0 every gated item passes and nothing is held for the advisor without a release
(rehearsal: everything completed and clean); 1 otherwise; 2 a refused input; 3 a defect in this
analysis. No difference from the focal baseline is formed here.
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from functools import partial
from pathlib import Path
from typing import Any

import numpy as np

from equilibrium_analysis import phase2_sanity as ps
from equilibrium_analysis import phase3_sanity as p3
from equilibrium_analysis import phase4a_metrics as pm
from equilibrium_analysis import phase4a_roles as pr
from equilibrium_analysis import phase4a_sanity as sn
from equilibrium_analysis import phase4b_gate as gate
from equilibrium_analysis import phase4c_checks as c
from equilibrium_analysis import phase4c_load as ld

# Readings and notes, fixed by the thresholds file and ADR-011 s7
CLAIM_CCE = (
    "an approximate CCE of the 12-strategy game at tolerance delta, conditional on one learning "
    "run; it is not a Nash equilibrium and says nothing about strategies outside the grid"
)
CLAIM_NONE = "no combined equilibrium claim: the items are reported one by one"
CLAIM_VOID = "VOID attempt: an integrity check failed, so no number here is a result"
LOOK_RELEASED = "LOOK flagged, no defect found"
RAW_FORM_NOTE = (
    "for comparison only: the dealers' raw markout is not the V-based adverse component and has "
    "an upward bias against it (4b: 3.48 raw, 1.89 V-based), which would set the benchmark too "
    "high"
)
ATTEMPT_ONLY = ("expect_episodes", "expect_analysis_commit", "release", "held_run")  # no rehearsal
NOT_DISCRIMINATING = "supports, not discriminating: uniform play by any one seat would also pass"
COARSE_F = (
    "bias stated in advance (coarse f grid): the only non-zero floor is f = 1, at the dealer's a, "
    "so weight on f = 1 widens quotes because the grid is coarse; join and behind are "
    "price-matching rules; strategies cannot condition on rivals' history, so 'collusion' means a "
    "supra-competitive outcome only"
)
DELTA_NOTE = (
    "delta = 5,000 was confirmed by the user on 2026-12-23, before any pilot or learning run"
)
READING_NOTES = (
    "The field is not an equilibrium (carry-forward i).",
    "The dealer's a is a market-wide average over all aggressor volume, not conditioned on the "
    "depth it quotes at (carry-forward iii).",
    "Every run is 10,000 steps (carry-forward v).",
    "The no-rival fallback is exercised; its share is in the DEALERS rows (carry-forward vii).",
)
STATISTIC_GAINS = "max over (seat, k) of the t upper bounds of mean d_k = u(k) - baseline, floor 0"


def too_good(
    edge: float | None, adverse: Mapping[str, float | None], limit: float = c.TOO_GOOD_EDGE
) -> list[str]:
    """(a) the fixed-field learner's mean edge above the limit; (b) a population whose pooled
    V-based adverse part per share is at or above 0. What cannot be computed also triggers."""
    out = []
    if edge is None:
        out.append("edge unevaluable")
    elif edge > limit:
        out.append("edge")
    for pop, value in adverse.items():
        if value is None or not np.isfinite(value):
            out.append(f"adverse {pop} unevaluable")
        elif value >= 0.0:
            out.append(f"adverse {pop}")
    return out


class Unevaluable(Exception):
    """An item cannot be computed; the message says why and holds no result."""


@dataclass
class Recorder:
    """Builds items one by one: a failure fails that item and never the analysis."""

    completion: list[dict[str, str]] = field(default_factory=list)

    def guard(
        self, id_: str, config: str, statistic: str, fn: Callable[[], sn.Item], *, gated=False
    ) -> sn.Item:
        state = "completed"
        try:
            item = fn()
        except Unevaluable as exc:
            state = "unevaluable"
            item = sn._unevaluable(id_, config, statistic, sn.NONE, str(exc), gated=gated)
        except Exception as exc:  # reported in the item; the rest is still computed
            state = f"raised {type(exc).__name__}"
            why = f"{type(exc).__name__}: {exc}"
            item = sn._unevaluable(id_, config, statistic, sn.NONE, why, gated=gated)
        self.completion.append({"id": id_, "config": config, "state": state})
        return item


def _evaluate(attempt: ld.Attempt, pop: str) -> list[ld.SeedStats]:
    run = attempt.evaluate[pop]
    if not run.complete:
        raise Unevaluable(f"{pop}: evaluate seeds missing, unreadable or short")
    return [run.stats[s] for s in sorted(run.stats)]


def _interval(
    id_: str, config: str, unit: str, statistic: str, values: np.ndarray, settings: ld.Settings,
    *, note: str = "", detail: dict[str, Any] | None = None,
) -> sn.Item:  # fmt: skip
    """A reported mean over seeds with its 95 % percentile bootstrap interval."""
    values = np.asarray(values, dtype=float)
    if values.size < 2:
        raise Unevaluable("fewer than 2 seeds with a value")
    b = pm.mean_ci(values, n_resamples=settings.n_resamples)
    item = sn._info(id_, config, unit, statistic, b, note=note)
    item.detail = {**(detail or {}), "n": int(values.size)}
    return item


# ======================================================================================
# LOOK and the too-good triggers
# ======================================================================================


def look_item(attempt: ld.Attempt, pop: str, settings: ld.Settings) -> sn.Item:
    totals = np.array([s.look for s in _evaluate(attempt, pop)])
    b = pm.mean_ci(
        totals, level=pm.bonferroni_level(c.LOOK_FAMILY), n_resamples=settings.n_resamples
    )
    status = "pass" if not b.unevaluable and b.low <= 0.0 <= b.high else "flagged"
    item = sn._interval_item(
        "LOOK", pop, "ticks x shares",
        f"mean over seeds of sum s q (V_t+{c.LOOK_HORIZON} - V_t) over the learner seats' fills",
        f"CI (Bonferroni k = {c.LOOK_FAMILY}) contains 0", b, status, gated=False,
    )  # fmt: skip
    if item.status == "flagged":
        item.note = "goes to the advisor before any reading; void only if a test shows a defect"
    return item


def too_good_item(attempt: ld.Attempt, settings: ld.Settings) -> sn.Item:
    try:
        edge = float(np.mean([s.edge[0] for s in _evaluate(attempt, "ff")]))
    except Unevaluable:
        edge = None
    adverse: dict[str, float | None] = {}
    for pop in c.POPULATIONS:
        try:
            stats = _evaluate(attempt, pop)
        except Unevaluable:
            adverse[pop] = None
            continue
        adverse[pop] = pm.ratio_of_sums(*np.array([s.adverse for s in stats]).T)
    triggers = too_good(edge, adverse, settings.too_good_edge)
    note = (
        f"TRIGGERED ({', '.join(triggers)}): advisor review before any reading"
        if triggers
        else "not triggered"
    )
    return sn.Item(
        "TOO-GOOD", "", f"(a) fixed-field learner's mean edge above {settings.too_good_edge:g}; "
        "(b) a pooled V-based adverse part s (V_t - c_t) per share at or above 0",
        "advisor review if triggered", "info", False, "", estimate=edge, note=note,
        detail={"triggers": triggers, "adverse_per_share": adverse},
    )  # fmt: skip


def held_for_advisor(items: Sequence[sn.Item]) -> list[str]:
    held = [f"LOOK {i.config}" for i in items if i.id == "LOOK" and i.status != "pass"]
    for i in items:
        if i.id == "TOO-GOOD":
            held += [f"TOO-GOOD {t}" for t in i.detail.get("triggers", ["unevaluable"])]
    return held


# ======================================================================================
# Checks 3 and 3b
# ======================================================================================


def _payoff_key(estimator: str, variant: str) -> str:
    other = next(k for k in c.LEARNER_PAYOFF_KEYS if k != estimator)
    return {"primary": estimator, "eta_b": f"{estimator}_eta_b", "unselected": other}[variant]


def gains_item(
    attempt: ld.Attempt,
    id_: str,
    config: str,
    pop: str,
    source: str,
    variant: str,
    settings: ld.Settings,
    *,
    gated: bool,
) -> sn.Item:
    """Check 3 (``source`` frozen: baseline sum_j sigma(j) u(j)) or 3b (joint: u(played))."""
    learning = attempt.learning[pop]
    run = (attempt.frozen if source == "frozen" else attempt.joint)[pop]
    if not run.complete:
        raise Unevaluable(f"{pop} {source}: seeds missing or halted")
    u = run.u[_payoff_key(learning.estimator, variant)]
    learners = range(len(learning.seats))
    concentrated: list[c.Concentrated] = []
    if source == "frozen":
        gains = [c.deviation_gains(u[:, i], learning.mixes[i]) for i in learners]
        structural = np.array([c.structural_from_mix(learning.mixes[i]) for i in learners])
        baseline = [u[:, i] @ learning.mixes[i] for i in learners]
    else:
        gains = [c.realized_gains(u[:, i], run.profiles[:, i]) for i in learners]
        ok = ~learning.voided
        structural = c.structural_from_play(learning.profiles[ok])
        if variant == "primary":  # S and the episodes' payoffs are in this payoff's units
            payoff_bound = max(learning.scale, float(np.max(np.abs(learning.u[ok]))))
            concentrated = c.concentrated_play(run.profiles, learning.profiles[ok], payoff_bound)
        baseline = [u[np.arange(len(u)), i, run.profiles[:, i]] for i in learners]
    read = partial(
        c.read_gains, np.stack(gains, axis=1), structural,
        delta=settings.delta, n_resamples=settings.n_resamples,
    )  # fmt: skip
    reading = read(concentrated=concentrated)
    without_rule = read().reading if concentrated else reading.reading
    over_uniform = c.uniform_gain(u)
    notes = [reading.reading]
    if reading.reading == "supports" and c.vacuous(over_uniform, settings.delta):
        notes[0] = NOT_DISCRIMINATING
    if reading.above_zero:
        notes.append("some deviation's lower bound is above 0")
    if concentrated:
        notes.append(
            "concentrated play (seat, k, 1 - p_k, B, bound): "
            + ", ".join(
                f"({learning.seats[x.seat]}, {x.k}, {x.other_share:.4g}, {x.payoff_bound:.6g}, "
                f"{x.bound:.6g})"
                for x in concentrated
            )
            + f"; without the concentrated-play rule: {without_rule}"
        )
    seats = []
    for i, seat in enumerate(learning.seats):
        mean = float(np.mean(baseline[i]))
        eps = reading.epsilon_by_seat[i]
        seats.append(
            {
                "seat": seat,
                "exploitability": reading.exploitability[i],
                "epsilon_upper": eps,
                "mean_payoff": mean,
                "ratio": None if eps is None or mean <= 0.0 else eps / mean,
                "D": float(over_uniform[i]),
            }
        )
    notes.append(
        "by seat (epsilon_upper, ratio to the mean payoff, D): "
        + ", ".join(
            f"{x['seat']} ({sn._fmt(x['epsilon_upper'])}, {sn._fmt(x['ratio'])}, {sn._fmt(x['D'])})"
            for x in seats
        )
    )
    status = "info"
    if gated:
        status = "pass" if reading.reading == "supports" else "fail"
    else:
        notes.append("reported only")
        if source == "frozen" and pop != "ff":
            notes.append("product-of-marginals diagnostic, not in the family")
    return sn.Item(
        id_, config, STATISTIC_GAINS,
        f"every upper bound (t and bootstrap) <= delta = {settings.delta:g}", status, gated,
        "u", estimate=reading.epsilon_upper, note="; ".join(notes),
        detail={
            "reading": reading.reading,
            "discriminating": not c.vacuous(over_uniform, settings.delta),
            "payoff": _payoff_key(learning.estimator, variant),
            "seats": seats,
            "concentrated": [
                {**vars(x), "seat": learning.seats[x.seat], "bound": x.bound}
                for x in concentrated
            ],
            "reading_without_the_rule": without_rule,
            "pairs": [
                {**vars(p), "seat": learning.seats[p.seat]} for p in reading.pairs
            ],
        },
    )  # fmt: skip


# ======================================================================================
# Check 4
# ======================================================================================


def check4_item(
    attempt: ld.Attempt, id_: str, pop: str, settings: ld.Settings, *, gated: bool
) -> sn.Item:
    stats = _evaluate(attempt, pop)
    sides: dict[str, Any] = {}
    passed = evaluable = True
    for side in ("bid", "ask"):
        counts = np.array([getattr(s, f"gamma_{side}") for s in stats], dtype=float)
        conc, disc, tied = counts.T
        values = np.array([c.gamma_value(int(a), int(b)) for a, b in zip(conc, disc, strict=True)])
        result = c.gamma_side(
            values, min_eligible=settings.min_eligible, n_resamples=settings.n_resamples
        )
        total = conc + disc + tied
        sides[side] = {
            **vars(result),
            "gamma": values.tolist(),
            "c_plus_d": (conc + disc).tolist(),
            "tie_rate": c.per_seed_ratio(tied, total).tolist(),
        }
        passed, evaluable = passed and result.passes, evaluable and result.evaluable
    status = "info"
    if gated:
        status = "unevaluable" if not evaluable else "pass" if passed else "fail"
    uppers = [sides[s]["upper"] for s in sides]
    means = [sides[s]["mean"] for s in sides]
    note = "; ".join(
        f"{s}: {sides[s]['eligible']} eligible seeds, {sides[s]['excluded']} with C + D = 0"
        for s in sides
    )
    if not evaluable:
        note += f"; unevaluable: fewer than {settings.min_eligible} eligible seeds on a side"
    return sn.Item(
        id_, pop, "Goodman-Kruskal gamma of inventory against posted price, mean over eligible "
        "seeds; estimate and bound are the larger of the two sides",
        "both one-sided upper bounds < 0", status, gated, "gamma",
        estimate=None if None in means else max(means),
        high=None if None in uppers else max(uppers), level=1.0 - c.ALPHA, note=note,
        detail=sides,
    )  # fmt: skip


def rank_share_item(attempt: ld.Attempt, pop: str, settings: ld.Settings) -> sn.Item:
    stats = _evaluate(attempt, pop)
    sides: dict[str, Any] = {}
    for side, name in (("ask", "longest dealer holds the best ask"),
                       ("bid", "shortest dealer holds the best bid")):  # fmt: skip
        values = np.array([getattr(s, f"rank_{side}") for s in stats], dtype=float)
        credit, bench, steps = values.T
        share = c.per_seed_ratio(credit, steps)
        keep = np.isfinite(share)
        if keep.sum() < 2:
            raise Unevaluable("fewer than 2 seeds with a qualifying step")
        over = share[keep] - c.per_seed_ratio(bench, steps)[keep]
        b = pm.mean_ci(over, n_resamples=settings.n_resamples)
        sides[side] = {
            "statistic": name,
            "share": float(np.mean(share[keep])),
            "benchmark": float(np.mean(c.per_seed_ratio(bench, steps)[keep])),
            "share_minus_benchmark": b.estimate,
            "low": b.low,
            "high": b.high,
            "seeds": int(keep.sum()),
            "excluded": int((~keep).sum()),
        }
    note = "; ".join(
        f"{v['statistic']}: {v['share']:.4f} against 1/n {v['benchmark']:.4f}"
        for v in sides.values()
    )
    return sn.Item(
        "RANK-SHARE", pop, "rank-share form of check 4 (detail)", sn.NONE, "info", False,
        "share", note=note, detail=sides,
    )  # fmt: skip


# ======================================================================================
# Checks 5 and 6
# ======================================================================================


def _spread_by_seed(stats: Sequence[ld.SeedStats]) -> np.ndarray:
    return c.per_seed_ratio(*np.array([s.spread for s in stats], dtype=float).T)


def _m0_by_seed(stats: Sequence[ld.SeedStats]) -> np.ndarray:
    return c.per_seed_ratio(*np.array([s.m0 for s in stats]).T)


def check5_spread_item(attempt: ld.Attempt, pop: str, settings: ld.Settings) -> sn.Item:
    stats = _evaluate(attempt, pop)
    values = _spread_by_seed(stats)
    steps = sum(s.dealer_steps for s in stats)
    keep = values[np.isfinite(values)]
    return _interval(
        "CHECK5-SPREAD", pop, "ticks",
        "dealers' mean quoted spread (ask - bid over two-sided dealer-steps), mean over seeds",
        keep, settings,
        detail={
            "one_sided_share": sum(s.one_sided for s in stats) / steps,
            "no_quote_share": sum(s.no_quote for s in stats) / steps,
            "seeds_without_a_two_sided_step": int(values.size - keep.size),
        },
    )  # fmt: skip


def check5_m0_item(attempt: ld.Attempt, pop: str, settings: ld.Settings) -> sn.Item:
    values = _m0_by_seed(_evaluate(attempt, pop))
    keep = values[np.isfinite(values)]
    return _interval(
        "CHECK5-M0", pop, "ticks per share",
        "net profit per share m_0 = s (V_t - p) on the dealers' fills, ratio of sums per seed, "
        "mean over seeds", keep, settings,
        detail={"seeds_without_fills": int(values.size - keep.size)},
    )  # fmt: skip


def check5_diff_item(
    attempt: ld.Attempt, id_: str, lo: str, hi: str, settings: ld.Settings
) -> sn.Item:
    """The per-seed difference hi minus lo (the evaluations are paired by seed)."""
    by_seed = _spread_by_seed if id_ == "CHECK5-SPREAD-DIFF" else _m0_by_seed
    unit = "ticks" if id_ == "CHECK5-SPREAD-DIFF" else "ticks per share"
    diffs = c.paired_differences(by_seed(_evaluate(attempt, hi)), by_seed(_evaluate(attempt, lo)))
    statistic = f"per seed {hi} minus {lo}, mean over seeds with both values"
    config = f"{lo} to {hi}"
    if diffs.size < max(2, settings.min_eligible):
        return sn.Item(
            id_, config, statistic, sn.NONE, "info", False, unit,
            note=f"descriptive: not resolved ({diffs.size} eligible seeds, needs "
            f"{settings.min_eligible})", detail={"n": int(diffs.size)},
        )  # fmt: skip
    item = _interval(id_, config, unit, statistic, diffs, settings)
    item.note = f"descriptive: {c.trend_reading(item.low, item.high)} (unadjusted 95% interval)"
    return item


def check6_item(attempt: ld.Attempt, settings: ld.Settings) -> sn.Item:
    values = _m0_by_seed(_evaluate(attempt, "n4"))
    keep = values[np.isfinite(values)]
    item = _interval(
        "CHECK6", "n4", "ticks per share",
        f"m_0 against the competitive benchmark {c.M0_BENCHMARK:g} tick (spread above 2a + 1)",
        keep, settings,
    )  # fmt: skip
    reading = c.benchmark_reading(item.low, item.high)
    if keep.size < settings.min_eligible:
        reading = f"not resolved ({keep.size} eligible seeds, needs {settings.min_eligible})"
    mixes = attempt.learning["n4"].mixes
    masses = [c.grid_masses(m) for m in mixes]
    item.note = f"{reading}; not gated; {COARSE_F}"
    item.detail = {**item.detail, "reading": reading, "masses_by_seat": masses}
    return item


def check6_spread_item(attempt: ld.Attempt, settings: ld.Settings) -> sn.Item:
    """a is the V-based adverse component of the dealers' own window fills (ADR-007, ADR-010
    s11): per seed -(sum s q (V_t - c_t)) / (sum q). The dealers' raw estimate is detail."""
    stats = _evaluate(attempt, "n4")
    spread = _spread_by_seed(stats)
    a = -c.per_seed_ratio(*np.array([s.adverse_window for s in stats]).T)
    keep = np.isfinite(spread) & np.isfinite(a)
    raw = np.array([s.a_hat for s in stats])
    both = keep & np.isfinite(raw)

    def mean(values: np.ndarray) -> float | None:
        return float(np.mean(values)) if values.size else None

    return _interval(
        "CHECK6-SPREAD", "n4", "ticks",
        "dealers' mean quoted spread minus (2 a + 1), a the V-based adverse part per share of "
        "the dealers' window fills",
        spread[keep] - (2.0 * a[keep] + 1.0), settings,
        note="endogenous: adverse selection per share rises with depth",
        detail={
            "mean_spread": mean(spread[keep]),
            "mean_a": mean(a[keep]),
            "mean_raw_a": mean(raw[both]),
            "raw_form_estimate": mean(spread[both] - (2.0 * raw[both] + 1.0)),
            "raw_form_note": RAW_FORM_NOTE,
        },
    )  # fmt: skip


# ======================================================================================
# Population items
# ======================================================================================


def grid_mass_item(attempt: ld.Attempt, pop: str) -> sn.Item:
    run = attempt.learning[pop]
    masses = {str(s): c.grid_masses(m) for s, m in zip(run.seats, run.mixes, strict=True)}
    note = "; ".join(
        f"seat {s}: f=1 {m['f1']:.3f}, join {m['join']:.3f}, behind {m['behind']:.3f}"
        for s, m in masses.items()
    )
    return sn.Item(
        "GRID-MASS", pop, "mass of each frozen mix on f = 1, join and behind", sn.NONE, "info",
        False, "share", note=note, detail=masses,
    )  # fmt: skip


def inventory_fund_item(attempt: ld.Attempt, pop: str, settings: ld.Settings) -> sn.Item:
    values = np.array([s.inventory_fund for s in _evaluate(attempt, pop)])
    return _interval(
        "INVENTORY-FUND", pop, "ticks x shares",
        "learners' summed inventory_fund per seed, mean over seeds (about 0 with no leak)",
        values, settings,
    )  # fmt: skip


def dealers_item(attempt: ld.Attempt, pop: str) -> sn.Item:
    stats = _evaluate(attempt, pop)
    fallback = float(np.mean([s.fallback_share for s in stats]))
    a = np.array([s.a_hat for s in stats])
    a_mean = float(np.mean(a[np.isfinite(a)])) if np.isfinite(a).any() else None
    return sn.Item(
        "DEALERS", pop, "dealers' mean fallback_share over seeds; mean raw a in detail", sn.NONE,
        "info", False, "share", estimate=fallback, detail={"mean_a": a_mean},
    )  # fmt: skip


def max_gap_item(attempt: ld.Attempt, pop: str) -> sn.Item:
    gaps = attempt.evaluate[pop].gaps
    if not gaps:
        raise Unevaluable(f"{pop}: no readable market.csv")
    largest = max(gaps.values())
    return sn.Item(
        "MAX-GAP", pop, "largest |reference_price - fundamental| over every step of every seed",
        sn.NONE, "info", False, "ticks", estimate=largest,
        note=f"largest {largest:g} ticks over {len(gaps)} seeds",
    )  # fmt: skip


def population_item(attempt: ld.Attempt, id_: str, pop: str, settings: ld.Settings) -> sn.Item:
    """ANCHOR, CAPSHARE and ST3 by the Phase 3 definitions, reported."""
    _evaluate(attempt, pop)  # every seed complete
    run = attempt.evaluate[pop]
    p3s = settings.p3()
    if id_ == "ANCHOR":
        result = p3.check_anchor(run.summaries, pop, p3s, gated=True)
    elif id_ == "CAPSHARE":
        result = pr.check_capshare_t(run.summaries, pop)
    else:
        result = ps.check_st3(run.thin, pop, p3s.ps())
    item = sn._from_check(result, pop, gated=False)
    item.id = id_
    if id_ == "ANCHOR" and item.status == "fail":
        item.note = f"{item.note}; an ANCHOR failure goes to the user before Phase 5"
    return item


# ======================================================================================
# The attempt
# ======================================================================================


def first_items(attempt: ld.Attempt, settings: ld.Settings, rec: Recorder) -> list[sn.Item]:
    """Integrity, LOOK and the too-good triggers: computed before any gated number."""
    items = ld.integrity_items(attempt)
    for pop in c.POPULATIONS:
        items.append(
            rec.guard("LOOK", pop, "LOOK", lambda pop=pop: look_item(attempt, pop, settings))
        )
    items.append(rec.guard("TOO-GOOD", "", "too-good", lambda: too_good_item(attempt, settings)))
    return items


def gated_items(attempt: ld.Attempt, settings: ld.Settings, rec: Recorder) -> list[sn.Item]:
    """The family of m = 4: FF-BR, CCE-4, CCE-2 and HS-4."""
    out = []
    for id_, pop, source in (("FF-BR", "ff", "frozen"), ("CCE-4", "n4", "joint"),
                             ("CCE-2", "n2", "joint")):  # fmt: skip
        out.append(
            rec.guard(
                id_,
                pop,
                STATISTIC_GAINS,
                lambda id_=id_, pop=pop, source=source: gains_item(
                    attempt, id_, pop, pop, source, "primary", settings, gated=True
                ),
                gated=True,
            )  # fmt: skip
        )
    out.append(
        rec.guard(
            "HS-4",
            "n4",
            "gamma",
            lambda: check4_item(attempt, "HS-4", "n4", settings, gated=True),
            gated=True,
        )  # fmt: skip
    )
    return out


def reported_items(attempt: ld.Attempt, settings: ld.Settings, rec: Recorder) -> list[sn.Item]:
    out: list[sn.Item] = []

    def add(id_: str, config: str, fn: Callable[[], sn.Item]) -> None:
        out.append(rec.guard(id_, config, id_, fn))

    for id_, source, pops in (("CHECK3", "frozen", c.POPULATIONS),
                              ("CHECK3B", "joint", c.JOINT_POPULATIONS)):  # fmt: skip
        for pop in pops:
            for variant in ("primary", "eta_b", "unselected"):
                gated_already = variant == "primary" and (source == "joint" or pop == "ff")
                if gated_already:
                    continue
                config = pop if variant == "primary" else f"{pop} {variant}"
                add(id_, config, lambda id_=id_, config=config, pop=pop, source=source,
                    variant=variant: gains_item(
                        attempt, id_, config, pop, source, variant, settings, gated=False
                    ))  # fmt: skip
    add("CHECK4", "n2", lambda: check4_item(attempt, "CHECK4", "n2", settings, gated=False))
    for pop in c.JOINT_POPULATIONS:
        add("RANK-SHARE", pop, lambda pop=pop: rank_share_item(attempt, pop, settings))
    for pop in ("n1", "n2", "n4"):
        add("CHECK5-SPREAD", pop, lambda pop=pop: check5_spread_item(attempt, pop, settings))
        add("CHECK5-M0", pop, lambda pop=pop: check5_m0_item(attempt, pop, settings))
    for lo, hi in (("n1", "n2"), ("n2", "n4")):
        for id_ in ("CHECK5-SPREAD-DIFF", "CHECK5-M0-DIFF"):
            add(id_, f"{lo} to {hi}", lambda id_=id_, lo=lo, hi=hi: check5_diff_item(
                attempt, id_, lo, hi, settings))  # fmt: skip
    add("CHECK6", "n4", lambda: check6_item(attempt, settings))
    add("CHECK6-SPREAD", "n4", lambda: check6_spread_item(attempt, settings))
    for pop in c.POPULATIONS:
        add("GRID-MASS", pop, lambda pop=pop: grid_mass_item(attempt, pop))
        add("INVENTORY-FUND", pop, lambda pop=pop: inventory_fund_item(attempt, pop, settings))
        add("DEALERS", pop, lambda pop=pop: dealers_item(attempt, pop))
        add("MAX-GAP", pop, lambda pop=pop: max_gap_item(attempt, pop))
        for id_ in ("ANCHOR", "CAPSHARE", "ST3"):
            add(id_, pop, lambda id_=id_, pop=pop: population_item(attempt, id_, pop, settings))
    return out


def is_void(items: Sequence[sn.Item]) -> bool:
    """An integrity item (gated, not one of the family) that does not pass voids the attempt."""
    return any(i.gated and i.id not in c.GATED and i.status != "pass" for i in items)


def label_readings(items: Sequence[sn.Item], void: bool, look_released: bool = False) -> None:
    unanchored = {i.config for i in items if i.id == "ANCHOR" and i.status != "pass"}
    for i in items:
        if i.id in c.GATED and i.config in unanchored:
            i.note = f"population not anchored; {i.note}"
        if i.id in c.GATED and look_released:
            i.note = f"{LOOK_RELEASED}; {i.note}"
        if void:
            i.note = f"VOID attempt; {i.note}"


def claim_of(
    items: Sequence[sn.Item], void: bool, held: Sequence[str], release: str | None = None
) -> str:
    """The combined claim needs both CCE items to pass and to discriminate: a pass that uniform
    play would also get supports no claim."""
    if void:
        return CLAIM_VOID
    found = {i.id: i for i in items}
    why = []
    for id_ in ("CCE-4", "CCE-2"):
        item = found.get(id_)
        if item is None or item.status != "pass":
            why.append(f"{id_} does not pass")
        elif not item.detail.get("discriminating"):
            why.append(f"{id_} {NOT_DISCRIMINATING}")
    claim = f"{CLAIM_NONE} ({'; '.join(why)})" if why else CLAIM_CCE
    if any(h.startswith("LOOK") for h in held):
        claim += f"; {LOOK_RELEASED} (released: {release})"
    if any(h.startswith("TOO-GOOD") for h in held):
        claim += f"; TOO-GOOD triggered, released for reading by the advisor: {release}"
    return claim


# ======================================================================================
# Writing
# ======================================================================================


def _write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("x", encoding="utf-8", newline="\n") as handle:
        handle.write(text)


def _json(doc: Mapping[str, Any]) -> str:
    return json.dumps(sn._jsonable(dict(doc)), indent=2) + "\n"


@dataclass
class _Table:
    items: Sequence[sn.Item]


def _word(item: sn.Item) -> str:
    """``sn.verdict_word``, but 4c has no replication run: a flagged LOOK goes to the advisor."""
    return "FLAGGED (advisor)" if item.status == "flagged" else sn.verdict_word(item)


def _markdown(title: str, head: Sequence[str], items: Sequence[sn.Item]) -> str:
    lines = [f"# {title}", "", *(f"- {x}" for x in head), ""]
    lines.append("| " + " | ".join(gate._COLUMNS) + " |")
    lines.append("|" + "---|" * len(gate._COLUMNS))
    for item, row in zip(items, gate._rows(_Table(items)), strict=True):
        row[-1] = _word(item)
        lines.append("| " + " | ".join(x.replace("|", "\\|") for x in row) + " |")
    return "\n".join(lines) + "\n"


def _text(items: Sequence[sn.Item]) -> str:
    return "".join(
        f"{i.id} [{i.config}] {_word(i)}: {sn._fmt(i.estimate)} {i.note}\n" for i in items
    )


def _write_section(out: Path, name: str, title: str, doc: dict, items: Sequence[sn.Item]) -> None:
    head = [f"{k}: {v}" for k, v in doc.items() if k not in ("items", "reading_notes")]
    head += doc.get("reading_notes", [])
    dicts = [{**sn._item_dict(i), "result": _word(i)} for i in items]
    _write(out / f"{name}.json", _json({**doc, "items": dicts}))
    _write(out / f"{name}.md", _markdown(title, head, items))


def _head(attempt: ld.Attempt, inputs: Mapping[str, ld.PopulationInputs], settings) -> dict:
    return {
        "seeds": list(attempt.block),
        "git_commits": attempt.commits,
        "thresholds_sha256": attempt.thresholds.sha256 if attempt.thresholds else None,
        "thresholds_fnv1a64": attempt.thresholds.fnv if attempt.thresholds else None,
        "delta": settings.delta,
        "delta_note": DELTA_NOTE,
        "config_hashes": {p: x.config_hash for p, x in inputs.items()},
        "learn_hashes": {p: x.learn_hash for p, x in inputs.items()},
        "estimator": next(iter(attempt.learning.values())).estimator,  # one: load_attempt
        "s_by_population": {p: r.scale for p, r in attempt.learning.items()},
        "final_json_fnv1a64": {p: r.final_hash for p, r in attempt.learning.items()},
        "episodes_jsonl_fnv1a64": {p: r.episodes_hash for p, r in attempt.learning.items()},
    }


def _check_held_run(held_run: Path, out: Path) -> None:
    """A release is for one held run: its integrity section must equal this run's, except for
    the release itself and HEAD, which moves when the advisor's decision is committed."""
    docs = []
    for directory in (held_run, out):
        path = Path(directory) / "integrity.json"
        try:
            doc = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            raise ld.Refusal(f"the held run has no readable {path}") from None
        docs.append({k: v for k, v in doc.items() if k not in ("release", "head_commit")})
    if not docs[0].get("held_for_advisor") or docs[0] != docs[1]:
        raise ld.Refusal(f"{held_run} is not a held run of these inputs and this analysis")


def run_attempt(
    inputs: Mapping[str, ld.PopulationInputs],
    out: Path,
    *,
    attempt_name: str,
    settings: ld.Settings,
    episodes: int,
    analysis_commit: str,
    release: str | None = None,
    held_run: Path | None = None,
) -> int:
    named, head_commit = ld.check_analysis_commit(settings.repo, analysis_commit)
    attempt = ld.load_attempt(
        inputs, rehearsal=False, attempt=attempt_name, settings=settings, episodes=episodes
    )
    rec = Recorder()
    head = {
        **_head(attempt, inputs, settings),
        "analysis_commit": named,
        "head_commit": head_commit,
        "episodes_requested": episodes,
        "release": release,
    }
    first = first_items(attempt, settings, rec)
    void = is_void(first)
    held = held_for_advisor(first)
    top = {**head, "void": void, "held_for_advisor": held}
    _write_section(out, "integrity", "Phase 4c integrity, LOOK and too-good triggers", top, first)
    sys.stdout.write(_text(first))
    if held_run is not None:
        _check_held_run(held_run, out)
    if held and not void and release is None:
        print(f"HELD for the advisor before any reading: {', '.join(held)}")
        print(
            "no gated number was computed or written; to continue, pass --release with the "
            "advisor's decision, --held-run with this output directory, and a new --out"
        )
        return 1
    items = [*gated_items(attempt, settings, rec), *reported_items(attempt, settings, rec)]
    look_released = not void and any(h.startswith("LOOK") for h in held)
    label_readings(items, void, look_released)
    family = [i for i in items if i.id in c.GATED]
    if void:
        verdict = "VOID"
    else:
        verdict = "PASS" if all(i.status == "pass" for i in family) else "FAIL"
    claim = claim_of(items, void, held, release)
    doc = {
        **top,
        "verdict": verdict,
        "claim": claim,
        "reading_notes": list(READING_NOTES),
    }
    _write_section(out, "report", "Phase 4c evaluation", doc, [*first, *items])
    sys.stdout.write(_text(items))
    print(f"VERDICT: {verdict}\n{claim}")
    if held:
        by = "void" if void else f"released: {release}"
        print(f"held for the advisor ({by}): {', '.join(held)}")
    return 0 if verdict == "PASS" else 1


def run_rehearsal(
    inputs: Mapping[str, ld.PopulationInputs],
    out: Path,
    *,
    attempt_name: str,
    settings: ld.Settings,
) -> int:
    """The whole analysis; only completion, integrity counts and timings leave this function."""
    start = time.perf_counter()
    attempt = ld.load_attempt(inputs, rehearsal=True, attempt=attempt_name, settings=settings)
    timings = dict(attempt.timings)
    timings["load total"] = time.perf_counter() - start
    # the attempt's share of eligible seeds, so that the items that need it run here too
    first_seed, last_seed = attempt.block
    n = last_seed - first_seed + 1
    settings = replace(settings, min_eligible=-(-n * c.REHEARSAL_ELIGIBLE_PERCENT // 100))
    rec = Recorder()
    mark = time.perf_counter()
    first = first_items(attempt, settings, rec)
    gated_items(attempt, settings, rec)
    reported_items(attempt, settings, rec)
    timings["statistics"] = time.perf_counter() - mark
    timings["total"] = time.perf_counter() - start
    integrity = [
        {"id": i.id, "config": i.config, "status": i.status, "note": i.note}
        for i in first
        if i.gated
    ]
    doc = {
        "mode": "rehearsal",
        "attempt": attempt_name,
        "seeds": {"first": first_seed, "last": last_seed},
        "completion": rec.completion,
        "integrity": integrity,
        "timings": timings,
    }
    _write(out / "rehearsal.json", _json(doc))
    short = [x for x in rec.completion if x["state"] != "completed"]
    dirty = [x for x in integrity if x["status"] != "pass"]
    for row in integrity:
        print(f"integrity {row['id']} [{row['config']}]: {row['status']} ({row['note']})")
    for row in short:
        print(f"item {row['id']} [{row['config']}]: {row['state']}")
    print(f"items completed: {len(rec.completion) - len(short)} of {len(rec.completion)}")
    print("timings (s): " + ", ".join(f"{k} {v:.2f}" for k, v in timings.items()))
    return 0 if not short and not dirty else 1


# ======================================================================================
# Checks 1 and 2
# ======================================================================================


def check1_item(run: ld.LearningRun, i: int, *, s_reset: bool) -> sn.Item:
    u, played = run.u[:, i], run.profiles[:, i]
    series = c.regret_series(u, played, run.voided, run.scale)
    e_ok = int(series.e_ok[-1])
    raw = float(series.raw[-1])
    spread, ratio = c.epsilon_ratio(raw, u, run.voided, run.scale)
    picks = c.thinned(len(u))
    label = "reference curve only" if s_reset else "expectation bound, not gated"
    return sn.Item(
        "CHECK1", f"{run.pop} seat {run.seats[i]}", "max(0, max_k R_k) / e_ok over the episodes",
        sn.NONE, "info", False, "u", estimate=raw,
        note=f"raw epsilon {raw:.6g} u; range of the 12 mean payoffs (second half) {spread:.6g}; "
        f"ratio {'undefined' if ratio is None else f'{ratio:.4g}'}",
        detail={
            "e_ok": e_ok,
            "scaled_regret": float(series.scaled[-1]),
            "raw_regret": raw,
            "bound": c.regret_bound(e_ok),
            "bound_label": label,
            "payoff_range": spread,
            "epsilon_over_range": ratio,
            "trajectory": {
                "episode": (picks + 1).tolist(),
                "scaled": series.scaled[picks].tolist(),
                "raw": series.raw[picks].tolist(),
                "bound": [c.regret_bound(series.e_ok[p]) for p in picks],
            },
        },
    )  # fmt: skip


def check2_item(run: ld.LearningRun, i: int) -> sn.Item:
    mixes, voided = run.mixes_in_force[:, i], run.voided
    e = len(mixes)
    last, previous = c.last_iterate_windows(mixes)
    picks = c.thinned(e)
    half = c.stability(mixes, voided, e)
    return sn.Item(
        "CHECK2", f"{run.pop} seat {run.seats[i]}",
        "L1 distance between the average mix at e and at e/2", sn.NONE, "info", False, "L1",
        estimate=half,
        detail={
            "l1_half": half,
            "last_window_l1": c.l1(last, previous),
            "last_window_mix": last.tolist(),
            "previous_window_mix": previous.tolist(),
            "played_frequencies": run.final["played_frequencies"][i],
            "average_mix": run.mixes[i].tolist(),
            "trajectory": {
                "episode": (picks + 1).tolist(),
                "l1_half": [c.stability(mixes, voided, int(p) + 1) for p in picks],
                "last_iterate": mixes[picks].tolist(),
            },
        },
    )  # fmt: skip


def run_learning(
    paths: Mapping[str, tuple[Path, str, str]],
    out: Path,
    *,
    s_reset: Sequence[str],
    settings: ld.Settings,
    episodes: int,
) -> int:
    thresholds = ld.check_thresholds(settings)
    runs = {p: ld.load_learning(d, p, cfg, learn, episodes) for p, (d, cfg, learn) in paths.items()}
    ld.check_one_estimator(runs)
    commit = ld.check_one_commit(set().union(*(r.commits for r in runs.values())))
    rec = Recorder()
    items = [ld.learning_item(run) for run in runs.values()]
    void = any(i.status != "pass" for i in items)
    for run in runs.values():
        for i, seat in enumerate(run.seats):
            config = f"{run.pop} seat {seat}"
            items.append(
                rec.guard("CHECK1", config, "regret", lambda run=run, i=i: check1_item(
                    run, i, s_reset=run.pop in s_reset))
            )  # fmt: skip
            items.append(
                rec.guard("CHECK2", config, "stability", lambda run=run, i=i: check2_item(run, i))
            )
    if void:
        for i in items:
            i.note = f"VOID; {i.note}"
    doc = {
        "git_commit": commit,
        "analysis_commit": ld.git_head(settings.repo),
        "thresholds_sha256": thresholds.sha256,
        "void": void,
        "s_reset": list(s_reset),
        "reading_notes": [
            "Training diagnostics on one learning seed per run; not gated. The claim about an "
            "epsilon-CCE is check 3b."
        ],
    }
    _write_section(out, "learning", "Phase 4c checks 1 and 2", doc, items)
    sys.stdout.write(_text(items))
    return 1 if void or any(x["state"] != "completed" for x in rec.completion) else 0


# ======================================================================================
# Command line (nothing runs on import)
# ======================================================================================


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="phase4c_eval", description=__doc__.split("\n")[0])
    sub = parser.add_subparsers(dest="command", required=True)
    attempt = sub.add_parser("attempt", help="checks 3 to 6 and the population items")
    learning = sub.add_parser("learning", help="checks 1 and 2")
    for p in (attempt, learning):
        p.add_argument("--out", required=True, type=Path, help="a new directory")
        for pop in c.POPULATIONS:
            p.add_argument(f"--{pop}-learn", type=Path, help="learning run directory")
            p.add_argument(f"--expect-{pop}-config-hash")
            p.add_argument(f"--expect-{pop}-learn-hash")
    for p in (attempt, learning):
        p.add_argument("--expect-episodes", type=int, help="E of every learning run")
    attempt.add_argument("--expect-analysis-commit", help="the commit whose python/ is running")
    attempt.add_argument("--release", help="the advisor's decision that releases a held attempt")
    attempt.add_argument("--held-run", type=Path, help="the held run's --out, with --release")
    learning.add_argument("--s-reset", nargs="+", choices=c.POPULATIONS, default=[])
    attempt.add_argument("--attempt", choices=tuple(c.ATTEMPT_BLOCKS), default="1")
    attempt.add_argument("--rehearsal", action="store_true")
    for pop in c.POPULATIONS:
        attempt.add_argument(f"--{pop}-evaluate", type=Path)
        attempt.add_argument(f"--{pop}-frozen", type=Path, help="deviations --source frozen")
        attempt.add_argument(f"--{pop}-mixes", type=Path, help="rehearsal: the synthetic mixes")
    for pop in c.JOINT_POPULATIONS:
        attempt.add_argument(f"--{pop}-joint", type=Path, help="deviations --source joint")
        attempt.add_argument(f"--{pop}-episodes", type=Path, help="rehearsal: synthetic episodes")
    return parser


def _need(args: Mapping[str, Any], names: Sequence[str]) -> list[Any]:
    missing = [f"--{n.replace('_', '-')}" for n in names if args.get(n) is None]
    if missing:
        raise ld.Refusal(f"missing arguments: {', '.join(missing)}")
    return [args[n] for n in names]


def _attempt_inputs(args: Mapping[str, Any]) -> dict[str, ld.PopulationInputs]:
    rehearsal = args["rehearsal"]
    out = {}
    for pop in c.POPULATIONS:
        joint = pop in c.JOINT_POPULATIONS
        evaluate, frozen, config, learn_hash = _need(
            args, [f"{pop}_evaluate", f"{pop}_frozen", f"expect_{pop}_config_hash",
                   f"expect_{pop}_learn_hash"],
        )  # fmt: skip
        given = ld.PopulationInputs(evaluate, frozen, config_hash=config, learn_hash=learn_hash)
        if joint:
            (given.joint,) = _need(args, [f"{pop}_joint"])
        other = [f"{pop}_learn"] if rehearsal else [f"{pop}_mixes", f"{pop}_episodes"]
        if any(args.get(n) is not None for n in other):
            raise ld.Refusal(
                "--rehearsal reads the synthetic files, not a learning run"
                if rehearsal
                else "the synthetic files are read with --rehearsal only"
            )
        if rehearsal:
            (given.mixes,) = _need(args, [f"{pop}_mixes"])
            if joint:
                (given.episodes,) = _need(args, [f"{pop}_episodes"])
        else:
            (given.learn,) = _need(args, [f"{pop}_learn"])
        out[pop] = given
    return out


def main(argv: Sequence[str] | None = None, *, settings: ld.Settings = ld.REAL) -> int:
    """``settings`` is overridden only by the unit tests."""
    args = vars(_parser().parse_args(argv))
    # in rehearsal no message of an unexpected error is printed: it could quote a value
    rehearsal = args.get("rehearsal", False)
    try:
        out = args["out"]
        if out.exists():
            raise ld.Refusal(f"the output path {out} already exists")
        if args["command"] == "learning":
            paths = {}
            for pop in c.POPULATIONS:
                if args[f"{pop}_learn"] is not None:
                    paths[pop] = tuple(
                        _need(args, [f"{pop}_learn", f"expect_{pop}_config_hash",
                                     f"expect_{pop}_learn_hash"])
                    )  # fmt: skip
            if not paths:
                raise ld.Refusal("give at least one learning run")
            (episodes,) = _need(args, ["expect_episodes"])
            return run_learning(
                paths, out, s_reset=args["s_reset"], settings=settings, episodes=episodes
            )
        inputs = _attempt_inputs(args)
        common = {"attempt_name": args["attempt"], "settings": settings}
        if rehearsal:
            given = [f"--{n.replace('_', '-')}" for n in ATTEMPT_ONLY if args[n] is not None]
            if given:
                raise ld.Refusal(f"--rehearsal takes no {', '.join(given)}")
            return run_rehearsal(inputs, out, **common)
        episodes, commit = _need(args, ["expect_episodes", "expect_analysis_commit"])
        release, held_run = args["release"], args["held_run"]
        if release is not None and not release.strip():
            raise ld.Refusal("--release needs the advisor's decision reference")
        if (release is None) != (held_run is None):
            raise ld.Refusal("--release and --held-run go together")
        return run_attempt(
            inputs, out, **common, episodes=episodes, analysis_commit=commit, release=release,
            held_run=held_run,
        )  # fmt: skip
    except ld.InputError as exc:
        hidden = rehearsal and not isinstance(exc, ld.Refusal)
        print(f"refused: {type(exc).__name__ if hidden else exc}", file=sys.stderr)
        return 2
    except Exception as exc:  # a defect in this analysis, not an input problem
        detail = "" if rehearsal else f": {exc}"
        print(f"internal error: {type(exc).__name__}{detail}", file=sys.stderr)
        return 3


if __name__ == "__main__":
    sys.exit(main())
