"""Phase 4a gate analysis: ``explore`` and ``gate`` (``.10x/sanity/phase-4a-thresholds.md``).

The specification is the thresholds file, fixed before any run; this module only computes it.
Every id (CONS, CONS-T, BOOK, MK4, CAP, INF-PX, PAR, ACCT, LOOK, WC-FILLS, WC-MARKOUT, SEAT,
TUNE-CONF, ANCHOR-T, ST1-T, ST2-T, ST3-T, CAPSHARE-T and the reported-only items) is defined
there and nowhere else. Thresholds, windows, the bootstrap rule and the seeds are constants
here and are never edited after a run on a reserved block (hard rules 6 and 7).

Definitions are reused, not copied: ``phase4a_configs`` (layouts), ``phase4a_metrics`` (edge,
markouts, accounting ties, the seed-cluster bootstrap) and ``phase4a_roles`` (the Phase 2 and 3
checks generalised to roles).

Input is a manifest, one JSON file::

    {"w_star": 4,
     "configs": {"T":      {"dir": "...", "hash": "<committed config_hash>", "config": "<path>"},
                 "H": {...}, "H-r1": {...}, "H-r2": {...}, "H-r3": {...}, "F1": {...},
                 "F1*": {...},            # omitted exactly when w* = 2 (F1* is F1)
                 "TC(1)": {...}, ...}}    # every grid width except w*

``dir`` holds the runner's ``seed_<n>/`` directories and ``summary.csv`` (``--log full`` for
every config but TC(w'), which is ``--log summary``); ``config`` (optional) is the committed
config file. Relative paths are relative to the manifest.

Two entry points:

* ``gate``: the whole gate on exactly 50,300-50,499 (``--attempt 1``) or exactly 50,500-50,699
  (``--attempt 1r``, the void rerun). Flagged LOOK and SEAT intervals are recomputed on the
  501-600 runs by ``replicate`` when ``--replicate-t`` and ``--replicate-h`` are given.
* ``explore``: T, H and the three rotations on seeds within 501-600. It computes only the
  integrity items and POP-T and prints ACCT as pass/fail counts. Every maker-level statistic
  (WC-FILLS, WC-MARKOUT, SEAT, LOOK, TUNE-CONF and every markout) lives in the functions named
  by ``GATE_ONLY_FUNCTIONS`` and in ``phase4a_metrics``' markout functions; explore calls none
  of them (a test enforces it).

Memory: one seed is loaded at a time and reduced to a few numbers.

``Settings`` carries the constants of the real gate; ``REAL`` holds them. Overriding it exists
only so the unit tests can run on tiny synthetic inputs; the command line always uses ``REAL``.
"""

from __future__ import annotations

import argparse
import copy
import csv
import json
import math
import sys
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import numpy as np

from equilibrium_analysis import phase2_long_horizon as lh
from equilibrium_analysis import phase2_sanity as ps
from equilibrium_analysis import phase3_sanity as p3
from equilibrium_analysis import phase4a_configs as pc
from equilibrium_analysis import phase4a_metrics as pm
from equilibrium_analysis import phase4a_roles as pr
from equilibrium_analysis import phase4a_tune as pt
from equilibrium_analysis import seeds as seedrange
from equilibrium_analysis.phase2_sanity import CheckResult, InputError, SeedData
from equilibrium_analysis.phase3_sanity import Trades

# --------------------------------------------------------------------------------------
# Constants fixed by the thresholds file
# --------------------------------------------------------------------------------------

GRID = pt.GRID
GRID_IN_USE = GRID  # the tuning grid: TC(w') is rerun for every width of it except w*
EXTENSION = pt.EXTENSION
EXTENDED_GRID = pt.EXTENDED_GRID
GATE_BLOCKS = {"1": (50_300, 50_499), "1r": (50_500, 50_699)}
EXPLORE_BLOCK = (501, 600)
PLUMBING_SEEDS = (1, 999)  # the gate never reads these (plumbing, tuning and exploration seeds)
# exploration never reads the reserved gate blocks (seeds.RESERVED: 50,000-59,999)
W_STAR_TUNED = 16  # tuning result (decisions.md); the manifest must carry exactly this w*
TEST_SEEDS_FROM = seedrange.TEST_FROM
STEPS = 10_000
SEAT_BAND = (0.24, 0.26)
SEAT_CENTRE = 0.25
SEAT_MAX_EXCLUDED = 0.01
SEAT_WIDE_HALF_WIDTH = 0.005
LOOK_HORIZON = 10
LOOK_FAMILY = 8
HORIZONS = (1, 10, 50, 100)
REF_HORIZON = 10
WC_WIDTHS = (2, 4, 8)
VOID_IDS = frozenset({"CONS", "CONS-T", "BOOK", "MK4", "CAP", "INF-PX", "PAR", "ACCT"})
POP_IDS = ("ANCHOR-T", "ST1-T", "ST2-T", "ST3-T", "CAPSHARE-T")
DX3 = (6.71, 33.75)  # Phase 3 DX-3: mean |ref - V| in F, quiet and stressed (ticks)
FIRST_MAKER_AGENT = pt.FIRST_MAKER_AGENT
N_TRADER_SEATS = FIRST_MAKER_AGENT - 1
REPORT_LEVEL = pm.BOOTSTRAP_LEVEL
bonferroni = pm.bonferroni_level

# Every function that computes a maker-level or markout statistic from a log. ``explore`` must
# not reach any of them (test_explore_gate_only_functions_are_unreachable).
GATE_ONLY_FUNCTIONS = (
    "gate_seed",
    "look_items",
    "wc_items",
    "seat_items",
    "tune_conf_items",
    "reported_items",
    "replicate",
)


class SeedRangeError(InputError):
    """A seed set that the use is not allowed to touch (the seed-range guard)."""


@dataclass(frozen=True)
class Settings:
    """Gate constants. ``REAL`` holds the real ones; other values are for unit tests only."""

    steps: int = STEPS
    w_star: int = W_STAR_TUNED
    grid: tuple[int, ...] = GRID_IN_USE
    window_a: tuple[int, int] = ps.WINDOW_A
    window_b: tuple[int, int] = ps.WINDOW_B
    window_full: tuple[int, int] = ps.WINDOW_FULL
    n_resamples: int = pm.BOOTSTRAP_RESAMPLES
    # Unit tests only: the allowed seed sets in place of the reserved and exploration blocks.
    gate_seeds: tuple[int, ...] | None = None
    explore_seeds: tuple[int, ...] | None = None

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


def check_seed_guard(
    mode: str, seeds: Sequence[int], settings: Settings = REAL, attempt: str = "1"
) -> None:
    """Refuse any seed set the use may not touch. ``gate``: exactly the reserved block of
    ``attempt`` ("1" = 50,300-50,499, "1r" = 50,500-50,699). ``explore``: a non-empty subset of
    501-600. Both always refuse 1,000,000 and up."""
    got = sorted(seeds)
    if mode not in ("gate", "explore"):
        raise SeedRangeError(f"unknown seed use {mode!r}; expected 'gate' or 'explore'")
    if not got:
        raise SeedRangeError(f"{mode}: no seeds")
    if got[-1] >= TEST_SEEDS_FROM:
        raise SeedRangeError(f"{mode}: seed {got[-1]} is a test seed (>= {TEST_SEEDS_FROM})")
    if len(set(got)) != len(got):
        raise SeedRangeError(f"{mode}: repeated seeds")
    # Not overridable: the gate never touches 1-999, exploration never touches 50,000-50,999.
    if mode == "gate":
        lo, hi = PLUMBING_SEEDS
        barred = [x for x in got if lo <= x <= hi]
        where = f"{lo}-{hi}"
    else:
        barred = [x for x in got if seedrange.is_reserved(x)]
        where = "50,000-59,999"
    if barred:
        raise SeedRangeError(f"{mode}: seed {barred[0]} is in {where}, which {mode} never uses")
    if mode == "gate":
        if settings.gate_seeds is not None:
            want = sorted(settings.gate_seeds)
        else:
            if attempt not in GATE_BLOCKS:
                raise SeedRangeError(
                    f"unknown attempt {attempt!r}; expected one of {list(GATE_BLOCKS)}"
                )
            lo, hi = GATE_BLOCKS[attempt]
            want = list(range(lo, hi + 1))
        if got != want:
            missing, extra = sorted(set(want) - set(got)), sorted(set(got) - set(want))
            raise SeedRangeError(
                f"gate attempt {attempt} needs exactly seeds {want[0]}-{want[-1]} "
                f"({len(want)} seeds); found {len(got)}, missing {len(missing)} {missing[:3]}, "
                f"extra {len(extra)} {extra[:3]}"
            )
        return
    allowed = (
        set(settings.explore_seeds)
        if settings.explore_seeds is not None
        else set(range(EXPLORE_BLOCK[0], EXPLORE_BLOCK[1] + 1))
    )
    outside = [s for s in got if s not in allowed]
    if outside:
        raise SeedRangeError(
            f"explore accepts seeds {EXPLORE_BLOCK[0]}-{EXPLORE_BLOCK[1]} only; "
            f"found {outside[:5]} outside"
        )


# --------------------------------------------------------------------------------------
# Items
# --------------------------------------------------------------------------------------


@dataclass(frozen=True)
class Flag:
    """An interval that excludes its null value: a LOOK CI that excludes 0, or a SEAT CI that
    excludes 0.25. ``seat`` is the maker seat index (0-3 among the makers); ``widths`` the
    maker widths of the config the interval is for."""

    kind: str  # "LOOK" or "SEAT"
    config: str  # "T" or "H"
    seat: int
    side: str  # "above" or "below" the null
    widths: tuple[int, ...] = ()

    @property
    def null(self) -> float:
        return 0.0 if self.kind == "LOOK" else SEAT_CENTRE


@dataclass
class Item:
    """One check or reported number. ``status``: pass, fail, unevaluable, flagged or info."""

    id: str
    config: str
    statistic: str
    threshold: str
    status: str
    gated: bool = True
    unit: str = ""
    estimate: float | None = None
    low: float | None = None
    high: float | None = None
    level: float | None = None
    note: str = ""
    detail: dict[str, Any] = field(default_factory=dict)
    flag: Flag | None = None
    replicated: bool | None = None


def verdict_word(item: Item) -> str:
    """The result column. An unevaluable gated item is always ``FAIL (unevaluable)``; an
    unevaluable reported-only item shows no pass or fail word."""
    if item.status == "pass":
        return "PASS"
    if item.status == "fail":
        return "FAIL" if item.gated else "FAIL (not gated)"
    if item.status == "unevaluable":
        return "FAIL (unevaluable)" if item.gated else "info (not evaluable)"
    if item.status == "flagged":
        return "FLAGGED (replication required)"
    return "info"


NONE = "none (reported)"


def _boot_dict(b: pm.Boot) -> dict[str, Any]:
    return {
        "estimate": b.estimate,
        "low": b.low,
        "high": b.high,
        "level": b.level,
        "dropped": b.dropped,
        "unevaluable": b.unevaluable,
    }


def _interval_item(
    id_: str,
    config: str,
    unit: str,
    statistic: str,
    threshold: str,
    b: pm.Boot,
    status: str,
    *,
    gated: bool = True,
    note: str = "",
    detail: dict[str, Any] | None = None,
) -> Item:
    return Item(
        id_,
        config,
        statistic,
        threshold,
        "unevaluable" if b.unevaluable and status != "info" else status,
        gated,
        unit,
        None if math.isnan(b.estimate) else b.estimate,
        None if b.unevaluable else b.low,
        None if b.unevaluable else b.high,
        b.level,
        note
        + ("; not evaluable (undefined or too many dropped resamples)" if b.unevaluable else ""),
        {**(detail or {}), "dropped": b.dropped},
    )


def _unevaluable(id_: str, config: str, statistic: str, threshold: str, why: str, **kw) -> Item:
    gated = kw.pop("gated", True)
    return Item(
        id_, config, statistic, threshold, "unevaluable", gated, note=f"not evaluable: {why}", **kw
    )


def _info(id_: str, config: str, unit: str, statistic: str, b: pm.Boot | None, **kw) -> Item:
    """A reported-only item from one interval (``info``, or ``unevaluable`` if undefined)."""
    if b is None:
        return Item(id_, config, statistic, NONE, "info", False, unit, **kw)
    status = "unevaluable" if b.unevaluable else "info"
    return Item(
        id_,
        config,
        statistic,
        NONE,
        status,
        False,
        unit,
        None if math.isnan(b.estimate) else b.estimate,
        None if b.unevaluable else b.low,
        None if b.unevaluable else b.high,
        b.level,
        **kw,
    )


def _from_check(r: CheckResult, config: str, *, gated: bool | None = None) -> Item:
    gated = r.in_gate if gated is None else gated
    unevaluable = r.note.startswith("not evaluable")
    if r.passed is None:
        status = "unevaluable" if unevaluable else "info"
    elif unevaluable:
        status = "unevaluable"
    else:
        status = "pass" if r.passed else "fail"
    return Item(
        r.id,
        config,
        r.statistic,
        r.threshold,
        status,
        gated,
        "",
        r.estimate,
        r.low,
        r.high,
        None,
        r.note,
        {},
    )


# --------------------------------------------------------------------------------------
# Manifest and input checks
# --------------------------------------------------------------------------------------


@dataclass(frozen=True)
class ConfigEntry:
    label: str
    dir: Path
    hash: str
    config: Path | None


@dataclass(frozen=True)
class Manifest:
    w_star: int
    entries: dict[str, ConfigEntry]


def expected_widths(label: str, w_star: int) -> list[int]:
    """The maker widths of each gate config, in seat order."""
    if label == "T":
        return [w_star] * 4
    if label == "H":
        return list(pc.H_WIDTHS)
    if label.startswith("H-r") and label[3:] in ("1", "2", "3"):
        r = int(label[3:])
        return list(pc.H_WIDTHS[r:] + pc.H_WIDTHS[:r])
    if label == "F1":
        return [pc.F1_WIDTH]
    if label == "F1*":
        return [w_star]
    if label.startswith("TC(") and label.endswith(")") and label[3:-1].isdigit():
        return [int(label[3:-1]), w_star, w_star, w_star]
    raise InputError(f"unknown config label {label!r}")


def _tc_width(label: str) -> int:
    return int(label[3:-1])


def load_manifest(path: str | Path) -> Manifest:
    path = Path(path)
    try:
        doc = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise InputError(f"cannot read manifest {path}: {exc}") from None
    try:
        w_star = int(doc["w_star"])
        raw = doc["configs"]
        entries: dict[str, ConfigEntry] = {}
        for label, e in raw.items():
            expected_widths(label, w_star)  # refuses unknown labels
            base = path.parent
            config = Path(e["config"]) if e.get("config") else None
            entries[label] = ConfigEntry(
                label,
                (base / e["dir"]) if not Path(e["dir"]).is_absolute() else Path(e["dir"]),
                str(e["hash"]),
                None if config is None else (config if config.is_absolute() else base / config),
            )
    except (KeyError, TypeError, ValueError, AttributeError) as exc:
        raise InputError(f"manifest {path} is malformed: {exc!r}") from None
    return Manifest(w_star, entries)


def _check_tuned(m: Manifest, settings: Settings) -> None:
    if m.w_star != settings.w_star:
        raise InputError(f"manifest w_star {m.w_star} is not the tuned w_star {settings.w_star}")


def _required_gate_labels(m: Manifest, settings: Settings) -> list[str]:
    _check_tuned(m, settings)
    labels = ["T", "H", "H-r1", "H-r2", "H-r3", "F1"]
    if m.w_star != 2:
        labels.append("F1*")
    elif "F1*" in m.entries:
        raise InputError("F1* must be omitted when w* = 2 (F1* is F1, run once)")
    missing = [lb for lb in labels if lb not in m.entries]
    if missing:
        raise InputError(f"manifest lacks config(s) {missing}")
    widths = sorted(_tc_width(lb) for lb in m.entries if lb.startswith("TC("))
    if m.w_star not in settings.grid or widths != sorted(w for w in settings.grid if w != m.w_star):
        raise InputError(
            f"TC(w') configs {widths} are not every grid width except w* = {m.w_star} "
            f"(grid {list(settings.grid)})"
        )
    labels += [f"TC({w})" for w in widths]
    no_config = [lb for lb in labels if m.entries[lb].config is None]
    if no_config:
        raise InputError(
            f"the gate needs the committed config of every entry; none for {no_config}"
        )
    return labels


def _check_explore_labels(m: Manifest) -> list[str]:
    labels = ["T", "H", "H-r1", "H-r2", "H-r3"]
    extra = [lb for lb in m.entries if lb not in labels]
    if extra:
        raise InputError(f"explore takes only {labels}; the manifest also has {extra}")
    missing = [lb for lb in labels if lb not in m.entries]
    if missing:
        raise InputError(f"manifest lacks config(s) {missing}")
    return labels


Scan = list[tuple[int, Path, dict[str, Any]]]


def _strip_seed(cfg: dict[str, Any], first_maker_width: bool = False) -> dict[str, Any]:
    out = copy.deepcopy(cfg)
    out.get("run", {}).pop("seed", None)
    out.get("run", {}).pop("steps", None)  # checked separately through steps_requested
    if first_maker_width:
        out["seats"][N_TRADER_SEATS]["half_spread_ticks"] = None
    return out


def input_problems(
    label: str, scan: Scan, entry: ConfigEntry, w_star: int, settings: Settings, base: pc.Config
) -> list[str]:
    """Per-config input checks (the analysis refuses to evaluate otherwise)."""
    problems: list[str] = []
    metas = [m for _, _, m in scan]
    hashes = sorted({str(m.get("config_hash")) for m in metas})
    if hashes != [entry.hash]:
        problems.append(f"{label}: config_hash {hashes} != the committed hash {entry.hash!r}")
    if any(m.get("steps_requested") != settings.steps for m in metas):
        problems.append(f"{label}: steps_requested is not {settings.steps} in every seed")
    want_log = "summary" if label.startswith("TC(") else "full"
    bad_log = sorted({str(m.get("log")) for m in metas if m.get("log") != want_log})
    if bad_log:
        problems.append(f"{label}: run with --log {bad_log}, the gate needs --log {want_log}")
    widths = expected_widths(label, w_star)
    seen: set[str] = set()
    for m in metas:
        for p in pr.layout_problems(m, widths=widths, base=base):
            text = f"{label}: {p.split(': ', 1)[-1]}"
            if text not in seen:
                seen.add(text)
                problems.append(text)
    if entry.config is not None and not problems:
        try:
            committed = json.loads(entry.config.read_text(encoding="utf-8"))
        except (OSError, ValueError) as exc:
            problems.append(f"{label}: cannot read the committed config {entry.config}: {exc}")
        else:
            if any(_strip_seed(m["config"]) != _strip_seed(committed) for m in metas):
                problems.append(f"{label}: run_meta config differs from the committed config file")
    return problems


def cross_problems(scans: Mapping[str, Scan]) -> list[str]:
    """Checks between configs: TC(w') differs from T only in the first maker seat's width, the
    rotations of H are cyclic, the seeds are the same."""
    problems: list[str] = []
    if "T" in scans:
        t_cfg = _strip_seed(scans["T"][0][2]["config"], first_maker_width=True)
        for label, scan in scans.items():
            if label.startswith("TC(") and _strip_seed(scan[0][2]["config"], True) != t_cfg:
                problems.append(f"{label} differs from T in more than the first maker seat's width")
    if "H" in scans:
        h = [s["half_spread_ticks"] for s in scans["H"][0][2]["config"]["seats"][N_TRADER_SEATS:]]
        for r in (1, 2, 3):
            label = f"H-r{r}"
            if label in scans:
                got = [
                    s["half_spread_ticks"]
                    for s in scans[label][0][2]["config"]["seats"][N_TRADER_SEATS:]
                ]
                if got != h[r:] + h[:r]:
                    problems.append(f"{label} is not the cyclic rotation of H by {r}: {got}")
    reference = None
    for label, scan in scans.items():
        seeds = [s for s, _, _ in scan]
        if reference is None:
            reference = seeds
        elif seeds != reference:
            problems.append(f"{label} does not have the same seeds as the other configs")
    return problems


# --------------------------------------------------------------------------------------
# Reading the runner's files
# --------------------------------------------------------------------------------------


def check_summary_steps(
    label: str, seed: int, rows: Sequence[Mapping[str, float]], meta: Mapping[str, Any]
) -> None:
    """The runner's summary rows and run_meta must agree on how many steps ran."""
    for r in rows:
        if r["steps"] != meta.get("steps_completed"):
            raise InputError(
                f"{label} seed {seed}: summary.csv says steps {r['steps']:g} but run_meta "
                f"steps_completed is {meta.get('steps_completed')}"
            )


# The summary.csv columns an analysis reads; inf or NaN in one is a damaged file.
SUMMARY_FINITE = (
    "seed", "agent", "final_inventory", "final_cash", "final_pnl_fund", "edge_fund",
    "inventory_fund", "volume", "steps", "mean_sq_inventory",
)  # fmt: skip


def check_accounts(
    label: str, seed: int, rows: Sequence[Mapping[str, float]], meta: Mapping[str, Any]
) -> None:
    """Exactly one summary row per account, or the integrity sums would run over a part."""
    problem = pm.account_set_problem(rows, meta)
    if problem is not None:
        raise InputError(f"{label} seed {seed}: {problem}")


def read_summary(directory: Path) -> dict[int, list[dict[str, float]]]:
    """``summary.csv`` rows by seed (``status`` dropped)."""
    path = directory / "summary.csv"
    try:
        handle = path.open(newline="", encoding="utf-8")
    except OSError as exc:
        raise InputError(f"cannot read {path}: {exc}") from None
    rows: dict[int, list[dict[str, float]]] = {}
    with handle:
        reader = csv.DictReader(handle)
        fields = reader.fieldnames or []
        for col in ("seed", "agent", "final_inventory", "final_cash", "final_pnl_fund", "steps"):
            if col not in fields:
                raise InputError(f"{path}: column {col!r} missing")
        for col in ("edge_fund", "inventory_fund", "volume"):
            if col not in fields:
                raise InputError(f"{path}: column {col!r} missing (needs the 4a runner)")
        for raw in reader:
            try:
                row = {k: float(raw[k]) for k in fields if k != "status"}
            except (TypeError, ValueError) as exc:  # TypeError: a short row
                raise InputError(f"{path}: {exc}") from None
            for col in SUMMARY_FINITE:
                if col in row and not math.isfinite(row[col]):
                    raise InputError(f"{path} line {reader.line_num}: {col} is {row[col]}")
            rows.setdefault(int(row["seed"]), []).append(row)
    return rows


def _row(rows: Sequence[Mapping[str, float]], agent: int, where: str) -> Mapping[str, float]:
    mine = [r for r in rows if int(r["agent"]) == agent]
    if len(mine) != 1:
        raise InputError(f"{where}: {len(mine)} summary rows for account {agent}")
    return mine[0]


def _opening(meta: Mapping[str, Any]) -> float:
    try:
        return float(meta["config"]["market"]["opening_price_ticks"])
    except (KeyError, TypeError, ValueError):
        raise InputError("run_meta.json has no config.market.opening_price_ticks") from None


# --------------------------------------------------------------------------------------
# Per-seed reductions
# --------------------------------------------------------------------------------------


@dataclass
class MakerSeed:
    """One maker in one seed (the numbers only the gate computes)."""

    agent: int
    seat: int
    width: int
    fills: int
    volume: int
    edge: float  # the runner's edge_fund
    n_trades: int
    m0_num: float
    m0_den: float
    mh: dict[int, tuple[float, float, int]]  # h -> (num, den, dropped fills)
    move: dict[int, float]  # h -> sum s q (V_{t+h} - V_t) over kept fills
    ref: tuple[float, float, int]  # (num, den, dropped) of the reference markout at h = 10
    spread: float
    adverse: float
    dec_den: float
    stats: p3.MakerStats


@dataclass
class GateSeed:
    seed: int
    makers: list[MakerSeed]
    err_quiet: float
    err_stressed: float
    spread: float
    depth: float
    trades: float
    inf_abs: dict[int, tuple[float, float]]  # informed agent -> (mean |q| in A, in B)


def _slice(bounds: tuple[int, int]) -> slice:
    return slice(bounds[0] - 1, bounds[1])


def _nanmean(values: np.ndarray) -> float:
    finite = values[np.isfinite(values)]
    return float(np.mean(finite)) if finite.size else math.nan


def gate_seed(
    data: SeedData, trades: Trades, settings: Settings, rows: Sequence[Mapping[str, float]]
) -> GateSeed:
    """Every maker-level and market-level number of one complete seed (gate only)."""
    meta = data.meta
    roles = pr.roles_of(meta)
    v = pm.v_path(_opening(meta), data.market["fundamental"])
    ref = data.market["reference_price"]
    opening = _opening(meta)
    makers: list[MakerSeed] = []
    for index, seat in enumerate(roles.makers):
        a = seat.agent
        f = pm.agent_fills(trades, a)
        m0 = pm.markout_parts(f, v, 0)
        mh: dict[int, tuple[float, float, int]] = {}
        move: dict[int, float] = {}
        for h in HORIZONS:
            part = pm.markout_parts(f, v, h)
            mh[h] = (part.num, part.den, part.dropped_fills)
            move[h] = pm.post_fill_move(f, v, h)[0]
        r10 = pm.ref_markout_parts(f, ref, REF_HORIZON)
        dec = pm.decomposition_parts(f, v, ref, opening)
        makers.append(
            MakerSeed(
                agent=a,
                seat=index,
                width=int(p3._param(seat, "half_spread_ticks")),
                fills=int(data.fills[-1, a]),
                volume=int(data.volume[-1, a]),
                edge=float(_row(rows, a, f"seed {data.seed}")["edge_fund"]),
                n_trades=int(f.step.size),
                m0_num=m0.num,
                m0_den=m0.den,
                mh=mh,
                move=move,
                ref=(r10.num, r10.den, r10.dropped_fills),
                spread=dec.spread,
                adverse=dec.adverse,
                dec_den=dec.den,
                stats=pr.maker_stats_agent(data, trades, a),
            )
        )
    full = _slice(settings.window_full)
    err = np.abs(ref - data.market["fundamental"])[full]
    regime = data.market["regime"][full]
    quiet = err[regime == "quiet"]
    stressed = err[regime == "stressed"]
    market = data.market
    inf_abs: dict[int, tuple[float, float]] = {}
    for seat in roles.informed:
        q = np.abs(data.inventory[:, seat.agent]).astype(float)
        inf_abs[seat.agent] = (
            float(np.mean(q[_slice(settings.window_a)])),
            float(np.mean(q[_slice(settings.window_b)])),
        )
    return GateSeed(
        seed=data.seed,
        makers=makers,
        err_quiet=float(np.mean(quiet)) if quiet.size else math.nan,
        err_stressed=float(np.mean(stressed)) if stressed.size else math.nan,
        spread=_nanmean(market["spread"]),
        depth=float(np.mean(market["bid_depth"] + market["ask_depth"])),
        trades=float(np.mean(market["trades"])),
        inf_abs=inf_abs,
    )


def acct_problems_seed(
    data: SeedData, trades: Trades, rows: Sequence[Mapping[str, float]]
) -> list[str]:
    """ACCT, all parts, for one complete full-log seed."""
    problems = pm.acct_problems_summary(rows, data.seed)
    v = pm.v_path(_opening(data.meta), data.market["fundamental"])
    for agent in pr.maker_agents(data.meta):
        r = _row(rows, agent, f"seed {data.seed}")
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


@dataclass
class FullConfig:
    """A full-log config reduced."""

    label: str
    seeds: list[int]
    metas: list[dict[str, Any]]
    summaries: list[p3.Summary]
    thin: list[SeedData]
    book_bad: list[tuple[int, int]]
    acct: dict[int, list[str]]
    gate: list[GateSeed]
    incomplete: list[int]
    first_edge: np.ndarray


def reduce_full(
    label: str, scan: Scan, settings: Settings, *, gate: bool, keep_thin: bool
) -> FullConfig:
    """Stream one full-log config: integrity reductions always; the maker-level numbers only
    when ``gate`` (``explore`` passes False and never reaches ``gate_seed``)."""
    p3s = settings.p3()
    rows = read_summary(scan[0][1].parent)
    out = FullConfig(label, [], [], [], [], [], {}, [], [], np.array([]))
    first_edge: list[float] = []
    for data, trades, parents in p3._items(scan):
        seed = data.seed
        if seed not in rows:
            raise InputError(f"{label}: summary.csv has no rows for seed {seed}")
        check_summary_steps(label, seed, rows[seed], data.meta)
        check_accounts(label, seed, rows[seed], data.meta)
        out.seeds.append(seed)
        out.metas.append(data.meta)
        s = pr.summarize_roles(data, trades, parents, p3s)
        if keep_thin and s.thin is not None:
            out.thin.append(s.thin)
        s.thin = None
        out.summaries.append(s)
        out.book_bad += pr.check_book([data], label).detail["violations"]
        if gate:
            first_edge.append(
                float(_row(rows[seed], FIRST_MAKER_AGENT, f"{label} seed {seed}")["edge_fund"])
            )
        complete = (
            data.n_steps == settings.steps and data.meta.get("steps_completed") == settings.steps
        )
        if not complete:
            out.incomplete.append(seed)
            out.acct[seed] = pm.acct_problems_summary(rows[seed], seed)
            continue
        out.acct[seed] = acct_problems_seed(data, trades, rows[seed])
        if gate:
            out.gate.append(gate_seed(data, trades, settings, rows[seed]))
    out.first_edge = np.array(first_edge)
    return out


@dataclass
class TcConfig:
    label: str
    width: int
    seeds: list[int]
    edge: np.ndarray
    mk4: list[str]
    acct: list[str]
    cons_t: list[str]
    metas: list[dict[str, Any]]


def reduce_summary(label: str, scan: Scan) -> TcConfig:
    """A summary-log config: MK4, CONS-T and ACCT's runner parts, and the first maker seat's
    runner ``edge_fund`` per seed."""
    rows = read_summary(scan[0][1].parent)
    mk4: list[str] = []
    acct: list[str] = []
    cons_t: list[str] = []
    edge: list[float] = []
    for seed, _, meta in scan:
        if seed not in rows:
            raise InputError(f"{label}: summary.csv has no rows for seed {seed}")
        check_summary_steps(label, seed, rows[seed], meta)
        check_accounts(label, seed, rows[seed], meta)
        mk4 += pt.mk4_problems(meta, seed)
        acct += pm.acct_problems_summary(rows[seed], seed)
        for column in ("final_inventory", "final_cash"):
            total = sum(r[column] for r in rows[seed])
            if total != 0.0:
                cons_t.append(f"seed {seed}: {column} sums to {total:g}, not 0")
        edge.append(float(_row(rows[seed], FIRST_MAKER_AGENT, f"{label} seed {seed}")["edge_fund"]))
    return TcConfig(
        label,
        _tc_width(label),
        [s for s, _, _ in scan],
        np.array(edge),
        mk4,
        acct,
        cons_t,
        [m for _, _, m in scan],
    )


# --------------------------------------------------------------------------------------
# Integrity and population items (explore and gate)
# --------------------------------------------------------------------------------------


def _count_item(id_: str, config: str, statistic: str, threshold: str, problems: list[str]) -> Item:
    return Item(
        id_,
        config,
        statistic,
        threshold,
        "pass" if not problems else "fail",
        True,
        estimate=float(len(problems)),
        note="; ".join(problems[:3]),
    )


def acct_item(label: str, acct: Mapping[int, list[str]], *, counts_only: bool) -> Item:
    bad = [p for ps_ in acct.values() for p in ps_]
    failing = sum(1 for v in acct.values() if v)
    passing = len(acct) - failing
    if counts_only:  # explore: its Python E per maker is the WC-MARKOUT numerator
        return Item(
            "ACCT",
            label,
            "accounting ties (pass/fail counts only)",
            "every seed",
            "pass" if not failing else "fail",
            True,
            note=f"{passing} seeds pass, {failing} fail",
        )
    return _count_item(
        "ACCT",
        label,
        "per account edge_fund + inventory_fund = final_pnl_fund; sums over accounts = 0; "
        "Python E and sum q s (V_T - p) tie per maker",
        "every seed within the tolerance",
        bad,
    )


def full_integrity_items(cfg: FullConfig, *, explore: bool) -> list[Item]:
    label = cfg.label
    items = [_from_check(r, label) for r in pr.integrity_checks(cfg.summaries, label)]
    items.append(
        _count_item(
            "BOOK",
            label,
            "steps with best_bid >= best_ask when both exist",
            "0 violations in every seed and step",
            [f"seed {s} step {t}" for s, t in cfg.book_bad],
        )
    )
    items.append(acct_item(label, cfg.acct, counts_only=explore))
    return items


def tc_integrity_items(tc: TcConfig) -> list[Item]:
    return [
        _count_item(
            "MK4",
            tc.label,
            "status, steps completed and expected-zero counters (maker_marketable, "
            "rejected_orders, rejected_cancels)",
            "status running, all steps completed and all counters 0 in every seed",
            tc.mk4,
        ),
        _count_item(
            "CONS-T",
            tc.label,
            "final_inventory and final_cash each sum to 0 over accounts (summary.csv)",
            "exactly 0 in every seed",
            tc.cons_t,
        ),
        _count_item(
            "ACCT",
            tc.label,
            "runner parts: edge_fund + inventory_fund = final_pnl_fund per account; sums = 0",
            "every seed within the tolerance",
            tc.acct,
        ),
    ]


def pop_items(cfg: FullConfig, settings: Settings) -> list[Item]:
    """POP-T: ANCHOR-T, ST1-T, ST2-T, ST3-T, CAPSHARE-T on T."""
    if cfg.incomplete or not cfg.thin:
        return [
            _unevaluable(id_, "T", "needs a complete run", "see thresholds file", "incomplete run")
            for id_ in POP_IDS
        ]
    data = p3.ConfigData("T", cfg.summaries, cfg.thin)
    return [_from_check(r, "T", gated=True) for r in pr.population_checks(data, settings.p3())]


# --------------------------------------------------------------------------------------
# Gate-only items
# --------------------------------------------------------------------------------------


def _ci(values: np.ndarray, level: float, s: Settings) -> pm.Boot:
    return pm.mean_ci(values, level=level, n_resamples=s.n_resamples)


def _pooled(num: np.ndarray, den: np.ndarray, level: float, s: Settings) -> pm.Boot:
    return pm.pooled_ratio_ci(num, den, level=level, n_resamples=s.n_resamples)


def look_items(t: FullConfig, h: FullConfig, s: Settings) -> list[Item]:
    """LOOK on T and H: per maker the per-seed post-fill move at h = 10, CI of the mean over
    seeds, Bonferroni k = 8; a CI that excludes 0 is a flag for the replication rule."""
    level = bonferroni(LOOK_FAMILY)
    out: list[Item] = []
    for cfg in (t, h):
        widths = tuple(m.width for m in cfg.gate[0].makers)
        for i in range(len(widths)):
            totals = np.array([g.makers[i].move[LOOK_HORIZON] for g in cfg.gate])
            b = _ci(totals, level, s)
            item = _interval_item(
                "LOOK",
                cfg.label,
                f"{cfg.label} seat {i}",
                f"mean over seeds of sum s q (V_t+{LOOK_HORIZON} - V_t) over the maker's fills",
                f"CI (Bonferroni k = {LOOK_FAMILY}) contains 0",
                b,
                "pass" if (not b.unevaluable and b.low <= 0.0 <= b.high) else "fail",
            )
            if item.status == "fail" and not b.unevaluable:
                item.status = "flagged"
                item.flag = Flag("LOOK", cfg.label, i, "above" if b.low > 0.0 else "below", widths)
            out.append(item)
    return out


def _by_width(cfgs: Sequence[FullConfig], attr: str) -> dict[int, np.ndarray]:
    """``attr`` of the maker with each width, shape (rotations, seeds)."""
    n = len(cfgs[0].gate)
    out: dict[int, np.ndarray] = {w: np.zeros((len(cfgs), n)) for w in pc.H_WIDTHS}
    for r, cfg in enumerate(cfgs):
        for k, g in enumerate(cfg.gate):
            for m in g.makers:
                out[m.width][r, k] = getattr(m, attr)
    return out


def wc_items(rotations: Sequence[FullConfig], s: Settings) -> list[Item]:
    """WC-FILLS and WC-MARKOUT: H and its three rotations, each width averaged (fills, shares)
    or summed (markout numerator and denominator) over the four."""
    level = bonferroni(len(WC_WIDTHS))
    fills = _by_width(rotations, "fills")
    volume = _by_width(rotations, "volume")
    num = _by_width(rotations, "edge")  # the runner's edge_fund (thresholds: Setup)
    den = _by_width(rotations, "m0_den")
    out: list[Item] = []
    for metric, arrays in (("fills", fills), ("shares", volume)):
        mean = {w: arrays[w].mean(axis=0) for w in arrays}
        for w in WC_WIDTHS:
            b = pm.mean_diff_ci(mean[1], mean[w], level=level, n_resamples=s.n_resamples)
            out.append(
                _interval_item(
                    "WC-FILLS",
                    "H",
                    f"{metric} w={w}",
                    f"per seed {metric}(w=1) - {metric}(w={w}), averaged over the four rotations",
                    f"CI (Bonferroni k = {len(WC_WIDTHS)}) strictly above 0",
                    b,
                    "pass" if (not b.unevaluable and b.low > 0.0) else "fail",
                )
            )
    pooled_num = {w: num[w].sum(axis=0) for w in num}
    pooled_den = {w: den[w].sum(axis=0) for w in den}
    for w in WC_WIDTHS:
        b = pm.pooled_ratio_diff_ci(
            pooled_num[1],
            pooled_den[1],
            pooled_num[w],
            pooled_den[w],
            level=level,
            n_resamples=s.n_resamples,
        )
        out.append(
            _interval_item(
                "WC-MARKOUT",
                "H",
                f"w={w}",
                f"pooled m_0(w=1) - m_0(w={w}), four rotations, all seeds",
                f"CI (Bonferroni k = {len(WC_WIDTHS)}) strictly below 0",
                b,
                "pass" if (not b.unevaluable and b.high < 0.0) else "fail",
            )
        )
    return out


def seat_items(volumes: np.ndarray, s: Settings, widths: Sequence[int] = ()) -> list[Item]:
    """SEAT: each maker seat's share of the four makers' volume per seed (seeds with no maker
    volume excluded and counted; more than 1% excluded makes the item unevaluable, a failure);
    CI of the mean (Bonferroni k = 4) inside [0.24, 0.26].

    ``volumes`` has shape (4, seeds). A CI that excludes 0.25 is a flag (the replication rule);
    one that contains 0.25 but leaves the band is unpowered, not a seat effect."""
    n_seats, n = volumes.shape
    total = volumes.sum(axis=0)
    keep = total > 0.0
    excluded = int(n - keep.sum())
    statistic = "mean over seeds of the seat's share of the four makers' volume"
    threshold = f"CI (Bonferroni k = {n_seats}) inside [{SEAT_BAND[0]}, {SEAT_BAND[1]}]"
    if excluded > SEAT_MAX_EXCLUDED * n or keep.sum() < 2:
        return [
            _unevaluable(
                "SEAT",
                "T",
                statistic,
                threshold,
                f"{excluded} of {n} seeds have no maker volume (more than 1%)",
                detail={"excluded": excluded},
            )
        ]
    level = bonferroni(n_seats)
    out: list[Item] = []
    for i in range(n_seats):
        shares = volumes[i, keep] / total[keep]
        b = _ci(shares, level, s)
        inside = (not b.unevaluable) and b.low >= SEAT_BAND[0] and b.high <= SEAT_BAND[1]
        excludes = (not b.unevaluable) and (b.low > SEAT_CENTRE or b.high < SEAT_CENTRE)
        band = "pass" if inside else "fail"
        half = (b.high - b.low) / 2.0 if not b.unevaluable else math.nan
        note = f"{excluded} seed(s) excluded (no maker volume)" if excluded else ""
        if not b.unevaluable and not inside and not excludes:
            note = "; ".join(
                x for x in (note, "inconclusive (unpowered), not evidence of a seat effect") if x
            )
        if not b.unevaluable and half > SEAT_WIDE_HALF_WIDTH:
            note = "; ".join(
                x
                for x in (
                    note,
                    f"half-width {half:.4f} exceeds 0.005: the power estimate was wrong",
                )
                if x
            )
        item = _interval_item(
            "SEAT",
            "T",
            f"seat {i}",
            statistic,
            threshold,
            b,
            band,
            note=note,
            detail={"excluded": excluded, "band_status": band, "half_width": half},
        )
        if excludes:
            item.status = "flagged"
            item.flag = Flag(
                "SEAT", "T", i, "above" if b.low > SEAT_CENTRE else "below", tuple(widths)
            )
        out.append(item)
    return out


def tune_conf_items(t_edge: np.ndarray, tcs: Mapping[int, TcConfig], s: Settings) -> list[Item]:
    """TUNE-CONF: per w', per seed the first maker seat's runner edge in TC(w') minus in T;
    fails if any CI (Bonferroni k = number of w') lies strictly above 0. Also the out-of-sample
    g(w*) = max(0, best deviation's mean gain)."""
    k = len(tcs)
    level = bonferroni(k)
    out: list[Item] = []
    gains: dict[int, float] = {}
    for w, tc in sorted(tcs.items()):
        diff = tc.edge - t_edge
        b = _ci(diff, level, s)
        gains[w] = float(np.mean(diff))
        half = (b.high - b.low) / 2.0 if not b.unevaluable else math.nan
        out.append(
            _interval_item(
                "TUNE-CONF",
                "TC",
                f"w'={w}",
                "per seed E of the first maker seat in TC(w') minus in T (runner edge_fund)",
                f"CI (Bonferroni k = {k}) not strictly above 0",
                b,
                "pass" if (not b.unevaluable and b.low <= 0.0) else "fail",
                detail={"half_width": half},
                note=f"half-width {half:.6g}" if not math.isnan(half) else "",
            )
        )
    best = max([0.0, *gains.values()])
    # The best response among the w' with a positive mean gain (None: no deviation gains, so w*
    # itself is the response; ties go to the smallest w').
    argmax = min((w for w, g in gains.items() if g == best), default=None) if best > 0 else None
    out.append(
        Item(
            "OOS-G",
            "TC",
            "out-of-sample g(w*) = max over w' of mean (E in TC(w') - E in T), at least 0",
            NONE,
            "info",
            False,
            estimate=best,
            note="the not-rejected set is the tuning one (decisions.md); "
            "only the w* column is rerun; "
            + (f"argmax w'={argmax}" if argmax is not None else "no deviation gains"),
            detail={"gains": {str(w): g for w, g in gains.items()}, "argmax": argmax},
        )
    )
    return out


def _regime_d(
    num_cfg: FullConfig, den_cfg: FullConfig, regime: str, s: Settings, alias: str
) -> Item:
    attr = "err_quiet" if regime == "quiet" else "err_stressed"
    a = np.array([getattr(g, attr) for g in num_cfg.gate])
    b = np.array([getattr(g, attr) for g in den_cfg.gate])
    ok = np.isfinite(a) & np.isfinite(b) & (a > 0.0) & (b > 0.0)
    excluded = int((~ok).sum())
    d = np.log(a[ok] / b[ok])
    note = f"{excluded} seed(s) excluded"
    if alias == "F1*" and den_cfg.label == "F1":
        note += "; F1* = F1 (w* = 2), run once and reported under both names"
    if d.size < 2:
        return _unevaluable(
            "REF-V",
            "T",
            "mean over seeds of d = ln(mean |ref - V| in T / in the baseline)",
            NONE,
            "fewer than 2 usable seeds",
            gated=False,
            unit=f"{regime} vs {alias}",
            detail={"excluded": excluded},
        )
    b_ = _ci(d, REPORT_LEVEL, s)
    return _info(
        "REF-V",
        "T",
        f"{regime} vs {alias}",
        f"mean over seeds of d = ln(mean |ref - V| in T / in {alias}), steps 1,001-10,000",
        b_,
        note=note + "; expected d >= 0",
        detail={"excluded": excluded},
    )


def reported_items(cfgs: Mapping[str, FullConfig], w_star: int, s: Settings) -> list[Item]:
    """Every reported-only item with the forms in the thresholds file."""
    out: list[Item] = []
    t, f1 = cfgs["T"], cfgs["F1"]
    f1_star = cfgs.get("F1*", f1)
    star_alias = "F1*"
    for regime in ("quiet", "stressed"):
        out.append(_regime_d(t, f1_star, regime, s, star_alias))
        out.append(_regime_d(t, f1, regime, s, "F1"))
    for label, cfg in (("T", t), ("F1", f1), *((("F1*", f1_star),) if "F1*" in cfgs else ())):
        for regime in ("quiet", "stressed"):
            attr = "err_quiet" if regime == "quiet" else "err_stressed"
            vals = np.array([getattr(g, attr) for g in cfg.gate])
            ok = vals[np.isfinite(vals)]
            note = f"{vals.size - ok.size} seed(s) without a {regime} step excluded"
            if label == "F1":
                note += f"; Phase 3 DX-3 in F: {DX3[0]} / {DX3[1]} ticks"
            if ok.size < 2:
                out.append(
                    _unevaluable(
                        "REF-V-LEVEL",
                        label,
                        "mean |ref - V|, ticks",
                        NONE,
                        "fewer than 2 seeds",
                        gated=False,
                        unit=f"{label} {regime}",
                    )
                )
                continue
            out.append(
                _info(
                    "REF-V-LEVEL",
                    label,
                    f"{label} {regime}",
                    f"mean over seeds of mean |ref - V| in {regime} steps 1,001-10,000 (ticks)",
                    _ci(ok, REPORT_LEVEL, s),
                    note=note,
                )
            )
    # informed inventory drift in T
    agents = sorted(t.gate[0].inf_abs)
    for agent in agents:
        a = np.array([g.inf_abs[agent][0] for g in t.gate])
        b = np.array([g.inf_abs[agent][1] for g in t.gate])
        zero_a = a <= 0.0
        ok = ~zero_a & (b > 0.0)
        d = np.log(b[ok] / a[ok])
        excluded = int((~ok).sum())
        detail = {"excluded": excluded, "excluded_zero_a": int(zero_a.sum())}
        stmt = "mean over seeds of ln(mean |q| in B / mean |q| in A), informed seat in T"
        if d.size < 2:
            out.append(
                _unevaluable(
                    "INF-DRIFT",
                    "T",
                    stmt,
                    NONE,
                    "fewer than 2 seeds with a usable mean",
                    gated=False,
                    unit=f"agent {agent}",
                    detail=detail,
                )
            )
        else:
            out.append(
                _info(
                    "INF-DRIFT",
                    "T",
                    f"agent {agent}",
                    stmt,
                    _ci(d, REPORT_LEVEL, s),
                    note=f"{excluded} seed(s) excluded (zero mean in A, or in B)",
                    detail=detail,
                )
            )
    # markouts, MK1, MK2 per maker in H and T
    rot = [cfgs[lb] for lb in ("H", "H-r1", "H-r2", "H-r3")]
    for cfg in (cfgs["H"], t):
        out += _maker_reports(cfg, s)
    out += _decomposition_items(rot, s)
    out += _market_items(t, s)
    out += _seat_edge_items(t, s)
    out += _position_items(rot, s)
    return out


def _table_row(h: str, b: pm.Boot, kept: int, dropped: int, **extra: Any) -> dict[str, Any]:
    return {
        "h": h,
        "estimate": None if math.isnan(b.estimate) else b.estimate,
        "low": None if b.unevaluable else b.low,
        "high": None if b.unevaluable else b.high,
        "level": b.level,
        "kept_fills": kept,
        "dropped_fills": dropped,
        **extra,
    }


def _maker_reports(cfg: FullConfig, s: Settings) -> list[Item]:
    p3s = s.p3()
    out: list[Item] = []
    n_seats = len(cfg.gate[0].makers)
    for i in range(n_seats):
        ms = [g.makers[i] for g in cfg.gate]
        total = sum(m.n_trades for m in ms)
        m0 = _pooled(
            np.array([m.m0_num for m in ms]), np.array([m.m0_den for m in ms]), REPORT_LEVEL, s
        )
        rows = []
        for h in HORIZONS:
            num = np.array([m.mh[h][0] for m in ms])
            den = np.array([m.mh[h][1] for m in ms])
            dropped = sum(m.mh[h][2] for m in ms)
            move = _ci(np.array([m.move[h] for m in ms]), REPORT_LEVEL, s)
            rows.append(
                _table_row(
                    str(h),
                    _pooled(num, den, REPORT_LEVEL, s),
                    total - dropped,
                    dropped,
                    move=_boot_dict(move),
                )
            )
        r_dropped = sum(m.ref[2] for m in ms)
        rows.append(
            _table_row(
                "ref10",
                _pooled(
                    np.array([m.ref[0] for m in ms]),
                    np.array([m.ref[1] for m in ms]),
                    REPORT_LEVEL,
                    s,
                ),
                total - r_dropped,
                r_dropped,
            )
        )
        unit = f"{cfg.label} seat {i}"
        out.append(
            _info(
                "MARKOUT",
                cfg.label,
                unit,
                "pooled markout per share at h = 1, 10, 50, 100 against V, and at h = 10 "
                "against the reference price; post-fill move per horizon",
                m0,
                note=f"width {ms[0].width}; estimate and CI are m_0",
                detail={"m0": _boot_dict(m0), "table": rows},
            )
        )
        pnl = np.array([m.stats.pnl_mid for m in ms])
        out.append(
            _info("MK1", cfg.label, unit, "mean terminal pnl_mid", _ci(pnl, REPORT_LEVEL, s))
        )
        mk2 = pr.check_mk2_agent(
            [m.stats for m in ms],
            half_spread=float(ms[0].width),
            config=cfg.label,
            id_="MK2",
            settings=p3s,
        )
        item = _from_check(mk2, cfg.label, gated=False)
        item.unit = unit
        if item.status != "unevaluable":
            item.status = "info"
            item.note = (
                "bound met" if mk2.passed else "bound not met"
            ) + " (a heuristic bound in a multi-maker field, ADR-009 s10)"
        out.append(item)
    return out


def _decomposition_items(rot: Sequence[FullConfig], s: Settings) -> list[Item]:
    spread = _by_width(rot, "spread")
    adverse = _by_width(rot, "adverse")
    den = _by_width(rot, "dec_den")
    out: list[Item] = []
    for w in pc.H_WIDTHS:
        sp, ad, dn = spread[w].sum(axis=0), adverse[w].sum(axis=0), den[w].sum(axis=0)
        bs, ba = _pooled(sp, dn, REPORT_LEVEL, s), _pooled(ad, dn, REPORT_LEVEL, s)
        bt = _pooled(sp + ad, dn, REPORT_LEVEL, s)
        out.append(
            _info(
                "DECOMP",
                "H",
                f"w={w}",
                "per share s (V_t - p) = s (c_t - p) + s (V_t - c_t), pooled over the four "
                "rotations (c_t = reference at the end of step t - 1)",
                bt,
                note="estimate is the total; spread, adverse and total in detail",
                detail={
                    "spread": _boot_dict(bs),
                    "adverse": _boot_dict(ba),
                    "total": _boot_dict(bt),
                },
            )
        )
    return out


def _market_items(t: FullConfig, s: Settings) -> list[Item]:
    out = []
    for unit, attr in (("spread", "spread"), ("depth", "depth"), ("trades", "trades")):
        vals = np.array([getattr(g, attr) for g in t.gate])
        ok = vals[np.isfinite(vals)]
        stmt = {
            "spread": "mean over seeds of the mean spread per step in T "
            "(ticks, both sides present)",
            "depth": "mean over seeds of the mean depth per step in T (bid + ask)",
            "trades": "mean over seeds of trades per step in T",
        }[unit]
        if ok.size < 2:
            out.append(
                _unevaluable(
                    "MARKET-T", "T", stmt, NONE, "fewer than 2 seeds", gated=False, unit=unit
                )
            )
        else:
            out.append(_info("MARKET-T", "T", unit, stmt, _ci(ok, REPORT_LEVEL, s)))
    return out


def _seat_edge_items(t: FullConfig, s: Settings) -> list[Item]:
    out = []
    for i in range(len(t.gate[0].makers)):
        ms = [g.makers[i] for g in t.gate]
        b = _pooled(
            np.array([m.edge for m in ms]), np.array([float(m.volume) for m in ms]), REPORT_LEVEL, s
        )
        out.append(
            _info(
                "SEAT-EDGE",
                "T",
                f"seat {i}",
                "pooled runner edge_fund per share traded, by seat",
                b,
            )
        )
    return out


def _position_items(rot: Sequence[FullConfig], s: Settings) -> list[Item]:
    out = []
    for r, cfg in enumerate(rot):
        for i in range(len(cfg.gate[0].makers)):
            ms = [g.makers[i] for g in cfg.gate]
            volume = float(sum(m.volume for m in ms))
            edge = sum(m.edge for m in ms) / volume if volume > 0 else None
            out.append(
                Item(
                    "H-POSITION",
                    cfg.label,
                    "mean fills per seed by maker position (rotation of H)",
                    NONE,
                    "info",
                    False,
                    f"r{r} seat {i}",
                    estimate=float(np.mean([m.fills for m in ms])),
                    note=f"width {ms[0].width}; mean shares "
                    f"{volume / len(ms):.6g}; edge per share "
                    f"{'n/a' if edge is None else f'{edge:.6g}'}",
                    detail={
                        "width": ms[0].width,
                        "mean_shares": volume / len(ms),
                        "edge_per_share": edge,
                    },
                )
            )
    return out


# --------------------------------------------------------------------------------------
# Replication rule
# --------------------------------------------------------------------------------------


@dataclass(frozen=True)
class Replication:
    flag: Flag
    ci: pm.Boot
    replicates: bool
    n_seeds: int


def replicate(
    flag: Flag,
    directories: Mapping[str, str | Path],
    settings: Settings = REAL,
    *,
    hashes: Mapping[str, str],
) -> Replication:
    """Recompute a flagged interval on the 501-600 runs: the same statistic for the same unit
    as a 95% percentile CI, no Bonferroni. It replicates if the CI excludes the null value on
    the same side. ``directories`` maps "T" and "H" to the 501-600 run directories."""
    if flag.config not in directories:
        raise InputError(f"no 501-600 directory for config {flag.config!r}")
    scan = lh._scan(directories[flag.config])
    got = [sd for sd, _, _ in scan]
    check_seed_guard("explore", got, settings)
    want = (
        sorted(settings.explore_seeds)
        if settings.explore_seeds is not None
        else list(range(EXPLORE_BLOCK[0], EXPLORE_BLOCK[1] + 1))
    )
    if sorted(got) != want:
        raise SeedRangeError(
            f"replication needs exactly seeds {want[0]}-{want[-1]} ({len(want)} seeds); "
            f"found {len(got)}"
        )
    found = sorted({str(m.get("config_hash")) for _, _, m in scan})
    if found != [hashes.get(flag.config)]:
        raise InputError(
            f"replication data for {flag.config}: config_hash {found} != the gate's "
            f"{hashes.get(flag.config)!r}"
        )
    mk4 = [p for sd, _, m in scan for p in pt.mk4_problems(m, sd)]
    if mk4:
        raise InputError(f"replication data for {flag.config}: MK4: {mk4[0]}")
    base = pc.load_base()
    problems = [
        p for _, _, m in scan for p in pr.layout_problems(m, widths=list(flag.widths), base=base)
    ]
    if problems:
        raise InputError(f"replication data for {flag.config}: {problems[0]}")
    if flag.kind not in ("LOOK", "SEAT"):
        raise InputError(f"unknown flag kind {flag.kind!r}")
    values: list[float] = []
    excluded = 0
    for _, directory, meta in scan:
        data = ps.load_seed_dir(directory)
        agents = pr.maker_agents(meta)
        if flag.kind == "LOOK":
            trades = p3.load_trades(directory / "trades.csv", meta=meta)
            v = pm.v_path(_opening(meta), data.market["fundamental"])
            f = pm.agent_fills(trades, agents[flag.seat])
            values.append(pm.post_fill_move(f, v, LOOK_HORIZON)[0])
        else:
            vols = np.array([float(data.volume[-1, a]) for a in agents])
            if vols.sum() > 0.0:
                values.append(float(vols[flag.seat] / vols.sum()))
            else:
                excluded += 1
    if flag.kind == "SEAT" and excluded > SEAT_MAX_EXCLUDED * len(scan):
        ci = pm.Boot(math.nan, math.nan, math.nan, REPORT_LEVEL, settings.n_resamples, 0, True)
    else:
        ci = pm.mean_ci(np.array(values), level=REPORT_LEVEL, n_resamples=settings.n_resamples)
    if ci.unevaluable:
        same = False
    elif flag.side == "above":
        same = ci.low > flag.null
    else:
        same = ci.high < flag.null
    return Replication(flag, ci, bool(same), len(scan))


REPLICATED_NOTE = "flag replicated on 501-600: Phase 4a stops and goes to the user"


def apply_replication(item: Item, rep: Replication) -> None:
    """Fold a replication result into a flagged item (the reading in the thresholds file)."""
    item.detail["replication"] = {
        **_boot_dict(rep.ci),
        "n_seeds": rep.n_seeds,
        "replicates": rep.replicates,
    }
    if rep.ci.unevaluable:
        item.replicated = None
        item.note = "; ".join(x for x in (item.note, "replication unevaluable") if x)
        return  # the item stays flagged: the verdict stays INCOMPLETE
    item.replicated = rep.replicates
    if rep.replicates:
        item.status = "fail"
        item.note = "; ".join(x for x in (item.note, REPLICATED_NOTE) if x)
    elif item.id == "LOOK":
        item.status = "pass"
        item.note = "; ".join(x for x in (item.note, "flagged, not replicated") if x)
    else:
        item.status = item.detail["band_status"]
        item.note = "; ".join(
            x for x in (item.note, "flagged, not replicated; read by its band") if x
        )


# --------------------------------------------------------------------------------------
# Reports and verdicts
# --------------------------------------------------------------------------------------


@dataclass
class Report:
    mode: str  # "gate" or "explore"
    items: list[Item]
    verdict: str
    void_reasons: list[str]
    seeds: dict[str, list[int]]
    hashes: dict[str, list[str]]
    commits: dict[str, list[str]]
    w_star: int
    attempt: str = ""


def decide(items: Sequence[Item]) -> tuple[str, list[str]]:
    """The verdict by "Reading, fixed now": void items first, then pending replications, then
    the gated items."""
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
    labels: Sequence[str], metas: Mapping[str, Sequence[Mapping[str, Any]]]
) -> tuple[dict[str, list[int]], dict[str, list[str]], dict[str, list[str]]]:
    seeds = {lb: [int(m["seed"]) for m in metas[lb]] for lb in labels}
    hashes = {lb: sorted({str(m.get("config_hash")) for m in metas[lb]}) for lb in labels}
    commits = {lb: sorted({str(m.get("git_commit")) for m in metas[lb]}) for lb in labels}
    return seeds, hashes, commits


def _load_scans(
    m: Manifest, labels: Sequence[str], mode: str, settings: Settings, attempt: str
) -> dict[str, Scan]:
    scans: dict[str, Scan] = {}
    for label in labels:
        scan = lh._scan(m.entries[label].dir)
        try:
            check_seed_guard(mode, [sd for sd, _, _ in scan], settings, attempt)
        except SeedRangeError as exc:
            raise SeedRangeError(f"{label}: {exc}") from None
        scans[label] = scan
    base = pc.load_base()
    problems: list[str] = []
    for label in labels:
        problems += input_problems(label, scans[label], m.entries[label], m.w_star, settings, base)
    if not problems:
        problems += cross_problems(scans)
    if problems:
        raise InputError("; ".join(problems))
    return scans


def run_explore(m: Manifest, settings: Settings = REAL) -> Report:
    """Integrity items and POP-T on T, H and the rotations. No maker-level statistic."""
    _check_tuned(m, settings)
    labels = _check_explore_labels(m)
    scans = _load_scans(m, labels, "explore", settings, "")
    items: list[Item] = []
    metas: dict[str, list[dict[str, Any]]] = {}
    for label in labels:
        cfg = reduce_full(label, scans[label], settings, gate=False, keep_thin=label == "T")
        items += full_integrity_items(cfg, explore=True)
        if label == "T":
            items += pop_items(cfg, settings)
        metas[label] = cfg.metas
    seeds, hashes, commits = _meta_summary(labels, metas)
    bad = [i for i in items if i.gated and i.id in VOID_IDS and i.status != "pass"]
    return Report(
        "explore", items, "INTEGRITY FAIL" if bad else "INTEGRITY OK", [i.id for i in bad],
        seeds, hashes, commits, m.w_star,
    )  # fmt: skip


_GATE_PLACEHOLDERS = (
    ("WC-FILLS", "per seed fills and shares of w=1 minus w, four rotations"),
    ("WC-MARKOUT", "pooled m_0(w=1) - m_0(w)"),
    ("SEAT", "each maker seat's share of the four makers' volume"),
    ("LOOK", "post-fill move per maker"),
    ("TUNE-CONF", "first maker seat's E in TC(w') minus in T"),
)


def run_gate(
    m: Manifest,
    settings: Settings = REAL,
    attempt: str = "1",
    replication_dirs: Mapping[str, str | Path] | None = None,
) -> Report:
    """Evaluate the whole gate (one attempt block) and read it by the thresholds file."""
    labels = _required_gate_labels(m, settings)
    scans = _load_scans(m, labels, "gate", settings, attempt)
    full_labels = [lb for lb in labels if not lb.startswith("TC(")]
    cfgs = {
        lb: reduce_full(lb, scans[lb], settings, gate=True, keep_thin=lb == "T")
        for lb in full_labels
    }
    tcs = {_tc_width(lb): reduce_summary(lb, scans[lb]) for lb in labels if lb.startswith("TC(")}
    items: list[Item] = []
    for lb in full_labels:
        items += full_integrity_items(cfgs[lb], explore=False)
    for tc in tcs.values():
        items += tc_integrity_items(tc)
    incomplete = {lb: c.incomplete for lb, c in cfgs.items() if c.incomplete}
    if incomplete:
        why = f"seeds did not complete {settings.steps} steps: {incomplete}"
        items += pop_items(cfgs["T"], settings)
        items += [
            _unevaluable(id_, "", stat, "see thresholds file", why)
            for id_, stat in _GATE_PLACEHOLDERS
        ]
    else:
        t = cfgs["T"]
        rotations = [cfgs[lb] for lb in ("H", "H-r1", "H-r2", "H-r3")]
        items += look_items(t, cfgs["H"], settings)
        items += wc_items(rotations, settings)
        vols = np.array(
            [[g.makers[i].volume for g in t.gate] for i in range(len(t.gate[0].makers))],
            dtype=float,
        )
        items += seat_items(vols, settings, widths=(m.w_star,) * 4)
        items += tune_conf_items(t.first_edge, tcs, settings)
        items += pop_items(t, settings)
        reported = {lb: cfgs[lb] for lb in full_labels}
        items += reported_items(reported, m.w_star, settings)
    if replication_dirs:
        for item in items:
            if item.status == "flagged" and item.flag and item.flag.config in replication_dirs:
                apply_replication(
                    item,
                    replicate(
                        item.flag,
                        replication_dirs,
                        settings,
                        hashes={lb: m.entries[lb].hash for lb in ("T", "H")},
                    ),
                )
    verdict, reasons = decide(items)
    metas = {lb: cfgs[lb].metas for lb in full_labels}
    metas.update({tc.label: tc.metas for tc in tcs.values()})
    seeds, hashes, commits = _meta_summary(list(metas), metas)
    return Report("gate", items, verdict, reasons, seeds, hashes, commits, m.w_star, attempt)


# --------------------------------------------------------------------------------------
# Rendering
# --------------------------------------------------------------------------------------


def _jsonable(obj: Any) -> Any:
    if isinstance(obj, dict):
        return {str(k): _jsonable(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [_jsonable(x) for x in obj]
    if isinstance(obj, np.generic):
        return _jsonable(obj.item())
    if isinstance(obj, float) and not math.isfinite(obj):
        return None
    if isinstance(obj, Flag):
        return _jsonable(
            {"kind": obj.kind, "config": obj.config, "seat": obj.seat, "side": obj.side,
             "widths": list(obj.widths)}
        )  # fmt: skip
    return obj


def _item_dict(i: Item) -> dict[str, Any]:
    return _jsonable(
        {
            "id": i.id,
            "config": i.config,
            "unit": i.unit,
            "statistic": i.statistic,
            "threshold": i.threshold,
            "status": i.status,
            "result": verdict_word(i),
            "gated": i.gated,
            "estimate": i.estimate,
            "low": i.low,
            "high": i.high,
            "level": i.level,
            "note": i.note,
            "flag": i.flag,
            "replicated": i.replicated,
            "detail": i.detail,
        }
    )


def report_json(report: Report) -> str:
    doc = {
        "mode": report.mode,
        "verdict": report.verdict,
        "void_reasons": report.void_reasons,
        "w_star": report.w_star,
        "attempt": report.attempt,
        "seeds": {k: [v[0], v[-1], len(v)] if v else [] for k, v in report.seeds.items()},
        "config_hashes": report.hashes,
        "git_commits": report.commits,
        "items": [_item_dict(i) for i in report.items],
    }
    return json.dumps(_jsonable(doc), indent=2) + "\n"


def _fmt(value: float | None) -> str:
    return "-" if value is None else f"{value:.6g}"


def _ci_text(i: Item) -> str:
    if i.low is None or i.high is None:
        return "-"
    level = "" if i.level is None else f" @{i.level * 100:.2f}%"
    return f"[{_fmt(i.low)}, {_fmt(i.high)}]{level}"


_COLUMNS = ["check", "config", "unit / statistic", "estimate", "CI", "threshold", "result"]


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
                _fmt(i.estimate),
                _ci_text(i),
                i.threshold,
                verdict_word(i),
            ]
        )
    return rows


def _verdict_line(report: Report) -> str:
    if report.mode == "explore":
        return f"EXPLORE: {report.verdict} (integrity and POP-T only; no gate verdict)"
    return f"GATE: {report.verdict}"


def _footer(report: Report) -> list[str]:
    lines = []
    for label, seeds in report.seeds.items():
        shown = f"{seeds[0]}..{seeds[-1]}" if seeds else "none"
        lines.append(f"config {label}: {len(seeds)} seeds ({shown})")
        lines.append(f"config {label} config_hash: {', '.join(report.hashes[label])}")
        lines.append(f"config {label} git_commit: {', '.join(report.commits[label])}")
    return lines


def _void_line(report: Report) -> str | None:
    if report.verdict != "VOID":
        return None
    replicated = [i.id for i in report.items if i.replicated is True]
    integrity = [r for r in report.void_reasons if r in VOID_IDS]
    parts = []
    if replicated:
        parts.append(f"{', '.join(dict.fromkeys(replicated))}: {REPLICATED_NOTE}.")
    if integrity:
        parts.append(
            f"{', '.join(integrity)}: an integrity check failed, so the attempt is void and is "
            "not a result. The numbers above are reported but void."
        )
    return "VOID ATTEMPT: " + " ".join(parts)


def render_text(report: Report) -> str:
    rows = [_COLUMNS, *_rows(report)]
    widths = [max(len(r[c]) for r in rows) for c in range(len(_COLUMNS))]
    lines = ["  ".join(c.ljust(w) for c, w in zip(r, widths, strict=True)) for r in rows]
    lines += ["", *_footer(report)]
    void = _void_line(report)
    if void:
        lines += ["", void]
    lines += ["", _verdict_line(report)]
    return "\n".join(lines) + "\n"


def render_markdown(report: Report) -> str:
    title = "Phase 4a gate" if report.mode == "gate" else "Phase 4a exploration (T, H, rotations)"
    lines = [f"# {title}", ""]
    void = _void_line(report)
    if void:
        lines += [f"**{void}**", ""]
    lines.append("| " + " | ".join(_COLUMNS) + " |")
    lines.append("|" + "---|" * len(_COLUMNS))
    for row in _rows(report):
        lines.append("| " + " | ".join(c.replace("|", "\\|") for c in row) + " |")
    tables = [i for i in report.items if "table" in i.detail]
    for i in tables:
        lines += [
            "",
            f"### {i.id} {i.config} {i.unit}",
            "",
            "| h | estimate | CI | kept | dropped |",
        ]
        lines.append("|---|---|---|---|---|")
        for r in i.detail["table"]:
            ci = "-" if r["low"] is None else f"[{_fmt(r['low'])}, {_fmt(r['high'])}]"
            lines.append(
                f"| {r['h']} | {_fmt(r['estimate'])} | {ci} | "
                f"{r['kept_fills']} | {r['dropped_fills']} |"
            )
    lines += ["", *(f"- {x}" for x in _footer(report)), "", f"**{_verdict_line(report)}**", ""]
    return "\n".join(lines)


# --------------------------------------------------------------------------------------
# Command line (nothing runs on import)
# --------------------------------------------------------------------------------------


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="phase4a_sanity", description=__doc__.split("\n")[0])
    sub = parser.add_subparsers(dest="command", required=True)
    gate = sub.add_parser("gate", help="the whole Phase 4a gate on a reserved block")
    gate.add_argument("--manifest", required=True)
    gate.add_argument(
        "--attempt",
        choices=sorted(GATE_BLOCKS),
        default="1",
        help="1 = 50,300-50,499 (default), 1r = 50,500-50,699 (void rerun)",
    )
    gate.add_argument("--replicate-t", help="501-600 run directory of T (flag replication)")
    gate.add_argument("--replicate-h", help="501-600 run directory of H (flag replication)")
    gate.add_argument("--out", help="path prefix; writes .md and .json")
    explore = sub.add_parser("explore", help="integrity items and POP-T on seeds 501-600")
    explore.add_argument("--manifest", required=True)
    explore.add_argument("--out", help="path prefix; writes .md and .json")
    return parser


def main(argv: Sequence[str] | None = None, *, settings: Settings = REAL) -> int:
    """Exit 0: the gate passes (explore: no integrity failure); 1: the gate does not pass
    (fail, void or incomplete); 2: an input error or a refused seed range; 3: any other
    exception (a defect in this analysis).

    ``settings`` is overridden only by the unit tests; the command line uses ``REAL``.
    """
    args = _parser().parse_args(argv)
    try:
        manifest = load_manifest(args.manifest)
        if args.command == "gate":
            dirs = {
                k: v for k, v in (("T", args.replicate_t), ("H", args.replicate_h)) if v is not None
            }
            report = run_gate(manifest, settings, args.attempt, dirs or None)
        else:
            report = run_explore(manifest, settings)
    except InputError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    except Exception as exc:  # anything else is a defect in this analysis, not an input problem
        print(f"internal error: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 3
    sys.stdout.write(render_text(report))
    if args.out:
        Path(args.out + ".md").write_text(render_markdown(report), encoding="utf-8", newline="\n")
        Path(args.out + ".json").write_text(report_json(report), encoding="utf-8", newline="\n")
    if args.command == "gate":
        return 0 if report.verdict == "PASS" else 1
    return 0 if report.verdict == "INTEGRITY OK" else 1


if __name__ == "__main__":
    sys.exit(main())
