"""Phase 6 headline test: ``.10x/sanity/phase-6-headline-plan.md``, with ADR-006 and ADR-012.

Four cells, each the frozen adaptive maker in seat 4 against the best fixed width on the grid in
the same seat (``--mode evaluate``, with and without ``--swap``), paired by seed; two more rivals
are descriptive (10 in cell A, 16 in cell B). The arms come from one committed JSON file:

    {"arms": [{"cell": "A", "regime": "frequent", "config": "configs/phase4c/FF.json",
               "mixes": "...", "config_hash": "...", "learn_hash": "...", "mixes_hash": "...",
               "swap": null}, ...]}

(``swap``: the fixed-spread maker's half-spread, null for the adaptive arm.) Five subcommands:

* ``power``: one cell's two arms on seeds 3,300-3,499; the sd of the paired ``pnl_fund`` difference,
  n_power and provenance, and nothing else. The runner's own files are deleted.
* ``combine``: the four power files give n.
* ``run``: every arm on the test interval of ``configs/seeds.json``: ``--log full`` on its first 200
  seeds, ``--log summary`` on all.
* ``analyze``: integrity and void, then LOOK, the too-good triggers and builder violations, then
  the reading. Exit codes: 0 read, 1 void, 2 refused, 3 held for the advisor, 4 a defect in this
  analysis.
* ``compare``: an interrupted run against its rerun, seed directory by seed directory; counts only.

With ``--plumbing`` (seeds 1,600-1,699, synthetic mixes) the output is marked as not a result.
"""

from __future__ import annotations

import argparse
import filecmp
import hashlib
import itertools
import json
import math
import sys
import tempfile
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import numpy as np

from equilibrium_analysis import metrics
from equilibrium_analysis import phase4a_configs as pc
from equilibrium_analysis import phase4a_metrics as pm
from equilibrium_analysis import phase4a_sanity as sn
from equilibrium_analysis import phase4a_tune as pt
from equilibrium_analysis import phase4b_gate as gate
from equilibrium_analysis import phase4b_measure as meas
from equilibrium_analysis import phase4c_eval as c4e
from equilibrium_analysis import phase4c_load as c4c
from equilibrium_analysis import phase6_baseline as pb
from equilibrium_analysis import phase6_light as pl
from equilibrium_analysis import seeds as seedrange
from equilibrium_analysis.phase2_sanity import InputError

PLAN = ".10x/sanity/phase-6-headline-plan.md"
SEEDS_FILE = "configs/seeds.json"
FOCAL_AGENT = pb.FOCAL_SEAT + 1

# The plan's numbers
TEST_STARTS = (1_000_000, 1_100_000)  # the test block and the void block
MAX_SEEDS = 50_000
MIN_SEEDS = 200
FULL_SEEDS = 200
POWER_SEEDS = (3_300, 3_499)
TARGET_HALF_WIDTH = 2_000.0  # tick-shares of pnl_fund
TOO_GOOD_E = 75_549.0  # trigger (b)
# Trigger (b) in cell A is released only with both arms' mean E inside these (the plan, "Release")
TRIGGER_B_BANDS = {"adaptive": (100_000.0, 106_500.0), "rival": (24_000.0, 34_000.0)}
CELL_D_NOTE = (
    "; this market failed its spread check on 200 seeds and passed one approved repeat on "
    "1,000 fresh seeds"
)
HEADLINE_ARMS = 8  # trigger (a)'s family
HEADLINE_LEVEL = pm.bonferroni_level(4)  # 98.75%
LOOK_FAMILY = 4  # one LOOK statistic per cell

EXIT_VOID, EXIT_REFUSED, EXIT_HELD, EXIT_DEFECT = 1, 2, 3, 4
RUNNER_HALTED, RUNNER_DIVERGED = 3, 4  # the runner finished and wrote every file

STATEMENTS = (
    "The intervals are conditional on one learning run per population.",
    "The baseline was selected on E and the learner trained on pnl_fund.",
    "The two regimes share learning episode seeds.",
    "The frequent dealer's parameters were measured with a focal maker at 10.",
    "The frequent regime's lag-20 trader loses money.",
    "u equals pnl_fund because eta = 0.",
    "The selective regime was selected as the lighter one on informed shares; informed trading "
    "in it costs the other accounts more in total, not less (ADR-012). The rename from 'light' "
    "came after the fixed-maker tuning matrix was read, and before any 4c payoff, mix or regret "
    "was. Two regimes show no trend in informed intensity.",
    "Learned field: the seats draw independently from their average mixes, so the field is a "
    "product of marginals, which 4c's CCE-4 does not certify even if it passes.",
    "If CCE-4 does not read 'supports', or passes without discriminating, or for D the reported "
    "selective check does not, the field is 'co-trained dealers, not shown to be near an "
    "equilibrium'. This tool does not read 4c's verdict.",
    "The fixed-spread maker is outside the 12-strategy grid: a win for it in C or D is a "
    "profitable deviation outside the grid and does not contradict a CCE pass.",
    "The other three dealers learned against a dealer in seat 4 and do not adapt to the "
    "fixed-spread maker: the learned-field cells measure a one-seat replacement.",
    "Only seat 4 is compared, fixed before any mix was read; the result is about that seat's mix.",
    "Seat 4 is not typical of its field: it was the worst of the four seats in 4c's evaluation and "
    "the best of the four in the selective equilibrium check.",
    "The number of seeds is set by cell A, so C and D resolve far smaller gaps: an interval that "
    "excludes 0 there does not mean that the gap is large.",
)


@dataclass(frozen=True)
class Cell:
    regime: str
    field: str
    rival: int | None  # None: step 7's width
    descriptive: tuple[int, ...] = ()


CELLS = {
    "A": Cell("frequent", "fixed", 14, (10,)),
    "B": Cell("selective", "fixed", 19, (16,)),
    "C": Cell("frequent", "learned", None),
    "D": Cell("selective", "learned", None),
}


def cell_configs() -> dict[str, Path]:
    ff, n4 = pl.population_paths("FF"), pl.population_paths("N4")
    return {
        "A": ff[pl.REFERENCE],
        "B": ff[pl.RECHECK],
        "C": n4[pl.REFERENCE],
        "D": n4[pl.RECHECK],
    }


@dataclass(frozen=True)
class Settings:
    """The real values by default; overriding is for unit tests only."""

    repo: Path = pl.REPO
    configs: Mapping[str, Path] = field(default_factory=cell_configs)
    steps: int = pl.STEPS
    window: tuple[int, int] = c4c.REAL.window
    n_resamples: int = pm.BOOTSTRAP_RESAMPLES
    full_seeds: int = FULL_SEEDS
    min_seeds: int = MIN_SEEDS
    seed_step: int = 100  # n is a multiple of this
    power_seeds: tuple[int, int] = POWER_SEEDS

    def checks(self) -> c4c.Settings:
        return c4c.Settings(steps=self.steps, window=self.window, n_resamples=self.n_resamples)


REAL = Settings()


# --------------------------------------------------------------------------------------
# Arms and seeds
# --------------------------------------------------------------------------------------

ARM_KEYS = (
    "cell", "regime", "config", "mixes", "config_hash", "learn_hash", "mixes_hash", "swap",
)  # fmt: skip


@dataclass(frozen=True)
class Arm:
    cell: str
    swap: int | None
    config: Path
    mixes: Path
    config_hash: str
    learn_hash: str
    mixes_hash: str

    @property
    def name(self) -> str:
        return f"{self.cell}_adaptive" if self.swap is None else f"{self.cell}_w{self.swap}"

    @property
    def role(self) -> str:
        if self.swap is None:
            return "adaptive"
        return "descriptive" if self.swap in CELLS[self.cell].descriptive else "rival"

    def entry(self) -> dict[str, Any]:
        return {
            "cell": self.cell,
            "regime": CELLS[self.cell].regime,
            "config": str(self.config),
            "mixes": str(self.mixes),
            "config_hash": self.config_hash,
            "learn_hash": self.learn_hash,
            "mixes_hash": self.mixes_hash,
            "swap": self.swap,
        }


def _arm(entry: Any, settings: Settings) -> Arm:
    if not isinstance(entry, dict) or set(entry) != set(ARM_KEYS):
        raise InputError(f"an arm needs exactly the keys {list(ARM_KEYS)}")
    cell, swap = entry["cell"], entry["swap"]
    if cell not in CELLS or entry["regime"] != CELLS[cell].regime:
        raise InputError(f"arm: cell {cell!r} with regime {entry['regime']!r} is not the plan's")
    if swap is not None and (type(swap) is not int or swap not in pt.GRID24):
        raise InputError(f"cell {cell}: swap {swap!r} is not null or a width of the grid")
    texts = [entry[k] for k in ARM_KEYS[2:-1]]
    if not all(isinstance(t, str) and t for t in texts):
        raise InputError(f"cell {cell}: paths and hashes must be non-empty strings")
    config, mixes = ((Path(settings.repo) / p).resolve() for p in texts[:2])
    if config != Path(settings.configs[cell]).resolve():
        raise InputError(f"cell {cell}: the config is {settings.configs[cell]}, not {config}")
    return Arm(cell, swap, config, mixes, *texts[2:])


def load_arms(entries: Any, settings: Settings = REAL) -> dict[str, Arm]:
    """The plan's arms by name, in the order adaptive, rival, descriptive of each cell."""
    if not isinstance(entries, list):
        raise InputError("the arms are not a list")
    arms = [_arm(e, settings) for e in entries]
    out: dict[str, Arm] = {}
    for name, cell in CELLS.items():
        mine = [a for a in arms if a.cell == name]
        adaptive = [a for a in mine if a.role == "adaptive"]
        rival = [a for a in mine if a.role == "rival"]
        extra = sorted((a for a in mine if a.role == "descriptive"), key=lambda a: a.swap)
        if (
            len(adaptive) != 1
            or len(rival) != 1
            or [a.swap for a in extra] != sorted(cell.descriptive)
            or (cell.rival is not None and rival[0].swap != cell.rival)
        ):
            want = "step 7's width" if cell.rival is None else str(cell.rival)
            raise InputError(
                f"cell {name}: needs one adaptive arm (swap null), the rival ({want}) and the "
                f"descriptive widths {list(cell.descriptive)}, each once; swaps found "
                f"{[a.swap for a in mine]}"
            )
        same = {(a.mixes, a.config_hash, a.learn_hash, a.mixes_hash) for a in mine}
        if len(same) != 1:
            raise InputError(f"cell {name}: its arms differ in mixes or hashes")
        out |= {a.name: a for a in (*adaptive, *rival, *extra)}
    return out


def _read_arms(path: Path, settings: Settings) -> tuple[dict[str, Arm], str]:
    """(the arms, the file's SHA-256)."""
    raw = c4c._read(path)
    doc = c4c._object(raw, path)
    if set(doc) != {"arms"}:
        raise InputError(f"{path}: needs exactly the key arms")
    return load_arms(doc["arms"], settings), hashlib.sha256(raw).hexdigest()


def _manifest(settings: Settings) -> seedrange.SeedManifest:
    path = Path(settings.repo) / SEEDS_FILE
    return seedrange.parse_manifest(c4c._read(path).decode("utf-8"))


def manifest_test_block(settings: Settings = REAL) -> tuple[int, int]:
    """The test interval of ``configs/seeds.json``, refused unless it is a block of the plan."""
    manifest = _manifest(settings)
    if manifest.test_interval is None:
        raise InputError(f"{SEEDS_FILE} lists no test_interval")
    low, high = manifest.test_interval
    n = high - low + 1
    if low not in TEST_STARTS:
        raise InputError(
            f"test_interval starts at {low}, not at {' or '.join(map(str, TEST_STARTS))}"
        )
    if not settings.min_seeds <= n <= MAX_SEEDS or n % settings.seed_step:
        raise InputError(
            f"test_interval holds {n} seeds: n is {settings.min_seeds} to {MAX_SEEDS} in steps "
            f"of {settings.seed_step}"
        )
    seedrange.check_mode_range("evaluate", low, n, manifest)
    return low, high


def _plumbing_block(text: str | None) -> tuple[int, int]:
    if text is None:
        raise InputError("--plumbing needs --seeds")
    low, high = pt._seed_pair(text)
    pb.check_seeds(range(low, high + 1), "", plumbing=True)  # the regime plays no part here
    return low, high


# --------------------------------------------------------------------------------------
# The runner
# --------------------------------------------------------------------------------------


def _command(
    runner: Path,
    arm: Arm,
    seeds: tuple[int, int],
    log: str,
    out: Path,
    threads: int,
    plumbing: bool,
) -> list[str]:
    return [
        str(runner),
        "--config", str(arm.config),
        "--mode", "evaluate",
        "--mixes", str(arm.mixes),
        *([] if arm.swap is None else ["--swap", f"{pb.FOCAL_SEAT}:{arm.swap}"]),
        "--seeds", f"{seeds[0]}..{seeds[1]}",
        "--log", log,
        "--threads", str(threads),
        "--expect-config-hash", arm.config_hash,
        "--expect-learn-hash", arm.learn_hash,
        "--out", str(out),
        *(["--plumbing"] if plumbing else []),
    ]  # fmt: skip


def _launch(launcher: meas.Launcher, command: list[str], accepted: tuple[int, ...]) -> int:
    code, _, stderr = launcher(command)
    if code not in accepted:
        raise InputError(f"runner failed: exit {code}: {stderr.strip()[:300]}")
    return code


def _prepare(runner: str | Path, arms: Sequence[Arm], out: Path, threads: int) -> Path:
    runner = Path(runner).resolve()
    if not runner.is_file():
        raise InputError(f"no runner at {runner}")
    if out.exists():
        raise InputError(f"output path {out} already exists")
    if threads < 1:
        raise InputError("--threads must be >= 1")
    for arm in arms:
        if not arm.mixes.is_file():
            raise InputError(f"{arm.name}: no mixes file at {arm.mixes}")
        if c4c.fnv1a64(arm.mixes.read_bytes()) != arm.mixes_hash:
            raise InputError(f"{arm.name}: {arm.mixes} does not have the hash {arm.mixes_hash}")
    return runner


def run_arms(
    runner: str | Path,
    arms_file: str | Path,
    out: str | Path,
    *,
    plumbing: bool = False,
    seeds: str | None = None,
    threads: int = 6,
    settings: Settings = REAL,
    launcher: meas.Launcher = meas.default_launcher,
) -> Path:
    """Every arm into ``out/<arm>/full`` (its first seeds) and ``out/<arm>/summary`` (all). Outside
    plumbing the seeds are the manifest's test interval, and the plan, the arms file and the
    manifest must be committed and unmodified."""
    repo, out = Path(settings.repo).resolve(), Path(out).resolve()
    arms_file = Path(arms_file).resolve()
    arms, arms_sha = _read_arms(arms_file, settings)
    if plumbing:
        block = _plumbing_block(seeds)
    else:
        if seeds is not None:
            raise InputError(f"the test seeds come from {SEEDS_FILE}; --seeds is for --plumbing")
        if not arms_file.is_relative_to(repo):
            raise InputError(f"the arms file {arms_file} is not in {repo}, so not committed")
        for path in (PLAN, arms_file.relative_to(repo).as_posix(), SEEDS_FILE):
            problem = c4c.uncommitted(repo, path)
            if problem is not None:
                raise InputError(f"{path} {problem}")
        block = manifest_test_block(settings)
    plan_sha = hashlib.sha256(c4c._read(repo / PLAN)).hexdigest()
    runner = _prepare(runner, list(arms.values()), out, threads)
    commit = pl._runner_commit(str(runner), launcher, allow_dirty=plumbing)
    first = (block[0], min(block[1], block[0] + settings.full_seeds - 1))

    out.mkdir(parents=True)
    record = {
        "runner": str(runner),
        "git_commit": commit,
        "plumbing": plumbing,
        "seeds": list(block),
        "full_seeds": list(first),
        "plan_sha256": plan_sha,
        "arms_sha256": arms_sha,
        "arms": [a.entry() for a in arms.values()],
    }
    (out / "run.json").write_text(json.dumps(record, indent=2) + "\n", encoding="utf-8")
    for arm in arms.values():
        for log, span in (("full", first), ("summary", block)):
            cmd = _command(runner, arm, span, log, out / arm.name / log, threads, plumbing)
            code = _launch(launcher, cmd, (0, RUNNER_HALTED, RUNNER_DIVERGED))
            note = "" if code == 0 else f" (runner exit {code})"
            print(f"{arm.name} {log}: done{note}", flush=True)
    return out


def _one_commit(commits: set[str], plumbing: bool) -> str:
    """One build for every run, and a clean one unless this is a rehearsal."""
    if not plumbing:
        return c4c.check_one_commit(commits)
    if len(commits) != 1:
        raise InputError(f"the runs are of different builds: {sorted(commits)}")
    return next(iter(commits))


# --------------------------------------------------------------------------------------
# Reading one arm
# --------------------------------------------------------------------------------------

METRICS = ("pnl_fund", "E", "inventory_fund", "max_drawdown", "mean_sq_inventory", "volume_share")
SUMMARY_CHECKS = ("OUTPUT", "MK4", "CONS-T", "ACCT", "DL-FLOOR", "DL-EST")
_CHECK_TEXT = {
    **c4c._CHECK_TEXT,
    "OUTPUT": "seeds missing or unreadable",
    "FULL-EQ": "summary.csv rows of the full-log run equal the summary-log run's byte for byte",
    "DIVERGED-AGREE": "diverged runs named or recomputed agree with the recorded counts",
    "PAIR": "the other dealers' drawn strategies are the same in every arm of the cell",
}
Problems = dict[str, dict[Any, list[str]]]


@dataclass
class ArmData:
    """One summary-log run: a value per seed of the block (NaN where the seed is unusable)."""

    values: dict[str, np.ndarray]
    problems: Problems
    drawn: dict[int, tuple] = field(default_factory=dict)
    diverged: set[int] = field(default_factory=set)  # the diverged seeds that are named
    recorded: int = 0  # the runner's count of diverged runs
    commits: set[str] = field(default_factory=set)
    built: set[int] = field(default_factory=set)  # seeds with a builder violation


def _expected(arm: Arm) -> tuple[pc.Config, dict[str, Any] | None, list[int], list[int]]:
    """(the config of the arm's seeds, its swap object, the learning seats, the dealer seats)."""
    base = pc.load_base(arm.config)
    learning = [i for i, s in enumerate(base["seats"]) if s["type"] == c4c.DEALER_TYPE]
    if pb.FOCAL_SEAT not in learning:
        raise InputError(f"{arm.config}: seat {pb.FOCAL_SEAT} is not a dealer")
    if arm.swap is None:
        return base, None, learning, learning
    want, swap = pb.swapped(base, arm.swap)
    return want, swap, learning, [i for i in learning if i != pb.FOCAL_SEAT]


def _root(
    directory: Path, arm: Arm, seeds: tuple[int, int], log: str, plumbing: bool
) -> dict[str, Any]:
    """The run's own run_meta.json, refused (not void) unless it is this arm's run."""
    _, swap, learning, _ = _expected(arm)
    meta = pl.evaluate_meta(
        directory, plumbing=plumbing, seeds=seeds, swap=swap, allow_diverged=True
    )
    where = directory / "run_meta.json"
    named = len(meta.get("diverged_seeds", []))  # the runner names them in test runs only
    if not plumbing and seeds[0] >= TEST_STARTS[0] and named != meta["diverged_runs"]:
        raise InputError(
            f"{where}: diverged_seeds names {named} seed(s), diverged_runs is "
            f"{meta['diverged_runs']}"
        )
    for key, value in (
        ("config_hash", arm.config_hash),
        ("learn_hash", arm.learn_hash),
        ("input_hash", arm.mixes_hash),
        ("learning_seats", learning),
        ("log", log),
    ):
        c4c._expect(meta, key, value, where)
    extra = {d.name for d in directory.iterdir() if d.is_dir()} - {
        f"seed_{s}" for s in range(seeds[0], seeds[1] + 1)
    }
    if extra:
        raise InputError(f"{directory}: seed directories outside the run: {sorted(extra)[:5]}")
    return meta


def _summary_rows(directory: Path) -> dict[int, list[dict[str, float]]]:
    try:
        return sn.read_summary(directory)
    except c4c.UNREADABLE:  # every seed then has no rows, which is an OUTPUT failure
        return {}


def _dealer_checks(entries: Sequence[Mapping[str, Any]], seed: int) -> tuple[list, list, bool]:
    """(DL-FLOOR, DL-EST, a builder violation). A runaway price alone can cause a builder
    violation, so here it does not void: the seed counts as diverged and the reading is held
    (headline plan, "Void")."""
    floor, estimators = c4c.dealer_problems(entries, seed, ("floor_violations",))
    return floor, estimators, any(d["builder_violations"] != 0 for d in entries)


def load_summary(
    directory: Path, arm: Arm, block: tuple[int, int], plumbing: bool, settings: Settings
) -> ArmData:
    root = _root(directory, arm, block, "summary", plumbing)
    want, _, _, dealers = _expected(arm)
    others = [i for i in dealers if i != pb.FOCAL_SEAT]
    n = block[1] - block[0] + 1
    data = ArmData(
        {k: np.full(n, np.nan) for k in METRICS},
        {k: {} for k in SUMMARY_CHECKS},
        recorded=root["diverged_runs"],
        diverged=set(root.get("diverged_seeds", [])),
        commits={c4c._commit(root)},
    )
    rows = _summary_rows(directory)
    for i, seed in enumerate(range(block[0], block[1] + 1)):
        where = directory / f"seed_{seed}"
        try:
            meta = pb._meta(where)
            mine = rows[seed]
            problem = pm.account_set_problem(mine, meta)
            if problem is not None or meta["seed"] != seed:
                raise InputError(problem or "run_meta.json is another seed's")
            sn.check_summary_steps(arm.name, seed, mine, meta)
            if not pl.matches_frozen(meta["config"], want):
                matches = False
            else:
                matches = True
                entries = meta.get("dealers", [])
                if [d["agent_id"] for d in entries] != [s + 1 for s in dealers]:
                    raise InputError("the dealers entries are not the dealer seats")
                floor, estimators, built = _dealer_checks(entries, seed)
                short = [] if meta["steps_requested"] == settings.steps else ["steps"]
                focal = sn._row(mine, FOCAL_AGENT, str(where))
                makers = sum(
                    sn._row(mine, a, str(where))["volume"] for a in gate._maker_agents(meta)
                )
                found = {
                    "MK4": pt.mk4_problems(meta, seed) + short,
                    "CONS-T": c4c.cons_t_problems(mine, seed),
                    "ACCT": pm.acct_problems_summary(mine, seed),
                    "DL-FLOOR": floor,
                    "DL-EST": estimators,
                }
                values = (
                    focal["final_pnl_fund"],
                    focal["edge_fund"],
                    focal["inventory_fund"],
                    focal["max_drawdown_fund"],
                    focal["mean_sq_inventory"],
                    focal["volume"] / makers if makers > 0 else math.nan,
                )
                drawn = tuple(
                    tuple(meta["config"]["seats"][s].get(k) for k in pl.DRAWN_KEYS) for s in others
                )
                commit = str(meta.get("git_commit") or "")
        except c4c.UNREADABLE as exc:
            data.problems["OUTPUT"][seed] = [f"seed {seed}: {type(exc).__name__}"]
            continue
        if not matches:  # a wrong input, not a failed run
            raise InputError(f"{where}: the config is not the arm's")
        for key, value in found.items():
            data.problems[key][seed] = value
        for key, value in zip(METRICS, values, strict=True):
            data.values[key][i] = value
        data.drawn[seed] = drawn
        data.commits.add(commit)
        if built:
            data.built.add(seed)
        if built or estimators:
            data.diverged.add(seed)
    return data


@dataclass
class FullData:
    """One full-log run (the first seeds): 4c's integrity checks, and the focal seat's fills."""

    run: c4c.EvaluateRun
    recorded: int
    adverse: tuple[float, float] = (0.0, 0.0)  # (sum s q (V_t - c_t), sum q) of seat 4
    look: list[float] = field(default_factory=list)  # by seed, over the arm's dealer seats
    built: set[int] = field(default_factory=set)  # seeds with a builder violation

    def diverged(self) -> set[int]:
        return {s for s, found in self.run.checks["DIVERGED"].items() if found}


def load_full(
    directory: Path, arm: Arm, seeds: tuple[int, int], plumbing: bool, settings: Settings
) -> FullData:
    root = _root(directory, arm, seeds, "full", plumbing)
    want, _, _, dealers = _expected(arm)
    n = seeds[1] - seeds[0] + 1
    out = FullData(
        c4c.EvaluateRun(arm.name, n, commits={c4c._commit(root)}), recorded=root["diverged_runs"]
    )
    rows = _summary_rows(directory)
    adverse = shares = 0.0
    for seed in range(seeds[0], seeds[1] + 1):
        where = directory / f"seed_{seed}"
        try:
            meta = pb._meta(where)
            matches = pl.matches_frozen(meta["config"], want)
            if matches:
                c4c._check_diverged(out.run, seed, where, meta)
                data, trades = c4c._load_eval_seed(
                    out.run, seed, where, meta, rows, dealers, settings.checks()
                )
                out.run.commits.add(str(meta.get("git_commit") or ""))
                floor, _, built = _dealer_checks(meta.get("dealers", []), seed)
                out.run.checks["DL-FLOOR"][seed] = floor  # without the builder violations
                if built:
                    out.built.add(seed)
                if arm.role == "adaptive":
                    opening = sn._opening(data.meta)
                    parts = pm.decomposition_parts(
                        pm.agent_fills(trades, FOCAL_AGENT),
                        pm.v_path(opening, data.market["fundamental"]),
                        data.market["reference_price"],
                        opening,
                    )
                    adverse += parts.adverse
                    shares += parts.den
        except c4c.UNREADABLE as exc:
            out.run.damaged[seed] = type(exc).__name__
            continue
        if not matches:
            raise InputError(f"{where}: the config is not the arm's")
    out.adverse = (adverse, shares)
    out.look = [s.look for s in out.run.stats.values()]
    return out


def _full_equals_summary(full: Path, summary: Path) -> dict[str, list[str]]:
    """By seed, where the full-log run's summary.csv is not the start of the summary-log run's."""
    try:
        want = (full / "summary.csv").read_bytes().splitlines(keepends=True)
        with (summary / "summary.csv").open("rb") as handle:
            got = list(itertools.islice(handle, len(want)))
    except OSError:
        return {"all": ["summary.csv is unreadable"]}
    bad: dict[str, list[str]] = {}
    for line, other in itertools.zip_longest(want, got):
        if line != other:
            bad[(line or b"").split(b",")[0].decode("utf-8", "replace")] = ["rows differ"]
    return bad


# --------------------------------------------------------------------------------------
# Integrity
# --------------------------------------------------------------------------------------


def _item(id_: str, config: str, by_seed: Mapping[Any, list[str]], n: int) -> dict[str, str]:
    """One item, counts only: no value of a failed check is printed or written."""
    found = c4c._seed_item(id_, config, _CHECK_TEXT[id_], by_seed, n, True)
    return {
        "id": found.id,
        "config": found.config,
        "statistic": found.statistic,
        "status": found.status,
        "note": found.note,
    }


def _arm_items(arm: Arm, summary: ArmData, full: FullData, directory: Path) -> list[dict[str, str]]:
    n = summary.values["pnl_fund"].size
    items = [_item(i, f"{arm.name} summary", summary.problems[i], n) for i in SUMMARY_CHECKS]
    run = full.run
    label = f"{arm.name} full"
    items.append(_item("OUTPUT", label, {s: [w] for s, w in run.damaged.items()}, run.n_block))
    for id_ in c4c.CHECK_IDS:
        if id_ == "DIVERGED" or (id_ == "PAR" and not run.has_parents):
            continue
        items.append(_item(id_, label, run.checks[id_], len(run.seeds)))
    items.append(
        _item(
            "FULL-EQ",
            arm.name,
            _full_equals_summary(directory / "full", directory / "summary"),
            run.n_block,
        )
    )
    recomputed = full.diverged()
    disagree: dict[str, list[str]] = {}
    if len(recomputed) != full.recorded:
        disagree["full"] = [f"recorded {full.recorded}, recomputed {len(recomputed)}"]
    if len(recomputed | summary.diverged) > summary.recorded:
        disagree["summary"] = ["more diverged seeds than the summary run recorded"]
    items.append(_item("DIVERGED-AGREE", arm.name, disagree, 2))
    return items


def _pair_item(name: str, mine: Sequence[ArmData], n: int) -> dict[str, str]:
    bad = {}
    for seed, drawn in mine[0].drawn.items():
        if any(d.drawn.get(seed, drawn) != drawn for d in mine[1:]):
            bad[seed] = [f"seed {seed}: not paired"]
    return _item("PAIR", f"cell {name}", bad, n)


# --------------------------------------------------------------------------------------
# Too-good triggers
# --------------------------------------------------------------------------------------


def trigger_b_bands(adaptive: float, rival: float) -> dict[str, str]:
    """Is each arm's mean E in cell A inside its release band? pass or fail, never a number."""
    means = {"adaptive": adaptive, "rival": rival}
    return {
        role: "pass" if low <= means[role] <= high else "fail"
        for role, (low, high) in TRIGGER_B_BANDS.items()
    }


def _by_role(arms: Mapping[str, Arm], cell: str, role: str) -> str:
    return next(n for n, a in arms.items() if a.cell == cell and a.role == role)


def too_good(
    arms: Mapping[str, Arm],
    summaries: Mapping[str, ArmData],
    fulls: Mapping[str, FullData],
    settings: Settings,
) -> list[str]:
    """LOOK (4c's statistic, on each cell's adaptive arm) and the triggers: the names of those that
    fired; what cannot be computed fires."""
    fired = []
    for cell in CELLS:
        b = pm.mean_ci(
            np.array(fulls[_by_role(arms, cell, "adaptive")].look),
            level=pm.bonferroni_level(LOOK_FAMILY),
            n_resamples=settings.n_resamples,
        )
        if b.unevaluable or not b.low <= 0.0 <= b.high:
            fired.append(f"LOOK cell {cell}")
    for name, arm in arms.items():
        if arm.role == "descriptive":
            continue
        b = pm.mean_ci(
            summaries[name].values["inventory_fund"],
            level=pm.bonferroni_level(HEADLINE_ARMS),
            n_resamples=settings.n_resamples,
        )
        if b.unevaluable or not b.low <= 0.0 <= b.high:
            fired.append(f"(a) {name}")
    for cell in CELLS:
        a, r = (_by_role(arms, cell, role) for role in ("adaptive", "rival"))
        if not np.mean(summaries[a].values["E"] - summaries[r].values["E"]) <= TOO_GOOD_E:
            fired.append(f"(b) cell {cell}")
    for cell in CELLS:
        adverse, shares = fulls[_by_role(arms, cell, "adaptive")].adverse
        if not (shares > 0 and adverse / shares < 0.0):
            fired.append(f"(c) cell {cell}")
    return fired


# --------------------------------------------------------------------------------------
# Reading
# --------------------------------------------------------------------------------------


def _sharpe(x: np.ndarray) -> float:
    try:
        return metrics.sharpe_across_seeds(x)
    except ValueError:  # every value the same: a dropped resample
        return math.nan


def headline(a: np.ndarray, r: np.ndarray, *, n_resamples: int) -> dict[str, Any]:
    """The 95% and 98.75% intervals of the paired difference ``a - r``."""
    return {
        key: pt._interval(pm.mean_diff_ci(a, r, level=level, n_resamples=n_resamples))
        for key, level in (("diff_95", pm.BOOTSTRAP_LEVEL), ("diff_98_75", HEADLINE_LEVEL))
    }


def _compare(
    a: np.ndarray, r: np.ndarray, statistic: Callable[[np.ndarray], float], n_resamples: int
) -> dict[str, Any]:
    """Each arm's statistic and their difference, recomputed inside each resample of seeds."""
    keep = np.isfinite(a) & np.isfinite(r)  # a volume share needs maker volume
    a, r = a[keep], r[keep]

    def boot(arrays, fn):
        return pt._interval(pm.cluster_bootstrap(arrays, fn, n_resamples=n_resamples))

    return {
        "adaptive": boot([a], statistic),
        "rival": boot([r], statistic),
        "difference": boot([a, r], lambda x, y: statistic(x) - statistic(y)),
        "seeds": int(a.size),
    }


def _metric_rows(a: ArmData, r: ArmData, settings: Settings) -> dict[str, Any]:
    rows = {
        key: _compare(a.values[key], r.values[key], np.mean, settings.n_resamples)
        for key in ("E", "pnl_fund", "max_drawdown", "mean_sq_inventory", "volume_share")
    }
    rows["sharpe"] = _compare(
        a.values["pnl_fund"], r.values["pnl_fund"], _sharpe, settings.n_resamples
    )
    return rows


def sentence(
    cell: str,
    rival_width: int,
    diff: Mapping[str, float],
    means: tuple[float, float],
    diverged: tuple[int, int] = (0, 0),
) -> str:
    """The plan's wording, from the 98.75% interval of adaptive minus fixed, with the two arms'
    own means (adaptive, fixed): "earned more" can mean "lost less". Then the diverged runs of
    the two arms, where there are any."""
    info = CELLS[cell]
    name = f"cell {cell} ({info.field} field, {info.regime} regime)"
    estimate, low, high = diff["estimate"], diff["low"], diff["high"]
    own = f"; mean per run: adaptive {pl._num(means[0])}, fixed {pl._num(means[1])}"
    rival = "best fixed width"
    note = f" ({rival_width}, close to not quoting)" if rival_width in pb.NOT_QUOTING_WIDTHS else ""
    if any(diverged):
        own += f" (diverged runs kept: adaptive {diverged[0]}, fixed {diverged[1]})"
    if cell == "D":
        own += CELL_D_NOTE
    if low > 0.0:
        word = "more"
    elif high < 0.0:
        word, estimate, low, high = "less", -estimate, -high, -low
    else:
        against = f" against the {rival}{note}" if note else ""
        return f"In {name}: no difference shown{against}{own}"
    return (
        f"In {name}, the frozen adaptive maker earned {word} than the {rival} on the "
        f"grid{note}, by {pl._num(estimate)} [{pl._num(low)}, {pl._num(high)}]{own}"
    )


def read_cell(
    cell: str, rival_width: int, a: ArmData, r: ArmData, block: tuple[int, int], settings: Settings
) -> dict[str, Any]:
    pnl = [a.values["pnl_fund"], r.values["pnl_fund"]]
    whole = headline(*pnl, n_resamples=settings.n_resamples)
    named = a.diverged | r.diverged
    if len(a.diverged) < a.recorded or len(r.diverged) < r.recorded:
        without = None  # not every diverged seed is known
    elif not named:
        without = whole
    else:
        keep = ~np.isin(np.arange(block[0], block[1] + 1), sorted(named))
        without = headline(*(x[keep] for x in pnl), n_resamples=settings.n_resamples)
    return {
        "regime": CELLS[cell].regime,
        "field": CELLS[cell].field,
        "rival_width": rival_width,
        "rival_edge_of_grid": rival_width in pb.EDGE_WIDTHS,
        "rival_close_to_not_quoting": rival_width in pb.NOT_QUOTING_WIDTHS,
        "n": int(pnl[0].size),
        "sentence": sentence(
            cell,
            rival_width,
            whole["diff_98_75"],
            (float(np.mean(pnl[0])), float(np.mean(pnl[1]))),
            (a.recorded, r.recorded),
        ),
        "pnl_fund": whole,
        "diverged": {"adaptive": a.recorded, "rival": r.recorded, "without": without},
        "metrics": _metric_rows(a, r, settings),
    }


def _holds(cells: Mapping[str, Any]) -> dict[str, str | None]:
    """What the adaptive maker earned in both cells of a field, "more" or "less" than the fixed
    width, where both 98.75% intervals exclude 0 on that side; None otherwise."""
    out = {}
    for name in ("fixed", "learned"):
        bounds = [c["pnl_fund"]["diff_98_75"] for c in cells.values() if c["field"] == name]
        out[name] = (
            "more"
            if all(b["low"] > 0.0 for b in bounds)
            else ("less" if all(b["high"] < 0.0 for b in bounds) else None)
        )
    return out


# --------------------------------------------------------------------------------------
# Rendering
# --------------------------------------------------------------------------------------


def _ci(i: Mapping[str, float]) -> str:
    estimate, low, high = (math.nan if i[k] is None else i[k] for k in ("estimate", "low", "high"))
    return f"{pl._num(estimate)} [{pl._num(low)}, {pl._num(high)}]"


def _metric_table(rows: Sequence[tuple[str, str, Mapping[str, Any]]], n: int) -> list[str]:
    return pl._table(
        ["cell", "metric (95%)", "adaptive", "fixed", "adaptive minus fixed"],
        [
            [
                cell,
                key if m["seeds"] == n else f"{key} ({m['seeds']} of {n} seeds)",
                _ci(m["adaptive"]),
                _ci(m["rival"]),
                _ci(m["difference"]),
            ]
            for cell, key, m in rows
        ],
    )


def report_markdown(report: Mapping[str, Any]) -> str:
    low, high, n = report["seeds"]
    lines = [f"# Phase 6 headline test (n = {n} seeds)", ""]
    if report["plumbing"]:
        lines += ["**PLUMBING RUN: not a result.**", ""]
    if report["release"] is not None:
        held = ", ".join(report["held_for_advisor"])
        flagged = f"{c4e.LOOK_RELEASED}. " if "LOOK" in held else ""
        lines += [f"{flagged}Held for the advisor ({held}); released: {report['release']}", ""]
    cells = report["cells"]
    lines += [c["sentence"] for c in cells.values()]
    lines += [""]
    for name, holds in report["holds_in_both_markets"].items():
        lines.append(
            f"{name} field: nothing holds in both markets."
            if holds is None
            else f"{name} field: the adaptive maker earned {holds} than the fixed width in both "
            "markets."
        )
    rows = []
    for name, c in cells.items():
        d = c["diverged"]
        notes = [f"diverged runs: adaptive {d['adaptive']}, fixed {d['rival']}"]
        if c["rival_edge_of_grid"]:
            notes.append("the fixed width is at the edge of the grid")
        if c["rival_close_to_not_quoting"]:
            notes.append("the fixed width is close to not quoting")
        without = d["without"]
        rows.append(
            [
                name,
                str(c["rival_width"]),
                _ci(c["pnl_fund"]["diff_95"]),
                _ci(c["pnl_fund"]["diff_98_75"]),
                "cannot be computed: not every diverged seed is named"
                if without is None
                else f"{_ci(without['diff_95'])}; {_ci(without['diff_98_75'])}",
                "; ".join(notes),
            ]
        )
    lines += ["", "## Headline: pnl_fund, adaptive minus fixed, paired by seed", ""]
    lines += pl._table(
        ["cell", "fixed width", "95%", "98.75%", "without diverged seeds (95%; 98.75%)", "notes"],
        rows,
    )
    lines += ["", "## Also reported", "", "These rows are descriptive, not findings.", ""]
    lines += _metric_table(
        [(name, key, m) for name, c in cells.items() for key, m in c["metrics"].items()], n
    )
    lines += ["", "## Descriptive arms (outside the four-cell family)", ""]
    lines += _metric_table(
        [
            (f"{d['cell']}, fixed at {d['width']}", key, m)
            for d in report["descriptive"].values()
            for key, m in d["metrics"].items()
        ],
        n,
    )
    lines += ["", "Diverged runs: " + ", ".join(
        f"{name} {d['diverged']}" for name, d in report["descriptive"].items()
    )]  # fmt: skip
    lines += ["", "## Stated with every result", "", *(f"- {s}" for s in STATEMENTS)]
    lines += [
        "",
        f"- seeds: {low}..{high} ({n})",
        *(f"- {k}: {report[k]}" for k in ("git_commit", "plan_sha256", "arms_sha256")),
    ]
    return "\n".join(lines) + "\n"


# --------------------------------------------------------------------------------------
# analyze
# --------------------------------------------------------------------------------------


def _write(path: Path, text: str) -> None:
    path.write_text(text, encoding="utf-8", newline="\n")


def analyze(
    run_dir: str | Path,
    out: str | Path,
    *,
    plumbing: bool = False,
    release: str | None = None,
    held_run: str | Path | None = None,
    settings: Settings = REAL,
) -> int:
    """In the plan's order: integrity (a failure voids, and nothing is read), the too-good
    triggers and builder violations (any one holds the reading), the reading. Outside plumbing
    the analysis code and the seed manifest must be as committed."""
    run_dir, out = Path(run_dir).resolve(), Path(out)
    if release is not None and not release.strip():
        raise InputError("--release needs the recorded reason")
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
    if tree.returncode != 0 and not plumbing:
        raise InputError(f"git cannot name the python tree of {repo}'s HEAD")
    path = run_dir / "run.json"
    record = c4c._object(c4c._read(path), path)
    c4c._expect(record, "plumbing", plumbing, path)
    arms = load_arms(record.get("arms"), settings)
    low, high = record["seeds"]
    block = (low, high)
    if plumbing:
        _plumbing_block(f"{low}..{high}")
    elif block != manifest_test_block(settings):
        raise InputError(f"{path}: seeds {low}..{high} are not the test interval of {SEEDS_FILE}")
    first = (low, min(high, low + settings.full_seeds - 1))

    summaries: dict[str, ArmData] = {}
    fulls: dict[str, FullData] = {}
    items: list[dict[str, str]] = []
    commits = {str(record["git_commit"])}
    for name, arm in arms.items():
        directory = run_dir / name
        summaries[name] = load_summary(directory / "summary", arm, block, plumbing, settings)
        fulls[name] = load_full(directory / "full", arm, first, plumbing, settings)
        items += _arm_items(arm, summaries[name], fulls[name], directory)
        commits |= summaries[name].commits | fulls[name].run.commits
        fulls[name].run.summaries.clear()  # read: only the checks and numbers are kept
        fulls[name].run.thin.clear()
        fulls[name].run.stats.clear()
    for cell in CELLS:
        mine = [summaries[n] for n, a in arms.items() if a.cell == cell]
        items.append(_pair_item(cell, mine, high - low + 1))
    commit = _one_commit(commits, plumbing)

    void = any(i["status"] != "pass" for i in items)
    held = [] if void else too_good(arms, summaries, fulls, settings)
    if not void:
        held += [f"builder violation {a}" for a in arms if summaries[a].built | fulls[a].built]
    bands = None
    if "(b) cell A" in held:
        bands = trigger_b_bands(
            *(
                float(np.mean(summaries[_by_role(arms, "A", role)].values["E"]))
                for role in ("adaptive", "rival")
            )
        )
    head = {
        "plumbing": plumbing,
        "seeds": [low, high, high - low + 1],
        "git_commit": commit,
        "plan_sha256": record["plan_sha256"],
        "arms_sha256": record["arms_sha256"],
        "release": release,
        "python_tree": tree.stdout.strip() if tree.returncode == 0 else "unknown",
    }
    out.mkdir(parents=True)
    integrity = {
        **head,
        "head_commit": head_commit,
        "void": void,
        "held_for_advisor": held,
        "trigger_b_bands": bands,
        "items": items,
    }
    _write(out / "integrity.json", pt.report_json(integrity))
    failed = [i for i in items if i["status"] != "pass"]
    print(f"integrity: {len(items) - len(failed)} of {len(items)} items pass")
    for i in failed:
        print(f"integrity {i['id']} [{i['config']}]: {i['status']} ({i['note']})")
    if held_run is not None:
        c4e._check_held_run(Path(held_run), out)
    if void:
        print("VOID: an integrity item failed; no trigger and no number was computed")
        return EXIT_VOID
    if held and release is None:
        print(f"HELD for the advisor before any reading: {', '.join(held)}")
        if bands is not None:
            print(
                "(b) cell A release bands on mean E: "
                + ", ".join(f"{role} {word}" for role, word in bands.items())
            )
        print(
            "nothing else was computed or written; to continue, pass --release with the recorded "
            "reason, --held-run with this output directory, and a new --out"
        )
        return EXIT_HELD

    cells = {}
    for cell in CELLS:
        a, r = (_by_role(arms, cell, role) for role in ("adaptive", "rival"))
        cells[cell] = read_cell(cell, arms[r].swap, summaries[a], summaries[r], block, settings)
    descriptive = {}
    for name, arm in arms.items():
        if arm.role != "descriptive":
            continue
        a = summaries[_by_role(arms, arm.cell, "adaptive")]
        descriptive[name] = {
            "cell": arm.cell,
            "width": arm.swap,
            "diverged": summaries[name].recorded,
            "metrics": _metric_rows(a, summaries[name], settings),
        }
    report = {
        **head,
        "held_for_advisor": held,
        "cells": cells,
        "holds_in_both_markets": _holds(cells),
        "descriptive": descriptive,
        "statements": list(STATEMENTS),
    }
    text = report_markdown(report)
    _write(out / "report.md", text)
    _write(out / "report.json", pt.report_json(report))
    sys.stdout.write(text)
    return 0


# --------------------------------------------------------------------------------------
# power and combine
# --------------------------------------------------------------------------------------


def n_power(sd: float) -> float:
    return (1.96 * sd / TARGET_HALF_WIDTH) ** 2 * 1.1


def number_of_seeds(powers: Sequence[float]) -> int:
    """max(200, the largest n_power), up to a multiple of 100, capped at 50,000."""
    return min(MAX_SEEDS, math.ceil(max(MIN_SEEDS, *powers) / 100) * 100)


def power(
    runner: str | Path,
    arms_file: str | Path,
    cell: str,
    out: str | Path,
    *,
    plumbing: bool = False,
    seeds: str | None = None,
    threads: int = 6,
    settings: Settings = REAL,
    launcher: meas.Launcher = meas.default_launcher,
) -> str:
    """One cell's power file. It holds the sd of the paired pnl_fund difference and no other
    statistic; the runs, which hold every payoff, are deleted."""
    out = Path(out).resolve()
    arms, arms_sha = _read_arms(Path(arms_file).resolve(), settings)
    if plumbing:
        block = _plumbing_block(seeds)
    else:
        if seeds is not None:
            raise InputError("the power run's seeds are fixed; --seeds is for --plumbing")
        block = settings.power_seeds
        seedrange.check_mode_range(
            "evaluate", block[0], block[1] - block[0] + 1, _manifest(settings)
        )
    pair = [arms[_by_role(arms, cell, role)] for role in ("adaptive", "rival")]
    runner = _prepare(runner, pair, out, threads)
    commit = pl._runner_commit(str(runner), launcher, allow_dirty=plumbing)

    out.parent.mkdir(parents=True, exist_ok=True)
    values, loaded = [], []
    with tempfile.TemporaryDirectory(dir=out.parent, prefix="phase6_power_") as tmp:
        for arm in pair:
            directory = Path(tmp) / arm.name
            cmd = _command(runner, arm, block, "summary", directory, threads, plumbing)
            _launch(launcher, cmd, (0, RUNNER_DIVERGED))  # a diverged seed stays in
            data = load_summary(directory, arm, block, plumbing, settings)
            bad = sorted({s for by_seed in data.problems.values() for s, v in by_seed.items() if v})
            if bad:
                raise InputError(f"{arm.name}: integrity failure on {len(bad)} seed(s): {bad[:5]}")
            _one_commit(data.commits | {commit}, plumbing)
            values.append(data.values["pnl_fund"])
            loaded.append(data)
    if _pair_item(cell, loaded, values[0].size)["status"] != "pass":
        raise InputError(f"cell {cell}: integrity failure: the two arms are not paired")
    sd = float(np.std(values[0] - values[1], ddof=1))
    doc = {
        "cell": cell,
        "sd": sd,
        "n_power": n_power(sd),
        "provenance": {
            "plumbing": plumbing,
            "seeds": list(block),
            "git_commit": commit,
            "config_hash": pair[0].config_hash,
            "learn_hash": pair[0].learn_hash,
            "mixes_hash": pair[0].mixes_hash,
            "swap": pair[1].swap,
            "arms_sha256": arms_sha,
        },
    }
    text = json.dumps(doc, indent=2) + "\n"
    _write(out, text)
    return text


def combine(files: Sequence[str | Path], *, settings: Settings = REAL) -> dict[str, Any]:
    """n from the four cells' power files."""
    docs = [c4c._object(c4c._read(Path(f)), Path(f)) for f in files]
    try:
        by_cell = {d["cell"]: d for d in docs}
        if len(docs) != len(CELLS) or set(by_cell) != set(CELLS):
            raise InputError(
                f"--power needs one file of each cell, got {[d['cell'] for d in docs]}"
            )
        provenance = [d["provenance"] for d in docs]
        same = {(p["plumbing"], p["git_commit"], p["arms_sha256"]) for p in provenance}
        if len(same) != 1:
            raise InputError(
                f"the power files differ in plumbing, build or arms file: {sorted(same)}"
            )
        plumbing = provenance[0]["plumbing"]
        if not plumbing and any(tuple(p["seeds"]) != settings.power_seeds for p in provenance):
            raise InputError(f"a power file is not of seeds {list(settings.power_seeds)}")
        sds = {cell: float(by_cell[cell]["sd"]) for cell in CELLS}
    except (KeyError, TypeError) as exc:
        raise InputError(f"not a power file: {exc!r}") from None
    if not all(math.isfinite(sd) and sd >= 0.0 for sd in sds.values()):
        raise InputError("a power file's sd is not a finite number >= 0")
    powers = {cell: n_power(sd) for cell, sd in sds.items()}
    n = number_of_seeds(list(powers.values()))
    return {
        "plumbing": plumbing,
        "git_commit": provenance[0]["git_commit"],
        "sd": sds,
        "n_power": powers,
        "n": n,
        "test_interval": [TEST_STARTS[0], TEST_STARTS[0] + n - 1],
    }


# --------------------------------------------------------------------------------------
# compare
# --------------------------------------------------------------------------------------


def _parses(path: Path) -> bool:
    try:
        json.loads(path.read_bytes())
    except ValueError:
        return False
    return True


def _repeats(directory: Path, other: Path) -> bool:
    names = sorted(p.name for p in directory.iterdir())
    return names == sorted(p.name for p in other.iterdir()) and all(
        filecmp.cmp(directory / name, other / name, shallow=False) for name in names
    )


def compare(first: str | Path, second: str | Path) -> int:
    """Every seed directory that an interrupted run finished (its run_meta.json, which the runner
    writes last, parses) against the same one of the rerun, byte for byte: a seed's files hold no
    wall time. Counts only, never a value. 0 when all are identical, 1 otherwise."""
    first, second = Path(first), Path(second)
    records = [c4c._object(c4c._read(d / "run.json"), d / "run.json") for d in (first, second)]
    keys = ("plumbing", "seeds", "full_seeds", "arms")
    if any(records[0].get(k) != records[1].get(k) for k in keys):
        raise InputError("the two run directories are not of the same arms and seeds")
    same = different = missing = 0
    for meta in first.glob("*/*/seed_*/run_meta.json"):
        if not _parses(meta):
            continue
        other = second / meta.parent.relative_to(first)
        if not other.is_dir():
            missing += 1
        elif _repeats(meta.parent, other):
            same += 1
        else:
            different += 1
    total = same + different + missing
    if total == 0:
        raise InputError(f"{first} holds no finished seed directory")
    print(
        f"seed directories complete in the first run: {total}; identical in the second: {same}; "
        f"different: {different}; missing: {missing}"
    )
    return 0 if same == total else 1


# --------------------------------------------------------------------------------------
# Command line (nothing runs on import)
# --------------------------------------------------------------------------------------


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="phase6_headline", description=__doc__.split("\n")[0])
    sub = parser.add_subparsers(dest="command", required=True)
    one = sub.add_parser("power", help="the sd of one cell's paired difference, and nothing else")
    one.add_argument("--cell", required=True, choices=list(CELLS))
    one.add_argument("--out", required=True, help="a new .json file")
    every = sub.add_parser("run", help="every arm on the test interval")
    every.add_argument("--out", required=True, help="a new directory")
    for command in (one, every):
        command.add_argument("--runner", required=True)
        command.add_argument("--arms", required=True, help="the arms file")
        command.add_argument("--threads", type=int, default=6)
        command.add_argument("--seeds", help="a..b, --plumbing only")
    number = sub.add_parser("combine", help="n from the four power files")
    number.add_argument("--power", required=True, nargs="+")
    number.add_argument("--out", help="a .json file")
    analysis = sub.add_parser("analyze", help="integrity, triggers, reading")
    analysis.add_argument("--dir", required=True)
    analysis.add_argument("--out", required=True, help="a new directory")
    analysis.add_argument("--release", help="the recorded reason that releases a held reading")
    analysis.add_argument("--held-run", help="the held run's --out, with --release")
    again = sub.add_parser("compare", help="an interrupted run against its rerun, counts only")
    again.add_argument("--first", required=True, help="the interrupted run's directory")
    again.add_argument("--second", required=True, help="the rerun's directory")
    for command in (one, every, analysis):
        command.add_argument("--plumbing", action="store_true", help="seeds 1600-1699 only")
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
        if args.command == "analyze":
            return analyze(
                args.dir,
                args.out,
                plumbing=args.plumbing,
                release=args.release,
                held_run=args.held_run,
                settings=settings,
            )
        if args.command == "compare":
            return compare(args.first, args.second)
        if args.command == "combine":
            text = json.dumps(combine(args.power, settings=settings), indent=2) + "\n"
            if args.out:
                _write(Path(args.out), text)
            sys.stdout.write(text)
            return 0
        common = {
            "plumbing": args.plumbing,
            "seeds": args.seeds,
            "threads": args.threads,
            "settings": settings,
            "launcher": launcher,
        }
        if args.command == "power":
            sys.stdout.write(power(args.runner, args.arms, args.cell, args.out, **common))
        else:
            run_arms(args.runner, args.arms, args.out, **common)
    except (InputError, ValueError) as exc:  # SeedRangeError is a ValueError
        print(f"error: {exc}", file=sys.stderr)
        return EXIT_REFUSED
    except Exception as exc:  # no message: it could quote a payoff
        print(f"internal error: {type(exc).__name__}", file=sys.stderr)
        return EXIT_DEFECT
    return 0


if __name__ == "__main__":
    sys.exit(main())
