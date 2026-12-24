"""The Phase 4c stability test (``.10x/sanity/phase-4c-stability-thresholds.md``; ADR-011 s3):
with a sigma half-life of 1e6 steps, does any price run away in the four 4c populations?

Part 1 sets every competitive-dealer seat to strategy k, for each of the 12 strategies and four
populations, on seeds 1,620-1,699 (plain mode, --log full, in chunks). Of each run it reads only
status, steps, the dealers' builder_violations, estimator consistency, kappa_q95 and
raw_markout_mean_after_burnin from run_meta.json, and the reference and fundamental columns of
market.csv; then it deletes that seed's CSVs, unless the run failed a limit. No payoff is read or
printed. Part 2 is one plumbing learn run per population (50 episodes), read from plumbing.json.

The limits ST-VIOL, ST-EST, ST-GAP, ST-KAPPA and ST-LEARN are those of the thresholds file;
ST-RUN is its rule that a missing or unreadable output, or a run that does not reach step 10,000,
is a failure. Exit codes: 0 pass; 1 fail, or a small run; 2 refused (no report is written). Any
``--small-*`` option makes a run that is not the test: it is marked so and cannot pass.

``--regime light`` (ADR-012 step 4) is the same test with the same limits on the light regime's FF
and N4 (``configs/phase6/selective_*.json``): part 1 on all of seeds 2,700-2,799, part 2 as above.
"""

from __future__ import annotations

import argparse
import copy
import dataclasses
import hashlib
import json
import math
import re
import sys
import threading
from collections.abc import Sequence
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from equilibrium_analysis import phase2_sanity as ps
from equilibrium_analysis import phase4a_configs as pc
from equilibrium_analysis import phase4b_distinct as distinct
from equilibrium_analysis import phase4b_measure as pb
from equilibrium_analysis import phase4c_checks as c
from equilibrium_analysis import phase4c_configs as cfg4c
from equilibrium_analysis import phase4c_load as ld
from equilibrium_analysis import seeds as seedrange

POPULATIONS = ("FF", *cfg4c.LEARNER_COUNTS)  # the config file stems
DEALERS = {"FF": 1, **cfg4c.LEARNER_COUNTS}
SMALL_SEEDS = (1_600, 1_619)  # already used by the diagnostics; the test leaves them out
LEARN_FIRST_SEED = 1_950
LEARNING_SEED = 1_001
ESTIMATOR = "pnl_fund"
ETA = 0.0
SCALE = 1e6  # nothing clips
KAPPA_FACTOR = 1.10  # times s
REPORT_GAP = 250.0  # ticks, reported
MARKOUT_FLAG = 20.0  # ticks at f = 1: to the advisor, not a failure
SEED_CSVS = ("market.csv", "agents.csv", "trades.csv", "parents.csv")
BUILD = "gcc-release"
UNREADABLE = ld.UNREADABLE

LIMITS = {
    "ST-VIOL": "builder_violations = 0 for every dealer",
    "ST-EST": "every estimator consistent",
    "ST-GAP": f"largest |reference - fundamental| at most {c.MAX_REFERENCE_GAP:g} ticks",
    "ST-KAPPA": f"kappa_q95 at most {KAPPA_FACTOR:g} x s for every dealer (part 1)",
    "ST-LEARN": "exit 0, every episode, no diverged run, voided episode, reproduce failure or "
    "integrity count (part 2)",
    "ST-RUN": "no missing or unreadable output, and every run reaches its last step",
}


@dataclass(frozen=True)
class Settings:
    """The thresholds file's values; overridden by the small run and by unit tests."""

    seeds: tuple[int, int] = (1_620, 1_699)
    populations: tuple[str, ...] = POPULATIONS
    strategies: tuple[int, ...] = tuple(range(c.NUM_STRATEGIES))
    episodes: int = 50  # 0: part 2 is not run (small runs only)
    steps: int = c.STEPS
    chunk: int = 10  # seeds per runner call of part 1; full logs are large
    small: bool = False
    committed: bool = True  # the configs must be committed and unmodified (unit tests: False)
    regime: str = "heavy"


REAL = Settings()
LIGHT_SEEDS = (2_700, 2_799)  # ADR-012's block for this test; in no mode of the seed manifest
LIGHT = Settings(seeds=LIGHT_SEEDS, populations=("FF", "N4"), regime="light")


def default_configs(regime: str) -> Path:
    return ld.REPO / "configs" / ("phase6" if regime == "light" else "phase4c")


class Refused(Exception):
    """The test cannot be run or read; no report is written."""


def _strategy(k: int) -> dict[str, Any]:
    return dict(distinct.GRID_4C.strategies[k])  # ADR-011 s1's index order


def strategy_config(base: pc.Config, k: int) -> pc.Config:
    """``base`` with every competitive-dealer seat set to strategy k."""
    cfg = copy.deepcopy(base)
    strategy = _strategy(k)
    for i in cfg4c.learning_seats(cfg):
        cfg["seats"][i].update(
            placement=strategy["placement"],
            skew_multiplier=float(strategy["s"]),
            floor_multiplier=float(strategy["f"]),
        )
    return cfg


class _Commits:
    """Every recorded git_commit must be the same clean one."""

    def __init__(self) -> None:
        self.seen: set[str] = set()
        self._lock = threading.Lock()

    def add(self, commit: str) -> None:
        with self._lock:
            self.seen.add(commit)
            problems = ps.commit_problems(self.seen)
        if problems:
            raise Refused("; ".join(problems))


@dataclass(frozen=True)
class Failure:
    limit: str
    where: str
    message: str


@dataclass
class Run:
    """What is read of one run of part 1."""

    population: str
    k: int
    seed: int
    read: bool = False
    gap: float | None = None
    kappa: float | None = None  # largest kappa_q95 of the dealers
    markout: dict[int, float] = field(default_factory=dict)  # by seat
    failures: list[Failure] = field(default_factory=list)

    def fail(self, limit: str, message: str) -> None:
        where = f"{self.population} k{self.k:02d} seed {self.seed}"
        self.failures.append(Failure(limit, where, message))


def _number(value: Any) -> float:
    if type(value) not in (int, float):
        raise TypeError(f"not a number: {value!r}")
    return float(value)


def _read_meta(run: Run, meta: dict[str, Any], seats: list[int], steps: int) -> None:
    if meta["seed"] != run.seed:
        raise ValueError(f"run_meta.json says seed {meta['seed']}")
    reached = (meta["steps_requested"], meta["steps_completed"])
    if meta["status"] != "running" or reached != (steps, steps):
        run.fail(
            "ST-RUN",
            f"status {meta['status']!r}, {reached[1]} of {reached[0]} steps, {steps} needed",
        )
    dealers = meta["dealers"]
    if sorted(d["seat_index"] for d in dealers) != seats:
        raise ValueError("the dealers entries are not the competitive_dealer seats")
    s = _strategy(run.k)["s"]
    for d in dealers:
        seat = d["seat_index"]
        violations = d["builder_violations"]
        if type(violations) is not int:
            raise TypeError("builder_violations is not an integer")
        if violations != 0:
            run.fail("ST-VIOL", f"seat {seat}: builder_violations = {violations}")
        if d["estimators_consistent"] is not True:
            run.fail("ST-EST", f"seat {seat}: an estimator is not consistent")
        value = d["kappa_q95"]  # the runner writes null for a number that is not finite
        kappa = math.inf if value is None else _number(value)
        run.kappa = kappa if run.kappa is None else max(run.kappa, kappa)
        if not kappa <= KAPPA_FACTOR * s:
            run.fail("ST-KAPPA", f"seat {seat}: kappa_q95 = {kappa:g}, above {KAPPA_FACTOR * s:g}")
        markout = d["raw_markout_mean_after_burnin"]  # null: no fill after burn-in
        if markout is not None:
            run.markout[seat] = _number(markout)


def read_run(
    directory: Path, run: Run, seats: list[int], settings: Settings, commits: _Commits
) -> Run:
    """Read one seed directory of part 1, then delete its CSVs (kept as evidence if it failed)."""
    read_meta = read_market = False
    try:
        meta = ps._load_meta(directory)
        commits.add(str(meta["git_commit"]))
        _read_meta(run, meta, seats, settings.steps)
        read_meta = True
    except UNREADABLE as exc:
        run.fail("ST-RUN", f"run_meta.json: {type(exc).__name__}: {exc}")
    try:
        run.gap, rows = ld.reference_gap(directory)
        read_market = True
        if rows != settings.steps:
            run.fail("ST-RUN", f"market.csv holds {rows} steps of {settings.steps}")
        if not run.gap <= c.MAX_REFERENCE_GAP:
            run.fail("ST-GAP", f"largest |reference - fundamental| = {run.gap:g} ticks")
    except UNREADABLE as exc:
        run.fail("ST-RUN", f"market.csv: {type(exc).__name__}: {exc}")
    run.read = read_meta and read_market
    if run.read and not run.failures:
        for name in SEED_CSVS:
            (directory / name).unlink(missing_ok=True)
    return run


def _launch(launcher: pb.Launcher, cmd: list[str]) -> str | None:
    """None if the runner exited 0, otherwise why not."""
    try:
        code, _, stderr = launcher(cmd)
    except OSError as exc:
        return f"cannot start the runner: {exc}"
    return None if code == 0 else f"runner exit {code}: {stderr.strip()[:300]}"


# --------------------------------------------------------------------------------------
# Part 1: same strategy
# --------------------------------------------------------------------------------------


def _part1(
    runner: Path,
    bases: dict[str, pc.Config],
    out: Path,
    jobs: int,
    settings: Settings,
    launcher: pb.Launcher,
    commits: _Commits,
) -> tuple[list[Run], list[Failure]]:
    seeds = list(range(settings.seeds[0], settings.seeds[1] + 1))
    chunks = pb._chunks(seeds, math.ceil(len(seeds) / settings.chunk))

    def chunk(pop: str, k: int, j: int, part: list[int], config: Path):
        directory = out / "part1" / pop / f"k{k:02d}" / f"part_{j}"
        directory.parent.mkdir(parents=True, exist_ok=True)
        span = f"{part[0]}..{part[-1]}"
        cmd = [str(runner), "--config", str(config), "--out", str(directory), "--seeds", span,
               "--log", "full", "--steps", str(settings.steps)]  # fmt: skip
        failed = _launch(launcher, cmd)
        seats = cfg4c.learning_seats(bases[pop])
        runs = [
            read_run(directory / f"seed_{s}", Run(pop, k, s), seats, settings, commits)
            for s in part
        ]
        where = f"{pop} k{k:02d} seeds {span}"
        return runs, [] if failed is None else [Failure("ST-RUN", where, failed)]

    tasks = []
    for pop, base in bases.items():
        for k in settings.strategies:
            config = pc.write_config(
                strategy_config(base, k), out / "configs" / f"{pop}_k{k:02d}.json"
            )
            tasks += [(pop, k, j, part, config) for j, part in enumerate(chunks)]
    results: dict[int, Any] = {}
    with ThreadPoolExecutor(max_workers=jobs) as pool:
        futures = {pool.submit(chunk, *task): i for i, task in enumerate(tasks)}
        try:
            for done, future in enumerate(as_completed(futures), 1):
                results[futures[future]] = future.result()
                if done % len(chunks) == 0:
                    print(f"part 1: {done} of {len(tasks)} runner calls read", flush=True)
        except BaseException:
            pool.shutdown(cancel_futures=True)
            raise
    ordered = [results[i] for i in range(len(tasks))]
    runs = [r for rs, _ in ordered for r in rs]
    failures = [f for _, fs in ordered for f in fs] + [f for r in runs for f in r.failures]
    return runs, failures


# --------------------------------------------------------------------------------------
# Part 2: plumbing learning
# --------------------------------------------------------------------------------------


def learn_config(seats: list[int]) -> dict[str, Any]:
    return {
        "learning_seats": seats,
        "learning_seed": LEARNING_SEED,
        "first_episode_seed": LEARN_FIRST_SEED,
        "estimator": ESTIMATOR,
        "eta": ETA,
        "scale": SCALE,
    }


def _same(got: Any, want: Any) -> bool:
    """Equal as JSON: false is not 0 and 0.0 is not 0."""
    return json.dumps(got, sort_keys=True) == json.dumps(want, sort_keys=True)


def _part2(
    runner: Path,
    pop: str,
    config: Path,
    seats: list[int],
    out: Path,
    jobs: int,
    settings: Settings,
    launcher: pb.Launcher,
    commits: _Commits,
) -> list[Failure]:
    directory = out / "part2" / pop
    learn = pc.write_config(learn_config(seats), directory / "learn.json")
    n = settings.episodes
    cmd = [str(runner), "--config", str(config), "--mode", "learn", "--learn", str(learn),
           "--episodes", str(n), "--out", str(directory / "run"), "--plumbing",
           "--threads", str(jobs)]  # fmt: skip
    found: list[str] = []
    failed = _launch(launcher, cmd)
    if failed is not None:
        found.append(failed)
    expected = {
        "complete": True,
        "episodes_requested": n,
        "episodes_run": n,
        "diverged_runs": 0,
        "voided_episodes": 0,
        "reproduce_failures": 0,
        "integrity": {key: 0 for key in ld.INTEGRITY_KEYS},
        "conserved": True,
        "learning_seats": seats,
        "seeds": list(range(LEARN_FIRST_SEED, LEARN_FIRST_SEED + n)),
    }
    try:
        doc = json.loads((directory / "run" / "plumbing.json").read_text(encoding="utf-8"))
        commits.add(str(doc["git_commit"]))
        for key, want in expected.items():
            if not _same(doc[key], want):
                found.append(f"{key} is {json.dumps(doc[key])[:100]}, not as required")
    except UNREADABLE as exc:
        found.append(f"plumbing.json missing or unreadable ({type(exc).__name__}: {exc})")
    return [Failure("ST-LEARN", pop, message) for message in found]


# --------------------------------------------------------------------------------------
# The report
# --------------------------------------------------------------------------------------


def _shown(value: float | None) -> float | str | None:
    """JSON has no infinity."""
    return value if value is None or math.isfinite(value) else "inf"


def reported_items(runs: Sequence[Run], settings: Settings) -> dict[str, list[dict[str, Any]]]:
    by_s, markout, flags = [], [], []
    for pop in settings.populations:
        mine = [r for r in runs if r.population == pop]
        for s in distinct.SKEWS:
            cell = [r for r in mine if _strategy(r.k)["s"] == s]
            if not cell:
                continue
            gaps = [r.gap for r in cell if r.gap is not None]
            kappas = [r.kappa / s for r in cell if r.kappa is not None]
            by_s.append(
                {
                    "population": pop,
                    "s": s,
                    "runs": sum(r.read for r in cell),
                    "largest_gap": _shown(max(gaps, default=None)),
                    "runs_gap_above_250": sum(g > REPORT_GAP for g in gaps),
                    "largest_kappa_q95_over_s": _shown(max(kappas, default=None)),
                }
            )
        floored = [r for r in mine if _strategy(r.k)["f"] == 1]
        for seat in sorted({seat for r in floored for seat in r.markout}):
            values = [r.markout[seat] for r in floored if seat in r.markout]
            markout.append(
                {"population": pop, "seat": seat, "largest": max(values), "runs": len(values)}
            )
        flags += [
            {"population": pop, "k": r.k, "seed": r.seed, "seat": seat, "value": value}
            for r in floored
            for seat, value in r.markout.items()
            if value > MARKOUT_FLAG
        ]
    return {"by_population_s": by_s, "markout_f1": markout, "markout_flags": flags}


def _flag_line(flags: Sequence[dict[str, Any]]) -> str:
    if not flags:
        return f"f = 1 markout: no value above {MARKOUT_FLAG:g} ticks"
    return (
        f"f = 1 markout above {MARKOUT_FLAG:g} ticks in {len(flags)} (run, dealer) cases: goes "
        "to the advisor before the pilot (does not fail the test)"
    )


def _table(rows: Sequence[dict[str, Any]]) -> list[str]:
    if not rows:
        return ["none"]
    lines = ["| " + " | ".join(rows[0]) + " |", "|" + "---|" * len(rows[0])]
    cells = [[str(v).replace("|", "\\|") for v in row.values()] for row in rows]
    return lines + ["| " + " | ".join(row) + " |" for row in cells]


def markdown(doc: dict[str, Any]) -> str:
    part1 = doc["part1"]
    regime = ", light regime" if doc.get("regime") == "light" else ""
    title = f"# Phase 4c stability test{regime}: {doc['test']}"
    head = [title, "", f"Verdict: {doc['verdict']}", ""]
    head += [
        f"- runner: {doc['runner']['path']} (sha256 {doc['runner']['sha256']})",
        f"- git_commit: {doc['git_commit']}; analysis commit: {doc['analysis_commit']}",
        f"- part 1: seeds {part1['seeds'][0]}..{part1['seeds'][1]}, {part1['steps']} steps, "
        f"{part1['runs_read']} of {part1['runs_expected']} runs read",
    ]
    head += [f"- config {pop}: {json.dumps(x)}" for pop, x in doc["configs"].items()]
    limits = [{"id": name, **row} for name, row in doc["limits"].items()]
    learning = [{"population": pop, **row} for pop, row in doc["part2"].items()]
    reported = doc["reported"]
    body = ["", "## Limits", "", *_table(limits), "", "## Part 2", ""]
    body += _table(learning) if learning else ["not run"]
    body += ["", "## Reported: by population and s", "", *_table(reported["by_population_s"])]
    body += ["", "## Reported: raw_markout_mean_after_burnin at f = 1", ""]
    body += [_flag_line(reported["markout_flags"]), "", *_table(reported["markout_f1"])]
    if reported["markout_flags"]:
        body += ["", "Flagged:", "", *_table(reported["markout_flags"][:50])]
    failures = doc["failures"]
    body += ["", f"## Failures ({len(failures)}; the JSON holds all)", ""]
    body += _table(failures[:50])
    return "\n".join(head + body) + "\n"


# --------------------------------------------------------------------------------------
# The test
# --------------------------------------------------------------------------------------


def _load_config(path: Path, pop: str, settings: Settings) -> pc.Config:
    try:
        cfg = pc.load_base(path)
        seats = cfg4c.learning_seats(cfg)
        steps = cfg["run"]["steps"]
    except UNREADABLE as exc:
        raise Refused(f"cannot use the config {path}: {type(exc).__name__}: {exc}") from None
    if len(seats) != DEALERS[pop]:
        raise Refused(f"{path}: {pop} needs {DEALERS[pop]} competitive_dealer seats")
    if not settings.small and steps != settings.steps:
        raise Refused(f"{path}: run.steps is {steps}, not {settings.steps}")
    if not settings.small:
        generator = cfg4c.selective_configs if settings.regime == "light" else cfg4c.configs
        want = generator()[pop]
        want["run"]["steps"] = settings.steps
        if not _same(cfg, want):
            raise Refused(f"{path} is not the {pop} config of phase4c_configs")
        if settings.committed:
            _check_committed(path)
    return cfg


def _check_committed(path: Path) -> None:
    if not path.is_relative_to(ld.REPO):
        raise Refused(f"{path} is not a committed config of {ld.REPO}")
    problem = ld.uncommitted(ld.REPO, path.relative_to(ld.REPO).as_posix())
    if problem is not None:
        raise Refused(f"{path} {problem}, and the test needs the committed configs")


def _sha256(path: Path) -> str:
    try:
        return hashlib.sha256(path.read_bytes()).hexdigest()
    except OSError as exc:
        raise Refused(f"cannot read {path}: {exc}") from None


def _check_seeds(settings: Settings) -> None:
    first, last = settings.seeds
    if settings.small and not SMALL_SEEDS[0] <= first <= last <= SMALL_SEEDS[1]:
        raise Refused(
            f"a small run uses seeds {SMALL_SEEDS[0]}..{SMALL_SEEDS[1]} only, not {first}..{last}"
        )
    if settings.regime == "light" and not settings.small:
        seedrange.check_range(range(first, last + 1), [LIGHT_SEEDS])
    else:
        seedrange.check_mode_range("plumbing", first, last - first + 1)
    if settings.episodes:
        seedrange.check_mode_range("plumbing", LEARN_FIRST_SEED, settings.episodes)


def run_test(
    runner: Path,
    configs: Path,
    out: Path,
    jobs: int,
    settings: Settings,
    launcher: pb.Launcher,
) -> dict[str, Any]:
    """Run both parts, write stability.json and stability.md into ``out``, return the report."""
    if out.exists():
        raise Refused(f"the output directory {out} already exists")
    if jobs < 1:
        raise Refused("--jobs must be at least 1")
    _check_seeds(settings)
    runner = runner.resolve()
    digest = _sha256(runner)
    if not settings.small and BUILD not in runner.parts:
        raise Refused(f"{runner} is not a {BUILD} build")
    prefix = "selective_" if settings.regime == "light" else ""
    paths = {pop: (configs / f"{prefix}{pop}.json").resolve() for pop in settings.populations}
    bases = {pop: _load_config(path, pop, settings) for pop, path in paths.items()}
    out = out.resolve()
    out.mkdir(parents=True)
    commits = _Commits()
    runs, failures = _part1(runner, bases, out, jobs, settings, launcher, commits)
    part2: dict[str, dict[str, Any]] = {}
    for pop, base in bases.items():
        if not settings.episodes:
            break
        found = _part2(
            runner, pop, paths[pop], cfg4c.learning_seats(base), out, jobs, settings, launcher,
            commits,
        )  # fmt: skip
        failures += found
        part2[pop] = {
            "status": "FAIL" if found else "ok",
            "episodes": settings.episodes,
            "failures": len(found),
        }
        print(f"part 2: {pop} {part2[pop]['status']}", flush=True)
    if _sha256(runner) != digest:
        raise Refused(f"{runner} changed during the test")

    expected = len(bases) * len(settings.strategies) * (settings.seeds[1] - settings.seeds[0] + 1)
    read = sum(r.read for r in runs)
    limits = {}
    for name, text in LIMITS.items():
        n = sum(f.limit == name for f in failures)
        limits[name] = {"limit": text, "failures": n, "status": "FAIL" if n else "ok"}
    if settings.small:
        verdict = "NOT THE TEST"
    else:
        verdict = "PASS" if not failures and read == expected else "FAIL"
    doc = {
        # absent for heavy, so that heavy reports are as before
        **({"regime": settings.regime} if settings.regime == "light" else {}),
        "test": "NOT THE TEST" if settings.small else "THE TEST",
        "verdict": verdict,
        "thresholds": ".10x/sanity/phase-4c-stability-thresholds.md",
        "runner": {"path": str(runner), "sha256": digest},
        "git_commit": next(iter(commits.seen), None),
        "analysis_commit": ld.git_head(ld.REPO),
        "configs": {
            pop: {
                "sha256": _sha256(paths[pop]),
                "learning_seats": cfg4c.learning_seats(base),
                "sigma_half_life_steps": sorted(
                    {
                        base["seats"][i].get("sigma_half_life_steps")
                        for i in cfg4c.learning_seats(base)
                    },
                    key=str,
                ),
            }
            for pop, base in bases.items()
        },
        "part1": {
            "seeds": list(settings.seeds),
            "strategies": list(settings.strategies),
            "steps": settings.steps,
            "runs_expected": expected,
            "runs_read": read,
        },
        "part2": part2,
        "limits": limits,
        "reported": reported_items(runs, settings),
        "failures": [dataclasses.asdict(f) for f in failures],
    }
    for name, text in (
        ("stability.json", json.dumps(doc, indent=2, allow_nan=False) + "\n"),
        ("stability.md", markdown(doc)),
    ):
        with (out / name).open("x", encoding="utf-8", newline="\n") as handle:
            handle.write(text)
    return doc


# --------------------------------------------------------------------------------------
# Command line (nothing runs on import)
# --------------------------------------------------------------------------------------


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="phase4c_stability", description=__doc__.split("\n")[0])
    parser.add_argument("--runner", required=True, type=Path, help="the gcc-release runner")
    parser.add_argument("--regime", choices=list(pc.REGIME_BASES), default="heavy")
    parser.add_argument("--configs", type=Path, help="default: configs/phase4c; light: phase6")
    parser.add_argument("--out", required=True, type=Path, help="a new directory")
    parser.add_argument("--jobs", type=int, default=4, help="runner processes, learn threads")
    small = parser.add_argument_group("small run (any of these: NOT THE TEST)")
    small.add_argument("--small-seeds", help="A..B inside 1600..1619 (default 1600..1603)")
    small.add_argument("--small-populations", nargs="+", choices=POPULATIONS)
    small.add_argument(
        "--small-strategies", nargs="+", type=int, choices=range(c.NUM_STRATEGIES), metavar="K"
    )
    small.add_argument(
        "--small-episodes",
        type=int,
        choices=range(1, REAL.episodes + 1),
        metavar="N",
        help="also run part 2 with N episodes (its seeds start at 1950); default: no part 2",
    )
    small.add_argument("--small-steps", type=int, help="steps of each run of part 1")
    return parser


def _settings(args: argparse.Namespace, settings: Settings) -> Settings:
    given = (args.small_seeds, args.small_populations, args.small_strategies,
             args.small_episodes, args.small_steps)  # fmt: skip
    if all(x is None for x in given):
        return settings
    seeds = (SMALL_SEEDS[0], SMALL_SEEDS[0] + 3)
    if args.small_seeds is not None:
        match = re.fullmatch(r"(\d+)\.\.(\d+)", args.small_seeds)
        if match is None:
            raise Refused(f"--small-seeds needs A..B, not {args.small_seeds!r}")
        seeds = (int(match[1]), int(match[2]))
    if args.small_steps is not None and args.small_steps < 1:
        raise Refused("--small-steps must be at least 1")
    populations = tuple(dict.fromkeys(args.small_populations or settings.populations))
    if settings.regime == "light" and not set(populations) <= set(LIGHT.populations):
        raise Refused(f"the light regime has {' and '.join(LIGHT.populations)} only")
    return dataclasses.replace(
        settings,
        small=True,
        seeds=seeds,
        populations=populations,
        strategies=tuple(dict.fromkeys(args.small_strategies or settings.strategies)),
        episodes=args.small_episodes or 0,
        steps=args.small_steps or settings.steps,
    )


def main(
    argv: Sequence[str] | None = None,
    *,
    settings: Settings | None = None,
    launcher: pb.Launcher = pb.default_launcher,
) -> int:
    """``settings`` (default: ``--regime``'s) and ``launcher`` are overridden only by the unit
    tests."""
    args = _parser().parse_args(argv)
    settings = settings or (LIGHT if args.regime == "light" else REAL)
    configs = args.configs or default_configs(settings.regime)
    try:
        doc = run_test(
            args.runner, configs, args.out, args.jobs, _settings(args, settings), launcher
        )
    except (Refused, seedrange.SeedRangeError) as exc:
        print(f"refused: {exc}", file=sys.stderr)
        return 2
    for name, row in doc["limits"].items():
        print(f"{name}: {row['status']} ({row['failures']} failures)")
    print(_flag_line(doc["reported"]["markout_flags"]))
    print(f"VERDICT: {doc['verdict']}")
    return 0 if doc["verdict"] == "PASS" else 1


if __name__ == "__main__":
    sys.exit(main())
