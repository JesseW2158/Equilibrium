"""Static PNG charts of the Phase 6 analysis (spec section 7), one subcommand per chart.

Read-only: every chart is drawn from files that are already there. A missing file or a number
that is not finite is an error, never a gap. Run ``python -m equilibrium_analysis.charts --help``.
"""

from __future__ import annotations

import argparse
import json
import math
import sys
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import matplotlib
import numpy as np
from matplotlib.figure import Figure
from matplotlib.lines import Line2D
from matplotlib.patches import Patch
from matplotlib.ticker import EngFormatter

from equilibrium_analysis import phase2_sanity as ps
from equilibrium_analysis import phase4a_metrics as pm
from equilibrium_analysis import phase4a_sanity as sn
from equilibrium_analysis import phase4c_checks as c
from equilibrium_analysis import phase4c_load as ld
from equilibrium_analysis import phase6_headline as ph
from equilibrium_analysis.phase2_sanity import InputError

POPULATIONS = ("FF", "N1", "N2", "N4")
POPULATION_TEXT = {
    "FF": "one learning dealer, three fixed-spread makers",
    "N1": "one learning dealer",
    "N2": "two learning dealers",
    "N4": "four learning dealers",
}
BAND = (0.1, 0.5, 0.9)
BIN_STEPS = 100
HISTOGRAM_BINS = 80

# The default categorical slots, in their fixed order, one per maker or population, so that each
# keeps its colour in every chart. Accounts that are not makers are grey.
DEALER, FIXED = "#257de0", "#f47230"
POPULATION_COLOUR = dict(
    zip(POPULATIONS, ("#00b894", "#f2a600", "#ee7fac", "#008a17"), strict=True)
)
BAND_EDGE = "#0e3d7e"  # a darker step of the dealer's blue
INK, INK2, GRID, AXIS = "#191919", "#666666", "#e7e7e7", "#c2c2c2"
KIND_COLOUR = {"dealer": DEALER, "fixed": FIXED, "other": INK2}
STYLE = {
    "font.family": "sans-serif",
    "font.sans-serif": ["Segoe UI", "DejaVu Sans"],
    "font.size": 10,
    "axes.titlesize": 10,
    "axes.titlelocation": "left",
    "axes.titlecolor": INK,
    "axes.labelcolor": INK2,
    "axes.edgecolor": AXIS,
    "axes.linewidth": 0.8,
    "axes.spines.top": False,
    "axes.spines.right": False,
    "axes.grid": True,
    "axes.axisbelow": True,
    "grid.color": GRID,
    "grid.linewidth": 0.8,
    "xtick.color": AXIS,
    "ytick.color": AXIS,
    "xtick.labelcolor": INK2,
    "ytick.labelcolor": INK2,
    "text.color": INK,
    "legend.frameon": False,
    "legend.labelcolor": INK2,
}


# --------------------------------------------------------------------------------------
# The numbers
# --------------------------------------------------------------------------------------


def _json(path: Path) -> dict[str, Any]:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise InputError(f"cannot read {path}: {exc}") from None


def _finite(values: Sequence[Any], where: str) -> None:
    if any(v is None or not math.isfinite(v) for v in values):
        raise InputError(f"{where}: a number is missing or not finite")


def eval_block(directory: Path) -> tuple[list[int], list[int]]:
    """An evaluate directory's seeds and learning seats, from its own run_meta.json."""
    meta = _json(Path(directory) / "run_meta.json")
    seeds = meta["seeds"]
    return list(range(seeds["first"], seeds["last"] + 1)), meta["learning_seats"]


@dataclass
class Runs:
    seeds: list[int]
    values: np.ndarray  # [seed, step, account]
    meta: dict[str, Any]  # the first seed's run_meta.json
    learning: list[int]  # seat indices


def load_column(directory: Path, column: str) -> Runs:
    """One agents.csv column of every seed of an evaluate directory."""
    seeds, learning = eval_block(directory)
    for i, seed in enumerate(seeds):
        data = ps.load_seed_dir(Path(directory) / f"seed_{seed}")
        one = getattr(data, column)
        if i == 0:
            values, meta = np.empty((len(seeds), *one.shape)), data.meta
        if one.shape != values.shape[1:] or data.seed != seed:
            raise InputError(f"{data.path}: not the steps, accounts or seed of the block")
        if not np.isfinite(one).all():
            raise InputError(f"{data.path}: {column} is not finite")
        values[i] = one
    return Runs(seeds, values, meta, learning)


def bands(values: np.ndarray) -> np.ndarray:
    """The 10%, 50% and 90% quantiles over seeds (the first axis)."""
    return np.quantile(values, BAND, axis=0)


@dataclass(frozen=True)
class Account:
    agent: int
    title: str
    group: str  # panels of one group share a y scale: "maker" and "informed"
    kind: str  # "dealer", "fixed" or "other": the colour


def account_roles(meta: dict[str, Any], learning: Sequence[int]) -> list[Account]:
    """Account 0 is the noise flow's ledger account and has no seat; seat i is account i + 1."""
    accounts = [Account(0, "noise flow (account 0)", "other", "other")]
    for i, seat in enumerate(meta["config"]["seats"]):
        group, kind = "other", "other"
        if seat["type"] == "competitive_dealer":
            group, kind = "maker", "dealer"
            role = "learning dealer" if i in learning else "competitive dealer"
        elif seat["type"] == "fixed_spread_maker":
            group, kind = "maker", "fixed"
            role = f"fixed-spread maker, half spread {seat['half_spread_ticks']}"
        elif seat["type"] == "informed_trader":
            group = "informed"
            role = f"informed trader, lag {seat['lag_steps']}"
        else:
            role = seat["type"].replace("_", " ")
        accounts.append(Account(i + 1, f"seat {i}: {role} (account {i + 1})", group, kind))
    return accounts


def load_spread(directory: Path) -> tuple[list[int], np.ndarray]:
    """best_ask - best_bid as [seed, step], NaN where the book is one-sided or empty."""
    seeds, _ = eval_block(directory)
    rows_of = []
    for seed in seeds:
        seed_dir = Path(directory) / f"seed_{seed}"
        path = seed_dir / "market.csv"
        rows = ps._read_table(path, ps.MARKET_HEADER)
        if len(rows) != ps._load_meta(seed_dir)["steps_completed"]:
            raise InputError(f"{path}: rows are missing")
        bid, ask = (
            np.array(ps._column(rows, ps.MARKET_HEADER, side, ps._float_or_nan, path))
            for side in ("best_bid", "best_ask")
        )
        rows_of.append(ask - bid)
    if len({len(r) for r in rows_of}) != 1:
        raise InputError(f"{directory}: the seeds do not have the same number of steps")
    return seeds, np.array(rows_of)


def binned_spread(spread: np.ndarray, width: int = BIN_STEPS) -> np.ndarray:
    """[seed, bin]: each seed's mean spread over the two-sided steps of each bin of steps."""
    two_sided = np.isfinite(spread)
    starts = np.arange(0, spread.shape[1], width)
    counts = np.add.reduceat(two_sided.astype(int), starts, axis=1)
    if (counts == 0).any():
        raise InputError("a seed has a bin of steps without a two-sided step")
    return np.add.reduceat(np.where(two_sided, spread, 0.0), starts, axis=1) / counts


def mean_bands(
    binned: np.ndarray, *, n_resamples: int = pm.BOOTSTRAP_RESAMPLES
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Per bin, the mean over seeds and its 95% percentile bootstrap interval."""
    boots = [pm.mean_ci(column, n_resamples=n_resamples) for column in binned.T]
    return tuple(np.array([getattr(b, k) for b in boots]) for k in ("estimate", "low", "high"))


@dataclass
class Arm:
    seeds: list[int]
    values: np.ndarray  # final pnl_fund of the seat, by seed
    kind: str
    label: str
    name: str


def load_arm(directory: Path, agent: int) -> Arm:
    """One account's final pnl_fund over a batch directory's summary.csv."""
    directory = Path(directory)
    rows = sn.read_summary(directory)
    seeds = sorted(rows)
    if not seeds or seeds != list(range(seeds[0], seeds[-1] + 1)):
        raise InputError(f"{directory}: the seeds of summary.csv are not one unbroken block")
    values = np.array(
        [sn._row(rows[s], agent, f"{directory} seed {s}")["final_pnl_fund"] for s in seeds]
    )
    account = account_roles(_json(directory / f"seed_{seeds[0]}" / "run_meta.json"), [])[agent]
    label = account.title.split(": ", 1)[-1].rsplit(" (", 1)[0]
    # phase6_headline writes <arm>/summary and <arm>/full
    path = directory.resolve()
    name = path.parent.name if path.name in ("summary", "full") else path.name
    return Arm(seeds, values, account.kind, label, name)


def shared_edges(a: Arm, b: Arm, bins: int = HISTOGRAM_BINS) -> np.ndarray:
    if a.seeds != b.seeds:
        raise InputError("the two arms do not hold the same seeds")
    return np.histogram_bin_edges(np.concatenate([a.values, b.values]), bins=bins)


@dataclass
class Regret:
    regret: dict[int, np.ndarray]  # seat -> time-averaged external regret after each episode
    learning_seed: int
    episode_seeds: tuple[int, int]
    voided: int


def regret_curves(path: Path) -> Regret:
    """One learning run's regret series (4c's definition), reading episodes.jsonl line by line."""
    with Path(path).open(encoding="utf-8") as handle:
        header = json.loads(handle.readline())
        seats, total = header["learning_seats"], header["episodes_requested"]
        u = np.zeros((total, len(seats), c.NUM_STRATEGIES))
        played = np.zeros((total, len(seats)), dtype=int)
        voided = np.zeros(total, dtype=bool)
        seeds, count = [], 0
        for count, line in enumerate(handle, 1):
            if count > total:
                break
            doc = json.loads(line)
            i = count - 1
            profile = ld._profile(doc["profile"], len(seats))
            payoffs = None if doc["voided"] else ld._finite_array(doc["u"], u.shape[1:])
            if profile is None or (payoffs is None and not doc["voided"]):
                raise InputError(f"{path}, episode line {i}: no usable profile or payoffs")
            played[i], voided[i] = profile, doc["voided"]
            if payoffs is not None:
                u[i] = payoffs
            seeds.append(doc["seed"])
    if count != total or total < 1:
        raise InputError(f"{path}: the header requests {total} episode lines, not those found")
    return Regret(
        {
            seat: c.regret_series(u[:, i], played[:, i], voided, header["scale"]).raw
            for i, seat in enumerate(seats)
        },
        header["learning_seed"],
        (min(seeds), max(seeds)),
        int(voided.sum()),
    )


@dataclass(frozen=True)
class SwapRow:
    cell: str
    name: str
    width: int
    n: int
    diff: float
    low: float
    high: float
    adaptive: float
    fixed: float
    not_quoting: bool  # the fixed width is close to not quoting


def seat_swap_rows(report: dict[str, Any]) -> list[SwapRow]:
    """From phase6_headline's report.json: the 98.75% interval of adaptive minus fixed."""
    rows = []
    for key, cell in report["cells"].items():
        diff, means = cell["pnl_fund"]["diff_98_75"], cell["metrics"]["pnl_fund"]
        numbers = (
            diff["estimate"],
            diff["low"],
            diff["high"],
            means["adaptive"]["estimate"],
            means["rival"]["estimate"],
        )
        _finite(numbers, f"cell {key}")
        name = f"{key}: {cell['field']} field, {cell['regime']} regime"
        quiet = cell["rival_close_to_not_quoting"]
        rows.append(SwapRow(key, name, cell["rival_width"], cell["n"], *numbers, quiet))
    return rows


# What the plan requires with every statement of cell D's result
CELL_D_LINE = f"\nCell D: {ph.CELL_D_NOTE.removeprefix('; ')}."


def seat_swap_note(rows: Sequence[SwapRow]) -> str:
    return CELL_D_LINE if any(row.cell == "D" for row in rows) else ""


def pnl_hist_note(arms: Sequence[Arm]) -> str:
    """phase6_headline names an arm <cell>_adaptive or <cell>_w<width>."""
    return CELL_D_LINE if any(arm.name.startswith("D_") for arm in arms) else ""


@dataclass(frozen=True)
class SpreadPoint:
    dealers: int
    estimate: float
    low: float
    high: float
    n: int


def spread_n_points(report: dict[str, Any]) -> list[SpreadPoint]:
    """The CHECK5-SPREAD items (95% intervals) of a phase4c_eval attempt's report.json."""
    if report["void"] is not False:
        raise InputError("the attempt is VOID: its numbers are not results")
    items = {i["config"]: i for i in report["items"] if i["id"] == "CHECK5-SPREAD"}
    points = []
    for dealers in (1, 2, 4):
        item = items.get(f"n{dealers}")
        if item is None:
            raise InputError(f"the report has no CHECK5-SPREAD item for n{dealers}")
        numbers = (item["estimate"], item["low"], item["high"])
        _finite(numbers, f"CHECK5-SPREAD n{dealers}")
        points.append(SpreadPoint(dealers, *numbers, item["detail"]["n"]))
    return points


# --------------------------------------------------------------------------------------
# The figures
# --------------------------------------------------------------------------------------


def _figure(width: float, height: float) -> Figure:
    return Figure(figsize=(width, height), layout="constrained")


def _save(
    fig: Figure,
    out: Path,
    title: str,
    note: str,
    handles: Sequence[Any] = (),
    columns: int | None = None,
) -> None:
    if handles:  # the title is the legend's: a separate suptitle would sit on top of the legend
        fig.legend(
            handles=list(handles),
            title=title,
            title_fontsize=13,
            alignment="left",
            loc="outside upper left",
            ncols=columns or len(handles),
        )
    else:
        fig.suptitle(title, x=0.01, ha="left", fontsize=13)
    fig.supxlabel(note, x=0.01, ha="left", fontsize=8.5, color=INK2)
    out.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(out, dpi=160, format="png")


def _key(colour: str, label: str, **kw) -> Line2D:
    return Line2D([], [], color=colour, lw=2, label=label, **kw)


def _population(directory: Path) -> str:
    name = Path(directory).resolve().name.removeprefix("eval_")
    return f"{name} ({POPULATION_TEXT[name]})" if name in POPULATION_TEXT else name


def _panel_title(title: str) -> str:
    """ "seat 4: learning dealer (account 5)" on two lines, the role on the second."""
    seat, _, role = title.rpartition(": ")
    if not seat:
        return title
    role, _, account = role.rpartition(" (")
    return f"{seat} ({account}\n{role}"


def _seed_text(seeds: Sequence[int]) -> str:
    return f"n = {len(seeds)} seeds ({seeds[0]}–{seeds[-1]})"


def plot_equity(args: argparse.Namespace) -> None:
    runs = load_column(args.dir, "pnl_fund")
    q = bands(runs.values)
    accounts = account_roles(runs.meta, runs.learning)
    groups = [[a for a in accounts if a.group == g] for g in ("maker", "informed", "other")]
    groups = [g for g in groups if g]
    ncols = max(max(len(g) for g in groups), 3)
    fig = _figure(max(3.0 * ncols, 10.0), 2.4 * len(groups) + 1.4)
    axes = fig.subplots(len(groups), ncols, squeeze=False)
    steps = np.arange(1, q.shape[1] + 1)
    for row, group in zip(axes, groups, strict=True):
        agents = [a.agent for a in group]
        low, high = min(q[0][:, agents].min(), 0.0), max(q[2][:, agents].max(), 0.0)
        pad = 0.06 * (high - low or 1.0)
        for ax, account in zip(row, group, strict=False):
            colour = KIND_COLOUR[account.kind]
            ax.axhline(0.0, color=AXIS, lw=1)
            ax.fill_between(
                steps,
                q[0][:, account.agent],
                q[2][:, account.agent],
                color=colour,
                alpha=0.18,
                lw=0,
            )
            ax.plot(steps, q[1][:, account.agent], color=colour, lw=1.6)
            ax.set_title(_panel_title(account.title), fontsize=9)
            if account.group != "other":
                ax.set_ylim(low - pad, high + pad)
            ax.xaxis.set_major_formatter(EngFormatter(sep=""))
            ax.yaxis.set_major_formatter(EngFormatter(sep=""))
            ax.set_xlabel("step")
        row[0].set_ylabel("PnL (ticks × shares)")
        for ax in row[len(group) :]:
            ax.remove()
    kinds = {a.kind for a in accounts}
    handles = [
        _key(KIND_COLOUR[k], text)
        for k, text in (
            ("dealer", "learning dealer"),
            ("fixed", "fixed-spread maker"),
            ("other", "other accounts"),
        )
        if k in kinds
    ]
    handles.append(Patch(color=INK2, alpha=0.18, label="10–90% of seeds"))
    _save(
        fig,
        args.out,
        f"PnL at fundamental value by step, population {_population(args.dir)}",
        "PnL marked at the fundamental value, in ticks × shares, cumulative within a run. Line: "
        "median over seeds at each step; band: 10th to 90th percentile over seeds.\n"
        "Maker panels share one y scale and informed-trader panels another; the institutional "
        f"trader and the noise flow each have their own. {_seed_text(runs.seeds)}.",
        handles,
    )


def plot_inventory(args: argparse.Namespace) -> None:
    runs = load_column(args.dir, "inventory")
    q = bands(runs.values)
    agents = [seat + 1 for seat in runs.learning]
    titles = {a.agent: a.title for a in account_roles(runs.meta, runs.learning)}
    ncols = min(len(agents), 2)
    nrows = math.ceil(len(agents) / ncols)
    fig = _figure(10.0, 2.7 * nrows + 1.6)
    axes = fig.subplots(nrows, ncols, squeeze=False, sharex=True, sharey=True)
    steps = np.arange(1, q.shape[1] + 1)
    for ax, agent in zip(axes.flat, agents, strict=False):
        ax.axhline(0.0, color=AXIS, lw=1)
        ax.fill_between(steps, q[0][:, agent], q[2][:, agent], color=DEALER, alpha=0.25, lw=0)
        ax.plot(steps, runs.values[0][:, agent], color=DEALER, lw=0.4, alpha=0.7)
        for edge in (q[0], q[2]):  # over the run, which would otherwise hide the band
            ax.plot(steps, edge[:, agent], color=BAND_EDGE, lw=0.3)
        ax.set_title(titles[agent])
        ax.xaxis.set_major_formatter(EngFormatter(sep=""))
    for ax in axes[-1]:
        ax.set_xlabel("step")
    for ax in axes[:, 0]:
        ax.set_ylabel("inventory (shares)")
    handles = [
        _key(DEALER, f"one run, seed {runs.seeds[0]}"),
        _key(BAND_EDGE, "10th and 90th percentile of seeds (shaded between)"),
    ]
    _save(
        fig,
        args.out,
        f"Learning dealers' inventory by step, population {_population(args.dir)}",
        f"Line: the run of seed {runs.seeds[0]}, the first of the block, fixed in advance. Band: "
        "10th to 90th percentile over seeds at each step.\n"
        f"All panels share one y scale. {_seed_text(runs.seeds)}.",
        handles,
    )


def plot_spread_time(args: argparse.Namespace) -> None:
    lines, seeds = {}, None
    for pop in POPULATIONS:
        found, spread = load_spread(args.root / f"eval_{pop}")
        if seeds is not None and found != seeds:
            raise InputError("the populations do not hold the same seeds")
        seeds, steps = found, spread.shape[1]
        lines[pop] = mean_bands(binned_spread(spread))
    starts = np.arange(0, steps, BIN_STEPS)
    centres = (starts + 1 + np.minimum(starts + BIN_STEPS, steps)) / 2
    fig = _figure(10.0, 5.6)
    ax = fig.subplots()
    for pop, (mean, low, high) in lines.items():
        ax.fill_between(centres, low, high, color=POPULATION_COLOUR[pop], alpha=0.18, lw=0)
        ax.plot(centres, mean, color=POPULATION_COLOUR[pop], lw=1.6)
    # names at the line ends, pushed apart where two lines end close together
    bottom, top = ax.get_ylim()
    gap, placed = 0.045 * (top - bottom), -math.inf
    for pop in sorted(lines, key=lambda p: lines[p][0][-1]):
        placed = max(lines[pop][0][-1], placed + gap)
        ax.annotate(
            pop,
            (centres[-1], placed),
            xytext=(6, 0),
            textcoords="offset points",
            va="center",
            color=INK,
            annotation_clip=False,
        )
    ax.set_xlim(0, steps)
    ax.set_xlabel("step")
    ax.set_ylabel("best ask − best bid (ticks)")
    ax.xaxis.set_major_formatter(EngFormatter(sep=""))
    _save(
        fig,
        args.out,
        "Quoted market spread by step, four populations",
        f"Each seed's mean over the two-sided steps of each {BIN_STEPS}-step bin; line: mean over "
        "seeds; band: 95% percentile bootstrap interval of that mean, per bin.\n"
        f"{_seed_text(seeds)} per population. The y axis does not start at zero.",
        [_key(POPULATION_COLOUR[p], f"{p}: {POPULATION_TEXT[p]}") for p in POPULATIONS],
        columns=2,
    )


def plot_pnl_hist(args: argparse.Namespace) -> None:
    arms = [load_arm(args.a, args.agent), load_arm(args.b, args.agent)]
    edges = shared_edges(*arms)
    fig = _figure(10.0, 6.0)
    axes = fig.subplots(2, 1, sharex=True, sharey=True)
    for ax, arm in zip(axes, arms, strict=True):
        ax.hist(arm.values, bins=edges, color=KIND_COLOUR[arm.kind], edgecolor="white", lw=0.5)
        mean = float(arm.values.mean())
        right = mean > (edges[0] + edges[-1]) / 2
        ax.axvline(mean, color=INK, lw=1.5, ls=(0, (4, 3)))
        ax.annotate(
            f"mean {mean:,.0f}",
            (mean, 0.97),
            xycoords=("data", "axes fraction"),
            xytext=(-5 if right else 5, 0),
            textcoords="offset points",
            va="top",
            ha="right" if right else "left",
        )
        ax.set_title(
            f"{arm.label} ({arm.name}); lowest {arm.values.min():,.0f}, "
            f"highest {arm.values.max():,.0f}"
        )
        ax.set_ylabel("seeds")
        ax.grid(axis="x", visible=False)
    axes[0].margins(y=0.18)
    axes[1].xaxis.set_major_formatter(EngFormatter(sep=""))
    axes[1].set_xlabel("final PnL at fundamental value (ticks × shares)")
    _save(
        fig,
        args.out,
        f"Final PnL of account {args.agent} (seat {args.agent - 1}) in two batches",
        "One count per seed. The two panels share their bins and both scales; dashed line: the "
        f"batch's mean.\n{_seed_text(arms[0].seeds)}, the same in both batches."
        f"{pnl_hist_note(arms)}",
    )


def plot_regret(args: argparse.Namespace) -> None:
    runs = {p: regret_curves(args.root / p / "episodes.jsonl") for p in POPULATIONS}
    learners = [(p, seat, y) for p, run in runs.items() for seat, y in run.regret.items()]
    ncols = 4
    nrows = math.ceil(len(learners) / ncols)
    fig = _figure(10.5, 2.7 * nrows + 1.6)
    axes = fig.subplots(nrows, ncols, squeeze=False, sharex=True, sharey=True)
    for ax, (pop, seat, y) in zip(axes.flat, learners, strict=False):
        ax.plot(np.arange(1, y.size + 1), y, color=DEALER, lw=1.6)
        ax.set_title(f"{pop}, learner in seat {seat}")
        ax.text(
            0.97,
            0.95,
            f"{y[-1]:.3g} after {y.size:,}",
            transform=ax.transAxes,
            ha="right",
            va="top",
            color=INK2,
            fontsize=9,
        )
    for ax in axes.flat[len(learners) :]:
        ax.remove()
    axes[0][0].set_xscale("log")
    axes[0][0].set_yscale("symlog", linthresh=0.1)
    axes[0][0].set_ylim(bottom=0)
    for ax in axes[-1]:
        ax.set_xlabel("episode")
    for ax in axes[:, 0]:
        ax.set_ylabel("regret (ticks × shares)")
    learning_seeds = ", ".join(f"{p} {r.learning_seed}" for p, r in runs.items())
    first = min(r.episode_seeds[0] for r in runs.values())
    last = max(r.episode_seeds[1] for r in runs.values())
    _save(
        fig,
        args.out,
        "Time-averaged external regret of each learner, by episode",
        "max(0, best single strategy's total payoff minus the played strategies' total), divided "
        "by the episodes so far; unscaled payoffs in ticks × shares.\n"
        "Log x axis; y axis linear below 0.1 and log above, shared by all panels. One learning "
        "run per population, so n = 1 and there is no band.\n"
        f"Learning seeds: {learning_seeds}. Episode seeds {first}–{last}. "
        f"Voided episodes: {sum(r.voided for r in runs.values())}.",
    )


def plot_seat_swap(args: argparse.Namespace) -> None:
    report = _json(args.report)
    rows = seat_swap_rows(report)
    low, high, n = report["seeds"]
    marks = ["FABRICATED DATA"] if args.fabricated else []
    marks += ["PLUMBING RUN: not a result"] if report["plumbing"] else []
    fig = _figure(10.0, 1.0 * len(rows) + 2.0)
    ax, text = fig.subplots(1, 2, sharey=True, width_ratios=(3, 1))
    y = np.arange(len(rows))
    ax.axvline(0.0, color=INK2, lw=1.5, ls=(0, (4, 3)))
    ax.errorbar(
        [r.diff for r in rows],
        y,
        xerr=[[r.diff - r.low for r in rows], [r.high - r.diff for r in rows]],
        fmt="o",
        color=INK,
        ms=7,
        elinewidth=1.6,
        capsize=4,
    )
    for i, row in enumerate(rows):
        text.text(0.0, i, f"adaptive {row.adaptive:,.0f}\nfixed {row.fixed:,.0f}", va="center")
    labels = [
        r.name.replace(", ", ",\n")
        + f"\nfixed half spread {r.width}"
        + ("\n(close to not quoting)" if r.not_quoting else "")
        for r in rows
    ]
    ax.set_yticks(y, labels)
    ax.set_ylim(len(rows) - 0.5, -0.5)
    ax.grid(axis="y", visible=False)
    ax.xaxis.set_major_formatter(EngFormatter(sep=""))
    ax.set_xlabel("adaptive minus fixed, final PnL (ticks × shares)")
    text.set_title("mean per run", color=INK2)
    text.axis("off")
    title = "Seat swap: seat 4's final PnL, adaptive minus fixed-spread maker"
    if marks:
        title = f"{'; '.join(marks)}\n{title}"
        fig.text(
            0.45,
            0.5,
            marks[0],
            ha="center",
            va="center",
            rotation=20,
            fontsize=34,
            color=INK,
            alpha=0.08,
        )
    _save(
        fig,
        args.out,
        title,
        "Point: mean over seeds of the difference, paired by seed; bar: its 98.75% percentile "
        "bootstrap interval. PnL is marked at the fundamental value.\n"
        f"n = {n} seeds ({low}–{high}) per arm.{seat_swap_note(rows)}",
    )


def plot_spread_n(args: argparse.Namespace) -> None:
    report = _json(args.report)
    points = spread_n_points(report)
    first, last = report["seeds"]
    fig = _figure(8.0, 5.0)
    ax = fig.subplots()
    for x, p in enumerate(points):
        ax.errorbar(
            x,
            p.estimate,
            yerr=[[p.estimate - p.low], [p.high - p.estimate]],
            fmt="o",
            color=POPULATION_COLOUR[f"N{p.dealers}"],
            ms=8,
            elinewidth=2,
            capsize=6,
        )
        ax.annotate(
            f"{p.estimate:.2f}\n[{p.low:.2f}, {p.high:.2f}]",
            (x, p.estimate),
            xytext=(12, 0),
            textcoords="offset points",
            va="center",
        )
    ax.set_xticks(
        range(len(points)),
        [f"{p.dealers} dealer{'s' if p.dealers > 1 else ''} (N{p.dealers})" for p in points],
    )
    ax.set_xlim(-0.4, len(points) - 0.4)
    ax.margins(y=0.15)
    ax.grid(axis="x", visible=False)
    ax.set_ylabel("dealers' mean quoted spread (ticks)")
    counts = ", ".join(str(n) for n in sorted({p.n for p in points}))
    _save(
        fig,
        args.out,
        "Dealers' mean quoted spread by number of dealers",
        "Ask minus bid over two-sided dealer-steps, per seed; point: mean over seeds; bar: 95% "
        f"percentile bootstrap interval.\nn = {counts} seeds ({first}–{last}) per population. "
        "The y axis does not start at zero.",
    )


# --------------------------------------------------------------------------------------
# Command line
# --------------------------------------------------------------------------------------


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="charts", description=__doc__.split("\n")[0])
    sub = parser.add_subparsers(dest="chart", required=True)

    def chart(name: str, plot, help_: str) -> argparse.ArgumentParser:
        p = sub.add_parser(name, help=help_)
        p.set_defaults(plot=plot)
        p.add_argument("--out", type=Path, required=True, help="the PNG to write")
        return p

    for name, plot, help_ in (
        ("equity", plot_equity, "PnL by step, one panel per account"),
        ("inventory", plot_inventory, "the learning dealers' inventory by step"),
    ):
        chart(name, plot, help_).add_argument(
            "--dir", type=Path, required=True, help="an evaluate directory, eval_<population>"
        )
    chart("spread-time", plot_spread_time, "market spread by step").add_argument(
        "--root", type=Path, required=True, help="holds eval_FF, eval_N1, eval_N2 and eval_N4"
    )
    hist = chart("pnl-hist", plot_pnl_hist, "final PnL of one account in two batches")
    hist.add_argument("--a", type=Path, required=True, help="a batch directory with summary.csv")
    hist.add_argument("--b", type=Path, required=True, help="the other one")
    hist.add_argument("--agent", type=int, default=5, help="account (default 5, seat 4)")
    chart("regret", plot_regret, "external regret by episode").add_argument(
        "--root", type=Path, required=True, help="holds <population>/episodes.jsonl"
    )
    swap = chart("seat-swap", plot_seat_swap, "adaptive minus fixed, by cell")
    swap.add_argument("--report", type=Path, required=True, help="phase6_headline's report.json")
    swap.add_argument("--fabricated", action="store_true", help="mark the figure as fabricated")
    chart("spread-n", plot_spread_n, "dealers' spread by number of dealers").add_argument(
        "--report", type=Path, required=True, help="phase4c_eval's attempt report.json"
    )
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    matplotlib.use("Agg")
    try:
        with matplotlib.rc_context(STYLE):
            args.plot(args)
    except (OSError, ValueError, KeyError) as exc:  # InputError is a ValueError
        print(f"error: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
