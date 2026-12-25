"""ADR-012 Decision 2 step 7: the fixed-spread baseline against the learned field.

One seat of the frozen N = 4 population (seat 4, ``--swap 4:<w>``, Decision 4) is a fixed-spread
maker of every half-spread ``w`` of the grid; the other three dealers keep their drawn strategies.
The baseline is the width with the largest mean E over seeds, ties to the smaller, E and its
per-seed value being ``phase4a_tune``'s (seat 4's ``edge_fund``). A winner at the edge of the grid
is accepted; 48 and 64 are described as close to not quoting. The light regime is
``configs/phase6/selective_N4.json`` on seeds 2,900-3,099, the heavy one
``configs/phase4c/N4.json`` on 3,100-3,299.

No number of the three frozen dealers is computed or printed: of them only the integrity
counters are checked, their accounts enter ACCT's sums, and their drawn strategies must be the
same at every width (the pairing).

Two subcommands: ``run`` (one evaluate run per width into ``out/w_<w>/``; 1,600-1,699 with
``--plumbing``) and ``analyze``.
"""

from __future__ import annotations

import argparse
import copy
import json
import sys
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np

from equilibrium_analysis import phase4a_configs as pc
from equilibrium_analysis import phase4a_metrics as pm
from equilibrium_analysis import phase4a_tune as pt
from equilibrium_analysis import phase4b_measure as meas
from equilibrium_analysis import phase4c_load as c4c
from equilibrium_analysis import phase6_light as pl
from equilibrium_analysis import seeds as seedrange
from equilibrium_analysis.phase2_sanity import InputError

# Regime -> (the frozen N = 4 population, its seed block).
REGIMES: dict[str, tuple[Path, tuple[int, int]]] = {
    "light": (pl.population_paths("N4")[pl.RECHECK], (2_900, 3_099)),
    "heavy": (pl.population_paths("N4")[pl.REFERENCE], (3_100, 3_299)),
}
WIDTHS = pt.GRID24
FOCAL_SEAT = 4  # account 5, phase4a_tune's first maker
EDGE_WIDTHS = (WIDTHS[0], WIDTHS[-1])
NOT_QUOTING_WIDTHS = (48, 64)


@dataclass(frozen=True)
class Settings:
    """The real values by default; overriding is for unit tests only."""

    seeds: tuple[int, ...] | None = None  # in place of the regime's block
    n_resamples: int = pm.BOOTSTRAP_RESAMPLES


REAL = Settings()


def cell_name(width: int) -> str:
    return f"w_{width}"


def check_seeds(
    seeds: Sequence[int], regime: str, *, plumbing: bool, settings: Settings = REAL
) -> None:
    """Exactly the regime's block; with ``plumbing``, two or more of 1,600-1,699."""
    got = sorted(seeds)
    if plumbing:
        seedrange.check_range(got, [pt.FIELD7_PLUMBING_SEEDS])
        if len(got) < 2:
            raise seedrange.SeedRangeError("a plumbing run needs at least 2 seeds")
        return
    low, high = REGIMES[regime][1]
    want = sorted(settings.seeds) if settings.seeds is not None else list(range(low, high + 1))
    if got != want:
        raise seedrange.SeedRangeError(
            f"the {regime} regime uses seeds {want[0]}-{want[-1]} ({len(want)} seeds) only; "
            f"other seeds need --plumbing"
        )


# --------------------------------------------------------------------------------------
# run
# --------------------------------------------------------------------------------------


def run_widths(
    runner: str | Path,
    regime: str,
    out: str | Path,
    seeds: tuple[int, int],
    *,
    mixes: str | Path,
    config_hash: str,
    learn_hash: str,
    plumbing: bool = False,
    threads: int = 1,
    settings: Settings = REAL,
    launcher: meas.Launcher = meas.default_launcher,
) -> Path:
    """One evaluate run per width, in turn, into ``out/w_<w>/``; the first failure stops."""
    lo, hi = seeds
    check_seeds(range(lo, hi + 1), regime, plumbing=plumbing, settings=settings)
    runner, out, mixes = (Path(p).resolve() for p in (runner, out, mixes))
    if not runner.is_file():
        raise InputError(f"no runner at {runner}")
    if not mixes.is_file():
        raise InputError(f"no mixes file at {mixes}")
    if out.exists():
        raise InputError(f"output directory {out} already exists")
    if threads < 1:
        raise InputError("--threads must be >= 1")
    commit = pl._runner_commit(str(runner), launcher)

    config = REGIMES[regime][0]
    out.mkdir(parents=True)
    record = {
        "runner": str(runner),
        "git_commit": commit,
        "regime": regime,
        "seeds": [lo, hi],
        "plumbing": plumbing,
        "config": str(config),
        "mixes": str(mixes),
        "config_hash": config_hash,
        "learn_hash": learn_hash,
    }
    (out / "run.json").write_text(json.dumps(record, indent=2) + "\n", encoding="utf-8")
    for width in WIDTHS:
        code, _, stderr = launcher(
            [
                str(runner),
                "--config",
                str(config),
                "--mode",
                "evaluate",
                "--mixes",
                str(mixes),
                "--swap",
                f"{FOCAL_SEAT}:{width}",
                "--seeds",
                f"{lo}..{hi}",
                "--log",
                "summary",
                "--threads",
                str(threads),
                "--expect-config-hash",
                config_hash,
                "--expect-learn-hash",
                learn_hash,
                "--out",
                str(out / cell_name(width)),
                *(["--plumbing"] if plumbing else []),
            ]  # fmt: skip
        )
        if code != 0:
            raise InputError(f"runner failed; width {width}: exit {code}: {stderr.strip()[:300]}")
    return out


# --------------------------------------------------------------------------------------
# analyze
# --------------------------------------------------------------------------------------


def _meta(directory: Path) -> dict[str, Any]:
    path = directory / "run_meta.json"
    return c4c._object(c4c._read(path), path)


def _block(root: Path, regime: str, plumbing: bool, settings: Settings) -> list[int]:
    """The seeds every width must have: the regime's block, or, with ``plumbing``, those of the
    first width's run."""
    if plumbing:
        seeds = _meta(root / cell_name(WIDTHS[0]))["seeds"]
        block = list(range(seeds["first"], seeds["last"] + 1))
        check_seeds(block, regime, plumbing=True)
        return block
    if settings.seeds is not None:
        return sorted(settings.seeds)
    low, high = REGIMES[regime][1]
    return list(range(low, high + 1))


def swapped(base: pc.Config, width: int) -> tuple[pc.Config, dict[str, Any]]:
    """(``base`` with seat 4 a fixed-spread maker of ``width``, the ``swap`` object that run's
    run_meta.json must carry)."""
    maker = {
        "type": pc.MAKER_TYPE,
        "half_spread_ticks": width,
        "quote_qty": base["seats"][FOCAL_SEAT]["quote_qty"],
    }
    want = copy.deepcopy(base)
    want["seats"][FOCAL_SEAT] = maker
    swap = {"seat": FOCAL_SEAT, "half_spread_ticks": width, "quote_qty": maker["quote_qty"]}
    return want, swap


def _load_width(
    directory: Path,
    width: int,
    regime: str,
    base: pc.Config,
    block: list[int],
    plumbing: bool,
) -> tuple[np.ndarray, dict[str, Any], set[str], dict[int, list[Any]]]:
    """(E per seed, root run_meta, every commit, per seed the other dealers' seats) of one
    width, refused unless every run is the regime's population with this swap and clean."""
    dealers = [i for i, s in enumerate(base["seats"]) if s["type"] == c4c.DEALER_TYPE]
    others = [i for i in dealers if i != FOCAL_SEAT]
    want, swap = swapped(base, width)
    root = pl.evaluate_meta(directory, plumbing=plumbing, seeds=(block[0], block[-1]), swap=swap)
    c4c._expect(root, "learning_seats", dealers, directory)

    use = "field7_plumbing" if plumbing else "field7"
    cell = pt.load_cell(directory, use=use, regime=regime)
    if cell.seeds.tolist() != block:
        raise InputError(
            f"{directory}: seeds must be exactly {block[0]}-{block[-1]} ({len(block)} seeds)"
        )
    if cell.problems:  # the text after the colon may hold a dealer's money: only where
        where = [p.split(":")[0] for p in cell.problems[:5]]
        raise InputError(f"{directory}: {len(cell.problems)} MK4/ACCT problem(s), first {where}")

    commits = {root["git_commit"]}
    drawn: dict[int, list[Any]] = {}
    for seed in block:
        where = directory / f"seed_{seed}"
        meta = _meta(where)
        commits.add(str(meta.get("git_commit") or ""))
        if not pl.matches_frozen(meta["config"], want):
            raise InputError(f"{where}: the config is not the {regime} population's with the swap")
        entries = meta.get("dealers")
        if not isinstance(entries, list) or [d["agent_id"] for d in entries] != [
            i + 1 for i in others
        ]:
            raise InputError(f"{where}: the dealers entries are not the other learning seats")
        for d in entries:
            for key in ("floor_violations", "builder_violations"):
                if d[key] != 0:
                    raise InputError(f"{where}: {key} is not 0")
            if d["estimators_consistent"] is not True:
                raise InputError(f"{where}: estimators_consistent is not true")
        drawn[seed] = [meta["config"]["seats"][i] for i in others]
    return cell.edge, root, commits, drawn


def analyze(
    run_dir: str | Path, regime: str, *, plumbing: bool = False, settings: Settings = REAL
) -> dict[str, Any]:
    directory = Path(run_dir).resolve()
    if not directory.is_dir():
        raise InputError(f"{directory} is not a directory")
    found = sorted(p.name for p in directory.iterdir() if p.is_dir())
    names = [cell_name(w) for w in WIDTHS]
    if found != sorted(names):
        raise InputError(
            f"{directory}: needs exactly one directory per width; missing "
            f"{sorted(set(names) - set(found))}, extra {sorted(set(found) - set(names))}"
        )
    base = pc.load_base(REGIMES[regime][0])
    try:
        block = _block(directory, regime, plumbing, settings)
        edge: dict[int, np.ndarray] = {}
        roots: dict[int, dict[str, Any]] = {}
        commits: set[str] = set()
        drawn: dict[int, list[Any]] = {}
        for width in WIDTHS:
            edge[width], roots[width], more, seats = _load_width(
                directory / cell_name(width), width, regime, base, block, plumbing
            )
            commits |= more
            if not drawn:
                drawn = seats
            unpaired = [s for s in block if seats[s] != drawn[s]]
            if unpaired:
                raise InputError(
                    f"width {width}: the other dealers' strategies are not paired with width "
                    f"{WIDTHS[0]} on seed(s) {unpaired[:5]}"
                )
    except (KeyError, TypeError) as exc:
        raise InputError(f"{directory}: a run_meta.json lacks or mistypes {exc}") from None
    hashes = {}
    for key in ("config_hash", "learn_hash", "input_hash"):
        values = sorted({root[key] for root in roots.values()})
        if len(values) != 1:
            raise InputError(f"the widths have different {key} values {values}")
        hashes[key] = values[0]
    commit = c4c.check_one_commit(commits)

    mean = {w: float(np.mean(e)) for w, e in edge.items()}
    best = max(WIDTHS, key=mean.__getitem__)  # the first of equals: the smaller width
    runner_up = max((w for w in WIDTHS if w != best), key=mean.__getitem__)
    return {
        "regime": regime,
        "plumbing": plumbing,
        "seeds": [block[0], block[-1], len(block)],
        "git_commit": commit,
        "config_hash": hashes["config_hash"],
        "learn_hash": hashes["learn_hash"],
        "mixes_hash": hashes["input_hash"],
        "baseline": best,
        "edge_winner": best in EDGE_WIDTHS,
        "close_to_not_quoting": best in NOT_QUOTING_WIDTHS,
        "runner_up": runner_up,
        "baseline_minus_runner_up": pt._interval(
            pm.mean_diff_ci(
                edge[best],
                edge[runner_up],
                level=pm.BOOTSTRAP_LEVEL,
                n_resamples=settings.n_resamples,
            )
        ),
        "edge": {
            w: pt._interval(pm.mean_ci(edge[w], n_resamples=settings.n_resamples)) for w in WIDTHS
        },
    }


def report_markdown(report: dict[str, Any]) -> str:
    low, high, n = report["seeds"]
    diff = report["baseline_minus_runner_up"]
    lines = [
        f"# ADR-012 step 7: fixed-spread baseline against the learned field "
        f"({report['regime']} regime, n = {n} seeds)",
        "",
    ]
    if report["plumbing"]:
        lines += ["**PLUMBING RUN: not a result.**", ""]
    lines += [f"**baseline = {report['baseline']}**", ""]
    if report["edge_winner"]:
        lines += ["The winner is at the edge of the grid; it is accepted.", ""]
    if report["close_to_not_quoting"]:
        lines += ["The baseline is close to not quoting.", ""]
    lines += [
        f"baseline minus runner-up ({report['runner_up']}), paired by seed: "
        f"{diff['estimate']:.6g}, 95% CI [{diff['low']:.6g}, {diff['high']:.6g}]",
        "",
        *pt.width_table(report["edge"]),
        "",
        f"- seeds: {low}..{high} ({n})",
        *(f"- {k}: {report[k]}" for k in ("git_commit", "config_hash", "learn_hash", "mixes_hash")),
    ]
    return "\n".join(lines) + "\n"


# --------------------------------------------------------------------------------------
# Command line (nothing runs on import)
# --------------------------------------------------------------------------------------


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="phase6_baseline", description=__doc__.split("\n")[0])
    sub = parser.add_subparsers(dest="command", required=True)
    run = sub.add_parser("run", help="one evaluate run per width")
    run.add_argument("--runner", required=True)
    run.add_argument("--out", required=True, help="a new directory")
    run.add_argument("--mixes", required=True, help="the learned N = 4 mixes (final.json)")
    run.add_argument("--expect-config-hash", required=True)
    run.add_argument("--expect-learn-hash", required=True)
    run.add_argument("--seeds", help="a..b (default: the regime's; required with --plumbing)")
    run.add_argument("--threads", type=int, default=6)
    analysis = sub.add_parser("analyze", help="apply the baseline rule to a run directory")
    analysis.add_argument("--dir", required=True)
    analysis.add_argument("--out", help="path prefix; writes .md and .json")
    for command in (run, analysis):
        command.add_argument("--regime", required=True, choices=list(REGIMES))
        command.add_argument("--plumbing", action="store_true", help="seeds 1600-1699 only")
    return parser


def main(
    argv: Sequence[str] | None = None,
    *,
    settings: Settings = REAL,
    launcher: meas.Launcher = meas.default_launcher,
) -> int:
    """Exit 0: done; 2: a refused input or seed set, or a failed runner."""
    args = _parser().parse_args(argv)
    try:
        if args.command == "run":
            if args.seeds is None and args.plumbing:
                raise InputError("--plumbing needs --seeds")
            block = REGIMES[args.regime][1]
            run_widths(
                args.runner,
                args.regime,
                args.out,
                block if args.seeds is None else pt._seed_pair(args.seeds),
                mixes=args.mixes,
                config_hash=args.expect_config_hash,
                learn_hash=args.expect_learn_hash,
                plumbing=args.plumbing,
                threads=args.threads,
                settings=settings,
                launcher=launcher,
            )
            return 0
        report = analyze(args.dir, args.regime, plumbing=args.plumbing, settings=settings)
    except (InputError, ValueError, pt.RefusedError) as exc:  # SeedRangeError is a ValueError
        print(f"error: {exc}", file=sys.stderr)
        return 2
    text = report_markdown(report)
    sys.stdout.write(text)
    if args.out:
        Path(args.out + ".md").write_text(text, encoding="utf-8", newline="\n")
        Path(args.out + ".json").write_text(pt.report_json(report), encoding="utf-8", newline="\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
