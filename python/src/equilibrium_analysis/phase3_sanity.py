"""Phase 3 sanity checks, evaluated from runner output.

The specification is ``.10x/sanity/phase-3-thresholds.md``; every check id below (CONS, MK4,
CAP, INF-PX, ACT-A0, ACT-OFF, PAR, P1, ACT-A, P2, ANCHOR-F, MK2-A/P/F, ST1-F, ST2-F, ST3-F and
the config M regression) is defined there and nowhere else. This module only computes them.
The thresholds, windows, bootstrap rule, seed and tolerances are fixed constants here and must
never be edited after a run on a reserved block (hard rules 6 and 7, ADR-006).

Input is the runner's batch layout: ``<dir>/seed_<n>/run_meta.json``, ``market.csv``,
``agents.csv``, ``trades.csv`` and (config F) ``parents.csv``. The seat parameters are read from
``run_meta.json`` ``config.seats[i]`` (seat ``i`` is account ``i + 1``); ``seats[i]`` itself holds
only ``agent`` and ``type``.

Two entry points:

* ``gate``: the full evaluation of configs A, P-on, P-off, F and M on one reserved block of 200
  seeds: exactly 50,100-50,299 (attempt 1, the default) or exactly 50,300-50,499 (``--attempt 1r``,
  the rerun of a void attempt 1). Any other seed set, Phase 2's 50,000-50,099 or a short batch
  included, is an input error.
* ``explore``: config F only, on seeds 401-900; ``--seeds LO-HI`` is required and the batch must
  hold exactly those seeds. It computes only the exploration target items,
  CONS, MK4, CAP, INF-PX and PAR. It reaches no maker number, P1, P2 or any statistic of A,
  P-on or P-off (a test enforces this): every maker-level function is a separate function that
  ``explore`` never calls.

Memory: one seed is loaded at a time and reduced to a small ``Summary``; only the market columns
a Phase 2 check needs are kept (config F: four columns, config M: six plus the accounts).

``Settings`` carries the numbers that are constants in the real gate. ``REAL`` holds them.
Overriding ``Settings`` exists ONLY so the unit tests can run on tiny synthetic inputs; the
command line always uses ``REAL``.
"""

from __future__ import annotations

import argparse
import csv
import math
import sys
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any

import numpy as np

from equilibrium_analysis import phase2_long_horizon as lh
from equilibrium_analysis import phase2_sanity as ps
from equilibrium_analysis.metrics import bootstrap_ci
from equilibrium_analysis.phase2_sanity import CheckResult, InputError, SeedData

# --------------------------------------------------------------------------------------
# Constants fixed by the thresholds file
# --------------------------------------------------------------------------------------

BOOTSTRAP_SEED = ps.BOOTSTRAP_SEED
BOOTSTRAP_LEVEL = ps.BOOTSTRAP_LEVEL
BOOTSTRAP_RESAMPLES = ps.BOOTSTRAP_RESAMPLES
STEPS = 10_000
WINDOW_A = ps.WINDOW_A  # (1,001, 4,000), the Phase 2 windows A and B
WINDOW_B = ps.WINDOW_B  # (7,001, 10,000)
WINDOW_FULL = ps.WINDOW_FULL  # burn-in (steps 1 to 1,000) excluded
# The gate takes exactly one of these seed blocks (thresholds file, "Seeds and attempts").
ATTEMPT_SEEDS = range(50_100, 50_300)  # attempt 1, n = 200
VOID_RERUN_SEEDS = range(50_300, 50_500)  # the rerun of a void attempt 1, n = 200
ATTEMPT_BLOCKS = {"1": ATTEMPT_SEEDS, "1r": VOID_RERUN_SEEDS}
MIN_SEEDS = len(ATTEMPT_SEEDS)
EXPLORE_SEED_RANGE = (401, 900)  # 901-999 are plumbing only (thresholds revision note)
ANCHOR_MAX = 0.15  # ANCHOR-F: upper end of the CI of mean d must be <= +0.15
EH_REL_TOL = 1e-6  # E + H = pnl_fund_T to this fraction of max(1, |pnl_fund_T|)
MAKER_HALF_SPREAD = 2
MAKER_QUOTE_QTY = 10
P_OFF_ENTRY = 10_000.0
F_LAGS = (0, 5, 20)
EXPLORE_MIN_FILLS = 100.0  # each informed seat, mean fills per seed
EXPLORE_MAX_CAP_SHARE = 0.5  # each informed seat, share of steps at the cap
EXPLORE_MAX_SHORTFALL = 0.20  # institutional mean quantity shortfall

MAKER_TYPE = ps.MAKER_TYPE
INFORMED_TYPE = "informed_trader"
INSTITUTIONAL_TYPE = "institutional_trader"
LABELS = ("A", "P-on", "P-off", "F", "M")
INFORMED_LABELS = ("A", "P-on", "P-off", "F")
P_LABEL = "P-on/P-off"
MK2_IDS = {"A": "MK2-A", "P-on": "MK2-P", "F": "MK2-F"}

# A failure of one of these is a bug, not a result: the attempt is void.
VOID_IDS = frozenset({"CONS", "MK4", "CAP", "INF-PX", "PAR", "ACT-OFF", "ACT-A0"})

# Every (id, config) pair that counts toward the gate verdict.
GATE_CHECKS: tuple[tuple[str, str], ...] = (
    *(("CONS", c) for c in LABELS),
    *(("MK4", c) for c in LABELS),
    *(("CAP", c) for c in INFORMED_LABELS),
    *(("INF-PX", c) for c in INFORMED_LABELS),
    ("PAR", "F"),
    ("ACT-A", "A"),
    ("ACT-A0", "A"),
    ("P1", "A"),
    ("ACT-OFF", "P-off"),
    ("P2", P_LABEL),
    ("MK2-A", "A"),
    ("MK2-P", "P-on"),
    ("MK2-F", "F"),
    ("ST1-F", "F"),
    ("ST2-F", "F"),
    ("ST3-F", "F"),
    ("ANCHOR-F", "F"),
    *((f"{i}-M", "M") for i in ("ST1", "ST2", "ST3", "ACT", "MK1b", "MK2", "MK3")),
)

TRADES_HEADER = ["step", "seq", "price", "qty", "aggressor", "resting_agent", "incoming_agent"]
# One row per closed TWAP parent: the fields of ParentRecord (core/include/equilibrium/agent.hpp)
# in order, plus unfilled_qty. Keep this list in one place so the writer and the reader agree.
PARENTS_HEADER = [
    "agent",
    "start_step",
    "end_step",
    "side",
    "parent_qty",
    "filled_qty",
    "filled_notional",
    "arrival_reference",
    "unfilled_qty",
]


@dataclass(frozen=True)
class Settings:
    """Gate constants. ``REAL`` holds the real ones; other values are for unit tests only."""

    steps: int = STEPS
    window_a: tuple[int, int] = WINDOW_A
    window_b: tuple[int, int] = WINDOW_B
    window_full: tuple[int, int] = WINDOW_FULL
    min_seeds: int = MIN_SEEDS
    # Unit tests only: the exact seed set of a gate batch, in place of --attempt's block.
    attempt_seeds: tuple[int, ...] | None = None
    n_resamples: int = BOOTSTRAP_RESAMPLES
    act_mean_fills_min: float = ps.ACT_MEAN_FILLS_MIN
    explore_min_fills: float = EXPLORE_MIN_FILLS
    explore_max_cap_share: float = EXPLORE_MAX_CAP_SHARE
    explore_max_shortfall: float = EXPLORE_MAX_SHORTFALL

    def ps(self) -> ps.Settings:
        """The Phase 2 settings with the same windows, used by the reused Phase 2 checks."""
        return ps.Settings(
            steps=self.steps,
            window_a=self.window_a,
            window_b=self.window_b,
            window_full=self.window_full,
            min_seeds=self.min_seeds,
            n_resamples=self.n_resamples,
            act_mean_fills_min=self.act_mean_fills_min,
        )


REAL = Settings()


# --------------------------------------------------------------------------------------
# Loaders
# --------------------------------------------------------------------------------------


@dataclass
class Trades:
    """One seed's trade log as arrays (``buy`` is True when the aggressor bought)."""

    step: np.ndarray  # int64
    price: np.ndarray  # float64 (integer ticks, exact)
    qty: np.ndarray  # int64
    buy: np.ndarray  # bool
    resting: np.ndarray  # int64
    incoming: np.ndarray  # int64

    @classmethod
    def from_rows(cls, rows: Sequence[tuple]) -> Trades:
        """Rows are (step, price, qty, aggressor, resting_agent, incoming_agent)."""
        return cls(
            np.array([r[0] for r in rows], dtype=np.int64),
            np.array([r[1] for r in rows], dtype=float),
            np.array([r[2] for r in rows], dtype=np.int64),
            np.array([r[3] == "buy" for r in rows], dtype=bool),
            np.array([r[4] for r in rows], dtype=np.int64),
            np.array([r[5] for r in rows], dtype=np.int64),
        )


@dataclass(frozen=True)
class Parent:
    """One closed TWAP parent (a ``parents.csv`` row)."""

    agent: int
    start_step: int
    end_step: int
    side: str
    parent_qty: int
    filled_qty: int
    filled_notional: int
    arrival_reference: float
    unfilled_qty: int


def _read_rows(path: Path, header: list[str]) -> list[list[str]]:
    try:
        handle = path.open(newline="", encoding="utf-8")
    except OSError as exc:
        raise InputError(f"cannot read {path}: {exc}") from None
    with handle:
        reader = csv.reader(handle)
        first = next(reader, None)
        if first != header:
            raise InputError(f"{path}: header is {first}, expected {header}")
        rows = list(reader)
    for i, row in enumerate(rows):
        if len(row) != len(header):
            raise InputError(f"{path} line {i + 2}: expected {len(header)} fields, got {len(row)}")
    return rows


def load_trades(path: str | Path, *, meta: Mapping[str, Any] | None = None) -> Trades:
    """Read ``trades.csv``. An empty log (header only) is valid.

    With ``meta`` (the run's ``run_meta.json``) the log must also be complete: ``stats.trades``
    rows whose ``seq`` is exactly 1..n. The gate reducers and replications always pass it. A run
    the ledger halted counts the trades of its last, unlogged step, so it may hold fewer rows
    (MK4 fails it anyway)."""
    path = Path(path)
    rows = _read_rows(path, TRADES_HEADER)

    def col(name: str, convert: Callable[[str], Any]) -> list[Any]:
        return ps._column(rows, TRADES_HEADER, name, convert, path)

    aggressor = col("aggressor", str)
    bad = sorted({a for a in aggressor if a not in ("buy", "sell")})
    if bad:
        raise InputError(f"{path}: unknown aggressor values {bad}")
    if meta is not None:
        try:
            expected = int(meta["stats"]["trades"])
        except (KeyError, TypeError, ValueError):
            raise InputError(f"{path}: run_meta.json has no stats.trades") from None
        halted = meta.get("status") == "ledger_overflow"
        if len(rows) > expected or (len(rows) < expected and not halted):
            raise InputError(f"{path}: {len(rows)} trades, run_meta stats.trades is {expected}")
        if col("seq", int) != list(range(1, len(rows) + 1)):
            raise InputError(f"{path}: the trades are not numbered exactly 1..{len(rows)}")
    return Trades(
        np.array(col("step", int), dtype=np.int64),
        np.array(col("price", int), dtype=float),
        np.array(col("qty", int), dtype=np.int64),
        np.array([a == "buy" for a in aggressor], dtype=bool),
        np.array(col("resting_agent", int), dtype=np.int64),
        np.array(col("incoming_agent", int), dtype=np.int64),
    )


def load_parents(path: str | Path) -> list[Parent]:
    """Read ``parents.csv``. No rows (no parent closed) is valid."""
    path = Path(path)
    rows = _read_rows(path, PARENTS_HEADER)
    conv: dict[str, Callable[[str], Any]] = {
        "side": str,
        "arrival_reference": float,
    }
    cols = {n: ps._column(rows, PARENTS_HEADER, n, conv.get(n, int), path) for n in PARENTS_HEADER}
    return [Parent(*(cols[n][i] for n in PARENTS_HEADER)) for i in range(len(rows))]


# --------------------------------------------------------------------------------------
# Seats
# --------------------------------------------------------------------------------------


@dataclass(frozen=True)
class Seat:
    agent: int
    type: str
    cfg: dict[str, Any]


def seats_of(meta: dict[str, Any]) -> list[Seat]:
    """Seats of a run: ``meta['seats'][i]`` gives the type, ``meta['config']['seats'][i]`` the
    parameters, account ``i + 1``."""
    try:
        listed = meta["seats"]
        configs = meta["config"]["seats"]
    except (KeyError, TypeError):
        raise InputError("run_meta.json has no seats or no config.seats") from None
    if len(listed) != len(configs):
        raise InputError(f"seats ({len(listed)}) and config.seats ({len(configs)}) differ")
    out = []
    for i, (entry, cfg) in enumerate(zip(listed, configs, strict=True)):
        if int(entry.get("agent", i + 1)) != i + 1:
            raise InputError(f"seat {i} has agent {entry.get('agent')}, expected {i + 1}")
        if entry.get("type") != cfg.get("type"):
            raise InputError(f"seat {i}: type {entry.get('type')!r} != config {cfg.get('type')!r}")
        out.append(Seat(i + 1, str(entry["type"]), dict(cfg)))
    return out


def _param(seat: Seat, key: str) -> float:
    try:
        return float(seat.cfg[key])
    except (KeyError, TypeError, ValueError):
        raise InputError(f"seat {seat.agent} ({seat.type}): missing or bad {key!r}") from None


def _of_type(seats: Sequence[Seat], type_: str) -> list[Seat]:
    return [s for s in seats if s.type == type_]


# --------------------------------------------------------------------------------------
# Per-seed integrity checks
# --------------------------------------------------------------------------------------


def _v_lagged_base(data: SeedData) -> np.ndarray:
    """``V_0 .. V_T``: index 0 is the opening price from the config, index t is market.csv's
    ``fundamental`` at step t."""
    try:
        opening = float(data.meta["config"]["market"]["opening_price_ticks"])
    except (KeyError, TypeError, ValueError):
        raise InputError(f"seed {data.seed}: no market.opening_price_ticks in config") from None
    return np.concatenate([[opening], data.market["fundamental"]])


def inf_px_problems(
    data: SeedData, trades: Trades, informed: Sequence[Seat]
) -> tuple[list[str], int]:
    """INF-PX violations of one seed, and the count of informed fills with ``|price - s| <
    entry`` (reported in A).

    For every trade whose incoming agent is an informed seat with lag k, ``s = V_{max(0, t-k)}``;
    a buy needs ``price <= s + exit`` and a sell ``price >= s - exit``, compared in double with no
    tolerance. An informed seat is never the resting agent of a trade.
    """
    if not informed:
        return [], 0
    if trades.step.size and (trades.step.min() < 1 or trades.step.max() > data.n_steps):
        raise InputError(f"seed {data.seed}: a trade step is outside 1..{data.n_steps}")
    v = _v_lagged_base(data)
    problems: list[str] = []
    inside = 0
    ids = [s.agent for s in informed]
    for k in np.nonzero(np.isin(trades.resting, ids))[0]:
        problems.append(
            f"seed {data.seed} step {trades.step[k]}: informed agent {trades.resting[k]} "
            f"is the resting agent"
        )
    for seat in informed:
        lag = int(_param(seat, "lag_steps"))
        entry, exit_ = _param(seat, "entry_threshold_ticks"), _param(seat, "exit_threshold_ticks")
        mask = trades.incoming == seat.agent
        if not mask.any():
            continue
        step, price, buy = trades.step[mask], trades.price[mask], trades.buy[mask]
        s = v[np.maximum(0, step - lag)]
        bad = np.where(buy, price > s + exit_, price < s - exit_)
        for k in np.nonzero(bad)[0]:
            side = "buy" if buy[k] else "sell"
            problems.append(
                f"seed {data.seed} step {step[k]}: agent {seat.agent} {side} at {price[k]:g} "
                f"with s = {s[k]:.17g}, exit {exit_:g}"
            )
        inside += int(np.sum(np.abs(price - s) < entry))
    return problems, inside


def cap_problems(data: SeedData, informed: Sequence[Seat]) -> list[str]:
    """CAP: ``|inventory| <= inventory_cap`` at every step, for every informed seat."""
    problems = []
    for seat in informed:
        cap = _param(seat, "inventory_cap")
        over = np.nonzero(np.abs(data.inventory[:, seat.agent]) > cap)[0]
        problems.extend(
            f"seed {data.seed} step {int(t) + 1}: agent {seat.agent} inventory "
            f"{int(data.inventory[t, seat.agent])} exceeds cap {cap:g}"
            for t in over
        )
    return problems


def parent_problems(
    parents: Sequence[Parent], trades: Trades, inst: Seat, n_steps: int
) -> list[str]:
    """PAR for one seed: identity, trade-log match, the start-step schedule and, in a run of
    ``n_steps`` steps, one record for every parent whose last step was reached."""
    gap = int(_param(inst, "gap_steps"))
    duration = int(_param(inst, "duration_steps"))
    problems: list[str] = []
    mine = (trades.incoming == inst.agent) | (trades.resting == inst.agent)
    # Parent p runs from gap + 1 + p (duration + gap) and is recorded at the end of its last
    # step, (p + 1)(duration + gap).
    closed = n_steps // (duration + gap)
    if len(parents) != closed:
        problems.append(
            f"{len(parents)} parent records, but {closed} parents closed in {n_steps} steps"
        )
    for p, rec in enumerate(parents):
        if rec.agent != inst.agent:
            problems.append(f"parent {p}: agent {rec.agent} is not the institutional seat")
        if rec.filled_qty + rec.unfilled_qty != rec.parent_qty:
            problems.append(
                f"parent {p}: filled {rec.filled_qty} + unfilled {rec.unfilled_qty} "
                f"!= parent_qty {rec.parent_qty}"
            )
        in_steps = mine & (trades.step >= rec.start_step) & (trades.step <= rec.end_step)
        logged = int(trades.qty[in_steps].sum())
        if logged != rec.filled_qty:
            problems.append(
                f"parent {p}: filled {rec.filled_qty} but the trade log has {logged} in steps "
                f"{rec.start_step}-{rec.end_step}"
            )
        expected_start = gap + 1 + p * (duration + gap)
        if rec.start_step != expected_start:
            problems.append(
                f"parent {p}: start step {rec.start_step}, the schedule says {expected_start}"
            )
        if rec.end_step != rec.start_step + duration - 1:
            problems.append(
                f"parent {p}: end step {rec.end_step}, not start step {rec.start_step} + "
                f"duration {duration} - 1"
            )
    return problems


# --------------------------------------------------------------------------------------
# Per-seed summaries
# --------------------------------------------------------------------------------------


@dataclass(frozen=True)
class InformedStats:
    agent: int
    lag: int
    entry: float
    cap: int
    fills: int
    volume: int
    pnl_fund: float  # terminal
    mean_abs_inv: float  # over the full window
    cap_share: float  # share of full-window steps with |inventory| >= cap


@dataclass(frozen=True)
class MakerStats:
    """Maker numbers of one seed. Only the gate computes these (never ``explore``)."""

    pnl_mid: float
    pnl_fund: float
    volume: int
    fills: int
    inv_component: float  # I
    spread_component: float  # S
    corr_d0: float  # corr(q_{t-1}, dref_t)
    corr_d6: float  # corr(q_{t-2}, dref_t)
    e: float  # sum over maker fills of signed_qty * (V_t - price)
    h: float  # sum over t of q_{t-1} (V_t - V_{t-1})
    e_volume: int  # maker volume from the trade log
    eh_residual: float  # |E + H - pnl_fund_T|


@dataclass
class Summary:
    """One seed reduced to what the gate needs."""

    seed: int
    meta: dict[str, Any] = field(default_factory=dict)
    cons_bad: list[tuple[int, int]] = field(default_factory=list)
    mk4_problems: list[str] = field(default_factory=list)
    cap_problems: list[str] = field(default_factory=list)
    infpx_problems: list[str] = field(default_factory=list)
    inside_entry: int = 0
    par_problems: list[str] = field(default_factory=list)
    parents: list[Parent] = field(default_factory=list)
    act0_fills: int = 0
    informed: dict[int, InformedStats] = field(default_factory=dict)
    err_ref: float = math.nan  # mean |ref - V|, full window
    err_mid: float = math.nan  # mean |mid - V|, full window, two-sided steps only
    err_a: float = math.nan  # mean |ref - V|, window A
    err_b: float = math.nan  # mean |ref - V|, window B
    both_share: float = math.nan
    maker: MakerStats | None = None
    thin: SeedData | None = None


def _slice(bounds: tuple[int, int]) -> slice:
    return slice(bounds[0] - 1, bounds[1])


def maker_stats(data: SeedData, trades: Trades) -> MakerStats:
    """Maker numbers of one seed, including the mechanism terms E and H (A report)."""
    d = ps.decompose(data)
    agent = ps.maker_agent(data)
    v = data.market["fundamental"]
    ref = data.market["reference_price"]
    q = data.inventory[:, agent].astype(float)
    mine = (trades.incoming == agent) | (trades.resting == agent)
    maker_buys = (trades.incoming == agent) == trades.buy  # incoming buys <=> maker buys
    sign = np.where(maker_buys, 1.0, -1.0)[mine]
    qty = trades.qty[mine].astype(float)
    step = trades.step[mine]
    e = float(np.sum(sign * qty * (v[step - 1] - trades.price[mine])))
    h = float(np.sum(q[:-1] * np.diff(v)))
    dref = np.diff(ref)
    if q.size >= 3 and np.std(q[:-2]) > 0.0 and np.std(dref[1:]) > 0.0:
        corr_d6 = float(np.corrcoef(q[:-2], dref[1:])[0, 1])
    else:
        corr_d6 = math.nan
    return MakerStats(
        pnl_mid=d.pnl_mid_final,
        pnl_fund=d.pnl_fund_final,
        volume=d.volume_final,
        fills=d.fills_final,
        inv_component=d.inventory_component,
        spread_component=d.spread_component,
        corr_d0=d.correlation,
        corr_d6=corr_d6,
        e=e,
        h=h,
        e_volume=int(trades.qty[mine].sum()),
        eh_residual=abs(e + h - d.pnl_fund_final),
    )


_THIN_COLUMNS = {
    "F": ("best_bid", "best_ask", "bid_depth", "ask_depth", "trades"),
    "M": ("best_bid", "best_ask", "bid_depth", "ask_depth", "trades", "reference_price"),
}


def _thin(data: SeedData, label: str) -> SeedData | None:
    """The part of a seed the reused Phase 2 checks need (config F: market only; M: also the
    accounts), so 200 seeds fit in memory."""
    columns = _THIN_COLUMNS.get(label)
    if columns is None:
        return None
    market = {c: data.market[c] for c in columns}
    if label == "M":
        return SeedData(
            data.seed,
            data.meta,
            market,
            data.inventory,
            data.cash,
            data.pnl_mid,
            data.pnl_fund,
            data.volume,
            data.fills,
        )
    n = data.n_steps
    zi, zf = np.zeros((n, 0), dtype=np.int64), np.zeros((n, 0))
    return SeedData(data.seed, data.meta, market, zi, zi, zf, zf, zi, zi)


def summarize(
    data: SeedData,
    trades: Trades,
    parents: Sequence[Parent],
    label: str,
    settings: Settings,
    *,
    with_maker: bool,
) -> Summary:
    """Reduce one seed. ``with_maker=False`` never touches a maker quantity (explore)."""
    seats = seats_of(data.meta)
    informed = _of_type(seats, INFORMED_TYPE)
    institutional = _of_type(seats, INSTITUTIONAL_TYPE)
    s = Summary(seed=data.seed, meta=data.meta)
    s.cons_bad = list(ps.check_cons([data], label).detail["violations"])
    s.mk4_problems = list(ps.check_mk4([data], label).detail["problems"])
    s.infpx_problems, s.inside_entry = inf_px_problems(data, trades, informed)
    s.cap_problems = cap_problems(data, informed)
    s.parents = list(parents)
    if institutional:
        s.par_problems = parent_problems(parents, trades, institutional[0], data.n_steps)
    s.act0_fills = int(data.fills[-1, 0])
    full = _slice(settings.window_full)
    complete = data.n_steps == settings.steps
    for seat in informed:
        inv = np.abs(data.inventory[full, seat.agent])
        cap = _param(seat, "inventory_cap")
        s.informed[seat.agent] = InformedStats(
            agent=seat.agent,
            lag=int(_param(seat, "lag_steps")),
            entry=_param(seat, "entry_threshold_ticks"),
            cap=int(cap),
            fills=int(data.fills[-1, seat.agent]),
            volume=int(data.volume[-1, seat.agent]),
            pnl_fund=float(data.pnl_fund[-1, seat.agent]),
            mean_abs_inv=float(np.mean(inv)) if inv.size else math.nan,
            cap_share=float(np.mean(inv >= cap)) if inv.size else math.nan,
        )
    if complete:
        v = data.market["fundamental"]
        err = np.abs(data.market["reference_price"] - v)
        s.err_ref = float(np.mean(err[full]))
        s.err_a = float(np.mean(err[_slice(settings.window_a)]))
        s.err_b = float(np.mean(err[_slice(settings.window_b)]))
        both = ps._both_sides(data)[full]
        s.both_share = float(np.mean(both))
        if both.any():
            mid_err = np.abs(data.market["mid"] - v)[full]
            s.err_mid = float(np.mean(mid_err[both]))
    if with_maker:
        s.maker = maker_stats(data, trades)
    s.thin = _thin(data, label)
    return s


@dataclass
class ConfigData:
    """All seeds of one config, reduced."""

    label: str
    summaries: list[Summary]
    thin: list[SeedData]

    @property
    def seeds(self) -> list[int]:
        return [s.seed for s in self.summaries]

    @property
    def hashes(self) -> list[str]:
        return sorted({str(s.meta.get("config_hash")) for s in self.summaries})

    @property
    def commits(self) -> list[str]:
        return sorted({str(s.meta.get("git_commit")) for s in self.summaries})


def reduce_config(
    label: str,
    items: Iterable[tuple[SeedData, Trades, Sequence[Parent]]],
    settings: Settings,
    *,
    with_maker: bool,
) -> ConfigData:
    """Reduce a stream of (seed data, trades, parents), one seed at a time."""
    summaries: list[Summary] = []
    thin: list[SeedData] = []
    for data, trades, parents in items:
        s = summarize(data, trades, parents, label, settings, with_maker=with_maker)
        if s.thin is not None:
            thin.append(s.thin)
            s.thin = None
        summaries.append(s)
    order = sorted(range(len(summaries)), key=lambda i: summaries[i].seed)
    summaries = [summaries[i] for i in order]
    if thin:
        thin = [thin[i] for i in order]
    return ConfigData(label, summaries, thin)


# --------------------------------------------------------------------------------------
# Result helpers
# --------------------------------------------------------------------------------------

NONE = "none (reported)"


def _unev(
    id_: str, config: str, statistic: str, threshold: str, why: str, *, in_gate: bool = True
) -> CheckResult:
    return CheckResult(
        id_,
        config,
        statistic,
        None,
        None,
        None,
        threshold,
        False if in_gate else None,
        in_gate,
        note=f"not evaluable: {why}",
    )


def _boot_mean(values: np.ndarray, settings: Settings):
    return ps._bootstrap_mean(values, settings)  # type: ignore[arg-type]


def _boot_ratio(num: np.ndarray, den: np.ndarray, settings: Settings):
    return ps._bootstrap_ratio(num, den, settings)  # type: ignore[arg-type]


def _mean_row(
    id_: str, config: str, statistic: str, values: Sequence[float], settings: Settings, note=""
) -> CheckResult:
    """A reported mean over seeds with its bootstrap CI (finite values only)."""
    arr = np.array(values, dtype=float)
    finite = arr[np.isfinite(arr)]
    if finite.size < 2:
        return _unev(id_, config, statistic, NONE, "fewer than 2 finite values", in_gate=False)
    interval = _boot_mean(finite, settings)
    extra = (
        f"{arr.size - finite.size} non-finite seed(s) excluded" if finite.size < arr.size else ""
    )
    return CheckResult(
        id_,
        config,
        statistic,
        interval.estimate,
        interval.low,
        interval.high,
        NONE,
        None,
        False,
        "; ".join(x for x in (note, extra) if x),
    )


def _value_row(id_: str, config: str, statistic: str, value: float | None, note="", **detail):
    return CheckResult(
        id_, config, statistic, value, None, None, NONE, None, False, note, dict(detail)
    )


# --------------------------------------------------------------------------------------
# Integrity checks (from the per-seed summaries)
# --------------------------------------------------------------------------------------


def check_cons(summaries: Sequence[Summary], config: str) -> CheckResult:
    bad = [pair for s in summaries for pair in s.cons_bad]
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


def check_mk4(summaries: Sequence[Summary], config: str) -> CheckResult:
    problems = [p for s in summaries for p in s.mk4_problems]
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


def _count_check(
    id_: str, config: str, statistic: str, threshold: str, problems: list[str], **detail
) -> CheckResult:
    return CheckResult(
        id_,
        config,
        statistic,
        float(len(problems)),
        None,
        None,
        threshold,
        not problems,
        True,
        "; ".join(problems[:3]),
        {"problems": problems, **detail},
    )


def check_cap(summaries: Sequence[Summary], config: str) -> CheckResult:
    problems = [p for s in summaries for p in s.cap_problems]
    return _count_check(
        "CAP",
        config,
        "informed |inventory| above inventory_cap (step violations)",
        "0 violations at every step of every seed",
        problems,
    )


def check_inf_px(summaries: Sequence[Summary], config: str) -> CheckResult:
    problems = [p for s in summaries for p in s.infpx_problems]
    return _count_check(
        "INF-PX",
        config,
        "informed trades outside s +/- exit, and informed resting fills (violations)",
        "0 violations over every trade of every seed",
        problems,
    )


def check_par(summaries: Sequence[Summary], config: str) -> CheckResult:
    problems = [p for s in summaries for p in s.par_problems]
    return _count_check(
        "PAR",
        config,
        "parent identity, trade-log match and start-step schedule (violations)",
        "0 violations over every parent of every seed",
        problems,
    )


# --------------------------------------------------------------------------------------
# Adverse selection (config A)
# --------------------------------------------------------------------------------------


def check_act_a0(summaries: Sequence[Summary]) -> CheckResult:
    bad = [(s.seed, s.act0_fills) for s in summaries if s.act0_fills != 0]
    return CheckResult(
        "ACT-A0",
        "A",
        "fills of the noise account (agent 0) in A",
        float(sum(f for _, f in bad)),
        None,
        None,
        "0 in every seed, else P1 is unevaluable and fails",
        not bad,
        True,
        f"seeds with noise fills: {bad[:5]}" if bad else "",
        {"bad": bad},
    )


def check_act_off(summaries: Sequence[Summary]) -> CheckResult:
    bad = [
        (s.seed, st.agent, st.fills) for s in summaries for st in s.informed.values() if st.fills
    ]
    return CheckResult(
        "ACT-OFF",
        "P-off",
        "fills of the informed seat in P-off",
        float(sum(f for _, _, f in bad)),
        None,
        None,
        "0 in every seed, else P2 is unevaluable and fails",
        not bad,
        True,
        f"(seed, agent, fills): {bad[:5]}" if bad else "",
        {"bad": bad},
    )


def check_act_a(summaries: Sequence[Summary]) -> CheckResult:
    low = [
        (s.seed, st.agent, st.fills)
        for s in summaries
        for st in s.informed.values()
        if st.fills < 1
    ]
    mean = float(np.mean([st.fills for s in summaries for st in s.informed.values()]))
    return CheckResult(
        "ACT-A",
        "A",
        "informed fills per seed in A (mean shown)",
        mean,
        None,
        None,
        "every seed >= 1 fill, else P1 is unevaluable and fails",
        not low,
        True,
        f"(seed, agent, fills) below 1: {low[:5]}" if low else "",
        {"low": low},
    )


def check_p1(summaries: Sequence[Summary], settings: Settings) -> CheckResult:
    pnl = np.array([_maker(s).pnl_fund for s in summaries])
    interval = _boot_mean(pnl, settings)
    return CheckResult(
        "P1",
        "A",
        "mean terminal maker pnl_fund in A",
        interval.estimate,
        interval.low,
        interval.high,
        "95% CI of the mean strictly below 0",
        bool(interval.high < 0.0),
        True,
    )


def _maker(s: Summary) -> MakerStats:
    if s.maker is None:
        raise InputError(f"seed {s.seed}: maker numbers were not computed for this config")
    return s.maker


def report_adverse(summaries: Sequence[Summary], settings: Settings) -> list[CheckResult]:
    """A: maker terminal pnl_mid and the informed seat's terminal pnl_fund (reported)."""
    informed = [
        sum(st.pnl_fund for st in s.informed.values()) / max(1, len(s.informed)) for s in summaries
    ]
    return [
        _mean_row(
            "PNL-MID",
            "A",
            "mean terminal maker pnl_mid in A",
            [_maker(s).pnl_mid for s in summaries],
            settings,
        ),
        _mean_row("PNL-FUND-INF", "A", "mean terminal informed pnl_fund in A", informed, settings),
    ]


def report_mechanism(summaries: Sequence[Summary], settings: Settings) -> list[CheckResult]:
    """A: E and H per seed with E + H = pnl_fund_T, E / volume against the entry threshold, and
    the informed fills inside the entry band. Reported, never gated."""
    makers = [_maker(s) for s in summaries]
    e = np.array([m.e for m in makers])
    h = np.array([m.h for m in makers])
    rows = [
        _mean_row(
            "EH-E",
            "A",
            "mean E = sum over maker fills of signed_qty * (V_t - price)",
            e,
            settings,
            note=f"std {float(np.std(e, ddof=1)):.6g}" if e.size > 1 else "",
        ),
        _mean_row(
            "EH-H",
            "A",
            "mean H = sum_t q_{t-1} (V_t - V_{t-1}); expected about 0, carries the variance",
            h,
            settings,
            note=f"std {float(np.std(h, ddof=1)):.6g}" if h.size > 1 else "",
        ),
    ]
    bad = [
        s.seed
        for s, m in zip(summaries, makers, strict=True)
        if m.eh_residual > EH_REL_TOL * max(1.0, abs(m.pnl_fund))
    ]
    rows.append(
        CheckResult(
            "EH-ID",
            "A",
            "E + H = pnl_fund_T per seed (reported)",
            float(len(bad)),
            None,
            None,
            f"|E + H - pnl_fund_T| <= {EH_REL_TOL:g} * max(1, |pnl_fund_T|) in every seed",
            not bad,
            False,
            f"seeds off: {bad[:5]}" if bad else "",
        )
    )
    ratios, entries = [], []
    for s, m in zip(summaries, makers, strict=True):
        ratios.append(m.e / m.e_volume if m.e_volume else math.nan)
        entries.extend(st.entry for st in s.informed.values())
    finite = [r for r in ratios if math.isfinite(r)]
    entry = min(entries) if entries else math.nan
    worst = max(finite) if finite else None
    rows.append(
        CheckResult(
            "EH-EVOL",
            "A",
            "largest per-seed E / maker volume (ticks per share)",
            worst,
            None,
            None,
            "expected <= -entry_threshold_ticks in every seed (reported)",
            None if worst is None else bool(worst <= -entry),
            False,
            f"entry {entry:g}",
        )
    )
    inside = sum(s.inside_entry for s in summaries)
    rows.append(
        CheckResult(
            "EH-INSIDE",
            "A",
            "informed fills with |price - s| < entry",
            float(inside),
            None,
            None,
            "expected 0 (reported)",
            inside == 0,
            False,
        )
    )
    return rows


# --------------------------------------------------------------------------------------
# Price discovery (P-on against P-off)
# --------------------------------------------------------------------------------------


def _pair(on: Sequence[Summary], off: Sequence[Summary]) -> None:
    if [s.seed for s in on] != [s.seed for s in off]:
        raise InputError("P-on and P-off do not have the same seeds, so they cannot be paired")


def _paired_log_ratio(on: Sequence[float], off: Sequence[float]) -> tuple[np.ndarray | None, str]:
    on_a, off_a = np.array(on, dtype=float), np.array(off, dtype=float)
    ok = np.isfinite(on_a) & np.isfinite(off_a) & (on_a > 0.0) & (off_a > 0.0)
    if not ok.all():
        return None, f"{int((~ok).sum())} seed(s) have a zero or missing error mean"
    return np.log(on_a / off_a), ""


def check_p2(on: Sequence[Summary], off: Sequence[Summary], settings: Settings) -> CheckResult:
    """P2: mean over seeds of d = ln(mean |ref - V| in P-on / the same in P-off)."""
    _pair(on, off)
    statistic = "mean over seeds of d = ln(mean |ref - V| P-on / P-off), steps 1,001-10,000"
    threshold = "95% CI of mean d strictly below 0"
    d, why = _paired_log_ratio([s.err_ref for s in on], [s.err_ref for s in off])
    if d is None:
        return _unev("P2", P_LABEL, statistic, threshold, why)
    interval = _boot_mean(d, settings)
    return CheckResult(
        "P2",
        P_LABEL,
        statistic,
        interval.estimate,
        interval.low,
        interval.high,
        threshold,
        bool(interval.high < 0.0),
        True,
        detail={"d": d.tolist()},
    )


def p2_variants(
    on: Sequence[Summary], off: Sequence[Summary], settings: Settings
) -> list[CheckResult]:
    """Reported with P2: the mid on two-sided steps only, each arm's mean error in ticks, and
    ST3 in each arm."""
    _pair(on, off)
    rows: list[CheckResult] = []
    d, why = _paired_log_ratio([s.err_mid for s in on], [s.err_mid for s in off])
    statistic = "P2 recomputed on the mid over two-sided steps only: mean d"
    if d is None:
        rows.append(_unev("P2-MID", P_LABEL, statistic, NONE, why, in_gate=False))
    else:
        interval = _boot_mean(d, settings)
        rows.append(
            CheckResult(
                "P2-MID",
                P_LABEL,
                statistic,
                interval.estimate,
                interval.low,
                interval.high,
                NONE,
                None,
                False,
            )
        )
    for label, arm in (("P-on", on), ("P-off", off)):
        rows.append(
            _mean_row(
                "ERR",
                label,
                "mean |ref - V| in ticks, steps 1,001-10,000",
                [s.err_ref for s in arm],
                settings,
            )
        )
        shares = np.array([s.both_share for s in arm])
        rows.append(
            _value_row(
                "ST3",
                label,
                "share of steps with both sides present (pooled; worst seed in note)",
                float(np.mean(shares)),
                note=f"worst seed {arm[int(np.argmin(shares))].seed}: {float(np.min(shares)):.4f}",
            )
        )
    return rows


def report_cap_share(summaries: Sequence[Summary], config: str) -> CheckResult:
    shares = [st.cap_share for s in summaries for st in s.informed.values()]
    return _value_row(
        "CAPSHARE",
        config,
        "share of steps 1,001-10,000 with the informed seat at its cap (mean over seeds)",
        float(np.mean(shares)) if shares else None,
    )


# --------------------------------------------------------------------------------------
# Anchoring (config F, reported for P-on and P-off)
# --------------------------------------------------------------------------------------


def check_anchor(
    summaries: Sequence[Summary], config: str, settings: Settings, *, gated: bool = True
) -> CheckResult:
    """d = ln(mean |ref - V| over window B / the same over window A), per seed."""
    id_ = "ANCHOR-F" if gated else "ANCHOR"
    statistic = "mean over seeds of d = ln(mean |ref - V| steps 7,001-10,000 / 1,001-4,000)"
    threshold = f"upper end of the 95% CI of mean d <= +{ANCHOR_MAX}" if gated else NONE
    d, why = _paired_log_ratio([s.err_b for s in summaries], [s.err_a for s in summaries])
    if d is None:
        return _unev(id_, config, statistic, threshold, why, in_gate=gated)
    interval = _boot_mean(d, settings)
    return CheckResult(
        id_,
        config,
        statistic,
        interval.estimate,
        interval.low,
        interval.high,
        threshold,
        bool(interval.high <= ANCHOR_MAX) if gated else None,
        gated,
        detail={"d": d.tolist()},
    )


# --------------------------------------------------------------------------------------
# Maker in the informed configs, the M regression and F reports
# --------------------------------------------------------------------------------------


def _maker_half_spread(summaries: Sequence[Summary]) -> float:
    values = set()
    for s in summaries:
        makers = _of_type(seats_of(s.meta), MAKER_TYPE)
        if len(makers) != 1:
            raise InputError(f"seed {s.seed}: expected exactly one {MAKER_TYPE} seat")
        values.add(_param(makers[0], "half_spread_ticks"))
    if len(values) != 1:
        raise InputError(f"half_spread_ticks differs between seeds: {sorted(values)}")
    return values.pop()


def check_mk2_config(
    summaries: Sequence[Summary], config: str, id_: str, settings: Settings
) -> CheckResult:
    """MK2 (Phase 2 definition): mean(pnl_mid_T) / mean(maker volume) <= half_spread + 0.5."""
    bound = _maker_half_spread(summaries) + ps.MK2_MARGIN
    pnl = np.array([_maker(s).pnl_mid for s in summaries])
    volume = np.array([float(_maker(s).volume) for s in summaries])
    threshold = f"upper end of 95% CI <= half_spread_ticks + 0.5 = {bound:g}"
    statistic = "mean(pnl_mid_T) / mean(maker volume), ticks per share traded"
    if float(np.mean(volume)) == 0.0:
        return _unev(id_, config, statistic, threshold, "mean maker volume is 0")
    interval = _boot_ratio(pnl, volume, settings)
    return CheckResult(
        id_,
        config,
        statistic,
        interval.estimate,
        interval.low,
        interval.high,
        threshold,
        bool(interval.high <= bound),
        True,
    )


def report_maker_rows(
    summaries: Sequence[Summary], config: str, settings: Settings
) -> list[CheckResult]:
    """MK1, MK1b, MK3, S and I in an informed config: reported only (no pass/fail)."""
    makers = [_maker(s) for s in summaries]
    pnl = np.array([m.pnl_mid for m in makers])
    s_values = np.array([m.spread_component for m in makers])
    i_values = np.array([m.inv_component for m in makers])
    rows = [
        _mean_row("MK1", config, "mean terminal maker pnl_mid (reported only)", pnl, settings),
        _mean_row("MK1b", config, "mean spread component S = pnl_mid_T - I (reported only)",
                  s_values, settings),
        _mean_row("S", config, "mean S (reported only)", s_values, settings),
        _mean_row("I", config, "mean inventory component I (reported only)", i_values, settings),
    ]  # fmt: skip
    if float(np.mean(s_values)) == 0.0:
        rows.append(_unev("MK3", config, "mean(I) / mean(S)", NONE, "mean S is 0", in_gate=False))
    else:
        interval = _boot_ratio(i_values, s_values, settings)
        rows.append(
            CheckResult(
                "MK3",
                config,
                "mean(I) / mean(S) (reported only)",
                interval.estimate,
                interval.low,
                interval.high,
                NONE,
                None,
                False,
            )
        )
    return rows


def report_corr(summaries: Sequence[Summary], config: str, settings: Settings) -> list[CheckResult]:
    """Per-seed corr(q_{t-1}, dref_t) and corr(q_{t-2}, dref_t) of the maker (Phase 2 D6)."""
    makers = [_maker(s) for s in summaries]
    return [
        _mean_row(
            "CORR-Q1", config, "mean per-seed corr(q_{t-1}, dref_t)", [m.corr_d0 for m in makers],
            settings,
        ),
        _mean_row(
            "CORR-Q2", config, "mean per-seed corr(q_{t-2}, dref_t)", [m.corr_d6 for m in makers],
            settings,
        ),
    ]  # fmt: skip


def _rename(result: CheckResult, id_: str, config: str | None = None) -> CheckResult:
    return replace(result, id=id_, config=result.config if config is None else config)


_ST_FUNCTIONS = {"ST1": ps.check_st1, "ST2": ps.check_st2, "ST3": ps.check_st3}


def check_st_f(cfg: ConfigData, id_: str, settings: Settings) -> CheckResult:
    """ST1-F, ST2-F or ST3-F: the Phase 2 definitions and bands on config F."""
    fn = _ST_FUNCTIONS[id_[:3]]
    return _rename(fn(cfg.thin, "F", settings.ps()), id_, "F")


def regression_m(cfg: ConfigData, settings: Settings) -> list[CheckResult]:
    """The Phase 2 gate checks on config M (Phase 2 definitions and bands), plus MK1 and the
    maker numbers as reported rows."""
    pset = settings.ps()
    thin = cfg.thin
    rows = [
        _rename(ps.check_st1(thin, "M", pset), "ST1-M"),
        _rename(ps.check_st2(thin, "M", pset), "ST2-M"),
        _rename(ps.check_st3(thin, "M", pset), "ST3-M"),
        _rename(ps.check_act(thin, pset), "ACT-M"),
        _rename(ps.check_mk1b(thin, pset), "MK1b-M"),
        _rename(ps.check_mk2(thin, pset), "MK2-M"),
        _rename(ps.check_mk3(thin, pset), "MK3-M"),
        _rename(ps.check_mk1(thin, pset), "MK1-M"),
    ]
    rows += ps.report_maker(thin, pset)
    return rows


def report_informed(summaries: Sequence[Summary], settings: Settings) -> list[CheckResult]:
    """F: per informed seat, fills, mean |inventory|, share of steps at the cap, terminal
    pnl_fund (reported)."""
    rows: list[CheckResult] = []
    agents = sorted({a for s in summaries for a in s.informed})
    for agent in agents:
        stats = [s.informed[agent] for s in summaries]
        tag = f"seat {agent} (lag {stats[0].lag})"
        rows.append(
            _mean_row(
                "INF-FILLS", "F", f"{tag}: fills per seed", [x.fills for x in stats], settings
            )
        )
        rows.append(
            _mean_row(
                "INF-ABSINV", "F", f"{tag}: mean |inventory|", [x.mean_abs_inv for x in stats],
                settings,
            )
        )  # fmt: skip
        rows.append(
            _value_row(
                "INF-CAPSHARE",
                "F",
                f"{tag}: share of steps at the cap (mean over seeds)",
                float(np.mean([x.cap_share for x in stats])),
            )
        )
        rows.append(
            _mean_row(
                "INF-PNL", "F", f"{tag}: terminal pnl_fund", [x.pnl_fund for x in stats], settings
            )
        )
    return rows


def report_lag_ordering(summaries: Sequence[Summary], settings: Settings) -> list[CheckResult]:
    """F: per informed seat mean(pnl_fund_T) / mean(volume), and the paired differences lag 0
    minus lag 5 and lag 0 minus lag 20, with the ratios recomputed inside each resample."""
    rows: list[CheckResult] = []
    by_lag: dict[int, tuple[np.ndarray, np.ndarray]] = {}
    for agent in sorted({a for s in summaries for a in s.informed}):
        stats = [s.informed[agent] for s in summaries]
        pnl = np.array([x.pnl_fund for x in stats])
        vol = np.array([float(x.volume) for x in stats])
        lag = stats[0].lag
        by_lag[lag] = (pnl, vol)
        statistic = f"seat {agent} (lag {lag}): mean(pnl_fund_T) / mean(volume)"
        if float(np.mean(vol)) == 0.0:
            rows.append(_unev("LAG-RATIO", "F", statistic, NONE, "mean volume is 0", in_gate=False))
        else:
            iv = _boot_ratio(pnl, vol, settings)
            rows.append(
                CheckResult(
                    "LAG-RATIO", "F", statistic, iv.estimate, iv.low, iv.high, NONE, None, False
                )
            )

    def ratio(p: np.ndarray, v: np.ndarray) -> float:
        d = float(np.mean(v))
        return math.nan if d == 0.0 else float(np.mean(p)) / d

    def diff(p0: np.ndarray, v0: np.ndarray, p1: np.ndarray, v1: np.ndarray) -> float:
        return ratio(p0, v0) - ratio(p1, v1)

    if 0 in by_lag:
        for other in (5, 20):
            if other not in by_lag:
                continue
            p0, v0 = by_lag[0]
            p1, v1 = by_lag[other]
            iv = bootstrap_ci(
                [p0, v0, p1, v1],
                diff,
                n_resamples=settings.n_resamples,
                level=BOOTSTRAP_LEVEL,
                seed=BOOTSTRAP_SEED,
            )
            rows.append(
                CheckResult(
                    f"LAG-DIFF-{other}",
                    "F",
                    f"mean(pnl)/mean(volume) of lag 0 minus lag {other}, ratios recomputed "
                    f"in each resample",
                    iv.estimate,
                    iv.low,
                    iv.high,
                    "expected > 0 (reported)",
                    None,
                    False,
                )
            )
    return rows


def report_institutional(summaries: Sequence[Summary]) -> list[CheckResult]:
    """F: completed parents and the mean quantity shortfall (unfilled / parent_qty)."""
    counts = [len(s.parents) for s in summaries]
    shortfalls = [p.unfilled_qty / p.parent_qty for s in summaries for p in s.parents]
    rows = [
        _value_row(
            "PARENTS",
            "F",
            "completed parents per seed (mean)",
            float(np.mean(counts)) if counts else None,
            total=int(sum(counts)),
        )
    ]
    if shortfalls:
        rows.append(
            _value_row(
                "SHORTFALL",
                "F",
                "mean quantity shortfall (unfilled / parent_qty) over completed parents",
                float(np.mean(shortfalls)),
            )
        )
    else:
        rows.append(
            _unev(
                "SHORTFALL", "F", "mean quantity shortfall", NONE, "no completed parents",
                in_gate=False,
            )
        )  # fmt: skip
    return rows


# --------------------------------------------------------------------------------------
# Reports
# --------------------------------------------------------------------------------------


@dataclass
class Report:
    mode: str  # "gate" or "explore"
    results: list[CheckResult]
    passed: bool
    void: bool
    void_reasons: list[str]
    seeds: dict[str, list[int]]
    hashes: dict[str, list[str]]
    commits: dict[str, list[str]]
    warnings: list[str] = field(default_factory=list)


def _void_reasons(results: Sequence[CheckResult]) -> list[str]:
    reasons: list[str] = []
    for r in results:
        if r.id in VOID_IDS and r.in_gate and r.passed is not True and r.id not in reasons:
            reasons.append(r.id)
    return reasons


def _summaries(
    cfgs: dict[str, ConfigData],
) -> tuple[dict[str, list[int]], dict[str, list[str]], dict[str, list[str]]]:
    return (
        {k: v.seeds for k, v in cfgs.items()},
        {k: v.hashes for k, v in cfgs.items()},
        {k: v.commits for k, v in cfgs.items()},
    )


def _incomplete(cfg: ConfigData, settings: Settings) -> list[int]:
    return [s.seed for s in cfg.summaries if s.meta.get("steps_completed") != settings.steps]


def evaluate_gate(cfgs: dict[str, ConfigData], settings: Settings = REAL) -> Report:
    """Evaluate the whole gate. A bug-class failure voids the attempt (its numbers stay)."""
    results: list[CheckResult] = []
    for label in LABELS:
        results += [
            check_cons(cfgs[label].summaries, label),
            check_mk4(cfgs[label].summaries, label),
        ]
    for label in INFORMED_LABELS:
        results += [
            check_cap(cfgs[label].summaries, label),
            check_inf_px(cfgs[label].summaries, label),
        ]
    results.append(check_par(cfgs["F"].summaries, "F"))
    incomplete = {k: _incomplete(v, settings) for k, v in cfgs.items()}
    incomplete = {k: v for k, v in incomplete.items() if v}
    unevaluated: list[CheckResult] = []
    if incomplete:
        # The activity checks need only their own config.
        if "A" not in incomplete:
            results += [check_act_a0(cfgs["A"].summaries), check_act_a(cfgs["A"].summaries)]
        if "P-off" not in incomplete:
            results.append(check_act_off(cfgs["P-off"].summaries))
        have = {(r.id, r.config) for r in results}
        why = f"seeds did not complete {settings.steps} steps: {incomplete}"
        unevaluated = [
            _unev(id_, config, "needs a complete run", "see thresholds file", why)
            for id_, config in GATE_CHECKS
            if (id_, config) not in have
        ]
        results += unevaluated
    else:
        results += _evaluate_complete(cfgs, settings)
    seeds, hashes, commits = _summaries(cfgs)
    # A check that could not be evaluated is not an observed violation. Without any observed
    # one (the runs finished, at the wrong length) the attempt still is void.
    observed = [r for r in results if r not in unevaluated]
    reasons = _void_reasons(observed) or _void_reasons(results)
    ok = ps.gate_passed(results) and not reasons
    return Report("gate", results, ok, bool(reasons), reasons, seeds, hashes, commits)


def _evaluate_complete(cfgs: dict[str, ConfigData], settings: Settings) -> list[CheckResult]:
    a, on, off = cfgs["A"].summaries, cfgs["P-on"].summaries, cfgs["P-off"].summaries
    f, m = cfgs["F"], cfgs["M"]
    out: list[CheckResult] = []
    act_a0, act_a, act_off = check_act_a0(a), check_act_a(a), check_act_off(off)
    out += [act_a0, act_a]
    p1_threshold = "95% CI of the mean strictly below 0"
    if act_a0.passed and act_a.passed:
        out.append(check_p1(a, settings))
    else:
        out.append(_unev("P1", "A", "mean terminal maker pnl_fund in A", p1_threshold,
                         "ACT-A or ACT-A0 failed"))  # fmt: skip
    out.append(act_off)
    if act_off.passed:
        out.append(check_p2(on, off, settings))
    else:
        out.append(_unev("P2", P_LABEL, "mean d", "95% CI of mean d strictly below 0",
                         "ACT-OFF failed"))  # fmt: skip
    for label, id_ in MK2_IDS.items():
        out.append(check_mk2_config(cfgs[label].summaries, label, id_, settings))
    out += [check_st_f(f, i, settings) for i in ("ST1-F", "ST2-F", "ST3-F")]
    out.append(check_anchor(f.summaries, "F", settings))
    out += regression_m(m, settings)
    # reported numbers
    out += p2_variants(on, off, settings)
    out.append(check_anchor(on, "P-on", settings, gated=False))
    out.append(check_anchor(off, "P-off", settings, gated=False))
    out.append(report_cap_share(on, "P-on"))
    out += report_adverse(a, settings)
    out += report_mechanism(a, settings)
    for label in ("A", "P-on", "F"):
        out += report_maker_rows(cfgs[label].summaries, label, settings)
    out += report_informed(f.summaries, settings)
    out += report_lag_ordering(f.summaries, settings)
    out += report_institutional(f.summaries)
    out += report_corr(m.summaries, "M", settings)
    out += report_corr(f.summaries, "F", settings)
    for label in ("F", "M"):
        out += ps.report_market_means(cfgs[label].thin, label, settings.ps())
    return out


def evaluate_explore(cfg: ConfigData, settings: Settings = REAL) -> Report:
    """Config F only: ST1-F, ST2-F, ST3-F, ANCHOR-F, the informed-fill, cap-share and
    shortfall target items, and CONS, MK4, CAP, INF-PX, PAR. No maker number is computed."""
    s = cfg.summaries
    results = [
        check_cons(s, "F"),
        check_mk4(s, "F"),
        check_cap(s, "F"),
        check_inf_px(s, "F"),
        check_par(s, "F"),
    ]
    if _incomplete(cfg, settings):
        for id_ in ("ST1-F", "ST2-F", "ST3-F", "ANCHOR-F"):
            results.append(_unev(id_, "F", "needs a complete run", "see thresholds file",
                                 f"seeds did not complete {settings.steps} steps"))  # fmt: skip
    else:
        results += [check_st_f(cfg, i, settings) for i in ("ST1-F", "ST2-F", "ST3-F")]
        results.append(check_anchor(s, "F", settings))
        results += ps.report_market_means(cfg.thin, "F", settings.ps())
    for agent in sorted({a for x in s for a in x.informed}):
        stats = [x.informed[agent] for x in s]
        tag = f"seat {agent} (lag {stats[0].lag})"
        fills = float(np.mean([x.fills for x in stats]))
        share = float(np.mean([x.cap_share for x in stats]))
        results.append(
            CheckResult(
                "T-FILLS", "F", f"{tag}: mean fills per seed", fills, None, None,
                f">= {settings.explore_min_fills:g}", bool(fills >= settings.explore_min_fills),
                True,
            )
        )  # fmt: skip
        results.append(
            CheckResult(
                "T-CAPSHARE", "F", f"{tag}: share of steps at the cap", share, None, None,
                f"< {settings.explore_max_cap_share:g}",
                bool(share < settings.explore_max_cap_share), True,
            )
        )  # fmt: skip
    shortfalls = [p.unfilled_qty / p.parent_qty for x in s for p in x.parents]
    if shortfalls:
        mean = float(np.mean(shortfalls))
        results.append(
            CheckResult(
                "T-SHORTFALL", "F", "institutional mean quantity shortfall", mean, None, None,
                f"< {settings.explore_max_shortfall:g}",
                bool(mean < settings.explore_max_shortfall), True,
                f"{len(shortfalls)} completed parents",
            )
        )  # fmt: skip
    else:
        results.append(
            _unev("T-SHORTFALL", "F", "institutional mean quantity shortfall",
                  f"< {settings.explore_max_shortfall:g}", "no completed parents")
        )  # fmt: skip
    seeds, hashes, commits = _summaries({"F": cfg})
    reasons = _void_reasons(results)
    ok = ps.gate_passed(results) and not reasons
    return Report("explore", results, ok, bool(reasons), reasons, seeds, hashes, commits)


# --------------------------------------------------------------------------------------
# Rendering
# --------------------------------------------------------------------------------------


def _fmt(value: float | None) -> str:
    return "-" if value is None else f"{value:.6g}"


def _ci(r: CheckResult) -> str:
    return "-" if r.low is None or r.high is None else f"[{_fmt(r.low)}, {_fmt(r.high)}]"


def _verdict(r: CheckResult) -> str:
    if r.passed is None:
        return "info"
    word = "PASS" if r.passed else "FAIL"
    return word if r.in_gate else f"{word} (not gated)"


_COLUMNS = ["check", "cfg", "statistic", "estimate", "95% CI", "threshold", "result"]


def _rows(report: Report) -> list[list[str]]:
    rows = []
    for r in report.results:
        statistic = r.statistic + (f" [{r.note}]" if r.note else "")
        rows.append(
            [r.id, r.config or "-", statistic, _fmt(r.estimate), _ci(r), r.threshold, _verdict(r)]
        )
    return rows


def _footer(report: Report) -> list[str]:
    lines = []
    for label in report.seeds:
        seeds = report.seeds[label]
        shown = f"{seeds[0]}..{seeds[-1]}" if seeds else "none"
        lines.append(f"config {label}: {len(seeds)} seeds ({shown})")
        lines.append(f"config {label} config_hash: {', '.join(report.hashes[label])}")
        lines.append(f"config {label} git_commit: {', '.join(report.commits[label])}")
    return lines


def _verdict_line(report: Report) -> str:
    if report.mode == "gate":
        return f"GATE: {'PASS' if report.passed else 'FAIL'}"
    return f"TARGET: {'MET' if report.passed else 'NOT MET'}"


def _void_line(report: Report) -> str | None:
    if not report.void:
        return None
    return (
        f"VOID ATTEMPT: {', '.join(report.void_reasons)} failed; this is a bug, not a result. "
        f"The numbers above are reported but void."
    )


def render_text(report: Report) -> str:
    rows = [_COLUMNS, *_rows(report)]
    widths = [max(len(row[i]) for row in rows) for i in range(len(_COLUMNS))]
    lines = ["  ".join(c.ljust(w) for c, w in zip(row, widths, strict=True)) for row in rows]
    lines += ["", *_footer(report)]
    lines += [f"WARNING: {w}" for w in report.warnings]
    void = _void_line(report)
    if void:
        lines += ["", void]
    lines += ["", _verdict_line(report)]
    return "\n".join(lines) + "\n"


def render_markdown(report: Report) -> str:
    title = "Phase 3 sanity gate" if report.mode == "gate" else "Phase 3 exploration (config F)"
    lines = [f"# {title}", ""]
    void = _void_line(report)
    if void:
        lines += [f"**{void}**", ""]
    lines.append("| " + " | ".join(_COLUMNS) + " |")
    lines.append("|" + "---|" * len(_COLUMNS))
    for row in _rows(report):
        lines.append("| " + " | ".join(cell.replace("|", "\\|") for cell in row) + " |")
    lines.append("")
    lines += [f"- {line}" for line in _footer(report)]
    lines += [f"- WARNING: {w}" for w in report.warnings]
    lines += ["", f"**{_verdict_line(report)}**"]
    return "\n".join(lines) + "\n"


# --------------------------------------------------------------------------------------
# Input validation
# --------------------------------------------------------------------------------------

Scan = list[tuple[int, Path, dict[str, Any]]]


def _informed_core(seat: Seat, *, drop_entry: bool) -> dict[str, Any]:
    drop = {"lag_steps", "entry_threshold_ticks"} if drop_entry else {"lag_steps"}
    return {k: v for k, v in seat.cfg.items() if k not in drop}


def layout_problems(label: str, meta: dict[str, Any], *, explore: bool = False) -> list[str]:
    """Seat layout of one seed against the thresholds file's table."""
    try:
        seats = seats_of(meta)
        noise = float(meta["config"]["noise"]["arrival_rate"])
    except (InputError, KeyError, TypeError, ValueError) as exc:
        return [f"config {label}: {exc}"]
    expected = {
        "A": [MAKER_TYPE, INFORMED_TYPE],
        "P-on": [MAKER_TYPE, INFORMED_TYPE],
        "P-off": [MAKER_TYPE, INFORMED_TYPE],
        "F": [MAKER_TYPE, INFORMED_TYPE, INFORMED_TYPE, INFORMED_TYPE, INSTITUTIONAL_TYPE],
        "M": [MAKER_TYPE],
    }[label]
    where = f"config {label} seed {meta.get('seed')}"
    if [s.type for s in seats] != expected:
        return [f"{where}: seats are {[s.type for s in seats]}, expected {expected}"]
    problems: list[str] = []
    try:
        maker = seats[0]
        if _param(maker, "half_spread_ticks") != MAKER_HALF_SPREAD:
            problems.append(f"{where}: maker half_spread_ticks is not {MAKER_HALF_SPREAD}")
        if _param(maker, "quote_qty") != MAKER_QUOTE_QTY:
            problems.append(f"{where}: maker quote_qty is not {MAKER_QUOTE_QTY}")
        lags = [int(_param(s, "lag_steps")) for s in _of_type(seats, INFORMED_TYPE)]
        want = list(F_LAGS) if label == "F" else [0]
        if lags != want and label != "M":
            problems.append(f"{where}: informed lags are {lags}, expected {want}")
        for s in _of_type(seats, INFORMED_TYPE):
            entry = _param(s, "entry_threshold_ticks")
            if label == "P-off" and entry != P_OFF_ENTRY:
                problems.append(f"{where}: P-off entry_threshold_ticks is {entry:g}, not 10,000")
            if label != "P-off" and entry >= P_OFF_ENTRY:
                problems.append(f"{where}: entry_threshold_ticks {entry:g} never triggers")
    except InputError as exc:
        problems.append(f"{where}: {exc}")
    if label == "F":
        cores = {
            repr(sorted(_informed_core(s, drop_entry=False).items()))
            for s in _of_type(seats, INFORMED_TYPE)
        }
        if len(cores) > 1:
            problems.append(
                f"{where}: the informed seats differ in a parameter other than lag_steps"
            )
    if label == "A" and noise != 0.0:
        problems.append(f"{where}: A must have noise arrival_rate 0, found {noise:g}")
    if label != "A" and not noise > 0.0:
        problems.append(f"{where}: noise arrival_rate must be > 0")
    return problems


def _config_consistency(first: dict[str, dict[str, Any]]) -> list[str]:
    """Cross-config checks on one seed's meta per config: shared market and noise, one informed
    parameter set, P-on and P-off differing only in the entry."""
    problems: list[str] = []
    markets = {k: m["config"].get("market") for k, m in first.items()}
    if len({repr(v) for v in markets.values()}) > 1:
        problems.append("market config differs between configs")
    noise = {k: dict(m["config"].get("noise", {})) for k, m in first.items()}
    ref = noise.get("P-on", {})
    for k, v in noise.items():
        got = {**v, "arrival_rate": ref.get("arrival_rate")} if k == "A" else v
        if got != ref:
            problems.append(f"noise config of {k} differs from the other configs")
    cores: set[str] = set()
    entries: set[float] = set()
    for k, m in first.items():
        for seat in _of_type(seats_of(m), INFORMED_TYPE):
            cores.add(repr(sorted(_informed_core(seat, drop_entry=True).items())))
            if k != "P-off":
                entries.add(_param(seat, "entry_threshold_ticks"))
    if len(cores) > 1:
        problems.append("informed parameters (apart from lag, and P-off's entry) differ")
    if len(entries) > 1:
        problems.append(
            f"informed entry_threshold_ticks differs between seats or configs {entries}"
        )
    makers = {
        repr(sorted(_of_type(seats_of(m), MAKER_TYPE)[0].cfg.items())) for m in first.values()
    }
    if len(makers) > 1:
        problems.append("maker parameters differ between configs")
    return problems


def _batch_problems(
    label: str, scan: Scan, settings: Settings, *, count: int, one_hash: bool = True
) -> list[str]:
    """``one_hash=False``: the seeds' configs differ by design (ADR-011 evaluate mode draws each
    seed's dealer strategies), so their hashes are not compared."""
    problems: list[str] = []
    metas = [m for _, _, m in scan]
    if len(scan) < count:
        problems.append(f"config {label}: {len(scan)} seeds, at least {count} are needed")
    hashes = sorted({str(m["config_hash"]) for m in metas})
    if one_hash and len(hashes) != 1:
        problems.append(f"config {label}: seeds have different config_hash values {hashes}")
    commits = sorted({str(m["git_commit"]) for m in metas})
    if len(commits) != 1:
        problems.append(f"config {label}: seeds have different git_commit values {commits}")
    problems += [
        f"config {label}: git_commit {c!r} is a dirty build"
        for c in commits
        if c.endswith("-dirty")
    ]
    if any(m["steps_requested"] != settings.steps for m in metas):
        problems.append(f"config {label}: steps_requested is not {settings.steps} in every seed")
    return problems


def seed_set_problems(label: str, seeds: Sequence[int], block: Sequence[int]) -> list[str]:
    """The batch's seed set must equal ``block`` exactly: no missing, extra or repeated seed."""
    want = sorted(block)
    got = sorted(seeds)
    if got == want:
        return []
    missing = sorted(set(want) - set(got))
    extra = sorted(set(got) - set(want))
    return [
        f"config {label}: seeds must be exactly {want[0]}-{want[-1]} ({len(want)} seeds); "
        f"found {len(got)}, missing {len(missing)} {missing[:3]}, extra {len(extra)} {extra[:3]}"
    ]


def gate_input_problems(
    scans: dict[str, Scan], settings: Settings, block: Sequence[int] = ATTEMPT_SEEDS
) -> list[str]:
    if settings.attempt_seeds is not None:
        block = settings.attempt_seeds
    problems: list[str] = []
    for label in LABELS:
        problems += seed_set_problems(label, [s for s, _, _ in scans[label]], block)
        problems += _batch_problems(label, scans[label], settings, count=settings.min_seeds)
        seen: set[str] = set()
        for _, _, meta in scans[label]:
            for p in layout_problems(label, meta):
                if p not in seen:
                    seen.add(p)
                    problems.append(p)
    all_commits = sorted({str(m["git_commit"]) for lab in LABELS for _, _, m in scans[lab]})
    if len(all_commits) > 1:
        problems.append(
            f"configs have different git_commit values across the attempt {all_commits}"
        )
    reference = [s for s, _, _ in scans["A"]]
    for label in LABELS[1:]:
        if [s for s, _, _ in scans[label]] != reference:
            problems.append(f"configs A and {label} do not have the same seed set")
    if not problems:
        try:
            problems += _config_consistency({k: v[0][2] for k, v in scans.items()})
        except InputError as exc:
            problems.append(str(exc))
    return problems


def explore_input_problems(
    scan: Scan, settings: Settings, seeds: tuple[int, int] | None = None
) -> list[str]:
    """Exploration input. With ``seeds`` = (LO, HI) the batch must hold exactly those seeds, and
    they must lie within 401-900; without it (the diagnostics module's batches) every seed must
    lie within 401-900."""
    lo, hi = EXPLORE_SEED_RANGE
    if seeds is None:
        outside = sorted({s for s, _, _ in scan if not lo <= s <= hi})
        problems = (
            [f"exploration seeds must be in {lo}-{hi}; found {outside[:5]}"] if outside else []
        )
    else:
        low, high = seeds
        if not lo <= low <= high <= hi:
            return [f"--seeds {low}-{high} must lie within {lo}-{hi}, low <= high"]
        problems = seed_set_problems("F", [s for s, _, _ in scan], range(low, high + 1))
    problems += _batch_problems("F", scan, settings, count=2)
    seen: set[str] = set()
    for _, _, meta in scan:
        for p in layout_problems("F", meta, explore=True):
            if p not in seen:
                seen.add(p)
                problems.append(p)
    return problems


# --------------------------------------------------------------------------------------
# Streaming and the command line
# --------------------------------------------------------------------------------------


def _items(scan: Scan) -> Iterable[tuple[SeedData, Trades, list[Parent]]]:
    for _, directory, meta in scan:
        data = ps.load_seed_dir(directory)  # released before the next seed is read
        trades = load_trades(directory / "trades.csv", meta=meta)
        has_inst = bool(_of_type(seats_of(meta), INSTITUTIONAL_TYPE))
        parents = load_parents(directory / "parents.csv") if has_inst else []
        yield data, trades, parents


def stream_config(label: str, scan: Scan, settings: Settings, *, with_maker: bool) -> ConfigData:
    return reduce_config(label, _items(scan), settings, with_maker=with_maker)


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="phase3_sanity", description=__doc__.split("\n")[0])
    sub = parser.add_subparsers(dest="command", required=True)
    gate = sub.add_parser("gate", help="evaluate the full Phase 3 gate")
    for name, text in (
        ("a", "config A (adverse selection)"),
        ("pon", "config P-on"),
        ("poff", "config P-off"),
        ("f", "config F (Phase 3 population)"),
        ("m", "config M (regression)"),
    ):
        gate.add_argument(f"--{name}", required=True, help=f"batch directory of {text}")
    gate.add_argument(
        "--attempt",
        choices=sorted(ATTEMPT_BLOCKS),
        default="1",
        help="seed block: 1 = 50,100-50,299 (default), 1r = 50,300-50,499 (void-attempt rerun)",
    )
    gate.add_argument("--out", help="also write the result as Markdown to this path")
    explore = sub.add_parser("explore", help="config F only; seeds 401-900; target items only")
    explore.add_argument("--f", required=True, help="batch directory of config F")
    explore.add_argument(
        "--seeds", required=True, help="LO-HI: the exact seed set of the batch, within 401-900"
    )
    explore.add_argument("--out", help="also write the result as Markdown to this path")
    return parser


def _parse_seeds(text: str) -> tuple[int, int]:
    try:
        low_text, high_text = text.split("-")
        return int(low_text), int(high_text)
    except ValueError:
        raise InputError(f"--seeds must look like 401-500, got {text!r}") from None


def main(argv: Sequence[str] | None = None, *, settings: Settings = REAL) -> int:
    """CLI entry. Exit 0: gate passes (or explore ran); 1: gate fails or the attempt is void;
    2: input error.

    ``settings`` is overridden only by the unit tests; the command line uses ``REAL``.
    """
    args = _parser().parse_args(argv)
    try:
        if args.command == "gate":
            dirs = {"A": args.a, "P-on": args.pon, "P-off": args.poff, "F": args.f, "M": args.m}
            scans = {label: lh._scan(path) for label, path in dirs.items()}
            problems = gate_input_problems(scans, settings, ATTEMPT_BLOCKS[args.attempt])
            if problems:
                raise InputError("; ".join(problems))
            cfgs = {
                label: stream_config(label, scans[label], settings, with_maker=label != "P-off")
                for label in LABELS
            }
            report = evaluate_gate(cfgs, settings)
        else:
            scan = lh._scan(args.f)
            problems = explore_input_problems(scan, settings, _parse_seeds(args.seeds))
            if problems:
                raise InputError("; ".join(problems))
            report = evaluate_explore(
                stream_config("F", scan, settings, with_maker=False), settings
            )
    except InputError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    sys.stdout.write(render_text(report))
    if args.out:
        Path(args.out).write_text(render_markdown(report), encoding="utf-8", newline="\n")
    if args.command == "gate":
        return 0 if report.passed else 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
