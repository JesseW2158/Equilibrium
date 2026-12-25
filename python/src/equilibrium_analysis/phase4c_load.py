"""Phase 4c loading and integrity: the runner's learn, evaluate and deviations outputs
(``apps/runner/modes.cpp``, ``mode_files.cpp``, ``output.cpp``, ``quote_log.cpp``), the input
refusals and the zero-tolerance integrity items (ADR-011 s7, the draft thresholds file).

Two kinds of failure are kept apart. A wrong or incomplete input (hash, commit, seed block, steps,
a missing top-level file) is a ``Refusal``: nothing is computed. Damaged or unclean output of a
run that reported success (a missing seed, a halt, a non-zero count) is an integrity failure: it
is returned as items that void the attempt, and everything that can be computed still is.
"""

from __future__ import annotations

import csv
import dataclasses
import hashlib
import json
import math
import subprocess
import time
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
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
from equilibrium_analysis import seeds as seedrange
from equilibrium_analysis.phase2_sanity import InputError

REPO = Path(__file__).resolve().parents[3]
THRESHOLDS = ".10x/sanity/phase-4c-thresholds.md"
DEALER_TYPE = gate.DEALER_TYPE
FIXED_MAKER_TYPE = "fixed_spread_maker"
ANALYSIS_PATHS = ("python", "configs/seeds.json")  # what must be as committed in an attempt
QUOTES_HEADER = ["step", "agent", "bid", "ask", "inventory_before_act"]
INTEGRITY_KEYS = ("maker_marketable", "rejected_orders", "rejected_cancels")
DEVIATION_KEYS = ("edge", "pnl_fund", "edge_eta_b", "pnl_fund_eta_b")
UNREADABLE = gate.UNREADABLE + (TypeError, AttributeError, OverflowError, csv.Error)


class Refusal(InputError):
    """An input the analysis refuses before computing anything. The message holds no result."""


@dataclass(frozen=True)
class Settings:
    """The real values by default; overriding is for unit tests only."""

    steps: int = c.STEPS
    window: tuple[int, int] = c.WINDOW
    blocks: Mapping[str, tuple[int, int]] = field(default_factory=lambda: dict(c.ATTEMPT_BLOCKS))
    rehearsal_block: tuple[int, int] = c.REHEARSAL_BLOCK
    n_resamples: int = pm.BOOTSTRAP_RESAMPLES
    min_eligible: int = c.MIN_ELIGIBLE
    delta: float = c.DELTA
    too_good_edge: float = c.TOO_GOOD_EDGE
    repo: Path = REPO
    manifest: seedrange.SeedManifest | None = None  # None: configs/seeds.json

    def p3(self) -> p3.Settings:
        return dataclasses.replace(
            gate.scaled_settings(self.steps).p3(),
            window_full=self.window,
            n_resamples=self.n_resamples,
        )


REAL = Settings()


def fnv1a64(data: bytes) -> str:
    """FNV-1a 64 as 16 hex digits, the runner's hash of files and configs."""
    h = 0xCBF29CE484222325
    for byte in data:
        h = ((h ^ byte) * 0x100000001B3) & 0xFFFFFFFFFFFFFFFF
    return f"{h:016x}"


def _git(repo: Path, *args: str) -> subprocess.CompletedProcess:
    try:
        return subprocess.run(
            ["git", "-C", str(repo), *args], capture_output=True, text=True, check=False
        )
    except OSError as exc:
        raise Refusal(f"cannot run git: {exc}") from None


def git_head(repo: Path, *, required: bool = False) -> str:
    """HEAD's hash; where git cannot say, "unknown", or a refusal when ``required``."""
    done = _git(repo, "rev-parse", "HEAD")
    if done.returncode == 0:
        return done.stdout.strip()
    if required:
        raise Refusal(f"git cannot name the HEAD commit of {repo}")
    return "unknown"


def uncommitted(repo: Path, path: str) -> str | None:
    """Why ``path`` (a file or directory from the root of ``repo``) is not as committed, or
    None."""
    if _git(repo, "ls-files", "--error-unmatch", "--", path).returncode != 0:
        return "is not committed"
    status = _git(repo, "status", "--porcelain", "--", path)
    if status.returncode != 0 or status.stdout.strip():
        return "has uncommitted changes"
    return None


def check_analysis_commit(repo: Path, commit: str) -> tuple[str, str]:
    """(the full hash of ``commit``, HEAD), after checking that the analysis running is that
    commit's: ``python/`` and the seed manifest are as committed, and HEAD's ``python/`` is the
    named commit's. HEAD itself may have moved (the predictions are committed after it)."""
    head = git_head(repo, required=True)
    for path in ANALYSIS_PATHS:
        problem = uncommitted(repo, path)
        if problem is not None:
            raise Refusal(f"{path} {problem}: the analysis must be the committed one")
    named = _git(repo, "rev-parse", "--verify", "--quiet", f"{commit}^{{commit}}")
    if named.returncode != 0:
        raise Refusal(f"--expect-analysis-commit: {commit} is not a commit of {repo}")
    full = named.stdout.strip()
    trees = [_git(repo, "rev-parse", "--verify", f"{rev}:python") for rev in ("HEAD", full)]
    if any(t.returncode != 0 for t in trees) or trees[0].stdout != trees[1].stdout:
        raise Refusal(f"python/ at HEAD is not the python/ of the analysis commit {full}")
    return full, head


@dataclass(frozen=True)
class Thresholds:
    path: str
    sha256: str
    fnv: str


def check_thresholds(settings: Settings) -> Thresholds:
    """The thresholds file exists, is committed and is unmodified."""
    path = Path(settings.repo) / THRESHOLDS
    try:
        raw = path.read_bytes()
    except OSError:
        raise Refusal(f"the thresholds file {path} is missing") from None
    problem = uncommitted(settings.repo, THRESHOLDS)
    if problem is not None:
        raise Refusal(f"the thresholds file {path} {problem}")
    return Thresholds(str(path), hashlib.sha256(raw).hexdigest(), fnv1a64(raw))


# --------------------------------------------------------------------------------------
# Reading whole input files
# --------------------------------------------------------------------------------------


def _read(path: Path) -> bytes:
    try:
        return Path(path).read_bytes()
    except OSError:
        raise Refusal(f"incomplete input: cannot read {path}") from None


def _object(raw: bytes, path: Path) -> dict[str, Any]:
    try:
        doc = json.loads(raw.decode("utf-8"))
    except ValueError:
        doc = None
    if not isinstance(doc, dict):
        raise Refusal(f"incomplete input: {path} is not a JSON object")
    return doc


def _expect(doc: Mapping[str, Any], key: str, want: Any, where: Any) -> None:
    got = doc.get(key)
    if type(got) is not type(want) or got != want:
        raise Refusal(f"{where}: {key} is not the expected {want!r}")


def _finite_array(value: Any, shape: tuple[int, ...]) -> np.ndarray | None:
    try:
        out = np.array(value, dtype=float)
    except (TypeError, ValueError):
        return None
    return out if out.shape == shape and np.all(np.isfinite(out)) else None


def _profile(value: Any, n: int) -> list[int] | None:
    if not isinstance(value, list) or len(value) != n:
        return None
    ok = all(type(k) is int and 0 <= k < c.NUM_STRATEGIES for k in value)
    return value if ok else None


# --------------------------------------------------------------------------------------
# Learning runs (final.json and episodes.jsonl are also the synthetic rehearsal inputs)
# --------------------------------------------------------------------------------------


@dataclass
class LearningRun:
    pop: str
    seats: list[int]
    estimator: str
    scale: float
    mixes: np.ndarray  # [learner, 12], the average mixes normalised to sum 1, as the runner does
    final: dict[str, Any]
    final_hash: str
    episodes_hash: str = ""
    profiles: np.ndarray | None = None  # [episode, learner]
    voided: np.ndarray | None = None  # [episode]
    u: np.ndarray | None = None  # [episode, learner, 12], unscaled, the run's estimator
    mixes_in_force: np.ndarray | None = None  # [episode, learner, 12]
    commits: set[str] = field(default_factory=set)
    problems: list[str] = field(default_factory=list)  # integrity


PROVENANCE_KEYS = (
    "learning_seats",
    "config_hash",
    "learn_hash",
    "learning_seed",
    "scale",
    "estimator",
    "episodes_requested",
)


def load_mixes(path: Path, pop: str, config_hash: str, learn_hash: str, *, synthetic: bool):
    """final.json: complete, with the expected hashes and the population's learner count."""
    raw = _read(path)
    doc = _object(raw, path)
    if doc.get("complete") is not True:
        raise Refusal(f"incomplete input: {path} does not carry complete = true")
    if any(k not in doc for k in (*PROVENANCE_KEYS, "git_commit", "average_mixes")):
        raise Refusal(f"incomplete input: {path} lacks keys")
    if bool(doc.get("synthetic", False)) != synthetic:
        raise Refusal(
            f"{path}: --rehearsal reads only inputs marked synthetic"
            if synthetic
            else f"{path}: the input is marked synthetic: only --rehearsal reads it"
        )
    _expect(doc, "config_hash", config_hash, path)
    _expect(doc, "learn_hash", learn_hash, path)
    seats = doc["learning_seats"]
    if not isinstance(seats, list) or len(seats) != c.LEARNERS[pop]:
        raise Refusal(f"{path}: {pop} needs {c.LEARNERS[pop]} learning seats")
    scale = doc["scale"]
    if type(scale) not in (int, float) or not scale > 0:
        raise Refusal(f"{path}: scale is not a positive number")
    if doc["estimator"] not in c.LEARNER_PAYOFF_KEYS:
        raise Refusal(f"{path}: unknown estimator")
    mixes = _finite_array(doc["average_mixes"], (len(seats), c.NUM_STRATEGIES))
    if mixes is None or (mixes < 0).any() or not (mixes.sum(axis=1) > 0).all():
        raise Refusal(f"{path}: average_mixes needs one mix of 12 weights per learner")
    mixes = mixes / mixes.sum(axis=1, keepdims=True)
    return LearningRun(
        pop, seats, doc["estimator"], float(scale), mixes, doc, fnv1a64(raw),
        commits={_commit(doc)},
    )  # fmt: skip


def load_episodes(path: Path, run: LearningRun) -> None:
    """episodes.jsonl into ``run``: as many episode lines as the header requests."""
    raw = _read(path)
    lines = raw.split(b"\n")
    if lines and lines[-1] == b"":
        lines.pop()
    if not lines:
        raise Refusal(f"incomplete input: {path} is empty")
    header = _object(lines[0], path)
    for key in PROVENANCE_KEYS:
        if header.get(key) != run.final.get(key):
            raise Refusal(f"{path}: the header's {key} differs from the mixes file's")
    if bool(header.get("synthetic", False)) != bool(run.final.get("synthetic", False)):
        raise Refusal(f"{path}: the synthetic mark differs from the mixes file's")
    if len(lines) - 1 != header["episodes_requested"]:
        raise Refusal(
            f"incomplete input: {path} holds {len(lines) - 1} episode lines, its header "
            f"requests {header['episodes_requested']}"
        )
    n, e = len(run.seats), len(lines) - 1
    run.profiles = np.zeros((e, n), dtype=int)
    run.voided = np.zeros(e, dtype=bool)
    run.u = np.zeros((e, n, c.NUM_STRATEGIES))
    run.mixes_in_force = np.zeros((e, n, c.NUM_STRATEGIES))
    for i, line in enumerate(lines[1:]):
        doc = _object(line, path)
        where = f"{path}, episode line {i}"
        profile = _profile(doc.get("profile"), n)
        voided = doc.get("voided")
        mixes = _finite_array(doc.get("mixes"), (n, c.NUM_STRATEGIES))
        if profile is None or type(voided) is not bool or mixes is None:
            raise Refusal(f"incomplete input: {where} has no usable profile, voided or mixes")
        u = None if voided else _finite_array(doc.get("u"), (n, c.NUM_STRATEGIES))
        if u is None and not voided:
            raise Refusal(f"incomplete input: {where} has no usable payoff matrix")
        run.profiles[i], run.voided[i], run.mixes_in_force[i] = profile, voided, mixes
        if u is not None:
            run.u[i] = u
    run.episodes_hash = fnv1a64(raw)
    run.commits.add(_commit(header))


def _diverged(doc: Any) -> int:
    """The recorded ``diverged_runs``: required, an integer (TypeError or KeyError otherwise)."""
    value = doc["diverged_runs"]
    if type(value) is not int:
        raise TypeError("diverged_runs is not an integer")
    return value


def reference_gap(seed_dir: Path) -> tuple[float, int]:
    """(largest |reference_price - fundamental| over market.csv, its number of rows); a gap that
    is not finite is infinity (ADR-011 s3). Only these two columns are read."""
    path = Path(seed_dir) / "market.csv"
    rows = ps._read_table(path, ps.MARKET_HEADER)
    ref, v = (
        np.array(ps._column(rows, ps.MARKET_HEADER, name, ps._float_or_nan, path))
        for name in ("reference_price", "fundamental")
    )
    gaps = np.abs(ref - v)
    return (float(gaps.max()) if np.isfinite(gaps).all() else math.inf), len(rows)


def _count_problems(doc: Mapping[str, Any], where: str) -> list[str]:
    """The non-zero integrity counts of a clip.json (read from the file: exit 0 is not clean)."""
    for key in INTEGRITY_KEYS:
        doc["integrity"][key]  # a missing count is refused (KeyError), never read as clean
    counts = {**doc["integrity"], "reproduce_failures": doc["reproduce_failures"]}
    counts["voided_episodes (halted runs)"] = doc["voided_episodes"]
    counts["diverged_runs"] = _diverged(doc)
    out = [f"{where}: {k} = {v}" for k, v in counts.items() if v != 0]
    if doc["conserved"] is not True:
        out.append(f"{where}: CONS-T failed (conserved is false)")
    return out


def check_one_estimator(runs: Mapping[str, LearningRun]) -> None:
    found = {p: r.estimator for p, r in runs.items()}
    if len(set(found.values())) > 1:
        raise Refusal(f"the estimator differs between populations: {found}")


def load_learning(
    directory: Path, pop: str, config_hash: str, learn_hash: str, episodes: int
) -> LearningRun:
    """A real (non-plumbing, non-synthetic) learning run's directory."""
    directory = Path(directory)
    run = load_mixes(directory / "final.json", pop, config_hash, learn_hash, synthetic=False)
    _expect(run.final, "episodes_requested", episodes, directory / "final.json")
    load_episodes(directory / "episodes.jsonl", run)
    meta_path = directory / "run_meta.json"
    meta = _object(_read(meta_path), meta_path)
    _expect(meta, "mode", "learn", meta_path)
    _expect(meta, "plumbing", False, meta_path)
    _expect(meta, "config_hash", config_hash, meta_path)
    _expect(meta, "learn_hash", learn_hash, meta_path)
    run.commits.add(_commit(meta))
    clip_path = directory / "clip.json"
    clip = _object(_read(clip_path), clip_path)
    try:
        run.problems = _count_problems(clip, pop)
    except (KeyError, TypeError):
        raise Refusal(f"incomplete input: {clip_path} lacks integrity counts") from None
    return run


# --------------------------------------------------------------------------------------
# Deviations runs
# --------------------------------------------------------------------------------------


@dataclass
class DeviationsRun:
    pop: str
    source: str
    seeds: list[int]  # seeds with a usable line, in block order
    profiles: np.ndarray  # [seed, learner]
    u: dict[str, np.ndarray]  # DEVIATION_KEYS -> [seed, learner, 12]
    problems: dict[int, list[str]]  # integrity, by seed (missing and halted seeds included)
    n_block: int
    commit: str

    @property
    def complete(self) -> bool:
        return len(self.seeds) == self.n_block


def frozen_meta(
    directory: Path,
    mode: str,
    run: LearningRun,
    input_hash: str,
    config_hash: str,
    learn_hash: str,
    thresholds: Thresholds | None,
) -> dict[str, Any]:
    """The top-level run_meta.json of an evaluate or deviations run (written last, so its absence
    means the job did not finish). ``thresholds`` None is rehearsal."""
    path = Path(directory) / "run_meta.json"
    meta = _object(_read(path), path)
    _expect(meta, "mode", mode, path)
    if meta.get("plumbing") is not (thresholds is None):
        raise Refusal(
            f"{path}: --rehearsal accepts only plumbing runs"
            if thresholds is None
            else f"{path}: a plumbing run is refused without --rehearsal"
        )
    _expect(meta, "config_hash", config_hash, path)
    _expect(meta, "learn_hash", learn_hash, path)
    _expect(meta, "input_hash", input_hash, path)
    _expect(meta, "learning_seats", run.seats, path)
    if thresholds is not None:
        _expect(meta, "thresholds_hash", thresholds.fnv, path)
    seeds = meta.get("seeds")
    if not isinstance(seeds, dict) or not all(type(seeds.get(k)) is int for k in ("first", "last")):
        raise Refusal(f"{path}: no seed range")
    try:
        _diverged(meta if mode == "evaluate" else meta["counts"])
    except (KeyError, TypeError):
        raise Refusal(f"incomplete input: {path} lacks an integer diverged_runs") from None
    return meta


def _block_of(meta: Mapping[str, Any]) -> tuple[int, int]:
    return meta["seeds"]["first"], meta["seeds"]["last"]


def _line_payoffs(line: Mapping[str, Any], seats: list[int]) -> dict[str, np.ndarray] | None:
    learners = line.get("learners")
    if not isinstance(learners, list) or not all(isinstance(x, dict) for x in learners):
        return None
    if [x.get("seat") for x in learners] != seats:
        return None
    out = {}
    for key in DEVIATION_KEYS:
        value = _finite_array([x.get(key) for x in learners], (len(seats), c.NUM_STRATEGIES))
        if value is None:
            return None
        out[key] = value
    return out


def _check_source(line: Mapping[str, Any], profile: list[int], source: str, run: LearningRun):
    """The base profile must come from the input the run names: a positive-probability strategy
    of each frozen mix, or the named non-voided episode's played profile."""
    if source == "frozen":
        if not all(run.mixes[i, k] > 0.0 for i, k in enumerate(profile)):
            raise Refusal(f"{run.pop} frozen: a base profile has probability 0 under the mixes")
        return
    e = line.get("source_episode")
    ok = type(e) is int and 0 <= e < len(run.voided) and not run.voided[e]
    if not ok or list(run.profiles[e]) != profile:
        raise Refusal(f"{run.pop} joint: a base profile is not its source episode's played one")


def load_deviations(
    directory: Path,
    source: str,
    run: LearningRun,
    meta: Mapping[str, Any],
) -> DeviationsRun:
    """deviations.jsonl of one run whose run_meta passed ``frozen_meta``."""
    directory = Path(directory)
    path = directory / "deviations.jsonl"
    raw = _read(path)
    first, last = _block_of(meta)
    block = range(first, last + 1)
    where = f"{run.pop} {source}"
    good: dict[int, tuple[list[int], dict[str, np.ndarray]]] = {}
    problems: dict[int, list[str]] = {}
    seen: set[int] = set()
    diverged_in_lines = 0
    for text in raw.split(b"\n"):
        if not text:
            continue
        try:
            line = json.loads(text.decode("utf-8"))
            seed = line["seed"]
        except (ValueError, KeyError, TypeError):
            continue  # an unreadable line: its seed is reported missing below
        if type(seed) is not int or seed not in block:
            raise Refusal(f"{path}: a line's seed is outside {first}..{last}")
        if seed in seen:
            raise Refusal(f"{path}: seed {seed} appears twice")
        seen.add(seed)
        if line.get("seats") != run.seats:
            raise Refusal(f"{path}: seed {seed} has other seats than the input's")
        mine: list[str] = []
        try:
            diverged = _diverged(line)
        except (KeyError, TypeError):
            raise Refusal(
                f"incomplete input: {path}: seed {seed} lacks an integer diverged_runs"
            ) from None
        diverged_in_lines += diverged
        if diverged != 0:
            mine.append(f"seed {seed}: diverged_runs = {diverged}")
        integrity = line.get("integrity")
        for key in INTEGRITY_KEYS:
            if not isinstance(integrity, dict) or integrity.get(key) != 0:
                mine.append(f"seed {seed}: {key} is not 0")
        if line.get("halted") is not False:
            mine.append(f"seed {seed}: a run halted")
        if line.get("played_reproduced") is not True:
            mine.append(f"seed {seed}: the played profile did not reproduce")
        if line.get("conserved") is not True:
            mine.append(f"seed {seed}: CONS-T failed")
        profile = _profile(line.get("profile"), len(run.seats))
        payoffs = None if line.get("halted") is True else _line_payoffs(line, run.seats)
        if profile is None or payoffs is None:
            mine.append(f"seed {seed}: no usable profile and payoffs")
        else:
            _check_source(line, profile, source, run)
            good[seed] = (profile, payoffs)
        if mine:
            problems[seed] = mine
    for seed in block:
        if seed not in seen:
            problems[seed] = [f"seed {seed}: no readable line"]
    counts = meta["counts"]  # a dict with diverged_runs: frozen_meta
    if counts["diverged_runs"] != diverged_in_lines:
        problems[-1] = [
            f"{where}: run_meta diverged_runs = {counts['diverged_runs']}, "
            f"the lines add up to {diverged_in_lines}"
        ]
    if not problems and any(v != 0 for v in counts.values()):
        problems[-1] = [f"{where}: run_meta counts are not all 0"]
    seeds = sorted(good)
    n = len(run.seats)
    return DeviationsRun(
        run.pop,
        source,
        seeds,
        np.array([good[s][0] for s in seeds], dtype=int).reshape(len(seeds), n),
        {
            key: np.array([good[s][1][key] for s in seeds]).reshape(len(seeds), n, c.NUM_STRATEGIES)
            for key in DEVIATION_KEYS
        },
        problems,
        len(block),
        _commit(meta),
    )


# --------------------------------------------------------------------------------------
# Evaluate runs
# --------------------------------------------------------------------------------------


@dataclass
class SeedStats:
    """One complete evaluate seed, the learner seats pooled."""

    look: float
    m0: tuple[float, float]  # (sum s q (V_t - p), sum q), window fills
    adverse: tuple[float, float]  # (sum s q (V_t - c_t), sum q), all fills (as 4b's trigger)
    adverse_window: tuple[float, float]  # the same over the window's fills (check 6's a)
    spread: tuple[float, int]  # (sum of ask - bid, two-sided dealer-steps)
    one_sided: int
    no_quote: int
    dealer_steps: int
    gamma_bid: tuple[int, int, int]
    gamma_ask: tuple[int, int, int]
    rank_bid: tuple[float, float, int]
    rank_ask: tuple[float, float, int]
    inventory_fund: float
    edge: list[float]  # per learner, runner edge_fund over the whole run
    pnl_fund: list[float]  # per learner, runner final_pnl_fund
    a_hat: float  # the dealers' raw markout after burn-in, weighted by burnin_shares
    fallback_share: float


CHECK_IDS = ("MK4", "CONS", "CONS-T", "BOOK", "CAP", "INF-PX", "PAR", "ACCT",
             "DL-POST", "DL-FLOOR", "DL-EST", "DIVERGED")  # fmt: skip


@dataclass
class EvaluateRun:
    pop: str
    n_block: int
    commits: set[str] = field(default_factory=set)
    seeds: list[int] = field(default_factory=list)  # loaded
    stats: dict[int, SeedStats] = field(default_factory=dict)  # complete seeds only
    summaries: list[p3.Summary] = field(default_factory=list)
    thin: list[ps.SeedData] = field(default_factory=list)
    checks: dict[str, dict[int, list[str]]] = field(
        default_factory=lambda: {k: {} for k in CHECK_IDS}
    )
    damaged: dict[int, str] = field(default_factory=dict)
    gaps: dict[int, float] = field(default_factory=dict)  # seeds with a readable market.csv
    has_parents: bool = False

    @property
    def complete(self) -> bool:
        """Every seed of the block loaded and ran all its steps."""
        return len(self.stats) == self.n_block


def read_quotes(path: Path, agents: Sequence[int], steps: int):
    """quotes.csv as (bid, ask, inventory_before_act), each [step, dealer], NaN for no order.
    Exactly one row per step and dealer."""
    bid = np.full((steps, len(agents)), np.nan)
    ask = bid.copy()
    inventory = np.zeros((steps, len(agents)))
    column = {a: i for i, a in enumerate(agents)}
    seen = np.zeros((steps, len(agents)), dtype=bool)
    with Path(path).open(newline="", encoding="utf-8") as handle:
        reader = csv.reader(handle)
        if next(reader, None) != QUOTES_HEADER:
            raise InputError(f"{path}: unexpected header")
        for row in reader:
            step, agent, b, a, q = row
            t, i = int(step) - 1, column[int(agent)]
            if not 0 <= t < steps or seen[t, i]:
                raise InputError(f"{path}: a step is out of range or repeated")
            seen[t, i] = True
            bid[t, i] = int(b) if b else math.nan  # int refuses "inf", "nan" and fractions
            ask[t, i] = int(a) if a else math.nan
            inventory[t, i] = int(q)
    if not seen.all():
        raise InputError(f"{path}: rows are missing")
    return bid, ask, inventory


def _window_fills(f: pm.Fills, window: tuple[int, int]) -> pm.Fills:
    keep = (f.step >= window[0]) & (f.step <= window[1])
    return pm.Fills(f.step[keep], f.price[keep], f.qty[keep], f.sign[keep])


def seed_stats(data, trades, rows, quotes, dealers, agents, settings: Settings) -> SeedStats:
    v = pm.v_path(sn._opening(data.meta), data.market["fundamental"])
    ref = data.market["reference_price"]
    look = m0_num = shares = adverse = adverse_shares = in_window = 0.0
    for agent in agents:
        fills = pm.agent_fills(trades, agent)
        look += pm.post_fill_move(fills, v, c.LOOK_HORIZON)[0]
        mine = _window_fills(fills, settings.window)
        markout = pm.markout_parts(mine, v, 0)
        m0_num += markout.num
        shares += markout.den
        parts = pm.decomposition_parts(fills, v, ref, v[0])
        adverse += parts.adverse
        adverse_shares += parts.den
        in_window += pm.decomposition_parts(mine, v, ref, v[0]).adverse  # its den is ``shares``
    window = sn._slice(settings.window)
    bid, ask, inventory = (x[window] for x in quotes)
    two = np.isfinite(bid) & np.isfinite(ask)
    mine_rows = [sn._row(rows, a, f"seed {data.seed}") for a in agents]
    pairs = [
        (float(d["raw_markout_mean_after_burnin"]), float(d["burnin_shares"]))
        for d in dealers
        if d.get("raw_markout_mean_after_burnin") is not None
    ]
    weight = sum(w for _, w in pairs)
    return SeedStats(
        look,
        (m0_num, shares),
        (adverse, adverse_shares),
        (in_window, shares),
        (float(np.sum((ask - bid)[two])), int(two.sum())),
        int((np.isfinite(bid) ^ np.isfinite(ask)).sum()),
        int((~np.isfinite(bid) & ~np.isfinite(ask)).sum()),
        int(two.size),
        c.gamma_counts(inventory, bid),
        c.gamma_counts(inventory, ask),
        c.rank_share(inventory, bid, largest=False),
        c.rank_share(inventory, ask, largest=True),
        float(sum(r["inventory_fund"] for r in mine_rows)),
        [float(r["edge_fund"]) for r in mine_rows],
        [float(r["final_pnl_fund"]) for r in mine_rows],
        sum(a * w for a, w in pairs) / weight if weight > 0 else math.nan,
        float(np.mean([float(d["fallback_share"]) for d in dealers])),
    )


def _check_seed_meta(
    meta: Mapping[str, Any], pop: str, seats: list[int], settings: Settings, where: Path
):
    """The input checks on one seed's run_meta (refusals, not integrity)."""
    if meta.get("steps_requested") != settings.steps:
        raise Refusal(f"{where}: steps_requested is not {settings.steps}")
    config = meta["config"]
    if config["run"]["steps"] != settings.steps:
        raise Refusal(f"{where}: the config's steps are not {settings.steps}")
    if meta.get("log") != "full":
        raise Refusal(f"{where}: not run with --log full")
    dealers = [i for i, s in enumerate(config["seats"]) if s.get("type") == DEALER_TYPE]
    if dealers != seats:
        raise Refusal(f"{where}: the competitive_dealer seats are not the learning seats")
    makers = sum(s.get("type") == FIXED_MAKER_TYPE for s in config["seats"])
    if makers != c.FIXED_MAKERS[pop]:
        raise Refusal(
            f"{where}: {pop} has {c.FIXED_MAKERS[pop]} {FIXED_MAKER_TYPE} seats, not {makers}"
        )


def cons_t_problems(rows: Sequence[Mapping[str, float]], seed: int) -> list[str]:
    """CONS-T: one seed's final inventories and cash each sum to 0 (summary.csv)."""
    return [
        f"seed {seed}: {column} does not sum to 0"
        for column in ("final_inventory", "final_cash")
        if sum(r[column] for r in rows) != 0.0
    ]


def dealer_problems(
    dealers: Sequence[Mapping[str, Any]],
    seed: int,
    floor_keys: Sequence[str] = ("floor_violations", "builder_violations"),
) -> tuple[list[str], list[str]]:
    """(DL-FLOOR, DL-EST) of one seed's dealers entries. ``floor_keys``: the counts DL-FLOOR
    fails on (4c: both)."""
    floor = [
        f"seed {seed} agent {d['agent_id']}: {k} = {d[k]}"
        for d in dealers
        for k in floor_keys
        if d[k] != 0
    ]
    estimators = [
        f"seed {seed} agent {d['agent_id']}: estimators_consistent is not true"
        for d in dealers
        if d["estimators_consistent"] is not True
    ]
    return floor, estimators


def _load_eval_seed(
    out: EvaluateRun,
    seed: int,
    directory: Path,
    meta: Mapping[str, Any],
    rows: Mapping[int, list[dict[str, float]]],
    seats: list[int],
    settings: Settings,
) -> tuple[ps.SeedData, p3.Trades]:
    """Every integrity check and number of one full-log seed, added to ``out``; returns what was
    read of it, for a caller that needs more."""
    data, trades, parents = gate._load_seed(directory, meta)
    mine = rows[seed]
    sn.check_accounts(out.pop, seed, mine, data.meta)
    sn.check_summary_steps(out.pop, seed, mine, data.meta)
    agents = [s + 1 for s in seats]
    dealers = data.meta.get("dealers", [])  # the runner writes none without a dealer seat
    if [d["agent_id"] for d in dealers] != agents:
        raise InputError(f"{directory}: the dealers entries are not the learning seats")
    quotes = read_quotes(directory / "quotes.csv", agents, data.n_steps)
    summary = pr.summarize_roles(data, trades, parents, settings.p3())
    complete = data.n_steps == settings.steps and data.meta["steps_completed"] == settings.steps
    floor, estimators = dealer_problems(dealers, seed)
    found: dict[str, list[str]] = {
        "MK4": list(summary.mk4_problems),
        "CONS": [str(x) for x in summary.cons_bad],
        "CAP": list(summary.cap_problems),
        "INF-PX": list(summary.infpx_problems),
        "PAR": list(summary.par_problems),
        "BOOK": [
            f"seed {s} step {t}" for s, t in pr.check_book([data], out.pop).detail["violations"]
        ],
        "CONS-T": cons_t_problems(mine, seed),
        "ACCT": gate.acct_problems_seed(data, trades, mine)
        if complete
        else pm.acct_problems_summary(mine, seed),
        "DL-POST": [f"seed {seed}: the dealer is the incoming account of a trade"]
        if np.isin(trades.incoming, agents).any()
        else [],
        "DL-FLOOR": floor,
        "DL-EST": estimators,
    }
    if not complete and not found["MK4"]:
        found["MK4"] = [f"seed {seed}: did not run {settings.steps} steps"]
    stats = None  # 4c's numbers are the dealers': none without a dealer seat
    if complete and agents:
        stats = seed_stats(data, trades, mine, quotes, dealers, agents, settings)
    # the seed is added only once every part of it has been read
    out.has_parents = out.has_parents or bool(pr.roles_of(data.meta).institutional)
    for key, value in found.items():
        out.checks[key][seed] = value
    out.seeds.append(seed)
    thin, summary.thin = summary.thin, None
    out.summaries.append(summary)
    if thin is not None:
        out.thin.append(thin)
    if stats is not None:
        out.stats[seed] = stats
    return data, trades


def _check_diverged(out: EvaluateRun, seed: int, directory: Path, meta: Mapping[str, Any]) -> None:
    """Recompute whether one evaluate run diverged (ADR-011 s3), from market.csv and the dealers
    entries. An unreadable part is left to the OUTPUT item, which then voids."""
    try:
        gap, _ = reference_gap(directory)
    except UNREADABLE:
        return
    out.gaps[seed] = gap
    found = []
    if not gap <= c.MAX_REFERENCE_GAP:
        found.append(
            f"seed {seed}: largest |reference_price - fundamental| is {gap:g} ticks, above "
            f"{c.MAX_REFERENCE_GAP:g}"
        )
    try:
        dealers = meta["dealers"]
        if any(d["builder_violations"] != 0 for d in dealers):
            found.append(f"seed {seed}: a builder violation")
        if any(d["estimators_consistent"] is not True for d in dealers):
            found.append(f"seed {seed}: an inconsistent estimator")
    except (KeyError, TypeError):
        pass
    out.checks["DIVERGED"][seed] = found


def load_evaluate(
    directory: Path, run: LearningRun, meta: Mapping[str, Any], settings: Settings, *, clean: bool
) -> EvaluateRun:
    """The seed directories and summary.csv of one run whose run_meta passed ``frozen_meta``.
    Every seed's run_meta is checked (with ``clean``, its commit too) before any log is read."""
    directory = Path(directory)
    first, last = _block_of(meta)
    block = range(first, last + 1)
    out = EvaluateRun(run.pop, len(block), commits={_commit(meta)})
    scan, damaged = gate.scan_tolerant(directory, list(block))
    out.damaged.update(damaged)
    for _, seed_dir, seed_meta in scan:
        try:
            _check_seed_meta(seed_meta, run.pop, run.seats, settings, seed_dir)
        except (KeyError, TypeError) as exc:
            raise Refusal(f"{seed_dir}: run_meta.json lacks {exc}") from None
        out.commits.add(_commit(seed_meta))
    if clean:
        check_one_commit(out.commits)
    if not (directory / "summary.csv").is_file():
        raise Refusal(f"incomplete input: {directory / 'summary.csv'} is missing")
    try:
        rows = sn.read_summary(directory)
    except UNREADABLE:
        rows = {}
    for seed, seed_dir, seed_meta in scan:
        _check_diverged(out, seed, seed_dir, seed_meta)
        try:
            _load_eval_seed(out, seed, seed_dir, seed_meta, rows, run.seats, settings)
        except UNREADABLE as exc:
            out.damaged[seed] = f"missing or unreadable output ({type(exc).__name__})"
    recorded = meta["diverged_runs"]
    recomputed = sum(1 for found in out.checks["DIVERGED"].values() if found)
    if recorded != recomputed:
        out.checks["DIVERGED"][-1] = [
            f"run_meta diverged_runs = {recorded}, the analysis recomputed {recomputed}"
        ]
    return out


# --------------------------------------------------------------------------------------
# The whole attempt
# --------------------------------------------------------------------------------------


@dataclass
class PopulationInputs:
    """The paths of one population: a learning directory, or (rehearsal) the synthetic files."""

    evaluate: Path
    frozen: Path
    joint: Path | None = None
    learn: Path | None = None
    mixes: Path | None = None
    episodes: Path | None = None
    config_hash: str = ""
    learn_hash: str = ""


@dataclass
class Attempt:
    rehearsal: bool
    block: tuple[int, int]
    thresholds: Thresholds | None
    learning: dict[str, LearningRun]
    evaluate: dict[str, EvaluateRun]
    frozen: dict[str, DeviationsRun]
    joint: dict[str, DeviationsRun]
    commits: list[str]
    timings: dict[str, float]


def _commit(doc: Mapping[str, Any]) -> str:
    return str(doc.get("git_commit") or "")


def check_one_commit(commits: set[str]) -> str:
    """Every input from one clean build (``phase2_sanity.commit_problems``), else a refusal."""
    problems = ps.commit_problems(commits)
    if problems:
        raise Refusal("; ".join(problems))
    return next(iter(commits))


def _check_block(block: tuple[int, int], attempt: str, rehearsal: bool, settings: Settings):
    first, last = block
    if rehearsal:
        lo, hi = settings.rehearsal_block
        if not lo <= first <= last <= hi:
            raise Refusal(f"--rehearsal accepts only seeds in {lo}..{hi}, not {first}..{last}")
    elif block != tuple(settings.blocks[attempt]):
        want = settings.blocks[attempt]
        raise Refusal(f"the seeds {first}..{last} are not the block {want[0]}..{want[1]}")
    manifest = {} if settings.manifest is None else {"manifest": settings.manifest}
    for mode in ("plumbing",) if rehearsal else ("evaluate", "deviations"):
        try:
            seedrange.check_mode_range(mode, first, last - first + 1, **manifest)
        except seedrange.SeedRangeError as exc:
            raise Refusal(str(exc)) from None


def load_attempt(
    inputs: Mapping[str, PopulationInputs],
    *,
    rehearsal: bool,
    attempt: str,
    settings: Settings = REAL,
    episodes: int | None = None,
) -> Attempt:
    """Every input of the attempt. All the input checks of the top-level files come first.
    ``episodes`` is E, which every learning run must have requested (None in rehearsal)."""
    if len({x.config_hash for x in inputs.values()}) != len(inputs):
        raise Refusal("the four expected config hashes must be distinct")
    thresholds = None if rehearsal else check_thresholds(settings)
    timings: dict[str, float] = {}

    def timed(name: str, fn, *args):
        start = time.perf_counter()
        value = fn(*args)
        timings[name] = time.perf_counter() - start
        return value

    learning: dict[str, LearningRun] = {}
    metas: dict[tuple[str, str], dict[str, Any]] = {}
    for pop, x in inputs.items():
        if rehearsal:
            run = load_mixes(x.mixes, pop, x.config_hash, x.learn_hash, synthetic=True)
            if x.episodes is not None:
                load_episodes(x.episodes, run)
        else:
            run = timed(
                f"{pop} learning",
                load_learning,
                x.learn,
                pop,
                x.config_hash,
                x.learn_hash,
                episodes,
            )
        learning[pop] = run
        runs = [("evaluate", x.evaluate, run.final_hash), ("frozen", x.frozen, run.final_hash)]
        if x.joint is not None:
            runs.append(("joint", x.joint, run.episodes_hash))
        for name, directory, input_hash in runs:
            mode = "evaluate" if name == "evaluate" else "deviations"
            meta = frozen_meta(
                directory, mode, run, input_hash, x.config_hash, x.learn_hash, thresholds
            )
            if name == "evaluate":
                _expect(meta, "log", "full", directory)
            else:
                _expect(meta, "source", name, directory)
                _expect(meta, "eta", 0.0, directory)
                _expect(meta, "eta_b", c.ETA_B, directory)
            metas[pop, name] = meta
    check_one_estimator(learning)
    blocks = {_block_of(m) for m in metas.values()}
    if len(blocks) != 1:
        raise Refusal(f"the runs do not share one seed range: {sorted(blocks)}")
    block = blocks.pop()
    _check_block(block, attempt, rehearsal, settings)
    top = {_commit(m) for m in metas.values()}
    if not rehearsal:
        check_one_commit(top.union(*(run.commits for run in learning.values())))

    evaluate, frozen, joint = {}, {}, {}
    for pop, x in inputs.items():
        run = learning[pop]
        frozen[pop] = timed(
            f"{pop} frozen", load_deviations, x.frozen, "frozen", run, metas[pop, "frozen"]
        )
        if x.joint is not None:
            joint[pop] = timed(
                f"{pop} joint", load_deviations, x.joint, "joint", run, metas[pop, "joint"]
            )
        evaluate[pop] = timed(
            f"{pop} evaluate",
            partial(load_evaluate, clean=not rehearsal),
            x.evaluate,
            run,
            metas[pop, "evaluate"],
            settings,
        )
    commits = top.union(*(r.commits for r in learning.values()))
    commits = commits.union(*(r.commits for r in evaluate.values()))
    if not rehearsal:
        check_one_commit(commits)
    return Attempt(
        rehearsal, block, thresholds, learning, evaluate, frozen, joint, sorted(commits), timings
    )


# --------------------------------------------------------------------------------------
# Integrity items (zero tolerance; any failure voids the whole attempt)
# --------------------------------------------------------------------------------------

_CHECK_TEXT = {
    "MK4": "status running, all steps completed, expected-zero counters",
    "CONS": "inventories and cash sum to 0 at every step",
    "CONS-T": "final inventories and cash each sum to 0 (summary.csv)",
    "BOOK": "steps with best_bid >= best_ask when both exist",
    "CAP": "informed |inventory| above inventory_cap",
    "INF-PX": "informed trades outside s +/- exit",
    "PAR": "parent identity and schedule",
    "ACCT": "accounting identities",
    "DL-POST": "trades whose incoming account is a dealer",
    "DL-FLOOR": "floor_violations and builder_violations of every dealer",
    "DL-EST": "estimators_consistent of every dealer",
    "DIVERGED": "runs with |reference - fundamental| above 1,000 ticks or not finite, a builder "
    "violation or an inconsistent estimator, and agreement with the recorded diverged_runs",
}


def tie_problems(evaluate: EvaluateRun, frozen: DeviationsRun) -> dict[int, list[str]]:
    """Evaluate and deviations-frozen draw the same profile on each seed, so each learner's
    edge_fund and final_pnl_fund in summary.csv are the deviations edge and pnl_fund (eta = 0)
    at the strategy it played: by seed, over the seeds both runs hold.

    Equality is exact. Both are one deterministic engine run of one build (ADR-004, and the
    one-commit check), and both files print each double in a form that reads back to the same
    bits (``std::to_chars`` in summary.csv, the JSON library's round-trip digits in
    deviations.jsonl), so no tolerance is needed and any difference is a defect."""
    out: dict[int, list[str]] = {}
    for row, seed in enumerate(frozen.seeds):
        stats = evaluate.stats.get(seed)
        if stats is None:
            continue  # reported by OUTPUT or MK4
        out[seed] = []
        for i, k in enumerate(frozen.profiles[row]):
            for name, key, ran in (("edge_fund", "edge", stats.edge),
                                   ("final_pnl_fund", "pnl_fund", stats.pnl_fund)):  # fmt: skip
                if frozen.u[key][row, i, k] != ran[i]:
                    out[seed].append(
                        f"seed {seed} learner {i}: {name} differs from the deviations {key} "
                        "of the played strategy"
                    )
    return out


def _seed_item(
    id_: str,
    config: str,
    statistic: str,
    by_seed: Mapping[int, list[str]],
    n: int,
    counts_only: bool,
) -> sn.Item:
    return gate._problem_item(
        id_, config, statistic, "every seed", by_seed, n, counts_only=counts_only
    )


def learning_item(run: LearningRun) -> sn.Item:
    return sn._count_item(
        "LEARNING",
        run.pop,
        "halts, reproduce failures, diverged runs, integrity counts and CONS-T over every "
        "learning run",
        "all 0",
        run.problems,
    )


def integrity_items(attempt: Attempt) -> list[sn.Item]:
    """Counts only in rehearsal (no value of any kind in a note)."""
    counts_only = attempt.rehearsal
    items: list[sn.Item] = []
    if not attempt.rehearsal:
        items += [learning_item(run) for run in attempt.learning.values()]
    for source, runs in (("frozen", attempt.frozen), ("joint", attempt.joint)):
        for pop, run in runs.items():
            items.append(
                _seed_item(
                    "DEVIATIONS",
                    f"{pop} {source}",
                    "halted, reproduce, integrity counts, CONS-T, diverged runs and missing lines",
                    run.problems,
                    run.n_block,
                    counts_only,
                )
            )
    for pop, run in attempt.evaluate.items():
        config = f"{pop} evaluate"
        ties = tie_problems(run, attempt.frozen[pop])
        items.append(
            _seed_item(
                "TIE",
                config,
                "evaluate's edge_fund and final_pnl_fund against the frozen deviations at the "
                "played strategy",
                ties,
                len(ties),
                counts_only,
            )
        )
        damaged = {s: [f"seed {s}: {why}"] for s, why in run.damaged.items()}
        items.append(
            _seed_item(
                "OUTPUT", config, "seeds missing or unreadable", damaged, run.n_block, counts_only
            )
        )
        for id_ in CHECK_IDS:
            if id_ == "PAR" and not run.has_parents:
                continue
            n = len(run.gaps) if id_ == "DIVERGED" else len(run.seeds)
            items.append(_seed_item(id_, config, _CHECK_TEXT[id_], run.checks[id_], n, counts_only))
    return items
