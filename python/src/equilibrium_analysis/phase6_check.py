"""ADR-012 Decision 2: 4c's equilibrium checks 3 (frozen) and 3b (joint) on the selective N = 4
learning run, on seeds 3,700-3,899. They are **reported, not gated**.

Loading, the integrity items, LOOK, the statistics, levels, delta and the concentrated-play rule
are 4c's (``phase4c_load``, ``phase4c_eval``, ``phase4c_checks``) with one population. 4c's
too-good triggers are not applied.

Two subcommands:

* ``run``: 4c's attempt for this population: evaluate (``--log full``), deviations frozen and
  deviations joint into ``out/evaluate``, ``out/frozen`` and ``out/joint``.
* ``analyze``: the integrity items and LOOK first (``integrity.json``); a flagged LOOK holds the
  run until ``--release`` and ``--held-run``; then the two readings (``report.json``,
  ``report.md``). Exit codes, none of which depends on a reading: 0 read, 1 void, 2 refused,
  3 held for the advisor, 4 a defect in this analysis.

With ``--plumbing`` (seeds 1,600-1,699, synthetic mixes and episodes) the output is marked as not
a result.
"""

from __future__ import annotations

import argparse
import json
import sys
from collections.abc import Sequence
from pathlib import Path

from equilibrium_analysis import phase4a_sanity as sn
from equilibrium_analysis import phase4a_tune as pt
from equilibrium_analysis import phase4b_measure as meas
from equilibrium_analysis import phase4c_eval as c4e
from equilibrium_analysis import phase4c_load as c4c
from equilibrium_analysis import phase6_headline as ph
from equilibrium_analysis import phase6_light as pl
from equilibrium_analysis import seeds as seedrange
from equilibrium_analysis.phase2_sanity import InputError

POPULATION = "n4"
CONFIG = pl.population_paths("N4")[pl.RECHECK]
ATTEMPT = "selective"
REAL = c4c.Settings(blocks={ATTEMPT: (3_700, 3_899)})
EPISODES = 40_000  # ADR-012 step 6
MIN_SEEDS = 11  # 4c's t quantile needs df >= 10
CHECKS = (("CHECK3", "frozen"), ("CHECK3B", "joint"))

STATUS = (
    "This check is reported, not gated: not in a gated family, and no exit code depends on a "
    "reading. It is conditional on one learning run. No claim of a Nash equilibrium is made."
)
PLUMBING_MARK = "PLUMBING RUN: not a result."
TITLE = "ADR-012: the selective N = 4 run's equilibrium checks"


def _delta_scope(settings: c4c.Settings) -> str:
    return (
        f"delta = {settings.delta:,.0f} is kept for comparability only (it was argued from the "
        "frequent market): read the measured bounds, each D and the ratio of each bound to that "
        "seat's mean payoff. The levels are 4c's per-item levels."
    )


# --------------------------------------------------------------------------------------
# run
# --------------------------------------------------------------------------------------


def run_check(
    runner: str | Path,
    learn_dir: str | Path,
    out: str | Path,
    *,
    config_hash: str,
    learn_hash: str,
    plumbing: bool = False,
    seeds: str | None = None,
    threads: int = 6,
    settings: c4c.Settings = REAL,
    launcher: meas.Launcher = meas.default_launcher,
) -> None:
    """The three runs in turn; the first failure stops."""
    if plumbing:
        if seeds is None:
            raise InputError("--plumbing needs --seeds a..b")
        try:
            first, last = pt._seed_pair(seeds)
        except ValueError:
            raise InputError(f"--seeds must be a..b, not {seeds!r}") from None
        seedrange.check_range(range(first, last + 1), [settings.rehearsal_block])
        if last - first + 1 < MIN_SEEDS:
            raise InputError(f"a plumbing run needs at least {MIN_SEEDS} seeds")
    else:
        if seeds is not None:
            raise InputError("the seeds are fixed; --seeds is for --plumbing")
        first, last = settings.blocks[ATTEMPT]
    runner, learn_dir, out = (Path(p).resolve() for p in (runner, learn_dir, out))
    mixes, episodes = learn_dir / "final.json", learn_dir / "episodes.jsonl"
    for path in (runner, mixes, episodes):
        if not path.is_file():
            raise InputError(f"no file at {path}")
    if out.exists():
        raise InputError(f"output directory {out} already exists")
    if threads < 1:
        raise InputError("--threads must be >= 1")
    commit = pl._runner_commit(str(runner), launcher)
    if not plumbing:  # 4c's one-build rule, checked before any seed is run
        learned = c4c._object(c4c._read(mixes), mixes).get("git_commit")
        if commit != learned:
            raise InputError(f"runner is {commit}, not the learning run's build {learned}")

    out.mkdir(parents=True)
    record = {
        "runner": str(runner),
        "git_commit": commit,
        "plumbing": plumbing,
        "seeds": [first, last],
        "config": str(CONFIG),
        "learn_dir": str(learn_dir),
        "config_hash": config_hash,
        "learn_hash": learn_hash,
    }
    (out / "run.json").write_text(json.dumps(record, indent=2) + "\n", encoding="utf-8")
    modes = {
        "evaluate": ["--mode", "evaluate", "--mixes", str(mixes), "--log", "full"],
        "frozen": ["--mode", "deviations", "--source", "frozen", "--mixes", str(mixes)],
        "joint": ["--mode", "deviations", "--source", "joint", "--episodes-file", str(episodes)],
    }
    for name, mode in modes.items():
        command = [
            str(runner),
            "--config", str(CONFIG),
            *mode,
            "--seeds", f"{first}..{last}",
            "--threads", str(threads),
            "--expect-config-hash", config_hash,
            "--expect-learn-hash", learn_hash,
            "--out", str(out / name),
            *(["--plumbing"] if plumbing else []),
        ]  # fmt: skip
        code, _, stderr = launcher(command)
        if code != 0:
            raise InputError(f"runner failed; {name}: exit {code}: {stderr.strip()[:300]}")


# --------------------------------------------------------------------------------------
# analyze
# --------------------------------------------------------------------------------------


def _reading_line(item: sn.Item, source: str) -> str:
    head = f"{item.id} ({source}):"
    detail = item.detail
    if "reading" not in detail:
        return f"{head} {item.status}: {item.note}"
    word = detail["reading"]
    if word == "supports" and not detail["discriminating"]:
        word = c4e.NOT_DISCRIMINATING
    seats = ", ".join(
        f"seat {x['seat']} (bound {sn._fmt(x['epsilon_upper'])}, D {sn._fmt(x['D'])}, "
        f"mean payoff {sn._fmt(x['mean_payoff'])}, bound/mean payoff {sn._fmt(x['ratio'])})"
        for x in detail["seats"]
    )
    return (
        f"{head} {word}; not in a gated family; largest bound {sn._fmt(item.estimate)}; "
        f"{'discriminating' if detail['discriminating'] else 'not discriminating'}; {seats}; "
        f"without the concentrated-play rule: {detail['reading_without_the_rule']}"
    )


def analyze(
    run_dir: str | Path,
    learn_dir: str | Path,
    out: str | Path,
    *,
    plumbing: bool = False,
    release: str | None = None,
    held_run: str | Path | None = None,
    settings: c4c.Settings = REAL,
    episodes: int = EPISODES,
) -> int:
    """4c's order: integrity and LOOK, the hold, then the readings. Outside plumbing the analysis
    code and the seed manifest must be as committed."""
    run_dir, learn_dir, out = Path(run_dir).resolve(), Path(learn_dir).resolve(), Path(out)
    if release is not None and not release.strip():
        raise InputError("--release needs the advisor's decision reference")
    if (release is None) != (held_run is None):
        raise InputError("--release and --held-run go together")
    if out.exists():
        raise InputError(f"output path {out} already exists")
    repo = Path(settings.repo)
    if not plumbing:
        for required in c4c.ANALYSIS_PATHS:
            problem = c4c.uncommitted(repo, required)
            if problem is not None:
                raise InputError(f"{required} {problem}")
    head_commit = c4c.git_head(repo, required=not plumbing)
    tree = c4c._git(repo, "rev-parse", "HEAD:python")

    path = run_dir / "run.json"
    record = c4c._object(c4c._read(path), path)
    c4c._expect(record, "plumbing", plumbing, path)
    hashes = {key: record.get(key) for key in ("config_hash", "learn_hash")}
    if not all(isinstance(x, str) and x for x in hashes.values()):
        raise InputError(f"{path}: no config_hash and learn_hash")
    given = c4c.PopulationInputs(
        run_dir / "evaluate", run_dir / "frozen", run_dir / "joint", **hashes
    )
    if plumbing:
        given.mixes, given.episodes = learn_dir / "final.json", learn_dir / "episodes.jsonl"
    else:
        given.learn = learn_dir
    inputs = {POPULATION: given}
    attempt = c4c.load_attempt(
        inputs,
        rehearsal=plumbing,
        attempt=ATTEMPT,
        settings=settings,
        episodes=None if plumbing else episodes,
    )

    rec = c4e.Recorder()
    first = c4c.integrity_items(attempt)
    first.append(
        rec.guard("LOOK", POPULATION, "LOOK", lambda: c4e.look_item(attempt, POPULATION, settings))
    )
    void = c4e.is_void(first)
    held = c4e.held_for_advisor(first)
    title = TITLE + (f" ({PLUMBING_MARK})" if plumbing else "")
    top = {
        "status": f"{PLUMBING_MARK} {STATUS}" if plumbing else STATUS,
        "plumbing": plumbing,
        **c4e._head(attempt, inputs, settings),
        "python_tree": tree.stdout.strip() if tree.returncode == 0 else "unknown",
        "head_commit": head_commit,
        "release": release,
        "void": void,
        "held_for_advisor": held,
    }
    c4e._write_section(out, "integrity", f"{title}: integrity and LOOK", top, first)
    print(top["status"])
    sys.stdout.write(c4e._text(first))
    if held_run is not None:
        c4e._check_held_run(Path(held_run), out)
    if held and not void and release is None:
        print(f"HELD for the advisor before any reading: {', '.join(held)}")
        print(
            "nothing else was computed or written; to continue, pass --release with the "
            "advisor's decision, --held-run with this output directory, and a new --out"
        )
        return ph.EXIT_HELD

    readings = [
        rec.guard(
            id_,
            POPULATION,
            c4e.STATISTIC_GAINS,
            lambda id_=id_, source=source: c4e.gains_item(
                attempt, id_, POPULATION, POPULATION, source, "primary", settings, gated=False
            ),
        )
        for id_, source in CHECKS
    ]
    c4e.label_readings(readings, void)
    lines = [
        _delta_scope(settings),
        *(_reading_line(i, source) for i, (_, source) in zip(readings, CHECKS, strict=True)),
    ]
    if void:
        lines.insert(0, c4e.CLAIM_VOID)
    elif held:
        lines.insert(0, f"{c4e.LOOK_RELEASED} (released: {release})")
    doc = {**top, "reading_notes": lines}
    c4e._write_section(out, "report", title, doc, [*first, *readings])
    print("\n".join(lines))
    if void:
        return ph.EXIT_VOID
    defect = any(x["state"].startswith("raised") for x in rec.completion)
    return ph.EXIT_DEFECT if defect else 0


# --------------------------------------------------------------------------------------
# Command line (nothing runs on import)
# --------------------------------------------------------------------------------------


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="phase6_check", description=__doc__.split("\n")[0])
    sub = parser.add_subparsers(dest="command", required=True)
    run = sub.add_parser("run", help="evaluate, deviations frozen and deviations joint")
    run.add_argument("--runner", required=True)
    run.add_argument("--expect-config-hash", required=True)
    run.add_argument("--expect-learn-hash", required=True)
    run.add_argument("--seeds", help="a..b, --plumbing only")
    run.add_argument("--threads", type=int, default=6)
    analysis = sub.add_parser("analyze", help="integrity, LOOK, the two readings")
    analysis.add_argument("--dir", required=True, help="run's --out")
    analysis.add_argument("--release", help="the advisor's decision that releases a held run")
    analysis.add_argument("--held-run", help="the held run's --out, with --release")
    for command in (run, analysis):
        command.add_argument("--learn-dir", required=True, help="final.json and episodes.jsonl")
        command.add_argument("--out", required=True, help="a new directory")
        command.add_argument("--plumbing", action="store_true", help="seeds 1600-1699 only")
    return parser


def main(
    argv: Sequence[str] | None = None,
    *,
    settings: c4c.Settings = REAL,
    episodes: int = EPISODES,
    launcher: meas.Launcher = meas.default_launcher,
) -> int:
    """``settings``, ``episodes`` and ``launcher`` are overridden only by the unit tests."""
    args = _parser().parse_args(argv)
    try:
        if args.command == "analyze":
            return analyze(
                args.dir,
                args.learn_dir,
                args.out,
                plumbing=args.plumbing,
                release=args.release,
                held_run=args.held_run,
                settings=settings,
                episodes=episodes,
            )
        run_check(
            args.runner,
            args.learn_dir,
            args.out,
            config_hash=args.expect_config_hash,
            learn_hash=args.expect_learn_hash,
            plumbing=args.plumbing,
            seeds=args.seeds,
            threads=args.threads,
            settings=settings,
            launcher=launcher,
        )
    except (InputError, seedrange.SeedRangeError) as exc:
        print(f"refused: {exc}", file=sys.stderr)
        return ph.EXIT_REFUSED
    except Exception as exc:  # no message: it could quote a payoff
        print(f"internal error: {type(exc).__name__}", file=sys.stderr)
        return ph.EXIT_DEFECT
    return 0


if __name__ == "__main__":
    sys.exit(main())
