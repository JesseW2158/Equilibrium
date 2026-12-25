"""Phase 6 sensitivity grid, volatility by entry threshold: ``.10x/sanity/phase-6-grid-plan.md``,
with ADR-012 Decision 3. Descriptive and out of regime: no gate, no test seed.

12 cells (volatility multiplier x informed entry threshold), two arms each: seat 4 is the frequent
market's dealer as its most-played strategy, or the fixed-spread maker at 14. The other three
makers are fixed at 16. Arms are plain batches with ``--log full``.

Three subcommands: ``configs`` (write ``configs/phase6/grid/``), ``run`` (seeds 3,900-4,099, or
1,900-1,949 with ``--plumbing``) and ``analyze``. ``run`` reduces each arm to its per-seed
statistics (``reduced/<arm>.json``) and then deletes that arm's per-step files; ``analyze`` reads
the reductions only. Exit codes: 0 read; 1 an integrity failure (only the failing items are
reported); 2 refused; 4 a defect in this analysis.

The definitions are ``phase6_light``'s (integrity, informed shares, the reduction), Phase 3's
(ANCHOR, ST3, CAPSHARE) and ``phase4a_metrics``' bootstrap.
"""

from __future__ import annotations

import argparse
import json
import math
import sys
from collections.abc import Mapping, Sequence
from concurrent.futures import FIRST_COMPLETED, ProcessPoolExecutor, ThreadPoolExecutor, wait
from dataclasses import asdict
from pathlib import Path
from typing import Any

import numpy as np

from equilibrium_analysis import phase2_long_horizon as lh
from equilibrium_analysis import phase2_sanity as ps
from equilibrium_analysis import phase3_sanity as p3
from equilibrium_analysis import phase4a_configs as pc
from equilibrium_analysis import phase4a_metrics as pm
from equilibrium_analysis import phase4a_roles as pr
from equilibrium_analysis import phase4a_sanity as sn
from equilibrium_analysis import phase4a_tune as pt
from equilibrium_analysis import phase4b_measure as meas
from equilibrium_analysis import phase4c_load as c4c
from equilibrium_analysis import phase6_baseline as pb
from equilibrium_analysis import phase6_light as pl
from equilibrium_analysis.phase2_sanity import InputError

GRID_DIR = pl.LIGHT_DIR / "grid"
FF_CONFIG = pl.population_paths("FF")[pl.REFERENCE]
FF_HASH = "7ca7438b112d60dd"  # that file's config_hash, at 10,000 steps
MULTIPLIERS = (0.5, 1.0, 2.0)  # on sigma_quiet and sigma_stressed
ENTRIES = (3, 6, 9, 12)  # entry_threshold_ticks of the three informed seats
MAKERS = ("adaptive", "fixed")  # seat 4
FIXED_WIDTH = 14
FOCAL_AGENT = pb.FOCAL_SEAT + 1
GRID_SEEDS = (3_900, 4_099)
DIVERGED_GAP_TICKS = 1_000.0  # the core's kMaxReferenceGapTicks
RAW_FILES = ("market.csv", "agents.csv", "trades.csv", "parents.csv")
RUNNER_DONE = (0, 3)  # 3: a seed halted; every file is written and MK4 fails on it
# The fields of phase3_sanity.Summary that the checks read
SUMMARY_KEYS = (
    "cons_bad",
    "mk4_problems",
    "cap_problems",
    "infpx_problems",
    "par_problems",
    "err_ref",
    "err_a",
    "err_b",
    "both_share",
)


def cell_name(multiplier: float, entry: int) -> str:
    return f"m{multiplier:g}_e{entry}"


def arm_name(maker: str, cell: str) -> str:
    return f"{maker}_{cell}"


CELLS = {cell_name(m, e): (m, e) for m in MULTIPLIERS for e in ENTRIES}
REFERENCE_CELL = cell_name(1.0, 3)  # the market both sides were fitted in
ARMS = tuple(arm_name(maker, cell) for maker in MAKERS for cell in CELLS)


class Settings(pl.Settings):
    """``phase6_light``'s settings with the grid's seed block."""

    @property
    def block(self) -> tuple[int, int]:
        return GRID_SEEDS


REAL = Settings()


# --------------------------------------------------------------------------------------
# Configs and seeds
# --------------------------------------------------------------------------------------


def grid_configs() -> dict[str, pc.Config]:
    out = {}
    for maker in MAKERS:
        for cell, (multiplier, entry) in CELLS.items():
            cfg = pc.load_base(FF_CONFIG)
            for key in ("sigma_quiet", "sigma_stressed"):
                cfg["market"][key] *= multiplier
            for seat in cfg["seats"]:
                if seat["type"] == p3.INFORMED_TYPE:
                    seat["entry_threshold_ticks"] = float(entry)
            if maker == "fixed":
                cfg = pb.swapped(cfg, FIXED_WIDTH)[0]
            out[arm_name(maker, cell)] = cfg
    return out


def write_grid_configs(out_dir: str | Path) -> list[Path]:
    return [
        pc.write_config(cfg, Path(out_dir) / f"{arm}.json") for arm, cfg in grid_configs().items()
    ]


def check_seeds(seeds: Sequence[int], *, plumbing: bool, settings: Settings = REAL) -> None:
    """Exactly 3,900-4,099; with ``plumbing``, two or more of 1,900-1,949."""
    pl.check_seeds(seeds, plumbing=plumbing, settings=settings, name="the grid")


# --------------------------------------------------------------------------------------
# run: one arm's batch, reduced
# --------------------------------------------------------------------------------------


def _seed_extra(data: ps.SeedData, settings: Settings) -> dict[str, Any]:
    """What ``phase6_light``'s reduction does not hold: the spread and divergence (the core's
    rule, ADR-011 s3, from the files)."""
    window = slice(settings.window_full[0] - 1, settings.window_full[1])
    market = data.market
    both = ps._both_sides(data)[window]
    spread = (market["best_ask"] - market["best_bid"])[window]
    gap = float(np.max(np.abs(market["reference_price"] - market["fundamental"])))
    seats = data.meta["config"]["seats"]
    dealers = [i + 1 for i, s in enumerate(seats) if s["type"] == c4c.DEALER_TYPE]
    entries = data.meta.get("dealers", [])
    if [d["agent_id"] for d in entries] != dealers:
        raise InputError(f"seed {data.seed}: run_meta.json lacks the dealers entries")
    builder = sum(d["builder_violations"] for d in entries)
    consistent = all(d["estimators_consistent"] is True for d in entries)
    return {
        "spread": float(np.mean(spread[both])) if both.any() else math.nan,
        "gap": gap,
        "builder_violations": builder,
        "estimators_consistent": consistent,
        "diverged": builder != 0 or not consistent or not gap <= DIVERGED_GAP_TICKS,
    }


def reduce_arm(
    directory: Path, arm: str, want: pc.Config, block: Sequence[int], settings: Settings
) -> dict[str, Any]:
    """One arm's run directory as the JSON document ``analyze`` reads."""
    scan = lh._scan(directory)
    problems = pl.arm_problems(arm, scan, block, want, settings)
    if problems:
        raise InputError("; ".join(problems))
    meta = scan[0][2]
    if arm == arm_name("adaptive", REFERENCE_CELL) and settings.steps == pl.STEPS:
        if meta["config_hash"] != FF_HASH:
            raise InputError(f"{arm}: config_hash {meta['config_hash']} is not {FF_HASH}")
    extra: dict[int, dict[str, Any]] = {}

    def each(data: ps.SeedData) -> None:
        extra[data.seed] = _seed_extra(data, settings)

    reduced = pl._reduce(scan, settings, each=each)
    complete = [s for s in reduced.seeds if s not in reduced.incomplete]
    shares = dict(zip(complete, reduced.shares, strict=True))
    money = sn.read_summary(directory)
    seeds = {}
    for summary in reduced.summaries:
        seed = summary.seed
        focal = [r for r in money.get(seed, []) if r["agent"] == FOCAL_AGENT]
        if len(focal) != 1:
            raise InputError(f"{arm}: summary.csv has no row for seed {seed} of seat 4")
        seeds[str(seed)] = {
            **{key: getattr(summary, key) for key in SUMMARY_KEYS},
            "informed": {a: asdict(x) for a, x in summary.informed.items()},
            "shares": shares.get(seed),
            **extra[seed],
            "E": focal[0]["edge_fund"],
            "pnl_fund": focal[0]["final_pnl_fund"],
            "mean_sq_inventory": focal[0]["mean_sq_inventory"],
        }
    return {
        "arm": arm,
        "config": pt._strip_run(meta["config"]),
        "seats": meta["seats"],
        "config_hash": meta["config_hash"],
        "git_commit": meta["git_commit"],
        "steps": settings.steps,
        "seeds": seeds,
    }


def _summaries(doc: Mapping[str, Any]) -> list[p3.Summary]:
    meta = {"seats": doc["seats"], "config": doc["config"]}
    return [
        p3.Summary(
            seed=int(seed),
            meta=meta,
            informed={int(a): p3.InformedStats(**x) for a, x in r["informed"].items()},
            **{key: r[key] for key in SUMMARY_KEYS},
        )
        for seed, r in doc["seeds"].items()
    ]


def integrity_failures(doc: Mapping[str, Any]) -> list[str]:
    return [
        f"{doc['arm']}: {r.id} ({r.estimate:g} violations) {r.note}"
        for r in pr.integrity_checks(_summaries(doc), doc["arm"])
        if r.passed is not True
    ]


def _run_arm(
    arm: str,
    runner: str,
    out: Path,
    seeds: tuple[int, int],
    settings: Settings,
    launcher: meas.Launcher,
) -> list[str]:
    """Run, reduce and, unless an integrity item fails, delete the per-step files the runner
    just wrote. Returns the failing items."""
    lo, hi = seeds
    directory = out / arm
    code, _, stderr = launcher(
        [
            runner,
            "--config",
            str(GRID_DIR / f"{arm}.json"),
            "--out",
            str(directory),
            "--seeds",
            f"{lo}..{hi}",
            "--steps",
            str(settings.steps),
            "--log",
            "full",
        ]  # fmt: skip
    )
    if code not in RUNNER_DONE:
        raise InputError(f"runner failed; {arm}: exit {code}: {stderr.strip()[:300]}")
    block = range(lo, hi + 1)
    try:
        doc = reduce_arm(directory, arm, grid_configs()[arm], block, settings)
    except (KeyError, TypeError) as exc:
        raise InputError(f"{arm}: a run_meta.json lacks or mistypes {exc}") from None
    path = out / "reduced" / f"{arm}.json"
    partial = path.with_suffix(".tmp")
    partial.write_text(json.dumps(doc) + "\n", encoding="utf-8")
    partial.replace(path)
    failing = integrity_failures(doc)
    if not failing:
        for seed in block:
            for name in RAW_FILES:
                (directory / f"seed_{seed}" / name).unlink()
    return failing


def run_grid(
    runner: str | Path,
    out: str | Path,
    seeds: tuple[int, int],
    *,
    plumbing: bool = False,
    settings: Settings = REAL,
    processes: int = 4,
    launcher: meas.Launcher = meas.default_launcher,
) -> list[str]:
    """All 24 arms, ``processes`` at a time. The first integrity failure starts no further arm;
    the failing items are returned and that arm's files are kept."""
    lo, hi = seeds
    check_seeds(range(lo, hi + 1), plumbing=plumbing, settings=settings)
    runner, out = Path(runner).resolve(), Path(out).resolve()
    if not runner.is_file():
        raise InputError(f"no runner at {runner}")
    if out.exists():
        raise InputError(f"output directory {out} already exists")
    if processes < 1:
        raise InputError("--processes must be >= 1")
    for arm, cfg in grid_configs().items():
        path = GRID_DIR / f"{arm}.json"
        if not path.is_file() or path.read_text(encoding="utf-8") != pc.canonical_text(cfg):
            raise InputError(f"{path} is missing or differs from the generated config")
    commit = pl._runner_commit(str(runner), launcher)

    (out / "reduced").mkdir(parents=True)
    record = {
        "runner": str(runner),
        "git_commit": commit,
        "seeds": [lo, hi],
        "steps": settings.steps,
        "plumbing": plumbing,
    }
    (out / "run.json").write_text(json.dumps(record, indent=2) + "\n", encoding="utf-8")
    pending = list(ARMS)
    running: set = set()
    failing: list[str] = []
    pool_type = ProcessPoolExecutor if processes > 1 else ThreadPoolExecutor
    with pool_type(max_workers=processes) as pool:
        while running or (pending and not failing):
            while pending and not failing and len(running) < processes:
                arm = pending.pop(0)
                running.add(pool.submit(_run_arm, arm, str(runner), out, seeds, settings, launcher))
            done, running = wait(running, return_when=FIRST_COMPLETED)
            for future in done:
                failing += future.result()
    return failing


# --------------------------------------------------------------------------------------
# analyze
# --------------------------------------------------------------------------------------


def _load(
    run_dir: Path, plumbing: bool, settings: Settings
) -> tuple[dict[str, dict[str, Any]], list[int], str]:
    """(the reductions present, the seed block, the build), refused unless each reduction is of
    this run: its seeds, its arm's config, one commit."""
    path = run_dir / "run.json"
    record = c4c._object(c4c._read(path), path)
    c4c._expect(record, "plumbing", plumbing, path)
    c4c._expect(record, "steps", settings.steps, path)
    lo, hi = record["seeds"]
    block = list(range(lo, hi + 1))
    check_seeds(block, plumbing=plumbing, settings=settings)
    configs = grid_configs()
    docs = {}
    for arm in ARMS:
        path = run_dir / "reduced" / f"{arm}.json"
        if not path.is_file():
            continue
        doc = c4c._object(c4c._read(path), path)
        c4c._expect(doc, "arm", arm, path)
        c4c._expect(doc, "steps", settings.steps, path)
        c4c._expect(doc, "git_commit", record["git_commit"], path)
        if sorted(doc["seeds"]) != sorted(map(str, block)):
            raise InputError(f"{path}: seeds are not exactly {lo}-{hi}")
        if doc["config"] != pt._strip_run(configs[arm]):
            raise InputError(f"{path}: the config is not the arm's")
        docs[arm] = doc
    return docs, block, record["git_commit"]


def _word(interval: pm.Boot) -> str:
    if interval.low > 0.0:
        return "more"
    return "less" if interval.high < 0.0 else "no difference shown"


def _view(
    docs: Mapping[str, Mapping[str, Any]], cell: str, seeds: Sequence[int], settings: Settings
) -> dict[str, Any]:
    """One cell over ``seeds`` (paired)."""
    kw = {"n_resamples": settings.n_resamples}
    arms: dict[str, Any] = {}
    values: dict[str, dict[str, np.ndarray]] = {}
    for maker in MAKERS:
        doc = docs[arm_name(maker, cell)]
        rows = [doc["seeds"][str(s)] for s in seeds]
        values[maker] = {k: np.array([r[k] for r in rows], dtype=float) for k in ("E", "pnl_fund")}
        shares = float(np.mean([r["shares"][0] for r in rows]))
        base = docs[arm_name(maker, REFERENCE_CELL)]["seeds"]
        base_shares = float(np.mean([base[str(s)]["shares"][0] for s in seeds]))
        spreads = [r["spread"] for r in rows if math.isfinite(r["spread"])]
        wanted = set(seeds)
        summaries = [s for s in _summaries(doc) if s.seed in wanted]
        checks = {
            "anchor": p3.check_anchor(summaries, cell, settings.p3(), gated=True),
            "capshare": pr.check_capshare_t(summaries, cell),
            "st3": ps.st3_from_shares(
                np.array([s.both_share for s in summaries]), [s.seed for s in summaries], cell
            ),
        }
        arms[maker] = {
            **{k: pt._interval(pm.mean_ci(v, **kw)) for k, v in values[maker].items()},
            "mean_sq_inventory": float(np.mean([r["mean_sq_inventory"] for r in rows])),
            "informed_shares_per_seed": shares,
            "informed_ratio_to_m1_e3": shares / base_shares if base_shares else math.nan,
            "spread": float(np.mean(spreads)) if spreads else math.nan,
            "mean_abs_ref_v": float(np.mean([r["err_ref"] for r in rows])),
            **{name: pl._check_dict(check) for name, check in checks.items()},
        }
    difference = {
        k: pm.mean_diff_ci(values["adaptive"][k], values["fixed"][k], **kw)
        for k in ("E", "pnl_fund")
    }
    failed = {
        name
        for arm in arms.values()
        for name in ("anchor", "capshare", "st3")
        if arm[name]["passed"] is not True
    }
    labels = ["not anchored"] if failed & {"anchor", "capshare"} else []
    labels += ["often one-sided"] if "st3" in failed else []
    return {
        "n": len(seeds),
        "word": _word(difference["E"]),
        "labels": labels,
        "difference": {k: pt._interval(v) for k, v in difference.items()},
        "arms": arms,
    }


def analyze(
    run_dir: str | Path, *, plumbing: bool = False, settings: Settings = REAL
) -> tuple[dict[str, Any] | None, list[str]]:
    """(the report, []) or (None, the failing integrity items)."""
    run_dir = Path(run_dir).resolve()
    try:
        docs, block, commit = _load(run_dir, plumbing, settings)
        failing = [item for doc in docs.values() for item in integrity_failures(doc)]
    except (KeyError, TypeError) as exc:
        raise InputError(f"{run_dir}: a file of the run lacks or mistypes {exc}") from None
    if failing:
        return None, failing
    missing = [arm for arm in ARMS if arm not in docs]
    if missing:
        raise InputError(f"{run_dir}: {len(missing)} arm(s) have no reduction, {missing[:3]}")
    cells = {}
    for cell, (multiplier, entry) in CELLS.items():
        out = {
            maker: [s for s in block if docs[arm_name(maker, cell)]["seeds"][str(s)]["diverged"]]
            for maker in MAKERS
        }
        diverged = sorted(set().union(*out.values()))
        kept = [s for s in block if s not in diverged]
        view = _view(docs, cell, block, settings)
        cells[cell] = {
            "multiplier": multiplier,
            "entry": entry,
            "labels": view["labels"],
            "diverged": {**{m: len(v) for m, v in out.items()}, "seeds": diverged},
            "all": view,
            # None: no run diverged, or fewer than 2 seeds are left
            "without_diverged": _view(docs, cell, kept, settings)
            if diverged and len(kept) >= 2
            else None,
        }
    report = {
        "plumbing": plumbing,
        "seeds": [block[0], block[-1], len(block)],
        "git_commit": commit,
        "config_hashes": {arm: docs[arm]["config_hash"] for arm in ARMS},
        "cells": cells,
    }
    return report, []


# --------------------------------------------------------------------------------------
# Rendering
# --------------------------------------------------------------------------------------

# The plan's wording
INTRO = (
    "Descriptive and out of regime: no gate, no test seed. Seat 4 is the frequent market's FF "
    "learner as its most-played strategy (join, s = 1, f = 1; 99.8% of its average mix), "
    "not the full mix, or the fixed-spread maker at 14, the frequent market's tuned width. "
    "Seats 5 to 7 are fixed-spread makers at 16. The grid says nothing about the learned field. "
    "Nothing is refitted."
)
CAVEATS = (
    "No claim about which maker is best in a cell. Neither side nor the field at 16 is tuned "
    "there, so a cell shows how a fitted pair carries over.",
    "Neither side is refitted, but the two are not equally rigid. The dealer's skew uses a "
    "volatility all but fixed at its prior, so off multiplier 1 it is wrong by design. Its "
    "profit floor does adapt during the run, because the adverse-selection estimate is updated "
    "from its own market's trades. The fixed maker's width never changes. A difference off "
    "multiplier 1 may therefore reflect that adaptation, and the grid does not separate the two.",
    "The two axes are not independent. The multiplier also changes informed activity, because "
    "thresholds, noise offsets and the institutional limit stay in ticks. A higher threshold "
    "means fewer trades. It is not less costly informed trading (ADR-012).",
    "A cell labelled 'not anchored' or 'often one-sided' is shown with its numbers, but is not "
    "used in any sentence about the grid as a whole.",
    "No multiplicity correction and no pass or fail. The cells share seeds, so their errors are "
    "correlated. With 12 uncorrected 95% intervals, about 0.6 would exclude 0 by chance if no "
    "cell had a difference.",
    "A trend across cells is described only as what the 12 intervals show. No test of a trend "
    "is planned.",
    "Cell (1, 3) repeats headline cell A on other seeds. It is the grid's reference point, not "
    "a second test of the headline. Cell (1, 12) is the selective market with the frequent "
    "market's makers. It is not headline cell B: there the field is at 20 and both sides are "
    "refitted.",
)


def _ci(i: Mapping[str, float]) -> str:
    return f"{pl._num(i['estimate'])} [{pl._num(i['low'])}, {pl._num(i['high'])}]"


def _check(c: Mapping[str, Any]) -> str:
    ci = "" if c["low"] is None else f" [{pl._num(c['low'])}, {pl._num(c['high'])}]"
    return f"{pl._num(c['estimate'])}{ci} {pl._word(c['passed'] is True)}"


def _label(cell: Mapping[str, Any]) -> str:
    return f"({cell['multiplier']:g}, {cell['entry']})"


def _tables(cells: Sequence[tuple[Mapping[str, Any], Mapping[str, Any]]]) -> list[str]:
    """The two tables for (cell, view) pairs."""
    payoffs, market = [], []
    for cell, view in cells:
        d, arms = view["difference"], view["arms"]
        payoffs.append(
            [
                _label(cell),
                str(view["n"]),
                view["word"],
                _ci(d["E"]),
                _ci(arms["adaptive"]["E"]),
                _ci(arms["fixed"]["E"]),
                _ci(d["pnl_fund"]),
                _ci(arms["adaptive"]["pnl_fund"]),
                _ci(arms["fixed"]["pnl_fund"]),
                ", ".join(view["labels"]) or "-",
                f"{cell['diverged']['adaptive']} / {cell['diverged']['fixed']}",
            ]
        )
        for maker in MAKERS:
            x = arms[maker]
            market.append(
                [
                    _label(cell),
                    maker,
                    pl._num(x["mean_sq_inventory"]),
                    pl._num(x["informed_shares_per_seed"]),
                    pl._num(x["informed_ratio_to_m1_e3"]),
                    pl._num(x["spread"]),
                    pl._num(x["mean_abs_ref_v"]),
                    _check(x["anchor"]),
                    _check(x["capshare"]),
                    _check(x["st3"]),
                ]
            )
    head = [
        "cell (vol, entry)", "seeds", "adaptive earns", "E, adaptive minus fixed",
        "E adaptive", "E fixed", "pnl_fund, adaptive minus fixed", "pnl_fund adaptive",
        "pnl_fund fixed", "label", "diverged (adaptive / fixed)",
    ]  # fmt: skip
    market_head = [
        "cell (vol, entry)", "arm", "mean sq inventory of seat 4", "informed shares per seed",
        "ratio to (1, 3)", "spread", "mean abs(ref - V)", "ANCHOR d", "CAPSHARE (worst seat)",
        "ST3 (pooled)",
    ]  # fmt: skip
    return [*pl._table(head, payoffs), "", *pl._table(market_head, market)]


def report_markdown(report: Mapping[str, Any]) -> str:
    low, high, n = report["seeds"]
    lines = ["# Phase 6: the sensitivity grid (volatility by entry threshold)", ""]
    if report["plumbing"]:
        lines += ["**PLUMBING RUN: not a result.**", ""]
    lines += [INTRO, "", *(f"- {c}" for c in CAVEATS), ""]
    cells = list(report["cells"].values())
    lines += [
        "95% percentile bootstrap intervals over seeds. E, pnl_fund and mean squared inventory "
        "cover the whole run; the other market statistics use steps 1,001-10,000.",
        "",
        *_tables([(c, c["all"]) for c in cells]),
    ]
    without = [(c, c["without_diverged"]) for c in cells if c["without_diverged"]]
    if without:
        lines += [
            "",
            "## The cells with diverged runs, without those seeds (in both arms)",
            "",
            *_tables(without),
        ]
    diverged = [f"{_label(c)}: {c['diverged']['seeds']}" for c in cells if c["diverged"]["seeds"]]
    lines += [
        "",
        f"- diverged seeds: {'; '.join(diverged) or 'none'}",
        f"- seeds: {low}..{high} ({n})",
        f"- git_commit: {report['git_commit']}",
        "- config_hash: " + ", ".join(f"{arm} {h}" for arm, h in report["config_hashes"].items()),
        "",
    ]
    return "\n".join(lines)


# --------------------------------------------------------------------------------------
# Command line (nothing runs on import)
# --------------------------------------------------------------------------------------


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="phase6_grid", description=__doc__.split("\n")[0])
    sub = parser.add_subparsers(dest="command", required=True)
    configs = sub.add_parser("configs", help="write the 24 configs")
    configs.add_argument("--out", default=str(GRID_DIR))
    run = sub.add_parser("run", help="run and reduce all 24 arms")
    run.add_argument("--runner", required=True)
    run.add_argument("--out", required=True, help="a new directory")
    run.add_argument("--seeds", help="a..b (default: 3900..4099; required with --plumbing)")
    run.add_argument("--processes", type=int, default=4, help="arms at a time")
    analysis = sub.add_parser("analyze", help="read a run directory's reductions")
    analysis.add_argument("--dir", required=True)
    analysis.add_argument("--out", help="path prefix; writes .md and .json")
    for command in (run, analysis):
        command.add_argument("--plumbing", action="store_true", help="seeds 1900-1949 only")
    return parser


def main(
    argv: Sequence[str] | None = None,
    *,
    settings: Settings = REAL,
    launcher: meas.Launcher = meas.default_launcher,
) -> int:
    """``settings`` and ``launcher`` are overridden only by the unit tests."""
    args = _parser().parse_args(argv)
    try:
        report = None
        if args.command == "configs":
            write_grid_configs(args.out)
            return 0
        if args.command == "run":
            if args.seeds is None and args.plumbing:
                raise InputError("--plumbing needs --seeds")
            failing = run_grid(
                args.runner,
                args.out,
                GRID_SEEDS if args.seeds is None else pt._seed_pair(args.seeds),
                plumbing=args.plumbing,
                settings=settings,
                processes=args.processes,
                launcher=launcher,
            )
        else:
            report, failing = analyze(args.dir, plumbing=args.plumbing, settings=settings)
        if failing:
            print("integrity failure: nothing is reported until it is explained")
            print("\n".join(failing))
            return 1
        if report is not None:
            text = report_markdown(report)
            sys.stdout.write(text)
            if args.out:
                Path(args.out + ".md").write_text(text, encoding="utf-8", newline="\n")
                Path(args.out + ".json").write_text(
                    pt.report_json(report), encoding="utf-8", newline="\n"
                )
    except (InputError, ValueError) as exc:  # SeedRangeError is a ValueError
        print(f"error: {exc}", file=sys.stderr)
        return 2
    except Exception as exc:  # no message: it could quote a payoff
        print(f"internal error: {type(exc).__name__}", file=sys.stderr)
        return 4
    return 0


if __name__ == "__main__":
    sys.exit(main())
