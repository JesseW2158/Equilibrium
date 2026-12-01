"""Phase 4b gate analysis (``.10x/sanity/phase-4b-thresholds.md``; ADR-010 s6 and s8).

The specification is the thresholds file, fixed before any run; this module only computes it.
Every number lives in the constants block below, and is never edited after a run on a reserved
block (hard rules 6 and 7).

Modes, each with its own seed guard (``check_seed_guard``; ``seeds.py`` underneath):

* ``gate``: exactly 51,000-51,199 (attempt 1) or 51,200-51,399 (attempt 1r, only with a recorded
  void fix). Computes every item of the file.
* ``replicate``: exactly 1,300-1,399, for the units flagged in an attempt report's
  ``look_flags``. Computes LOOK only.
* ``plumbing``: a subset of 1,900-1,999. Integrity pass/fail counts and timings only: no LOOK and
  no value of any gated or reported statistic. The ``plumbing`` command runs in a directory the
  tool owns and deletes it.

``GATE_ONLY_FUNCTIONS`` are the functions that compute a maker-level or dealer-level statistic.
Plumbing and replicate never reach them (``PLUMBING_FORBIDDEN``, ``REPLICATE_FORBIDDEN``; tests
enforce it).

Memory: one seed is loaded at a time and reduced to a few numbers.
"""

from __future__ import annotations

import argparse
import copy
import dataclasses
import json
import math
import re
import shutil
import sys
import tempfile
import time
from collections.abc import Callable, Mapping, Sequence
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from pathlib import Path
from statistics import NormalDist
from typing import Any

import numpy as np

from equilibrium_analysis import phase2_long_horizon as lh
from equilibrium_analysis import phase2_sanity as ps
from equilibrium_analysis import phase3_sanity as p3
from equilibrium_analysis import phase4a_metrics as pm
from equilibrium_analysis import phase4a_roles as pr
from equilibrium_analysis import phase4a_sanity as sn
from equilibrium_analysis import phase4a_tune as pt
from equilibrium_analysis import phase4b_measure as meas
from equilibrium_analysis import seeds as seedrange
from equilibrium_analysis.phase2_sanity import InputError, SeedData
from equilibrium_analysis.phase3_sanity import Trades

# ======================================================================================
# Constants fixed by the thresholds file (the only place a number is written)
# ======================================================================================

# Seeds
GATE_BLOCKS = {"1": (51_000, 51_199), "1r": (51_200, 51_399)}
REPLICATE_BLOCK = (1_300, 1_399)
PLUMBING_BLOCK = (1_900, 1_999)
NEVER_BLOCK = (50_500, 50_999)
MODES = ("gate", "replicate", "plumbing")
TC10_4A_SEEDS = (50_300, 50_499)

# Arms and the focal seat
FULL_ARMS = ("D", "D0", "B10", "D-off")
SUMMARY_ARMS = ("B12",)
ARMS = (*FULL_ARMS, *SUMMARY_ARMS)
DEALER_ARMS = ("D", "D0", "D-off")
FOCAL_SEAT = 4
FOCAL_AGENT = FOCAL_SEAT + 1
MAKER_TYPES = ("fixed_spread_maker", "competitive_dealer")
DEALER_TYPE = "competitive_dealer"
INFORMED_TYPE = "informed_trader"
INERT_ENTRY = 10_000.0
INERT_EXIT = 0.0
B12_WIDTH = 12

# Expected canonical hashes (run_meta config_hash at 10,000 steps, configs at 2f36d34).
EXPECTED_HASHES = {
    "D": "f3a40d3b36b5422d",
    "D0": "a0cfe3fe091cf16a",
    "D-off": "1bfbef5906273592",
    "B10": "244d9613af5306e2",
    "B12": "3f92fb21b94cd0a8",
    "B10-off": "80c2aafb885e0ccd",
    "TC_10": "244d9613af5306e2",
}

# Windows, bootstrap, family
STEPS = 10_000
ALPHA_FAMILY = 0.05
GATED_M = 3
ALPHA = ALPHA_FAMILY / GATED_M
LOOK_HORIZON = 10
LOOK_FAMILY = 4
REPORT_LEVEL = pm.BOOTSTRAP_LEVEL

# The A-NULL instrument and the gated numbers
MEASURE_H = 10
MEASURE_W = 10
MEASURE_BURN_IN = 501
MEASURE_VOLUME_MEMORY = 1000.0
F_MAX = 2.0
A_NULL_BOUND = 0.5 / F_MAX
A_NULL_MAX_EXCLUDED_PERCENT = 1  # more than 1% of seeds
POWER_EXPECTED_HALF_WIDTH = 0.021
POWER_WRONG_HALF_WIDTH = 0.125
TIE_REL_TOL = 1e-9
LIMIT_SHARE_CONFOUND = 0.01
B10_NEAR_LIMIT = 990
SIGMA_PRIOR = 3.168

# Reported
TOO_GOOD_PNL = 28_038.0
DEALER_KEYS = (
    "floor_binding_share",
    "fallback_share",
    "limit_binding_share",
    "small_rival_share",
    "fractional_shift_share",
    "sigma_mean",
    "kappa_q05",
    "kappa_q50",
    "kappa_q95",
    "abs_shift_q05",
    "abs_shift_q50",
    "abs_shift_q95",
)

VOID_IDS = frozenset(
    {
        "CONS", "CONS-T", "BOOK", "MK4", "CAP", "INF-PX", "PAR", "ACCT",
        "DL-POST", "DL-INERT", "DL-FLOOR", "DL-EST", "DL-ANULL-TIE",
    }
)  # fmt: skip

# Preconditions in decisions.md
REQUIRED_HEADINGS = ("REPRO (phase 4b)", "Predictions (phase 4b)")
DECISIONS_PATH = Path(__file__).resolve().parents[3] / ".10x" / "decisions.md"

# Functions that compute a dealer-level statistic (the tests make them unreachable)
GATE_ONLY_FUNCTIONS = ("focal_seed", "look_items", "gated_items", "reported_items")
PLUMBING_FORBIDDEN = (*GATE_ONLY_FUNCTIONS, "look_total", "replicate_look")
REPLICATE_FORBIDDEN = GATE_ONLY_FUNCTIONS

READING_NOTES = (
    "The field is not an equilibrium: it is exploitable by about 28k in edge. Every result "
    "compares against the focal baseline B10, with B12 as a sensitivity row (carry-forward i).",
    "The dealer's `a` is a market-wide average over all aggressor volume, not conditioned on the "
    "depth it quotes at; D's own m_0 is reported against it (carry-forward iii).",
    "The observable markout lags V, so `a` is expected to understate the V-based adverse part "
    "(carry-forward iv); it is reported, not corrected.",
)


class SeedRangeError(InputError):
    """A seed set that the mode is not allowed to touch (the seed-range guard)."""


class GateError(InputError):
    """A run or a plumbing chain failed."""


@dataclass(frozen=True)
class Settings:
    """Gate constants. ``REAL`` holds the real ones; overriding is for unit tests only."""

    expected_hashes: Mapping[str, str] = field(default_factory=lambda: dict(EXPECTED_HASHES))
    # False only for plumbing at fewer than 10,000 steps: the hash includes the step count, so
    # the committed hashes cannot apply; each arm's hash must then be one value across seeds.
    check_hashes: bool = True
    steps: int = STEPS
    window_a: tuple[int, int] = ps.WINDOW_A
    window_b: tuple[int, int] = ps.WINDOW_B
    window_full: tuple[int, int] = ps.WINDOW_FULL
    n_resamples: int = pm.BOOTSTRAP_RESAMPLES
    too_good_pnl: float = TOO_GOOD_PNL
    tc10_seeds: tuple[int, int] = TC10_4A_SEEDS
    # Unit tests only: the exact seed sets in place of the real blocks (still inside them).
    gate_seeds: tuple[int, ...] | None = None
    replicate_seeds: tuple[int, ...] | None = None

    def p3(self) -> p3.Settings:
        return p3.Settings(
            steps=self.steps,
            window_a=self.window_a,
            window_b=self.window_b,
            window_full=self.window_full,
            min_seeds=2,
            n_resamples=self.n_resamples,
        )


REAL = Settings()
verdict_word = sn.verdict_word


def scaled_settings(steps: int) -> Settings:
    """Windows in proportion to the 10,000-step ones, for plumbing runs of fewer steps."""
    if steps == STEPS:
        return REAL
    tenth = max(1, steps // 10)
    return dataclasses.replace(
        REAL,
        check_hashes=False,
        steps=steps,
        window_a=(tenth + 1, max(tenth + 1, 2 * steps // 5)),
        window_b=(max(1, 7 * steps // 10 + 1), steps),
        window_full=(tenth + 1, steps),
    )


# ======================================================================================
# Guards
# ======================================================================================


def has_dealer(cfg: Mapping[str, Any]) -> bool:
    return any(seat.get("type") == DEALER_TYPE for seat in cfg.get("seats", []))


def check_seed_guard(
    mode: str,
    seeds: Sequence[int],
    settings: Settings = REAL,
    attempt: str = "1",
    void_fix: str | None = None,
) -> None:
    """Refuse any seed set the mode may not touch. Test seeds (1,000,000 and up) and
    50,500-50,999 are refused in every mode."""
    got = sorted(seeds)
    if mode not in MODES:
        raise SeedRangeError(f"unknown mode {mode!r}; expected one of {list(MODES)}")
    if not got:
        raise SeedRangeError(f"{mode}: no seeds")
    for s in got:
        if seedrange.is_test(s):
            raise SeedRangeError(f"{mode}: seed {s} is a test seed (>= {seedrange.TEST_FROM})")
        if NEVER_BLOCK[0] <= s <= NEVER_BLOCK[1]:
            raise SeedRangeError(f"{mode}: seed {s} is in {NEVER_BLOCK[0]}-{NEVER_BLOCK[1]}")
    if len(set(got)) != len(got):
        raise SeedRangeError(f"{mode}: repeated seeds")
    try:
        if mode == "gate":
            if attempt not in GATE_BLOCKS:
                raise SeedRangeError(f"unknown attempt {attempt!r}; expected {list(GATE_BLOCKS)}")
            if attempt == "1r" and not (void_fix and void_fix.strip()):
                raise SeedRangeError(
                    "gate attempt 1r (51,200-51,399) is the void rerun and needs --void-fix "
                    "<the decisions.md commit that records the void fix>"
                )
            lo, hi = GATE_BLOCKS[attempt]
            seedrange.check_range(got, [(lo, hi)], allow_reserved=True)
            want = list(settings.gate_seeds) if settings.gate_seeds else list(range(lo, hi + 1))
            _exact(mode, got, want)
        elif mode == "replicate":
            seedrange.check_range(got, [REPLICATE_BLOCK])
            lo, hi = REPLICATE_BLOCK
            want = (
                list(settings.replicate_seeds)
                if settings.replicate_seeds
                else list(range(lo, hi + 1))
            )
            _exact(mode, got, want)
        else:
            seedrange.check_range(got, [PLUMBING_BLOCK])
    except seedrange.SeedRangeError as exc:
        raise SeedRangeError(f"{mode}: {exc}") from None


def _exact(mode: str, got: list[int], want: list[int]) -> None:
    if sorted(want) != got:
        missing, extra = sorted(set(want) - set(got)), sorted(set(got) - set(want))
        raise SeedRangeError(
            f"{mode} needs exactly seeds {min(want)}-{max(want)} ({len(want)} seeds); found "
            f"{len(got)}, missing {len(missing)} {missing[:3]}, extra {len(extra)} {extra[:3]}"
        )


def check_config_use(
    cfg: Mapping[str, Any],
    mode: str,
    seeds: Sequence[int],
    settings: Settings = REAL,
    attempt: str = "1",
    void_fix: str | None = None,
) -> None:
    """A config with a dealer seat is accepted only in one of the three modes and its range."""
    try:
        check_seed_guard(mode, seeds, settings, attempt, void_fix)
    except SeedRangeError as exc:
        if has_dealer(cfg):
            raise SeedRangeError(f"a competitive_dealer config is refused here: {exc}") from None
        raise


def check_preconditions(path: Path | str = DECISIONS_PATH) -> None:
    """The gate refuses to run unless decisions.md has a heading for each record."""
    path = Path(path)
    try:
        text = path.read_text(encoding="utf-8")
    except OSError as exc:
        raise InputError(f"cannot read the decisions file {path}: {exc}") from None
    headings = [ln for ln in text.splitlines() if ln.lstrip().startswith("#")]
    missing = [h for h in REQUIRED_HEADINGS if not any(h in ln for ln in headings)]
    if missing:
        raise InputError(f"{path.name}: no heading for {missing}; the gate refuses to run")


# ======================================================================================
# Small, tested functions
# ======================================================================================


def tie_ok(x: float | None, y: float | None) -> bool:
    """DL-ANULL-TIE: both null, or ``|x - y| <= 1e-9 * max(1, |y|)``."""
    if x is None or y is None:
        return x is None and y is None
    return abs(x - y) <= TIE_REL_TOL * max(1.0, abs(y))


def t_quantile(p: float, df: float) -> float:
    """Student t quantile by the Cornish-Fisher expansion (Abramowitz and Stegun 26.7.5)."""
    if not df >= 10.0:
        raise ValueError(f"t quantile needs df >= 10, got {df}")
    z = NormalDist().inv_cdf(p)
    g1 = (z**3 + z) / 4
    g2 = (5 * z**5 + 16 * z**3 + 3 * z) / 96
    g3 = (3 * z**7 + 19 * z**5 + 17 * z**3 - 15 * z) / 384
    g4 = (79 * z**9 + 776 * z**7 + 1482 * z**5 - 1920 * z**3 - 945 * z) / 92160
    return z + g1 / df + g2 / df**2 + g3 / df**3 + g4 / df**4


def welch(a: np.ndarray, b: np.ndarray, level: float) -> tuple[float, float, float, float]:
    """Welch interval for mean(a) - mean(b): (estimate, low, high, df)."""
    va, vb = float(np.var(a, ddof=1)) / a.size, float(np.var(b, ddof=1)) / b.size
    se2 = va + vb
    est = float(np.mean(a) - np.mean(b))
    if not se2 > 0.0:
        return est, est, est, float(a.size + b.size - 2)
    df = se2**2 / (va**2 / (a.size - 1) + vb**2 / (b.size - 1))
    half = t_quantile((1.0 + level) / 2.0, df) * math.sqrt(se2)
    return est, est - half, est + half, df


def mean_sq_inventory(q: np.ndarray, window: tuple[int, int]) -> float:
    """Mean of ``q_t^2`` over the window (inclusive steps), ``q`` the end-of-step inventory."""
    w = np.asarray(q, dtype=float)[sn._slice(window)]
    return float(np.mean(w * w))


def window_volume(cum: np.ndarray, window: tuple[int, int]) -> float:
    """Traded shares in the window from the cumulative volume at the end of each step."""
    lo, hi = window
    before = float(cum[lo - 2]) if lo > 1 else 0.0
    return float(cum[hi - 1]) - before


def too_good_triggers(d_pnl: float, d_edge: float, adverse: float, settings: Settings) -> list[str]:
    out = []
    if d_pnl > settings.too_good_pnl:
        out.append("pnl_fund")
    if d_edge > settings.too_good_pnl:
        out.append("edge")
    if not adverse < 0.0:
        out.append("adverse")
    return out


# ======================================================================================
# Bounds and items
# ======================================================================================


def _bound_item(
    id_: str,
    config: str,
    unit: str,
    statistic: str,
    threshold: str,
    b: pm.Boot,
    passed: Callable[[float], bool],
    *,
    note: str = "",
    detail: dict[str, Any] | None = None,
) -> sn.Item:
    if b.unevaluable:
        return sn.Item(
            id_, config, statistic, threshold, "unevaluable", True, unit,
            note="; ".join(x for x in (note, "not evaluable (undefined or too many dropped)") if x),
            detail={**(detail or {}), "dropped": b.dropped},
        )  # fmt: skip
    return sn.Item(
        id_, config, statistic, threshold, "pass" if passed(b.high) else "fail", True, unit,
        estimate=b.estimate, low=None, high=b.high, level=1.0 - ALPHA, note=note,
        detail={**(detail or {}), "dropped": b.dropped, "half_width": b.high - b.estimate},
    )  # fmt: skip


def one_sided(arrays: Sequence[np.ndarray], settings: Settings) -> pm.Boot:
    """Bootstrap of the mean (of a difference for two arrays) at level 1 - 2 alpha; its upper end
    is the (1 - alpha) quantile of the resampled means."""
    level = 1.0 - 2.0 * ALPHA
    if len(arrays) == 1:
        return pm.mean_ci(arrays[0], level=level, n_resamples=settings.n_resamples)
    return pm.mean_diff_ci(arrays[0], arrays[1], level=level, n_resamples=settings.n_resamples)


def paired_bound_item(
    id_: str,
    config: str,
    unit: str,
    statistic: str,
    threshold: str,
    a: np.ndarray,
    b: np.ndarray,
    settings: Settings,
    *,
    note: str = "",
) -> sn.Item:
    """A paired one-sided item: the upper bound of mean(a - b) must be below 0."""
    return _bound_item(
        id_, config, unit, statistic, threshold, one_sided([a, b], settings),
        lambda high: high < 0.0, note=note,
    )  # fmt: skip


def a_null_item(values: Sequence[float | None], settings: Settings) -> sn.Item:
    """A-NULL from the per-seed statistics of D-off (None: no observation after burn-in)."""
    keep = np.array([v for v in values if v is not None], dtype=float)
    n = len(values)
    excluded = n - keep.size
    statistic = (
        "across-seed mean of the raw volume-weighted mean of the observations with t >= 501 and "
        "t + h <= T (set a, burnin sums), D-off"
    )
    threshold = f"one-sided upper bound <= {A_NULL_BOUND:g} ticks (0.5 / f_max, f_max = {F_MAX:g})"
    if excluded * 100 > A_NULL_MAX_EXCLUDED_PERCENT * n or keep.size < 2:
        return sn.Item(
            "A-NULL", "D-off", statistic, threshold, "unevaluable", True, "ticks",
            note=f"not evaluable: {excluded} of {n} seeds have no observation after burn-in "
            "(more than 1%)", detail={"excluded": excluded},
        )  # fmt: skip
    b = one_sided([keep], settings)
    notes = [f"{excluded} seed(s) excluded (no observation after burn-in)"]
    if not b.unevaluable:
        half = b.high - b.estimate
        notes.append(f"achieved half-width {half:.4g} (expected about {POWER_EXPECTED_HALF_WIDTH})")
        if half > POWER_WRONG_HALF_WIDTH:
            notes.append(
                f"the half-width exceeds {POWER_WRONG_HALF_WIDTH}: the power estimate was wrong"
            )
    return _bound_item(
        "A-NULL", "D-off", "ticks", statistic, threshold, b, lambda high: high <= A_NULL_BOUND,
        note="; ".join(notes), detail={"excluded": excluded},
    )  # fmt: skip


def _ci(values: np.ndarray, settings: Settings) -> pm.Boot:
    return pm.mean_ci(values, level=REPORT_LEVEL, n_resamples=settings.n_resamples)


def _boot_item(
    id_: str, config: str, unit: str, statistic: str, b: pm.Boot, *, note: str = "",
    detail: dict[str, Any] | None = None,
) -> sn.Item:  # fmt: skip
    item = sn._info(id_, config, unit, statistic, b, note=note)
    item.detail = {**(detail or {}), "dropped": b.dropped}
    return item


# ======================================================================================
# Manifest
# ======================================================================================


@dataclass(frozen=True)
class ArmEntry:
    label: str
    dir: Path | None
    config: Path | None
    measure: Path | None


@dataclass(frozen=True)
class Manifest:
    entries: dict[str, ArmEntry]


def load_manifest(path: str | Path) -> Manifest:
    path = Path(path)
    try:
        doc = json.loads(path.read_text(encoding="utf-8"))
        raw = doc["arms"]
    except (OSError, ValueError, KeyError, TypeError) as exc:
        raise InputError(f"cannot read manifest {path}: {exc!r}") from None
    base = path.parent

    def p(value: Any) -> Path | None:
        if not value:
            return None
        q = Path(value)
        return q if q.is_absolute() else base / q

    entries = {}
    for label, e in raw.items():
        entries[label] = ArmEntry(label, p(e.get("dir")), p(e.get("config")), p(e.get("measure")))
    return Manifest(entries)


def check_hash_table(settings: Settings) -> None:
    table = settings.expected_hashes
    missing = [k for k in ("D", "D0", "D-off", "B10", "B12", "B10-off", "TC_10") if k not in table]
    if missing:
        raise InputError(f"the expected-hash table lacks {missing}")
    if table["B10"] != table["TC_10"]:
        raise InputError("B10's expected hash differs from TC_10's")


# ======================================================================================
# Input checks
# ======================================================================================

Scan = list[tuple[int, Path, dict[str, Any]]]


def _strip(cfg: Mapping[str, Any]) -> dict[str, Any]:
    out = copy.deepcopy(dict(cfg))
    run = out.get("run")
    if isinstance(run, dict):
        run.pop("seed", None)
        run.pop("steps", None)
    return out


def _read_cfg(path: Path | None, label: str) -> dict[str, Any]:
    if path is None:
        raise InputError(f"{label}: the manifest has no committed config")
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise InputError(f"{label}: cannot read the committed config {path}: {exc}") from None


def _seat_diff(a: Mapping[str, Any], b: Mapping[str, Any]) -> list[int]:
    sa, sb = a.get("seats", []), b.get("seats", [])
    if len(sa) != len(sb):
        return list(range(max(len(sa), len(sb))))
    return [i for i, (x, y) in enumerate(zip(sa, sb, strict=True)) if x != y]


def _rest_equal(a: Mapping[str, Any], b: Mapping[str, Any]) -> bool:
    return {k: v for k, v in _strip(a).items() if k != "seats"} == {
        k: v for k, v in _strip(b).items() if k != "seats"
    }


def _changed_keys(x: Mapping[str, Any], y: Mapping[str, Any]) -> set[str]:
    return {k for k in set(x) | set(y) if x.get(k) != y.get(k)}


def cross_problems(cfgs: Mapping[str, Mapping[str, Any]]) -> list[str]:
    """The cross-arm rules of the thresholds file, on the committed configs (``B10-off`` too)."""
    out: list[str] = []

    def only_focal(a: str, b: str) -> None:
        if (
            a in cfgs
            and b in cfgs
            and not (_rest_equal(cfgs[a], cfgs[b]) and _seat_diff(cfgs[a], cfgs[b]) == [FOCAL_SEAT])
        ):
            out.append(f"{a} differs from {b} in more than the focal seat (index {FOCAL_SEAT})")

    only_focal("D", "B10")
    only_focal("D0", "B10")
    only_focal("D-off", "B10-off")
    if "D" in cfgs and "D0" in cfgs:
        if _rest_equal(cfgs["D"], cfgs["D0"]) and _seat_diff(cfgs["D"], cfgs["D0"]) == [FOCAL_SEAT]:
            keys = _changed_keys(cfgs["D"]["seats"][FOCAL_SEAT], cfgs["D0"]["seats"][FOCAL_SEAT])
            if keys != {"skew_multiplier"}:
                out.append(f"D0 differs from D in {sorted(keys)}, not only skew_multiplier")
        else:
            out.append("D0 differs from D in more than skew_multiplier")
        if "D0" in cfgs and cfgs["D0"]["seats"][FOCAL_SEAT].get("skew_multiplier") != 0:
            out.append("D0 skew_multiplier is not 0")
    if "D" in cfgs and "D-off" in cfgs:
        d, off = cfgs["D"], cfgs["D-off"]
        diff = _seat_diff(d, off)
        informed = [i for i, s in enumerate(d.get("seats", [])) if s.get("type") == INFORMED_TYPE]
        ok = _rest_equal(d, off) and bool(diff) and set(diff) <= set(informed)
        if ok:
            for i in informed:
                a, b = d["seats"][i], off["seats"][i]
                if _changed_keys(a, b) - {"entry_threshold_ticks", "exit_threshold_ticks"} or (
                    b.get("entry_threshold_ticks") != INERT_ENTRY
                    or b.get("exit_threshold_ticks") != INERT_EXIT
                ):
                    ok = False
        if not ok:
            out.append(
                "D-off differs from D in more than the informed seats' entry_threshold_ticks = "
                f"{INERT_ENTRY:g} and exit_threshold_ticks = {INERT_EXIT:g}"
            )
    if "B12" in cfgs and "B10" in cfgs:
        b12, b10 = cfgs["B12"], cfgs["B10"]
        if not (_rest_equal(b12, b10) and _seat_diff(b12, b10) == [FOCAL_SEAT]):
            out.append("B12 differs from B10 in more than the focal seat")
        elif (
            _changed_keys(b12["seats"][FOCAL_SEAT], b10["seats"][FOCAL_SEAT])
            != {"half_spread_ticks"}
            or b12["seats"][FOCAL_SEAT].get("half_spread_ticks") != B12_WIDTH
        ):
            out.append(f"B12 focal half_spread_ticks is not {B12_WIDTH} (the only change)")
    return out


def dealer_diag(meta: Mapping[str, Any]) -> dict[str, Any] | None:
    """The one ``dealers`` entry of the focal seat, or None."""
    d = meta.get("dealers")
    if not isinstance(d, list) or len(d) != 1 or not isinstance(d[0], dict):
        return None
    return d[0] if d[0].get("agent_id") == FOCAL_AGENT else None


def input_problems(label: str, scan: Scan, entry: ArmEntry, settings: Settings) -> list[str]:
    problems: list[str] = []
    metas = [m for _, _, m in scan]
    want_hash = settings.expected_hashes[label]
    hashes = sorted({str(m.get("config_hash")) for m in metas})
    if len(hashes) != 1 or (settings.check_hashes and hashes != [want_hash]):
        problems.append(f"{label}: config_hash {hashes} != the expected hash {want_hash!r}")
    if any(m.get("steps_requested") != settings.steps for m in metas):
        problems.append(f"{label}: steps_requested is not {settings.steps} in every seed")
    want_log = "summary" if label in SUMMARY_ARMS else "full"
    bad_log = sorted({str(m.get("log")) for m in metas if m.get("log") != want_log})
    if bad_log:
        problems.append(f"{label}: run with --log {bad_log}, the gate needs --log {want_log}")
    for _, _, m in scan:
        if label in DEALER_ARMS and dealer_diag(m) is None:
            problems.append(f"seed {m.get('seed')}: {label} has no dealers object for agent 5")
            break
        if label not in DEALER_ARMS and "dealers" in m:
            problems.append(f"{label}: run_meta has a dealers object, which only dealer arms get")
            break
    want_type = DEALER_TYPE if label in DEALER_ARMS else "fixed_spread_maker"
    try:
        committed = _read_cfg(entry.config, label)
    except InputError as exc:
        return [*problems, str(exc)]
    if committed["seats"][FOCAL_SEAT].get("type") != want_type:
        problems.append(f"{label}: the focal seat (index {FOCAL_SEAT}) is not a {want_type}")
    if not problems and any(_strip(m["config"]) != _strip(committed) for m in metas):
        problems.append(f"{label}: run_meta config differs from the committed config file")
    return problems


# ======================================================================================
# Reading the runner's files
# ======================================================================================


def _slice(bounds: tuple[int, int]) -> slice:
    return sn._slice(bounds)


def look_total(data: SeedData, trades: Trades) -> float:
    """LOOK's per-seed total for the focal seat: ``sum s q (V_{t+10} - V_t)`` over its fills with
    ``t + 10 <= T``."""
    v = pm.v_path(sn._opening(data.meta), data.market["fundamental"])
    return pm.post_fill_move(pm.agent_fills(trades, FOCAL_AGENT), v, LOOK_HORIZON)[0]


@dataclass
class FocalSeed:
    """One focal seat in one seed: the numbers only the gate computes."""

    seed: int
    look: float
    msq: float
    near_limit: float
    runner_msq: float
    pnl_fund: float
    edge: float
    inventory_fund: float
    volume: float  # window volume (steps 1,001-10,000)
    maker_volume: float
    m0_num: float
    m0_den: float
    spread: float
    adverse: float
    dec_den: float
    dealer: dict[str, Any] | None


@dataclass
class FullArm:
    label: str
    seeds: list[int]
    metas: list[dict[str, Any]]
    summaries: list[p3.Summary]
    thin: list[SeedData]
    book_bad: list[tuple[int, int]]
    acct: dict[int, list[str]]
    post: dict[int, int]
    inert: dict[int, list[int]]
    incomplete: list[int]
    gate: list[FocalSeed]


@dataclass
class SummaryArm:
    label: str
    seeds: list[int]
    metas: list[dict[str, Any]]
    mk4: list[str]
    acct: list[str]
    cons_t: list[str]
    pnl: np.ndarray
    edge: np.ndarray
    inventory_fund: np.ndarray
    runner_msq: np.ndarray
    volume: np.ndarray
    maker_volume: np.ndarray


def _maker_agents(meta: Mapping[str, Any]) -> list[int]:
    return [s.agent for s in p3.seats_of(dict(meta)) if s.type in MAKER_TYPES]


def focal_seed(
    data: SeedData, trades: Trades, rows: Sequence[Mapping[str, float]], settings: Settings
) -> FocalSeed:
    """Every dealer-level number of one complete full-log seed (gate only)."""
    meta = data.meta
    opening = sn._opening(meta)
    v = pm.v_path(opening, data.market["fundamental"])
    ref = data.market["reference_price"]
    f = pm.agent_fills(trades, FOCAL_AGENT)
    q = data.inventory[:, FOCAL_AGENT].astype(float)
    win = _slice(settings.window_full)
    where = f"seed {data.seed}"
    row = sn._row(rows, FOCAL_AGENT, where)
    makers = _maker_agents(meta)
    m0 = pm.markout_parts(f, v, 0)
    dec = pm.decomposition_parts(f, v, ref, opening)
    return FocalSeed(
        seed=data.seed,
        look=look_total(data, trades),
        msq=mean_sq_inventory(q, settings.window_full),
        near_limit=float(np.mean(np.abs(q[win]) > B10_NEAR_LIMIT)),
        runner_msq=float(row["mean_sq_inventory"]),
        pnl_fund=float(row["final_pnl_fund"]),
        edge=float(row["edge_fund"]),
        inventory_fund=float(row["inventory_fund"]),
        volume=window_volume(data.volume[:, FOCAL_AGENT], settings.window_full),
        maker_volume=sum(window_volume(data.volume[:, a], settings.window_full) for a in makers),
        m0_num=m0.num,
        m0_den=m0.den,
        spread=dec.spread,
        adverse=dec.adverse,
        dec_den=dec.den,
        dealer=dealer_diag(meta),
    )


def acct_problems_seed(
    data: SeedData, trades: Trades, rows: Sequence[Mapping[str, float]]
) -> list[str]:
    """ACCT, all parts, with the dealer counted as a maker in the Python E tie."""
    problems = pm.acct_problems_summary(rows, data.seed)
    v = pm.v_path(sn._opening(data.meta), data.market["fundamental"])
    for agent in _maker_agents(data.meta):
        r = sn._row(rows, agent, f"seed {data.seed}")
        problems += pm.acct_problems_full(
            pm.agent_fills(trades, agent),
            v,
            data.inventory[:, agent].astype(float),
            final_cash=float(data.cash[-1, agent]),
            final_pnl_fund=float(data.pnl_fund[-1, agent]),
            runner_edge=float(r["edge_fund"]),
            runner_inventory=float(r["inventory_fund"]),
            label=f"seed {data.seed} agent {agent}",
        )
    return problems


def reduce_full_arm(
    label: str, scan: Scan, settings: Settings, *, gate: bool, keep_thin: bool
) -> FullArm:
    """Stream one full-log arm: integrity reductions always; the dealer-level numbers only when
    ``gate`` (plumbing passes False and never reaches ``focal_seed``)."""
    p3s = settings.p3()
    all_rows = sn.read_summary(scan[0][1].parent)
    out = FullArm(label, [], [], [], [], [], {}, {}, {}, [], [])
    for data, trades, parents in p3._items(scan):
        seed = data.seed
        if seed not in all_rows:
            raise InputError(f"{label}: summary.csv has no rows for seed {seed}")
        rows = all_rows[seed]
        sn.check_summary_steps(label, seed, rows, data.meta)
        out.seeds.append(seed)
        out.metas.append(data.meta)
        s = pr.summarize_roles(data, trades, parents, p3s)
        if keep_thin and s.thin is not None:
            out.thin.append(s.thin)
        s.thin = None
        out.summaries.append(s)
        out.book_bad += pr.check_book([data], label).detail["violations"]
        if label in DEALER_ARMS:
            out.post[seed] = int(np.sum(trades.incoming == FOCAL_AGENT))
        if label == "D-off":
            informed = [x.agent for x in p3.seats_of(data.meta) if x.type == INFORMED_TYPE]
            out.inert[seed] = [int(data.fills[-1, a]) for a in informed[:3]]
        complete = (
            data.n_steps == settings.steps and data.meta.get("steps_completed") == settings.steps
        )
        if not complete:
            out.incomplete.append(seed)
            out.acct[seed] = pm.acct_problems_summary(rows, seed)
            continue
        out.acct[seed] = acct_problems_seed(data, trades, rows)
        if gate:
            out.gate.append(focal_seed(data, trades, rows, settings))
    return out


def reduce_summary_arm(label: str, scan: Scan, settings: Settings) -> SummaryArm:
    """A summary-log arm: MK4, CONS-T, ACCT's runner parts, and the focal row's numbers."""
    rows = sn.read_summary(scan[0][1].parent)
    mk4: list[str] = []
    acct: list[str] = []
    cons_t: list[str] = []
    cols: dict[str, list[float]] = {k: [] for k in ("pnl", "edge", "inv", "msq", "vol", "mvol")}
    for seed, _, meta in scan:
        if seed not in rows:
            raise InputError(f"{label}: summary.csv has no rows for seed {seed}")
        sn.check_summary_steps(label, seed, rows[seed], meta)
        mk4 += pt.mk4_problems(meta, seed)
        acct += pm.acct_problems_summary(rows[seed], seed)
        for column in ("final_inventory", "final_cash"):
            total = sum(r[column] for r in rows[seed])
            if total != 0.0:
                cons_t.append(f"seed {seed}: {column} sums to {total:g}, not 0")
        r = sn._row(rows[seed], FOCAL_AGENT, f"{label} seed {seed}")
        cols["pnl"].append(r["final_pnl_fund"])
        cols["edge"].append(r["edge_fund"])
        cols["inv"].append(r["inventory_fund"])
        cols["msq"].append(r["mean_sq_inventory"])
        cols["vol"].append(r["volume"])
        cols["mvol"].append(
            sum(sn._row(rows[seed], a, label)["volume"] for a in _maker_agents(meta))
        )
    return SummaryArm(
        label,
        [s for s, _, _ in scan],
        [m for _, _, m in scan],
        mk4,
        acct,
        cons_t,
        np.array(cols["pnl"]),
        np.array(cols["edge"]),
        np.array(cols["inv"]),
        np.array(cols["msq"]),
        np.array(cols["vol"]),
        np.array(cols["mvol"]),
    )


# ======================================================================================
# The A-NULL instrument's output
# ======================================================================================


def read_measure_lines(
    path: Path | None, label: str, seeds: Sequence[int], settings: Settings
) -> dict[int, dict[str, Any]]:
    """The ``dealer_tools measure`` lines of one arm, checked against the arm."""
    if path is None:
        raise InputError(f"{label}: the manifest has no measure output")
    try:
        lines = [json.loads(x) for x in Path(path).read_text(encoding="utf-8").splitlines() if x]
    except (OSError, ValueError) as exc:
        raise InputError(f"{label}: cannot read the measure output {path}: {exc}") from None
    got = sorted(int(x["seed"]) for x in lines)
    if got != sorted(seeds):
        raise InputError(f"{label}: the measure output's seeds differ from the arm's seeds")
    seen = {str(x.get("config_hash")) for x in lines}
    want = {
        "h": MEASURE_H,
        "w": MEASURE_W,
        "burn_in_from": MEASURE_BURN_IN,
        "volume_memory": MEASURE_VOLUME_MEMORY,
        "steps": settings.steps,
        "config_hash": settings.expected_hashes[label] if settings.check_hashes else seen.pop(),
    }
    for x in lines:
        for key, value in want.items():
            if x.get(key) != value:
                if key == "config_hash":
                    raise InputError(
                        f"{label} seed {x['seed']}: measure config_hash {x.get(key)!r} is not "
                        f"the expected hash {value!r}"
                    )
                raise InputError(
                    f"{label} seed {x['seed']}: measure recorded {key} = {x.get(key)!r}, "
                    f"not {value!r}"
                )
    return {int(x["seed"]): x for x in lines}


def _a_ratio(block: Mapping[str, float], prefix: str = "burnin_") -> float | None:
    shares = block[f"{prefix}sum_shares"]
    return None if not shares > 0.0 else block[f"{prefix}sum_value_shares"] / shares


# ======================================================================================
# Integrity items
# ======================================================================================


def _problem_item(
    id_: str,
    config: str,
    statistic: str,
    threshold: str,
    by_seed: Mapping[int, list[str]],
    n: int,
    *,
    counts_only: bool,
) -> sn.Item:
    bad = [p for ps_ in by_seed.values() for p in ps_]
    failing = sum(1 for v in by_seed.values() if v)
    if counts_only:
        return sn.Item(
            id_, config, statistic, threshold, "pass" if not failing else "fail", True,
            note=f"{n - failing} seeds pass, {failing} fail",
        )  # fmt: skip
    return sn._count_item(id_, config, statistic, threshold, bad)


def plumbing_core_items(arm: FullArm) -> list[sn.Item]:
    n = len(arm.seeds)
    label = arm.label
    by: dict[str, dict[int, list[str]]] = {k: {} for k in ("CONS", "MK4", "CAP", "INF-PX", "PAR")}
    has_inst = False
    for s in arm.summaries:
        by["CONS"][s.seed] = [str(x) for x in s.cons_bad]
        by["MK4"][s.seed] = list(s.mk4_problems)
        by["CAP"][s.seed] = list(s.cap_problems)
        by["INF-PX"][s.seed] = list(s.infpx_problems)
        by["PAR"][s.seed] = list(s.par_problems)
        has_inst = has_inst or bool(pr.roles_of(s.meta).institutional)
    book: dict[int, list[str]] = {s: [] for s in arm.seeds}
    for seed, step in arm.book_bad:
        book[seed].append(f"step {step}")
    spec = [
        ("CONS", "inventories and cash sum to 0 at every step"),
        ("BOOK", "steps with best_bid >= best_ask when both exist"),
        ("MK4", "status, steps completed and expected-zero counters"),
        ("CAP", "informed |inventory| above inventory_cap"),
        ("INF-PX", "informed trades outside s +/- exit"),
    ]
    out = []
    for id_, text in spec:
        out.append(
            _problem_item(
                id_,
                label,
                text,
                "every seed",
                book if id_ == "BOOK" else by[id_],
                n,
                counts_only=True,
            )
        )
    if has_inst:
        out.append(
            _problem_item("PAR", label, "parent identity and schedule", "every seed", by["PAR"],
                          n, counts_only=True)
        )  # fmt: skip
    out.append(
        _problem_item("ACCT", label, "accounting identities", "every seed", arm.acct, n,
                      counts_only=True)
    )  # fmt: skip
    return out


def dealer_items(
    arm: FullArm,
    measure: Mapping[int, Mapping[str, Any]] | None,
    *,
    counts_only: bool,
) -> list[sn.Item]:
    """DL-POST, DL-FLOOR, DL-EST, DL-INERT (D-off) and DL-ANULL-TIE for one dealer arm."""
    label = arm.label
    n = len(arm.seeds)
    items: list[sn.Item] = []
    post = {s: ([f"{c} trades with the dealer as incoming agent"] if c else [])
            for s, c in arm.post.items()}  # fmt: skip
    items.append(
        _problem_item("DL-POST", label, "trades.csv rows whose incoming agent is the dealer",
                      "0 in every seed", post, n, counts_only=counts_only)
    )  # fmt: skip
    floor: dict[int, list[str]] = {}
    est: dict[int, list[str]] = {}
    for seed, meta in zip(arm.seeds, arm.metas, strict=True):
        d = dealer_diag(meta)
        if d is None:
            floor[seed] = [f"seed {seed}: no dealers object"]
            est[seed] = [f"seed {seed}: no dealers object"]
            continue
        floor[seed] = [
            f"seed {seed}: {k} = {d.get(k)}"
            for k in ("floor_violations", "builder_violations")
            if d.get(k) != 0
        ]
        est[seed] = [] if d.get("estimators_consistent") is True else [f"seed {seed}: false"]
    items.append(
        _problem_item("DL-FLOOR", label, "floor_violations and builder_violations",
                      "0 in every seed", floor, n, counts_only=counts_only)
    )  # fmt: skip
    items.append(
        _problem_item("DL-EST", label, "estimators_consistent", "true in every seed", est, n,
                      counts_only=counts_only)
    )  # fmt: skip
    if label == "D-off":
        inert = {s: [f"seat fills {v}"] if any(v) else [] for s, v in arm.inert.items()}
        items.append(
            _problem_item("DL-INERT", label, "fills of the inert informed seats (indices 0-2) at T",
                          "0 in every seed", inert, n, counts_only=counts_only)
        )  # fmt: skip
    if measure is not None:
        tie: dict[int, list[str]] = {}
        for seed, meta in zip(arm.seeds, arm.metas, strict=True):
            d = dealer_diag(meta)
            x = _a_ratio(measure[seed]["a_dealer_timing"])
            y = None if d is None else d.get("raw_markout_mean_after_burnin")
            tie[seed] = [] if tie_ok(x, y) else [f"seed {seed}: tool {x!r} != run_meta {y!r}"]
        text = (
            "dealer timing tie (pass/fail counts only)"
            if counts_only
            else "a_dealer_timing sums of dealer_tools measure against run_meta "
            "raw_markout_mean_after_burnin"
        )
        items.append(
            _problem_item("DL-ANULL-TIE", label, text,
                          "both null or within 1e-9 relative, every seed", tie, n,
                          counts_only=counts_only)
        )  # fmt: skip
    return items


def cross_item(arm: FullArm, items: Sequence[sn.Item]) -> sn.Item:
    ok = all(i.status == "pass" for i in items if i.config == arm.label and i.id in ("MK4", "BOOK"))
    return sn.Item(
        "DL-CROSS", arm.label, "implied by MK4 (maker_marketable = 0) and BOOK: their conjunction",
        "MK4 and BOOK pass", "pass" if ok else "fail", True,
    )  # fmt: skip


def look_items(arms: Mapping[str, FullArm], settings: Settings) -> list[sn.Item]:
    """LOOK per focal seat (k = 4): a CI that excludes 0 is a flag for the replication rule."""
    level = sn.bonferroni(LOOK_FAMILY)
    out: list[sn.Item] = []
    for label in FULL_ARMS:
        totals = np.array([x.look for x in arms[label].gate])
        b = pm.mean_ci(totals, level=level, n_resamples=settings.n_resamples)
        item = sn._interval_item(
            "LOOK", label, f"{label} focal seat",
            f"mean over seeds of sum s q (V_t+{LOOK_HORIZON} - V_t) over the focal seat's fills",
            f"CI (Bonferroni k = {LOOK_FAMILY}) contains 0", b,
            "pass" if (not b.unevaluable and b.low <= 0.0 <= b.high) else "fail",
        )  # fmt: skip
        if item.status == "fail" and not b.unevaluable:
            item.status = "flagged"
            item.flag = sn.Flag("LOOK", label, FOCAL_SEAT, "above" if b.low > 0.0 else "below")
        out.append(item)
    return out


# ======================================================================================
# Gated family and reported items
# ======================================================================================


def _vol_share(focals: Sequence[FocalSeed]) -> np.ndarray:
    return np.array([f.volume / f.maker_volume for f in focals if f.maker_volume > 0.0])


def gated_items(
    arms: Mapping[str, FullArm], a_values: Sequence[float | None], settings: Settings
) -> list[sn.Item]:
    d, d0, b10 = (np.array([x.msq for x in arms[k].gate]) for k in ("D", "D0", "B10"))
    skew = paired_bound_item(
        "INV-SKEW", "D - D0", "shares^2",
        "per seed mean_sq_inventory of the focal seat (steps 1,001-10,000), D minus D0",
        "one-sided upper bound < 0", d, d0, settings,
    )  # fmt: skip
    vs_d, vs_b = _vol_share(arms["D"].gate), _vol_share(arms["B10"].gate)
    sd, sb = _ci(vs_d, settings), _ci(vs_b, settings)
    limit = float(np.mean([x.dealer["limit_binding_share"] for x in arms["D"].gate if x.dealer]))
    near = float(np.mean([x.near_limit for x in arms["B10"].gate]))
    notes = [
        f"volume share D {sd.estimate:.4f} [{sd.low:.4f}, {sd.high:.4f}], "
        f"B10 {sb.estimate:.4f} [{sb.low:.4f}, {sb.high:.4f}]",
        f"D limit_binding_share {limit:.4f}",
        f"B10 near-limit share (|q| > {B10_NEAR_LIMIT}) {near:.4f}",
    ]
    base_item = paired_bound_item(
        "INV-BASE", "D - B10", "shares^2",
        "per seed mean_sq_inventory of the focal seat (steps 1,001-10,000), D minus B10",
        "one-sided upper bound < 0", d, b10, settings, note="; ".join(notes),
    )  # fmt: skip
    if base_item.status == "pass":
        if sd.estimate < sb.estimate:
            base_item.note += "; consistent with Ho-Stoll, confounded by lower volume"
        if limit > LIMIT_SHARE_CONFOUND:
            base_item.note += "; confounded by the inventory limit"
    elif base_item.status == "fail" and skew.status == "pass":
        base_item.note += "; INV-BASE fails while INV-SKEW passes: reported as found"
    out = [skew, base_item, a_null_item(a_values, settings)]
    for name, arm in (("INV-SKEW-RUNNER", "D0"), ("INV-BASE-RUNNER", "B10")):
        r_d = np.array([x.runner_msq for x in arms["D"].gate])
        r_o = np.array([x.runner_msq for x in arms[arm].gate])
        b = pm.mean_diff_ci(r_d, r_o, level=REPORT_LEVEL, n_resamples=settings.n_resamples)
        out.append(
            _boot_item(
                name, f"D - {arm}", "shares^2",
                "runner summary.csv mean_sq_inventory (every step), same contrast, not gated", b,
            )
        )  # fmt: skip
    return out


def _focal_arrays(arm: FullArm | SummaryArm) -> dict[str, np.ndarray]:
    if isinstance(arm, SummaryArm):
        return {"pnl_fund": arm.pnl, "E": arm.edge, "inventory_fund": arm.inventory_fund}
    return {
        "pnl_fund": np.array([x.pnl_fund for x in arm.gate]),
        "E": np.array([x.edge for x in arm.gate]),
        "inventory_fund": np.array([x.inventory_fund for x in arm.gate]),
    }


def load_tc10(path: Path | str | None, gate_seeds: Sequence[int], settings: Settings):
    """4a's per-seed (pnl_fund, E) of TC(10)'s focal seat, or a reason it is unavailable."""
    if path is None:
        return None, "no path to 4a's per-seed values was given"
    p = Path(path)
    directory = p.parent if p.is_file() else p
    try:
        rows = sn.read_summary(directory)
    except InputError as exc:
        return None, str(exc)
    want = list(range(settings.tc10_seeds[0], settings.tc10_seeds[1] + 1))
    if sorted(rows) != want:
        return None, f"the file does not hold exactly seeds {want[0]}-{want[-1]}"
    if set(want) & set(gate_seeds):
        return None, "4a's seeds overlap the attempt's seeds (the row must be unpaired)"
    try:
        vals = [sn._row(rows[s], FOCAL_AGENT, f"4a seed {s}") for s in want]
    except InputError as exc:
        return None, str(exc)
    return (
        np.array([v["final_pnl_fund"] for v in vals]),
        np.array([v["edge_fund"] for v in vals]),
    ), ""


def reported_items(
    arms: Mapping[str, FullArm],
    b12: SummaryArm,
    measure: Mapping[str, Mapping[int, Mapping[str, Any]]],
    tc10: Path | str | None,
    settings: Settings,
) -> tuple[list[sn.Item], list[str], bool]:
    """Every reported-only item. Returns the items, the too-good triggers and the Welch flag."""
    out: list[sn.Item] = []
    focal = {k: _focal_arrays(v) for k, v in arms.items()}
    focal["B12"] = _focal_arrays(b12)
    # levels and differences
    for label in (*FULL_ARMS, "B12"):
        for unit in ("pnl_fund", "E"):
            out.append(
                _boot_item("PNL-LEVEL", label, unit, f"mean over seeds of the focal seat's {unit}",
                           _ci(focal[label][unit], settings))
            )  # fmt: skip
    diffs: dict[tuple[str, str], pm.Boot] = {}
    for other in ("B10", "B12"):
        for unit in ("pnl_fund", "E"):
            b = pm.mean_diff_ci(
                focal["D"][unit], focal[other][unit], level=REPORT_LEVEL,
                n_resamples=settings.n_resamples,
            )  # fmt: skip
            diffs[(other, unit)] = b
            out.append(
                _boot_item("PNL-DIFF", f"D - {other}", unit,
                           f"paired mean over seeds of D minus {other}, focal seat, {unit}", b)
            )  # fmt: skip
    # decomposition, m_0
    d_seeds = arms["D"].gate
    num = np.array([x.m0_num for x in d_seeds])
    den = np.array([x.m0_den for x in d_seeds])
    sp = np.array([x.spread for x in d_seeds])
    ad = np.array([x.adverse for x in d_seeds])
    dd = np.array([x.dec_den for x in d_seeds])
    kw = {"level": REPORT_LEVEL, "n_resamples": settings.n_resamples}
    m0 = pm.pooled_ratio_ci(num, den, **kw)
    b_sp, b_ad = pm.pooled_ratio_ci(sp, dd, **kw), pm.pooled_ratio_ci(ad, dd, **kw)
    b_tot = pm.pooled_ratio_ci(sp + ad, dd, **kw)
    adverse = b_ad.estimate
    triggers = too_good_triggers(
        diffs[("B10", "pnl_fund")].estimate, diffs[("B10", "E")].estimate, adverse, settings
    )
    note = (
        "TRIGGERED (" + ", ".join(triggers) + "): advisor review before any reading"
        if triggers else "not triggered"
    )  # fmt: skip
    out.append(
        sn.Item("TOO-GOOD", "D - B10", "(a) D minus B10 above "
                f"{settings.too_good_pnl:g} in E or pnl_fund; (b) D's pooled adverse part >= 0",
                "advisor review if triggered", "info", False, "", estimate=adverse, note=note,
                detail={"triggers": triggers})
    )  # fmt: skip
    inv = pm.mean_ci(focal["D"]["inventory_fund"], **kw)
    out.append(
        _boot_item("INVENTORY-FUND", "D", "inventory_fund",
                   "mean over seeds of D's runner inventory_fund (0 with no leak)", inv)
    )  # fmt: skip
    out.append(
        _boot_item("M0", "D", "ticks per share", "pooled markout at h = 0 against V, D focal seat",
                   m0)
    )  # fmt: skip
    out.append(
        _boot_item(
            "DECOMP",
            "D",
            "ticks per share",
            "per share s (V_t - p) = s (c_t - p) + s (V_t - c_t), pooled, D focal seat",
            b_tot,
            note="estimate is the total; spread, adverse and total in detail",
            detail={
                "spread": sn._boot_dict(b_sp),
                "adverse": sn._boot_dict(b_ad),
                "total": sn._boot_dict(b_tot),
            },
        )  # fmt: skip
    )

    # D's m_0 against the market-wide a, and the bias of D's a
    def pooled_a(label: str) -> float | None:
        lines = measure.get(label)
        if not lines:
            return None
        shares = sum(x["a"]["burnin_sum_shares"] for x in lines.values())
        tot = sum(x["a"]["burnin_sum_value_shares"] for x in lines.values())
        return tot / shares if shares > 0 else None

    a_d, a_off = pooled_a("D"), pooled_a("D-off")
    out.append(
        sn.Item("M0-VS-A", "D", "D's own m_0 against the market-wide a (carry-forward iii)",
                "none (reported)", "info", False, "ticks per share", estimate=m0.estimate,
                note=f"market-wide a on D's tapes {a_d}, on D-off's {a_off}")
    )  # fmt: skip
    raws = [x.dealer["raw_markout_mean_after_burnin"] for x in d_seeds if x.dealer]
    raws_ok = [r for r in raws if r is not None]
    raw_mean = float(np.mean(raws_ok)) if raws_ok else None
    out.append(
        sn.Item(
            "A-BIAS",
            "D",
            "D's raw mean `a` after burn-in against the V-based adverse part "
            "(estimate: raw mean + adverse part, 0 if unbiased)",
            "none (reported)",
            "info",
            False,
            "ticks per share",
            estimate=None if raw_mean is None else raw_mean + adverse,
            note=f"raw mean {raw_mean}; V-based adverse part {adverse}; the final EWMA is not "
            "exported by the dealers diagnostics, so it is not reported",
        )  # fmt: skip
    )
    # volume share, every arm
    for label in FULL_ARMS:
        b = _ci(_vol_share(arms[label].gate), settings)
        out.append(_boot_item("VOLUME-SHARE", label, "share",
                              "focal seat's share of the four makers' shares, steps 1,001-10,000",
                              b))  # fmt: skip
    keep = b12.maker_volume > 0
    out.append(
        _boot_item("VOLUME-SHARE", "B12", "share",
                   "focal seat's share of the four makers' shares",
                   _ci(b12.volume[keep] / b12.maker_volume[keep], settings),
                   note="whole run (a summary-log arm has no per-step volume)")
    )  # fmt: skip
    # dealer diagnostics
    means: dict[tuple[str, str], float] = {}
    for label in DEALER_ARMS:
        ds = [x.dealer for x in arms[label].gate if x.dealer]
        for key in DEALER_KEYS:
            vals = np.array([float(x[key]) for x in ds])
            means[(label, key)] = float(np.mean(vals))
    for label in DEALER_ARMS:
        for key in DEALER_KEYS:
            vals = np.array([float(x.dealer[key]) for x in arms[label].gate if x.dealer])
            note = ""
            if key == "sigma_mean":
                note = (f"prior {SIGMA_PRIOR}; D0 mean {means[('D0', key)]:.4g}; "
                        f"D mean {means[('D', key)]:.4g}")  # fmt: skip
            out.append(_boot_item("DEALER", label, key, f"mean over seeds of dealers.{key}",
                                  _ci(vals, settings), note=note))  # fmt: skip
    # A-NULL extras
    d_vals = [_a_ratio(measure["D"][s]["a"]) for s in arms["D"].seeds]
    off_vals = [_a_ratio(measure["D-off"][s]["a"]) for s in arms["D-off"].seeds]
    pairs = [
        (o, d) for o, d in zip(off_vals, d_vals, strict=True) if o is not None and d is not None
    ]
    if len(pairs) >= 2:
        o_arr, d_arr = np.array([p[0] for p in pairs]), np.array([p[1] for p in pairs])
        ratio = pm.cluster_bootstrap(
            [o_arr, d_arr],
            lambda x, y: math.nan if float(np.mean(y)) == 0.0 else float(np.mean(x) / np.mean(y)),
            **kw,
        )
        pos = float(np.mean(o_arr > 0.0))
        out.append(
            _boot_item(
                "A-NULL-EXTRA",
                "D-off / D",
                "ratio",
                "ratio of D-off's mean raw statistic to D's, and the raw sign",
                ratio,
                note=f"ratio D-off / D; D's raw statistic {float(np.mean(d_arr)):.6g}; "
                f"D-off mean sign {'+' if np.mean(o_arr) > 0 else '-'}, "
                f"{pos:.3f} of seeds above 0",
            )
        )
    else:
        out.append(
            sn._unevaluable(
                "A-NULL-EXTRA", "D-off / D", "ratio and sign", "none (reported)",
                "fewer than 2 seeds", gated=False,
            )
        )  # fmt: skip
    # POP-D
    p3s = settings.p3()
    for label in ("D", "D0"):
        arm = arms[label]
        cfg = p3.ConfigData(label, arm.summaries, arm.thin)
        if arm.incomplete or not arm.thin:
            out += [
                sn._unevaluable(i, label, "needs a complete run", "see thresholds file",
                                "incomplete run", gated=False)
                for i in ("ANCHOR", "CAPSHARE", "ST3")
            ]  # fmt: skip
            continue
        res = {r.id: r for r in pr.population_checks(cfg, p3s)}
        for src, dst in (("ANCHOR-T", "ANCHOR"), ("CAPSHARE-T", "CAPSHARE"), ("ST3-T", "ST3")):
            item = sn._from_check(res[src], label, gated=False)
            item.id = dst
            if dst == "ANCHOR" and item.status == "fail":
                item.note = "; ".join(x for x in (item.note, "an ANCHOR failure goes to the user "
                                                  "before 4c") if x)  # fmt: skip
            out.append(item)
    # Welch
    welch_flag = False
    tc10_vals, why = load_tc10(tc10, arms["B10"].seeds, settings)
    for k, unit in ((0, "pnl_fund"), (1, "E")):
        stmt = f"B10 minus TC(10)'s 4a value, focal seat {unit}, unpaired, Welch 95% interval"
        if tc10_vals is None:
            out.append(sn.Item("WELCH", "B10 - TC(10) 4a", stmt, "none (reported)", "info", False,
                               unit, note=f"unavailable: {why}"))  # fmt: skip
            continue
        est, low, high, df = welch(focal["B10"][unit], tc10_vals[k], REPORT_LEVEL)
        excl = not (low <= 0.0 <= high)
        welch_flag = welch_flag or excl
        note = f"Welch df {df:.1f}"
        if excl:
            note += (
                "; unexplained, goes to advisor (two 95% tests: with nothing wrong one of them "
                "excludes 0 about 10% of the time; a single exclusion is not evidence of a "
                "defect, and stops nothing)"
            )
        out.append(sn.Item("WELCH", "B10 - TC(10) 4a", stmt, "none (reported)", "info", False,
                           unit, estimate=est, low=low, high=high, level=REPORT_LEVEL,
                           note=note))  # fmt: skip
    return out, triggers, welch_flag


# ======================================================================================
# Reports
# ======================================================================================


@dataclass
class Report:
    mode: str
    items: list[sn.Item]
    verdict: str
    void: bool
    void_reasons: list[str]
    seeds: dict[str, list[int]]
    hashes: dict[str, list[str]]
    commits: dict[str, list[str]]
    attempt: str = ""
    analysis_commit: str = ""
    look_flags: list[dict[str, Any]] = field(default_factory=list)
    too_good: list[str] = field(default_factory=list)
    welch_flag: bool = False
    w_star: int = 0  # unused; keeps the 4a renderers' duck type


def decide(items: Sequence[sn.Item]) -> tuple[str, list[str]]:
    reasons: list[str] = []
    for i in items:
        if i.gated and i.id in VOID_IDS and i.status != "pass" and i.id not in reasons:
            reasons.append(i.id)
        if i.replicated is True and i.id not in reasons:
            reasons.append(i.id)
    if reasons:
        return "VOID", reasons
    if any(i.status == "flagged" for i in items):
        return "INCOMPLETE (replication required)", []
    if any(i.gated and i.status != "pass" for i in items):
        return "FAIL", []
    return "PASS", []


def _meta_summary(
    metas: Mapping[str, Sequence[Mapping[str, Any]]],
) -> tuple[dict[str, list[int]], dict[str, list[str]], dict[str, list[str]]]:
    seeds = {k: [int(m["seed"]) for m in v] for k, v in metas.items()}
    hashes = {k: sorted({str(m.get("config_hash")) for m in v}) for k, v in metas.items()}
    commits = {k: sorted({str(m.get("git_commit")) for m in v}) for k, v in metas.items()}
    return seeds, hashes, commits


def load_scans(
    m: Manifest,
    labels: Sequence[str],
    mode: str,
    settings: Settings,
    attempt: str,
    void_fix: str | None,
    *,
    cross: bool = True,
) -> dict[str, Scan]:
    check_hash_table(settings)
    scans: dict[str, Scan] = {}
    for label in labels:
        entry = m.entries.get(label)
        if entry is None or entry.dir is None:
            raise InputError(f"the manifest has no directory for arm {label}")
        scan = lh._scan(entry.dir)
        seeds = [s for s, _, _ in scan]
        try:
            check_config_use(scan[0][2].get("config", {}), mode, seeds, settings, attempt, void_fix)
        except SeedRangeError as exc:
            raise SeedRangeError(f"{label}: {exc}") from None
        scans[label] = scan
    problems: list[str] = []
    for label in labels:
        problems += input_problems(label, scans[label], m.entries[label], settings)
    if cross and not problems:
        cfgs: dict[str, dict[str, Any]] = {lb: _read_cfg(m.entries[lb].config, lb) for lb in labels}
        if "D-off" in labels:
            if "B10-off" not in m.entries:
                raise InputError("the manifest has no B10-off entry (its committed config)")
            cfgs["B10-off"] = _read_cfg(m.entries["B10-off"].config, "B10-off")
        problems += cross_problems(cfgs)
        first = scans[labels[0]]
        ref = [s for s, _, _ in first]
        for label in labels[1:]:
            if [s for s, _, _ in scans[label]] != ref:
                problems.append(f"{label} does not have the same seeds as {labels[0]}")
    if problems:
        raise InputError("; ".join(problems))
    return scans


def _placeholders(why: str) -> list[sn.Item]:
    return [
        sn._unevaluable(i, "", "see thresholds file", "see thresholds file", why)
        for i in ("INV-SKEW", "INV-BASE", "A-NULL")
    ]


def run_gate(
    m: Manifest,
    settings: Settings = REAL,
    attempt: str = "1",
    tc10: Path | str | None = None,
    void_fix: str | None = None,
    analysis_commit: str = "",
) -> Report:
    """Evaluate the whole gate on one attempt block and read it by the thresholds file."""
    labels = [*FULL_ARMS, *SUMMARY_ARMS]
    scans = load_scans(m, labels, "gate", settings, attempt, void_fix)
    arms = {
        lb: reduce_full_arm(lb, scans[lb], settings, gate=True, keep_thin=lb in ("D", "D0"))
        for lb in FULL_ARMS
    }
    b12 = reduce_summary_arm("B12", scans["B12"], settings)
    measure = {
        lb: read_measure_lines(m.entries[lb].measure, lb, arms[lb].seeds, settings)
        for lb in DEALER_ARMS
    }
    items: list[sn.Item] = []
    for lb in FULL_ARMS:
        items += sn.full_integrity_items(arms[lb], explore=False)
    items += sn.tc_integrity_items(b12)  # MK4, CONS-T and ACCT's runner parts
    for lb in DEALER_ARMS:
        items += dealer_items(arms[lb], measure[lb], counts_only=False)
        items.append(cross_item(arms[lb], items))
    incomplete = {lb: a.incomplete for lb, a in arms.items() if a.incomplete}
    look_flags: list[dict[str, Any]] = []
    too_good: list[str] = []
    welch_flag = False
    if incomplete:
        items += _placeholders(f"seeds did not complete {settings.steps} steps: {incomplete}")
    else:
        items += look_items(arms, settings)
        a_values = [_a_ratio(measure["D-off"][s]["a"]) for s in arms["D-off"].seeds]
        items += gated_items(arms, a_values, settings)
        rep, too_good, welch_flag = reported_items(arms, b12, measure, tc10, settings)
        items += rep
    for i in items:
        if i.status == "flagged" and i.flag is not None:
            look_flags.append(
                {
                    "arm": i.flag.config,
                    "seat": i.flag.seat,
                    "side": i.flag.side,
                    "low": i.low,
                    "high": i.high,
                }  # fmt: skip
            )
    verdict, reasons = decide(items)
    metas = {lb: arms[lb].metas for lb in FULL_ARMS}
    metas["B12"] = b12.metas
    seeds, hashes, commits = _meta_summary(metas)
    return Report(
        "gate", items, verdict, verdict == "VOID", reasons, seeds, hashes, commits, attempt,
        analysis_commit, look_flags, too_good, welch_flag,
    )  # fmt: skip


def run_plumbing(
    m: Manifest,
    settings: Settings = REAL,
    measure_lines: Mapping[str, Mapping[int, Mapping[str, Any]]] | None = None,
) -> Report:
    """Integrity pass/fail counts on seeds within 1,900-1,999. No statistic is computed."""
    labels = [*FULL_ARMS, *SUMMARY_ARMS]
    scans = load_scans(m, labels, "plumbing", settings, "1", None)
    items: list[sn.Item] = []
    metas: dict[str, list[dict[str, Any]]] = {}
    for lb in FULL_ARMS:
        arm = reduce_full_arm(lb, scans[lb], settings, gate=False, keep_thin=False)
        items += plumbing_core_items(arm)
        if lb in DEALER_ARMS:
            lines = (
                measure_lines[lb]
                if measure_lines is not None
                else read_measure_lines(m.entries[lb].measure, lb, arm.seeds, settings)
            )
            items += dealer_items(arm, lines, counts_only=True)
            items.append(cross_item(arm, items))
        metas[lb] = arm.metas
    b12 = reduce_summary_arm("B12", scans["B12"], settings)
    for it in sn.tc_integrity_items(b12):
        n = len(b12.seeds)
        problems = {"MK4": b12.mk4, "CONS-T": b12.cons_t, "ACCT": b12.acct}[it.id]
        failing = len({p.split(":")[0] for p in problems})
        it.estimate, it.note = None, f"{n - failing} seeds pass, {failing} fail"
        it.statistic = f"{it.id} (counts only)"
        it.detail = {}
        items.append(it)
    metas["B12"] = b12.metas
    bad = [i for i in items if i.gated and i.id in VOID_IDS and i.status != "pass"]
    seeds, hashes, commits = _meta_summary(metas)
    return Report(
        "plumbing", items, "INTEGRITY FAIL" if bad else "INTEGRITY OK", False,
        [i.id for i in bad], seeds, hashes, commits,
    )  # fmt: skip


def load_trigger(path: Path | str) -> list[dict[str, Any]]:
    try:
        doc = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise InputError(f"cannot read the trigger {path}: {exc}") from None
    if not isinstance(doc, dict) or doc.get("mode") != "gate":
        raise InputError("the trigger must be a gate attempt report (mode 'gate')")
    flags = doc.get("look_flags")
    if not isinstance(flags, list) or not flags:
        raise InputError("the trigger has no look_flags: replicate mode needs a recorded flag")
    out = []
    for f in flags:
        if (
            not isinstance(f, dict)
            or f.get("arm") not in FULL_ARMS
            or f.get("seat") != FOCAL_SEAT
            or f.get("side") not in ("above", "below")
        ):
            raise InputError(f"a look_flags entry is not a full-log arm's focal seat: {f!r}")
        out.append({"arm": f["arm"], "seat": f["seat"], "side": f["side"]})
    return out


def replicate_look(scan: Scan, settings: Settings) -> pm.Boot:
    """LOOK of one unit on the replication seeds: a 95% percentile CI, no Bonferroni."""
    totals = []
    for _, directory, _ in scan:
        data = ps.load_seed_dir(directory)
        trades = p3.load_trades(directory / "trades.csv")
        totals.append(look_total(data, trades))
    return pm.mean_ci(np.array(totals), level=REPORT_LEVEL, n_resamples=settings.n_resamples)


def run_replicate(
    m: Manifest,
    flags: Sequence[Mapping[str, Any]],
    settings: Settings = REAL,
    void_fix: str | None = None,
) -> Report:
    """LOOK only, for the flagged units, on 1,300-1,399."""
    labels = sorted({str(f["arm"]) for f in flags}, key=FULL_ARMS.index)
    scans = load_scans(m, labels, "replicate", settings, "1", void_fix, cross=False)
    items: list[sn.Item] = []
    for f in flags:
        label = str(f["arm"])
        b = replicate_look(scans[label], settings)
        if b.unevaluable:
            same = False
        elif f["side"] == "above":
            same = b.low > 0.0
        else:
            same = b.high < 0.0
        item = sn._interval_item(
            "LOOK", label, f"{label} focal seat",
            f"replication on {REPLICATE_BLOCK[0]}-{REPLICATE_BLOCK[1]}: mean over seeds of "
            f"sum s q (V_t+{LOOK_HORIZON} - V_t), 95% percentile CI, no Bonferroni",
            f"CI excludes 0 on the flagged side ({f['side']})", b,
            "fail" if same else "pass",
        )  # fmt: skip
        item.replicated = bool(same)
        item.note = "; ".join(
            x for x in (item.note, "flag replicated: the attempt is void" if same
                        else "flagged, not replicated") if x
        )  # fmt: skip
        items.append(item)
    void = any(i.replicated for i in items)
    verdict = "VOID (flag replicated)" if void else "NOT REPLICATED (LOOK counts as passed)"
    metas = {lb: [x for _, _, x in scans[lb]] for lb in labels}
    seeds, hashes, commits = _meta_summary(metas)
    return Report(
        "replicate", items, verdict, void, ["LOOK"] if void else [], seeds, hashes, commits
    )  # fmt: skip


# ======================================================================================
# Rendering
# ======================================================================================

_COLUMNS = ["check", "config", "unit / statistic", "estimate", "CI", "threshold", "result"]


def _ci_text(i: sn.Item) -> str:
    level = "" if i.level is None else f" @{i.level * 100:.2f}%"
    if i.low is None and i.high is not None:
        return f"<= {sn._fmt(i.high)} (one-sided{level})"
    if i.low is None or i.high is None:
        return "-"
    return f"[{sn._fmt(i.low)}, {sn._fmt(i.high)}]{level}"


def _rows(report: Report) -> list[list[str]]:
    rows = []
    for i in report.items:
        stat = (f"{i.unit}: " if i.unit else "") + i.statistic
        if i.note:
            stat += f" [{i.note}]"
        rows.append(
            [
                i.id,
                i.config or "-",
                stat,
                sn._fmt(i.estimate),
                _ci_text(i),
                i.threshold,
                sn.verdict_word(i),
            ]  # fmt: skip
        )
    return rows


def _verdict_line(report: Report) -> str:
    if report.mode == "gate":
        return f"GATE: {report.verdict}"
    if report.mode == "replicate":
        return f"REPLICATE: {report.verdict}"
    return f"PLUMBING: {report.verdict} (integrity pass/fail counts only)"


def _void_line(report: Report) -> str | None:
    if not report.void:
        return None
    if report.mode == "replicate":
        return "VOID ATTEMPT: a LOOK flag replicated on the replication seeds."
    return (
        f"VOID ATTEMPT: {', '.join(report.void_reasons)}: an integrity check failed, so the "
        "attempt is void and is not a result. The numbers above are reported but void."
    )


def _footer(report: Report) -> list[str]:
    out = []
    for label, seeds in report.seeds.items():
        shown = f"{seeds[0]}..{seeds[-1]}" if seeds else "none"
        out.append(f"config {label}: {len(seeds)} seeds ({shown})")
        out.append(f"config {label} config_hash: {', '.join(report.hashes[label])}")
    if report.analysis_commit:
        out.append(f"analysis commit: {report.analysis_commit}")
    return out


def render_text(report: Report) -> str:
    rows = [_COLUMNS, *_rows(report)]
    widths = [max(len(r[c]) for r in rows) for c in range(len(_COLUMNS))]
    lines = ["  ".join(c.ljust(w) for c, w in zip(r, widths, strict=True)) for r in rows]
    lines += ["", *_footer(report)]
    void = _void_line(report)
    if void:
        lines += ["", void]
    if report.too_good:
        lines += ["", f"TOO-GOOD TRIGGERED {report.too_good}: advisor review before any reading"]
    lines += ["", _verdict_line(report)]
    return "\n".join(lines) + "\n"


def render_markdown(report: Report) -> str:
    title = {"gate": "Phase 4b gate", "replicate": "Phase 4b LOOK replication",
             "plumbing": "Phase 4b plumbing (integrity counts only)"}[report.mode]  # fmt: skip
    lines = [f"# {title}", ""]
    void = _void_line(report)
    if void:
        lines += [f"**{void}**", ""]
    if report.too_good:
        lines += [f"**TOO-GOOD TRIGGERED {report.too_good}: advisor review first.**", ""]
    lines.append("| " + " | ".join(_COLUMNS) + " |")
    lines.append("|" + "---|" * len(_COLUMNS))
    for row in _rows(report):
        lines.append("| " + " | ".join(c.replace("|", "\\|") for c in row) + " |")
    if report.mode == "gate":
        lines += ["", *(f"- {x}" for x in READING_NOTES)]
    lines += ["", *(f"- {x}" for x in _footer(report)), "", f"**{_verdict_line(report)}**", ""]
    return "\n".join(lines)


def report_json(report: Report) -> str:
    doc = {
        "mode": report.mode,
        "verdict": report.verdict,
        "void": bool(report.void),
        "void_reasons": report.void_reasons,
        "look_flags": report.look_flags,
        "too_good": report.too_good,
        "welch_flag": report.welch_flag,
        "attempt": report.attempt,
        "analysis_commit": report.analysis_commit,
        "seeds": {k: [v[0], v[-1], len(v)] if v else [] for k, v in report.seeds.items()},
        "config_hashes": report.hashes,
        "git_commits": report.commits,
        "items": [sn._item_dict(i) for i in report.items],
    }
    return json.dumps(sn._jsonable(doc), indent=2) + "\n"


# ======================================================================================
# Running the arms
# ======================================================================================

Launcher = Callable[[list[str]], tuple[int, str, str]]


def _write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="\n") as handle:
        handle.write(text)


def _merge_parts(arm_dir: Path, parts: Sequence[Path]) -> None:
    header = ""
    rows: list[tuple[int, str]] = []
    for part in parts:
        for d in part.glob("seed_*"):
            shutil.move(str(d), str(arm_dir / d.name))
        lines = (part / "summary.csv").read_text(encoding="utf-8").splitlines()
        header = lines[0]
        rows += [(int(x.split(",")[0]), x) for x in lines[1:] if x]
        shutil.rmtree(part)
    rows.sort(key=lambda r: r[0])
    _write(arm_dir / "summary.csv", "\n".join([header, *(r for _, r in rows)]) + "\n")


def run_arms(
    *,
    mode: str,
    runner: Sequence[str],
    tools: Sequence[str],
    config_dir: Path,
    out: Path,
    seeds: Sequence[int],
    processes: int,
    steps: int,
    settings: Settings = REAL,
    attempt: str = "1",
    void_fix: str | None = None,
    arms: Sequence[str] | None = None,
    launcher: Launcher = meas.default_launcher,
) -> Path:
    """Run the arms for ``seeds`` with the right log modes, then ``dealer_tools measure`` on D,
    D0 and D-off (gate and plumbing). Returns the manifest path."""
    seeds = sorted(seeds)
    check_seed_guard(mode, seeds, settings, attempt, void_fix)
    run_arm_list = list(arms) if arms is not None else list(ARMS)
    unknown = [a for a in run_arm_list if a not in ARMS]
    if unknown:
        raise InputError(f"unknown arms {unknown}")
    check_hash_table(settings)
    config_dir, out = Path(config_dir), Path(out)
    paths = {a: config_dir / f"{a}.json" for a in (*run_arm_list, "B10-off")}
    for a, p in paths.items():
        cfg = _read_cfg(p, a)
        check_config_use(cfg, mode, seeds, settings, attempt, void_fix)
    existing = [a for a in run_arm_list if (out / a).exists()]
    if existing:
        raise InputError(f"output directories already exist for {existing}")

    def call(cmd: list[str]) -> str:
        code, stdout, stderr = launcher(cmd)
        if code != 0:
            raise GateError(f"exit {code} from {cmd[:2]}: {stderr.strip()[:300]}")
        return stdout

    pool_size = max(1, processes)
    jobs = []
    with ThreadPoolExecutor(max_workers=pool_size) as pool:
        for arm in run_arm_list:
            log = "summary" if arm in SUMMARY_ARMS else "full"
            parts = []
            for k, part in enumerate(meas._chunks(seeds, pool_size)):
                part_dir = out / arm / f"part_{k}"
                parts.append(part_dir)
                cmd = [
                    *runner, "--config", str(paths[arm]), "--out", str(part_dir),
                    "--seeds", f"{part[0]}..{part[-1]}", "--log", log, "--steps", str(steps),
                ]  # fmt: skip
                jobs.append(pool.submit(call, cmd))
            for fut in jobs:
                fut.result()
            _merge_parts(out / arm, parts)
        measured: dict[str, list[tuple[int, Any]]] = {}
        if mode != "replicate":
            for arm in run_arm_list:
                if arm not in DEALER_ARMS:
                    continue
                flags = (
                    ["--gate", "--expect-config-hash", settings.expected_hashes[arm]]
                    if mode == "gate"
                    else ["--plumbing"]
                )
                for s in seeds:
                    cmd = [
                        *tools, "measure", "--run-dir", str(out / arm / f"seed_{s}"),
                        "--seed", str(s), *flags,
                        "--h", str(MEASURE_H), "--w", str(MEASURE_W),
                        "--burn-in-from", str(MEASURE_BURN_IN),
                        "--volume-memory", f"{MEASURE_VOLUME_MEMORY:g}",
                    ]  # fmt: skip
                    measured.setdefault(arm, []).append((s, pool.submit(call, cmd)))
        entries: dict[str, dict[str, str]] = {}
        for arm in run_arm_list:
            entries[arm] = {"dir": str((out / arm).resolve()), "config": str(paths[arm].resolve())}
            if arm in measured:
                text = "".join(
                    r.rstrip("\n") + "\n"
                    for _, r in sorted((s, f.result()) for s, f in measured[arm])
                )
                _write(out / arm / meas.MEASURE_FILE, text)
                entries[arm]["measure"] = str((out / arm / meas.MEASURE_FILE).resolve())
    entries["B10-off"] = {"config": str(paths["B10-off"].resolve())}
    manifest = out / "manifest.json"
    _write(manifest, json.dumps({"arms": entries}, indent=2) + "\n")
    return manifest


def _parse_seeds(text: str) -> list[int]:
    m = re.fullmatch(r"(\d+)\.\.(\d+)", text)
    if not m or int(m.group(1)) > int(m.group(2)):
        raise InputError(f"--seeds must look like 1900..1904, got {text!r}")
    return list(range(int(m.group(1)), int(m.group(2)) + 1))


def plumbing_command(
    *,
    runner: Sequence[str],
    tools: Sequence[str],
    config_dir: Path,
    seeds: Sequence[int],
    steps: int,
    processes: int,
    settings: Settings | None = None,
    launcher: Launcher = meas.default_launcher,
    work_root: Path | None = None,
) -> tuple[Report, dict[str, float]]:
    """Run the arms in a directory the tool owns, analyse integrity, delete the directory. Returns
    the counts-only report and the wall times."""
    settings = settings if settings is not None else scaled_settings(steps)
    check_seed_guard("plumbing", seeds, settings)
    if work_root is not None:
        Path(work_root).mkdir(parents=True, exist_ok=True)
    work = Path(tempfile.mkdtemp(prefix="phase4b_plumbing_", dir=work_root))
    timings: dict[str, float] = {}
    try:
        t0 = time.perf_counter()
        manifest = run_arms(
            mode="plumbing", runner=runner, tools=tools, config_dir=config_dir,
            out=work / "run", seeds=seeds, processes=processes, steps=steps, settings=settings,
            launcher=launcher,
        )  # fmt: skip
        timings["run_seconds"] = time.perf_counter() - t0
        t1 = time.perf_counter()
        try:
            report = run_plumbing(load_manifest(manifest), settings)
        except InputError as exc:
            if isinstance(exc, GateError):
                raise
            raise GateError(f"plumbing analysis refused: {exc}") from exc
        timings["analysis_seconds"] = time.perf_counter() - t1
    finally:
        shutil.rmtree(work, ignore_errors=True)
    timings["total_seconds"] = time.perf_counter() - t0
    return report, timings


# ======================================================================================
# Command line (nothing runs on import)
# ======================================================================================


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="phase4b_gate", description=__doc__.split("\n")[0])
    sub = parser.add_subparsers(dest="command", required=True)
    gate = sub.add_parser("gate", help="the whole Phase 4b gate on a reserved block")
    gate.add_argument("--manifest", required=True)
    gate.add_argument("--attempt", choices=sorted(GATE_BLOCKS), default="1")
    gate.add_argument("--void-fix", help="decisions.md commit that records the void fix (1r)")
    gate.add_argument("--analysis-commit", required=True)
    gate.add_argument("--decisions", default=str(DECISIONS_PATH))
    gate.add_argument("--tc10-4a", help="4a's TC(10) summary.csv (or its directory)")
    gate.add_argument("--out", help="path prefix; writes .md and .json")
    rep = sub.add_parser("replicate", help="LOOK only, on 1,300-1,399, for the flagged units")
    rep.add_argument("--manifest", required=True)
    rep.add_argument("--trigger", required=True, help="the attempt report JSON (look_flags)")
    rep.add_argument("--void-fix")
    rep.add_argument("--out")
    pa = sub.add_parser("plumbing-analyze", help="integrity counts on an existing 1,900-1,999 run")
    pa.add_argument("--manifest", required=True)
    pa.add_argument("--steps", type=int, default=STEPS)
    pa.add_argument("--out")
    pl = sub.add_parser("plumbing", help="run, count and delete (1,900-1,999)")
    for p in (pl,):
        p.add_argument("--runner", required=True)
        p.add_argument("--dealer-tools", required=True)
        p.add_argument("--configs", default=str(Path("configs") / "phase4b"))
        p.add_argument("--seeds", required=True)
        p.add_argument("--steps", type=int, default=2_000)
        p.add_argument("--processes", type=int, default=4)
        p.add_argument("--out")
    run = sub.add_parser("run", help="run the arms for a gate or replicate block")
    run.add_argument("--mode", choices=("gate", "replicate"), required=True)
    run.add_argument("--runner", required=True)
    run.add_argument("--dealer-tools", required=True)
    run.add_argument("--configs", default=str(Path("configs") / "phase4b"))
    run.add_argument("--seeds", required=True)
    run.add_argument("--out", required=True)
    run.add_argument("--steps", type=int, default=STEPS)
    run.add_argument("--processes", type=int, default=4)
    run.add_argument("--attempt", choices=sorted(GATE_BLOCKS), default="1")
    run.add_argument("--void-fix")
    run.add_argument("--trigger", help="the attempt report JSON (replicate mode)")
    return parser


def _write_reports(report: Report, prefix: str | None) -> None:
    if prefix:
        Path(prefix + ".md").write_text(render_markdown(report), encoding="utf-8", newline="\n")
        Path(prefix + ".json").write_text(report_json(report), encoding="utf-8", newline="\n")


def main(argv: Sequence[str] | None = None, *, settings: Settings = REAL) -> int:
    """Exit 0: gate PASS / plumbing integrity OK / flag not replicated; 1: otherwise; 2: an input
    error or a refused seed range; 3: a defect in this analysis. ``settings`` is overridden only
    by the unit tests."""
    args = _parser().parse_args(argv)
    try:
        if args.command == "gate":
            check_preconditions(args.decisions)
            report = run_gate(
                load_manifest(args.manifest), settings, args.attempt, args.tc10_4a,
                args.void_fix, args.analysis_commit,
            )  # fmt: skip
            sys.stdout.write(render_text(report))
            _write_reports(report, args.out)
            return 0 if report.verdict == "PASS" else 1
        if args.command == "replicate":
            flags = load_trigger(args.trigger)
            report = run_replicate(load_manifest(args.manifest), flags, settings, args.void_fix)
            sys.stdout.write(render_text(report))
            _write_reports(report, args.out)
            return 1 if report.void else 0
        if args.command == "plumbing-analyze":
            s = settings if settings is not REAL else scaled_settings(args.steps)
            report = run_plumbing(load_manifest(args.manifest), s)
            sys.stdout.write(render_text(report))
            _write_reports(report, args.out)
            return 0 if report.verdict == "INTEGRITY OK" else 1
        if args.command == "plumbing":
            report, timings = plumbing_command(
                runner=[args.runner], tools=[args.dealer_tools], config_dir=Path(args.configs),
                seeds=_parse_seeds(args.seeds), steps=args.steps, processes=args.processes,
            )  # fmt: skip
            sys.stdout.write(render_text(report))
            print("timings: " + ", ".join(f"{k} {v:.1f}" for k, v in timings.items()))
            _write_reports(report, args.out)
            return 0 if report.verdict == "INTEGRITY OK" else 1
        flags = load_trigger(args.trigger) if args.mode == "replicate" else None
        if args.mode == "replicate" and flags is None:
            raise InputError("replicate mode needs --trigger")
        manifest = run_arms(
            mode=args.mode, runner=[args.runner], tools=[args.dealer_tools],
            config_dir=Path(args.configs), out=Path(args.out), seeds=_parse_seeds(args.seeds),
            processes=args.processes, steps=args.steps, settings=settings,
            attempt=args.attempt, void_fix=args.void_fix,
            arms=sorted({f["arm"] for f in flags}) if flags else None,
        )  # fmt: skip
        print(f"manifest: {manifest}")
        return 0
    except InputError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    except Exception as exc:  # a defect in this analysis, not an input problem
        print(f"internal error: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 3


if __name__ == "__main__":
    sys.exit(main())
