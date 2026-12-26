"""ADR-012 Decision 1: which informed-light population, if any, Phase 6 uses.

The specification is ``.10x/adrs/ADR-012-informed-light-regime.md``, Decision 1, fixed before any
run; this module only computes it. The arms are T (``configs/phase4a/T.json``, the heavy
reference) and the candidates L1-L5, each T with one lever changed on all three informed seats.
The first candidate in that order that meets all of conditions 1 to 4 is selected.

Definitions are reused, not copied: CONS, MK4, CAP, INF-PX, PAR, ANCHOR, ST1-ST3 and CAPSHARE
are ``phase4a_roles``' (Phase 3's), the input checks ``phase3_sanity``'s, the bootstrap
``phase2_sanity``'s (95%, 10,000 resamples, seed 20261113).

No maker number is read: no PnL, edge, spread or volume of a maker. Each seed is reduced with
``with_makers=False`` and from the trade log only the informed seats' shares and the total are
taken; this module calls no maker function (a test enforces it).

Three subcommands: ``configs`` (write ``configs/phase6/light_L*.json``), ``run`` (the runner on
the round's seeds, or 1,900-1,949 with ``--plumbing``) and ``analyze``. Round 1 is L1-L4 on seeds
2,000-2,199, where none qualified; round 2 is L5 on 3,500-3,699, added by the user afterwards.

ADR-012 Decision 2 step 1b uses the same conditions on the refitted fixed field: ``run`` and
``analyze`` with ``--config PATH`` check that one light-regime config (``light_L5.json`` with any
four maker widths) against T on seeds 3,300-3,499. It passes, or it fails and goes to the user.

Decision 2 step 8 is the same re-check of a dealer population, ``--population FF`` or ``N4``:
the light one (``configs/phase6/selective_<p>.json``) against 4c's (``configs/phase4c/<p>.json``),
which takes T's place, both run by the runner's evaluate mode with frozen mixes and no swap on
seeds 3,300-3,499 (plumbing: 1,600-1,699). No dealer number is read either.
"""

from __future__ import annotations

import argparse
import copy
import json
import math
import sys
import tempfile
from collections.abc import Callable, Mapping, Sequence
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any

import numpy as np

from equilibrium_analysis import phase2_long_horizon as lh
from equilibrium_analysis import phase2_sanity as ps
from equilibrium_analysis import phase3_sanity as p3
from equilibrium_analysis import phase4a_configs as pc
from equilibrium_analysis import phase4a_roles as pr
from equilibrium_analysis import phase4a_tune as pt
from equilibrium_analysis import phase4b_measure as meas
from equilibrium_analysis import phase4c_load as c4c
from equilibrium_analysis import seeds as seedrange
from equilibrium_analysis.phase2_sanity import CheckResult, InputError

REPO = Path(__file__).resolve().parents[3]
T_CONFIG = REPO / "configs" / "phase4a" / "T.json"
LIGHT_DIR = REPO / "configs" / "phase6"

REFERENCE = "T"
# Candidate -> (the one lever, its value), in the order of the selection rule.
LEVERS: dict[str, tuple[str, float | int]] = {
    "L1": ("entry_threshold_ticks", 6.0),
    "L2": ("entry_threshold_ticks", 9.0),
    "L3": ("max_participation", 0.25),
    "L4": ("order_qty", 5),
    "L5": ("entry_threshold_ticks", 12.0),  # added by the user after round 1 was seen
}

LIGHT_SEEDS = (2_000, 2_199)
# Round -> (its candidates, its seeds). Round 1 is the ADR's; none of its candidates qualified.
ROUNDS: dict[int, tuple[tuple[str, ...], tuple[int, int]]] = {
    1: (("L1", "L2", "L3", "L4"), LIGHT_SEEDS),
    2: (("L5",), (3_500, 3_699)),
}
PLUMBING_SEEDS = (1_900, 1_949)
RECHECK = "recheck"  # the arm and the report's "round" of the re-check (--config)
RECHECK_SEEDS = (3_300, 3_499)
POPULATIONS = ("FF", "N4")  # step 8
REPEAT_POPULATION = "N4"  # step 8 is repeated once, for this population only
REPEAT_SEEDS = (4_100, 5_099)
POPULATION_PLUMBING_SEEDS = (1_600, 1_699)  # evaluate --plumbing takes no seed below these
DRAWN_KEYS = ("placement", "skew_multiplier", "floor_multiplier")  # a dealer's drawn strategy
STEPS = 10_000
PROBE_STEPS = 100  # the runner refuses run.steps below the largest informed lag (20)
SHARES_MAX_RATIO = 0.6  # condition 1: upper end of the CI of the informed shares ratio
LEVEL_MAX_LOG_RATIO = math.log(2.0)  # condition 3: upper end of the CI of the mean log ratio


@dataclass(frozen=True)
class Settings:
    """The constants of the real selection. ``REAL`` holds them; other values are for unit tests
    only, the command line always uses ``REAL``."""

    steps: int = STEPS
    window_a: tuple[int, int] = ps.WINDOW_A
    window_b: tuple[int, int] = ps.WINDOW_B
    window_full: tuple[int, int] = ps.WINDOW_FULL  # steps 1,001-10,000
    n_resamples: int = ps.BOOTSTRAP_RESAMPLES
    seeds: tuple[int, ...] | None = None  # unit tests only: in place of the round's seeds
    round: int = 1  # this and ``config`` are all the command line sets
    config: str | Path | None = None  # the re-check's light config, in place of a round
    population: str | None = None  # step 8's population, in place of a round
    repeat: bool = False  # step 8's one repeat

    def __post_init__(self) -> None:
        if self.repeat and self.population != REPEAT_POPULATION:
            raise InputError(f"--repeat is for --population {REPEAT_POPULATION} only")

    @property
    def is_recheck(self) -> bool:
        return self.config is not None or self.population is not None

    @property
    def round_id(self) -> int | str:
        return RECHECK if self.is_recheck else self.round

    @property
    def arms(self) -> tuple[str, ...]:
        return (REFERENCE, *((RECHECK,) if self.is_recheck else ROUNDS[self.round][0]))

    @property
    def block(self) -> tuple[int, int]:
        if self.repeat:
            return REPEAT_SEEDS
        return RECHECK_SEEDS if self.is_recheck else ROUNDS[self.round][1]

    @property
    def plumbing_block(self) -> tuple[int, int]:
        return PLUMBING_SEEDS if self.population is None else POPULATION_PLUMBING_SEEDS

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


# --------------------------------------------------------------------------------------
# Configs
# --------------------------------------------------------------------------------------


def base_config() -> pc.Config:
    return pc.load_base(T_CONFIG)


def light_config(arm: str, base: pc.Config | None = None) -> pc.Config:
    """T with the arm's lever changed on every informed seat."""
    key, value = LEVERS[arm]
    cfg = copy.deepcopy(base if base is not None else base_config())
    for seat in cfg["seats"]:
        if seat["type"] == p3.INFORMED_TYPE:
            seat[key] = value
    return cfg


def arm_configs() -> dict[str, pc.Config]:
    return {REFERENCE: base_config(), **{arm: light_config(arm) for arm in LEVERS}}


def recheck_config(path: str | Path) -> pc.Config:
    """The config to re-check, refused unless it is ``light_L5.json`` in everything but the
    half-spreads of its four fixed-spread makers."""
    try:
        cfg = json.loads(Path(path).read_text(encoding="utf-8"))
        widths = [s.get("half_spread_ticks") for s in cfg["seats"] if s["type"] == pc.MAKER_TYPE]
        light = pc.field(widths, base=pc.regime_base("light"))
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as exc:
        raise InputError(f"{path}: not a usable config: {exc!r}") from None
    if len(widths) != 4 or cfg != light:
        raise InputError(f"{path}: not the light market with four fixed-spread makers")
    return cfg


def population_paths(population: str) -> dict[str, Path]:
    """Step 8's two configs: 4c's population in T's place, and the light one."""
    return {
        REFERENCE: REPO / "configs" / "phase4c" / f"{population}.json",
        RECHECK: LIGHT_DIR / f"selective_{population}.json",
    }


def matches_frozen(config: Mapping[str, Any], base: pc.Config) -> bool:
    """Is one seed's evaluate-mode config ``base`` with, at most, other drawn strategies on the
    dealer seats?"""
    got = pt._strip_run(config)
    for seat, want in zip(got.get("seats", []), base["seats"], strict=False):
        if want["type"] == c4c.DEALER_TYPE:
            for key in DRAWN_KEYS:
                if key in seat:
                    seat[key] = want[key]
    return got == pt._strip_run(base)


def evaluate_meta(
    directory: Path,
    *,
    plumbing: bool,
    seeds: tuple[int, int],
    swap: Mapping[str, Any] | None = None,
    allow_diverged: bool = False,
) -> dict[str, Any]:
    """The top-level run_meta.json of one evaluate run (written last, so its absence means the
    run did not finish), refused unless it is of ``seeds``, has exactly this ``swap`` (none: no
    such key), names its build and hashes, and no run of it diverged (``allow_diverged``: the
    count must be there, and may be above 0)."""
    path = Path(directory) / "run_meta.json"
    meta = c4c._object(c4c._read(path), path)
    c4c._expect(meta, "mode", "evaluate", path)
    c4c._expect(meta, "plumbing", plumbing, path)
    c4c._expect(meta, "seeds", {"first": seeds[0], "last": seeds[1]}, path)
    if meta.get("swap") != swap:
        raise InputError(f"{path}: swap is {meta.get('swap')!r}, expected {swap!r}")
    for key in ("git_commit", "config_hash", "learn_hash", "input_hash"):
        if not isinstance(meta.get(key), str) or not meta[key]:
            raise InputError(f"{path}: no {key}")
    try:
        diverged = c4c._diverged(meta)
    except (KeyError, TypeError):
        raise InputError(f"{path}: no integer diverged_runs") from None
    if diverged != 0 and not allow_diverged:
        raise InputError(f"{path}: {diverged} diverged run(s)")
    return meta


def expected_configs(settings: Settings) -> dict[str, pc.Config]:
    """What each arm's runs must have used."""
    if settings.population is not None:
        paths = population_paths(settings.population)
        return {arm: pc.load_base(path) for arm, path in paths.items()}
    if settings.config is None:
        return arm_configs()
    return {REFERENCE: base_config(), RECHECK: recheck_config(settings.config)}


def config_path(arm: str, light_dir: Path = LIGHT_DIR) -> Path:
    return T_CONFIG if arm == REFERENCE else Path(light_dir) / f"light_{arm}.json"


def write_light_configs(out_dir: str | Path) -> list[Path]:
    return [pc.write_config(light_config(arm), config_path(arm, Path(out_dir))) for arm in LEVERS]


# --------------------------------------------------------------------------------------
# Seeds
# --------------------------------------------------------------------------------------


def check_seeds(
    seeds: Sequence[int], *, plumbing: bool, settings: Settings = REAL, name: str | None = None
) -> None:
    """Exactly the round's (or re-check's) seeds; with ``plumbing``, two or more of 1,900-1,949
    (step 8: of 1,600-1,699)."""
    got = sorted(seeds)
    low_p, high_p = settings.plumbing_block
    if plumbing:
        seedrange.check_range(got, [(low_p, high_p)])
        if len(got) < 2:
            raise seedrange.SeedRangeError("a plumbing run needs at least 2 seeds")
        return
    low, high = settings.block
    want = sorted(settings.seeds) if settings.seeds is not None else list(range(low, high + 1))
    if got != want:
        name = name or ("the re-check" if settings.is_recheck else f"round {settings.round}")
        raise seedrange.SeedRangeError(
            f"{name} uses seeds {want[0]}-{want[-1]} ({len(want)} seeds) only; "
            f"other seeds need --plumbing ({low_p}-{high_p})"
        )


# --------------------------------------------------------------------------------------
# run
# --------------------------------------------------------------------------------------


def _runner_commit(runner: str, launcher: meas.Launcher, *, allow_dirty: bool = False) -> str:
    """The build's git commit, from a short run on a plumbing seed (``--version`` does not
    print it). A dirty or unknown build is refused (``allow_dirty``: a rehearsal of code that
    is not committed yet)."""
    seed = PLUMBING_SEEDS[0]
    with tempfile.TemporaryDirectory(prefix="phase6_probe_") as tmp:
        out = Path(tmp) / "probe"
        cmd = [
            runner, "--config", str(T_CONFIG), "--out", str(out), "--seed", str(seed),
            "--steps", str(PROBE_STEPS), "--log", "summary",
        ]  # fmt: skip
        code, _, stderr = launcher(cmd)
        if code != 0:
            raise InputError(f"runner probe exit {code}: {stderr.strip()[:300]}")
        try:
            text = (out / f"seed_{seed}" / "run_meta.json").read_text(encoding="utf-8")
            commit = str(json.loads(text)["git_commit"])
        except (OSError, ValueError, KeyError) as exc:
            raise InputError(f"runner probe wrote no usable run_meta.json: {exc}") from None
    if commit in ("", "unknown") or (commit.endswith("-dirty") and not allow_dirty):
        raise InputError(f"runner git_commit {commit!r}: a dirty or unknown build is refused")
    return commit


def run_arms(
    runner: str | Path,
    out: str | Path,
    seeds: tuple[int, int],
    *,
    plumbing: bool = False,
    settings: Settings = REAL,
    processes: int = 5,
    light_dir: str | Path = LIGHT_DIR,
    mixes: Mapping[str, tuple[str | Path, str | None]] | None = None,
    threads: int = 1,
    launcher: meas.Launcher = meas.default_launcher,
) -> Path:
    """Run every arm with ``--log full`` into ``out/<arm>/`` and write ``out/run.json``. Step 8
    runs evaluate mode on ``threads`` threads per arm, ``mixes[arm]`` being the arm's mixes file
    and its expected learn hash (optional only with ``plumbing``)."""
    lo, hi = seeds
    check_seeds(range(lo, hi + 1), plumbing=plumbing, settings=settings)
    runner, out = Path(runner).resolve(), Path(out).resolve()
    if not runner.is_file():
        raise InputError(f"no runner at {runner}")
    if out.exists():
        raise InputError(f"output directory {out} already exists")
    if processes < 1 or threads < 1:
        raise InputError("--processes and --threads must be >= 1")
    if (mixes is None) != (settings.population is None):
        raise InputError("mixes files are needed by --population and by nothing else")
    for arm, (path, learn_hash) in (mixes or {}).items():
        if path is None or not Path(path).is_file():
            raise InputError(f"{arm}: no mixes file at {path}")
        if learn_hash is None and not plumbing:
            raise InputError(f"{arm}: the mixes file's expected learn hash is required")
    expected = expected_configs(settings)  # refuses an unusable re-check config
    if settings.population is not None:
        configs = population_paths(settings.population)
    elif settings.config is not None:
        configs = {REFERENCE: T_CONFIG, RECHECK: Path(settings.config).resolve()}
    else:
        configs = {arm: config_path(arm, Path(light_dir).resolve()) for arm in settings.arms}
        for arm in settings.arms[1:]:
            path = configs[arm]
            if not path.is_file() or path.read_text(encoding="utf-8") != pc.canonical_text(
                expected[arm]
            ):
                raise InputError(f"{path} is missing or differs from the generated config")
    commit = _runner_commit(str(runner), launcher)

    out.mkdir(parents=True)
    record = {
        "runner": str(runner),
        "git_commit": commit,
        "round": settings.round_id,
        "seeds": [lo, hi],
        "steps": settings.steps,
        "plumbing": plumbing,
        "configs": {arm: str(path) for arm, path in configs.items()},
    }
    if mixes is not None:
        record["population"] = settings.population
        if settings.repeat:
            record["repeat"] = True
        record["mixes"] = {
            arm: {"path": str(Path(path).resolve()), "learn_hash": learn_hash}
            for arm, (path, learn_hash) in mixes.items()
        }
    (out / "run.json").write_text(json.dumps(record, indent=2) + "\n", encoding="utf-8")
    commands = {
        arm: [
            str(runner),
            "--config",
            str(configs[arm]),
            "--out",
            str(out / arm),
            "--seeds",
            f"{lo}..{hi}",
            "--steps",
            str(settings.steps),
            "--log",
            "full",
        ]  # fmt: skip
        for arm in settings.arms
    }
    if mixes is not None:
        for arm, (path, learn_hash) in mixes.items():
            commands[arm] = [
                str(runner),
                "--config", str(configs[arm]),
                "--mode", "evaluate",
                "--mixes", str(Path(path).resolve()),
                "--seeds", f"{lo}..{hi}",
                "--log", "full",
                "--threads", str(threads),
                "--out", str(out / arm),
                *(["--expect-learn-hash", learn_hash] if learn_hash is not None else []),
                *(["--plumbing"] if plumbing else []),
            ]  # fmt: skip
    with ThreadPoolExecutor(max_workers=processes) as pool:
        results = dict(zip(commands, pool.map(launcher, commands.values()), strict=True))
    failed = [
        f"{arm}: exit {code}: {stderr.strip()[:300]}"
        for arm, (code, _, stderr) in results.items()
        if code != 0
    ]
    if failed:
        raise InputError("runner failed; " + "; ".join(failed))
    return out


# --------------------------------------------------------------------------------------
# Reduction
# --------------------------------------------------------------------------------------


def informed_shares(
    trades: p3.Trades, agents: Sequence[int], window: tuple[int, int]
) -> tuple[int, int, dict[int, int]]:
    """In the window's steps: shares of the trades with an informed seat on either side (each
    trade counted once), shares of all trades, and each informed seat's shares."""
    inside = (trades.step >= window[0]) & (trades.step <= window[1])
    qty = trades.qty[inside]
    incoming, resting = trades.incoming[inside], trades.resting[inside]
    either = np.isin(incoming, list(agents)) | np.isin(resting, list(agents))
    by_seat = {a: int(qty[(incoming == a) | (resting == a)].sum()) for a in agents}
    return int(qty[either].sum()), int(qty.sum()), by_seat


@dataclass
class _Arm:
    """One arm reduced, one seed at a time. Holds no maker number."""

    seeds: list[int]
    summaries: list[p3.Summary]
    thin: list[ps.SeedData]  # market columns only
    shares: list[tuple[int, int, dict[int, int]]]
    quiet: list[float]
    stressed: list[float]
    lags: dict[int, int]
    incomplete: list[int]


def _reduce(
    scan: list, settings: Settings, *, each: Callable[[ps.SeedData], None] | None = None
) -> _Arm:
    """``each`` is called with every seed's loaded logs, before they are released."""
    out = _Arm([], [], [], [], [], [], {}, [])
    p3s = settings.p3()
    window = slice(settings.window_full[0] - 1, settings.window_full[1])
    for data, trades, parents in p3._items(scan):
        if each is not None:
            each(data)
        s = pr.summarize_roles(data, trades, parents, p3s)
        if s.thin is not None:
            out.thin.append(s.thin)
            s.thin = None
        out.seeds.append(data.seed)
        out.summaries.append(s)
        informed = pr.roles_of(data.meta).informed
        out.lags = {seat.agent: int(seat.cfg["lag_steps"]) for seat in informed}
        if not (
            data.n_steps == settings.steps and data.meta.get("steps_completed") == settings.steps
        ):
            out.incomplete.append(data.seed)
            continue
        out.shares.append(informed_shares(trades, list(out.lags), settings.window_full))
        err = np.abs(data.market["reference_price"] - data.market["fundamental"])[window]
        regime = data.market["regime"][window]
        for name, values in (("quiet", out.quiet), ("stressed", out.stressed)):
            if (regime == name).any():
                values.append(float(np.mean(err[regime == name])))
    return out


# --------------------------------------------------------------------------------------
# Conditions and selection
# --------------------------------------------------------------------------------------


def _interval_check(
    id_: str, arm: str, statistic: str, threshold: str, iv, bound: float
) -> CheckResult:
    passed = bool(iv.high <= bound)
    return CheckResult(id_, arm, statistic, iv.estimate, iv.low, iv.high, threshold, passed, True)


def shares_check(arm: str, cand: np.ndarray, ref: np.ndarray, settings: Settings) -> CheckResult:
    """Condition 1: mean informed shares per seed, candidate over T, paired bootstrap."""
    statistic = "mean informed shares per seed, candidate / T"
    threshold = f"upper end of 95% CI <= {SHARES_MAX_RATIO}"
    if float(np.mean(ref)) == 0.0:
        return p3._unev("SHARES", arm, statistic, threshold, "T has no informed shares")
    iv = ps._bootstrap_ratio(cand, ref, settings.p3().ps())
    return _interval_check("SHARES", arm, statistic, threshold, iv, SHARES_MAX_RATIO)


def level_check(arm: str, cand: np.ndarray, ref: np.ndarray, settings: Settings) -> CheckResult:
    """Condition 3: paired mean of ln(mean |ref - V| candidate / the same in T)."""
    statistic = "mean over seeds of ln(mean |ref - V| candidate / T), steps 1,001-10,000"
    threshold = "upper end of 95% CI <= ln 2"
    d, why = p3._paired_log_ratio(cand, ref)
    if d is None:
        return p3._unev("LEVEL", arm, statistic, threshold, why)
    iv = p3._boot_mean(d, settings.p3())
    return _interval_check("LEVEL", arm, statistic, threshold, iv, LEVEL_MAX_LOG_RATIO)


def _not_run(id_: str, arm: str, why: str) -> CheckResult:
    return p3._unev(id_, arm, "needs complete runs", "see ADR-012", why)


def _conditions(
    arm: str, reduced: _Arm, ref: _Arm, settings: Settings
) -> dict[int, list[CheckResult]]:
    if reduced.incomplete:
        why = f"{len(reduced.incomplete)} incomplete seed(s)"
        population = [_not_run(i, arm, why) for i in ("ANCHOR", "ST1", "ST2", "ST3", "CAPSHARE")]
    else:
        data = p3.ConfigData(arm, reduced.summaries, reduced.thin)
        population = [
            replace(r, id=r.id.removesuffix("-T"))
            for r in pr.population_checks(data, settings.p3())
        ]
    by_id = {r.id: r for r in population}
    out = {
        2: [by_id["ANCHOR"], by_id["CAPSHARE"]],
        4: [by_id["ST1"], by_id["ST2"], by_id["ST3"]],
    }
    if arm == REFERENCE:
        return out
    if reduced.incomplete or ref.incomplete:
        why = "incomplete seeds in the arm or in T"
        out[1] = [_not_run("SHARES", arm, why)]
        out[3] = [_not_run("LEVEL", arm, why)]
    else:
        cand_shares, ref_shares = (
            np.array([x[0] for x in a.shares], dtype=float) for a in (reduced, ref)
        )
        out[1] = [shares_check(arm, cand_shares, ref_shares, settings)]
        out[3] = [
            level_check(
                arm,
                np.array([s.err_ref for s in reduced.summaries]),
                np.array([s.err_ref for s in ref.summaries]),
                settings,
            )
        ]
    return {n: out[n] for n in (1, 2, 3, 4)}


def _mean(values: Sequence[float]) -> float | None:
    return float(np.mean(values)) if len(values) else None


def _reported(reduced: _Arm, ratio: float | None) -> dict[str, Any]:
    once = [x[0] for x in reduced.shares]
    total = sum(x[1] for x in reduced.shares)
    errors = [s.err_ref for s in reduced.summaries if math.isfinite(s.err_ref)]
    return {
        "achieved_ratio": ratio,
        "informed_shares_per_seed": _mean(once),
        "informed_share_of_volume": sum(once) / total if total else None,
        "shares_by_seat": {a: _mean([x[2][a] for x in reduced.shares]) for a in reduced.lags},
        "lag_by_seat": reduced.lags,
        "mean_abs_ref_v": _mean(errors),
        "mean_abs_ref_v_quiet": _mean(reduced.quiet),
        "mean_abs_ref_v_stressed": _mean(reduced.stressed),
    }


def select(
    qualifies: Mapping[str, bool], integrity_failures: Sequence[str]
) -> tuple[str | None, str]:
    """The first candidate in the order of ``LEVERS`` that meets every condition. An integrity
    failure in any arm means no selection."""
    if integrity_failures:
        return None, f"no selection: integrity failure ({', '.join(integrity_failures)})"
    for arm in LEVERS:
        if qualifies.get(arm):
            return arm, f"selected: {arm}"
    return None, "none qualifies: goes to the user"


def recheck_verdict(
    passed: bool, integrity_failures: Sequence[str], *, repeat: bool = False
) -> tuple[str | None, str]:
    """The outcome of step 1b or step 8 for its one config."""
    failed = "fails: cell D is dropped" if repeat else "fails: goes to the user"
    if integrity_failures:
        return None, f"{failed} (integrity failure: {', '.join(integrity_failures)})"
    return (RECHECK, "passes") if passed else (None, failed)


@dataclass
class ArmReport:
    integrity: list[CheckResult]
    conditions: dict[int, list[CheckResult]]  # T has 2 and 4 only
    qualifies: bool | None  # None for T, which is not a candidate
    reported: dict[str, Any]
    config_hash: str
    learn_hash: str | None = None  # step 8 only, as is mixes_hash
    mixes_hash: str | None = None


@dataclass
class Report:
    arms: dict[str, ArmReport]
    selected: str | None
    selection: str
    integrity_failures: list[str]
    seeds: list[int]
    git_commit: str
    plumbing: bool
    round: int | str
    population: str | None = None  # step 8 only
    repeat: bool = False


# --------------------------------------------------------------------------------------
# analyze
# --------------------------------------------------------------------------------------


def _scans(
    run_dir: Path, plumbing: bool, settings: Settings
) -> tuple[dict[str, list], dict[str, dict[str, Any]]]:
    """Every arm's (seed, directory, run_meta), refused unless the seeds, configs, log mode,
    step count and commit are as the rule needs; and, for step 8, each arm's root run_meta."""
    scans = {arm: lh._scan(run_dir / arm) for arm in settings.arms}
    block = [s for s, _, _ in scans[REFERENCE]]
    try:
        check_seeds(block, plumbing=plumbing, settings=settings)
    except seedrange.SeedRangeError as exc:
        raise InputError(str(exc)) from None
    expected = expected_configs(settings)
    drawn = settings.population is not None
    roots: dict[str, dict[str, Any]] = {}
    if drawn:
        for arm in settings.arms:
            roots[arm] = evaluate_meta(
                run_dir / arm, plumbing=plumbing, seeds=(block[0], block[-1])
            )
            c4c._expect(roots[arm], "log", "full", run_dir / arm)
    problems: list[str] = []
    for arm, scan in scans.items():
        problems += arm_problems(arm, scan, block, expected[arm], settings, drawn=drawn)
    commits = {str(m["git_commit"]) for scan in scans.values() for _, _, m in scan}
    commits = sorted(commits | {root["git_commit"] for root in roots.values()})
    if len(commits) != 1:
        problems.append(f"the arms have different git_commit values {commits}")
    if problems:
        raise InputError("; ".join(problems))
    return scans, roots


def arm_problems(
    arm: str,
    scan: list,
    block: Sequence[int],
    want: pc.Config,
    settings: Settings,
    *,
    drawn: bool = False,
) -> list[str]:
    """One arm's full-log batch against its seeds and config (``drawn``: evaluate mode, where
    the dealers' strategies differ by seed)."""
    problems = p3.seed_set_problems(arm, [s for s, _, _ in scan], block)
    problems += p3._batch_problems(arm, scan, settings.p3(), count=2, one_hash=not drawn)
    metas = [m for _, _, m in scan]
    if any(m.get("log") != "full" for m in metas):
        problems.append(f"{arm}: every run needs --log full")
    configs = [m.get("config", {}) for m in metas]
    if drawn:
        same = all(matches_frozen(c, want) for c in configs)
    else:
        stripped = pt._strip_run(want)
        same = all(pt._strip_run(c) == stripped for c in configs)
    if not same:
        problems.append(f"{arm}: run_meta config differs from the arm's config")
    return problems


def analyze(run_dir: str | Path, *, plumbing: bool = False, settings: Settings = REAL) -> Report:
    scans, roots = _scans(Path(run_dir).resolve(), plumbing, settings)
    reduced = {arm: _reduce(scan, settings) for arm, scan in scans.items()}
    ref = reduced[REFERENCE]
    arms: dict[str, ArmReport] = {}
    failures: list[str] = []
    for arm in settings.arms:
        integrity = pr.integrity_checks(reduced[arm].summaries, arm)
        failures += [f"{arm}: {r.id}" for r in integrity if r.passed is not True]
        conditions = _conditions(arm, reduced[arm], ref, settings)
        if arm == REFERENCE:
            qualifies, ratio = None, 1.0
        else:
            qualifies = all(r.passed is True for rows in conditions.values() for r in rows)
            ratio = conditions[1][0].estimate
        root = roots.get(arm)
        arms[arm] = ArmReport(
            integrity,
            conditions,
            qualifies,
            _reported(reduced[arm], ratio),
            str((root or scans[arm][0][2])["config_hash"]),
            root and root["learn_hash"],
            root and root["input_hash"],
        )
    if not settings.is_recheck:
        selected, text = select({a: bool(arms[a].qualifies) for a in settings.arms[1:]}, failures)
    else:
        selected, text = recheck_verdict(
            bool(arms[RECHECK].qualifies), failures, repeat=settings.repeat
        )
    return Report(
        arms,
        selected,
        text,
        failures,
        ref.seeds,
        str(scans[REFERENCE][0][2]["git_commit"]),
        plumbing,
        settings.round_id,
        settings.population,
        settings.repeat,
    )


# --------------------------------------------------------------------------------------
# Rendering
# --------------------------------------------------------------------------------------


def _check_dict(r: CheckResult) -> dict[str, Any]:
    return {
        "id": r.id,
        "statistic": r.statistic,
        "estimate": r.estimate,
        "low": r.low,
        "high": r.high,
        "threshold": r.threshold,
        "passed": r.passed,
        "note": r.note,
    }


def report_json(report: Report) -> str:
    doc = {
        "round": report.round,
        "selected": report.selected,
        "selection": report.selection,
        "integrity_failures": report.integrity_failures,
        "seeds": [report.seeds[0], report.seeds[-1], len(report.seeds)],
        "git_commit": report.git_commit,
        "plumbing": report.plumbing,
        "arms": {
            arm: {
                "config_hash": a.config_hash,
                "qualifies": a.qualifies,
                "integrity": [_check_dict(r) for r in a.integrity],
                "conditions": {
                    n: [_check_dict(r) for r in rows] for n, rows in a.conditions.items()
                },
                "reported": a.reported,
            }
            for arm, a in report.arms.items()
        },
    }
    if report.population is not None:
        doc["population"] = report.population
        if report.repeat:
            doc["repeat"] = True
        for arm, a in report.arms.items():
            doc["arms"][arm].update(learn_hash=a.learn_hash, mixes_hash=a.mixes_hash)
    return json.dumps(pt._jsonable(doc), indent=2) + "\n"


def _num(value: float | None) -> str:
    return "-" if value is None or math.isnan(value) else f"{value:.6g}"


def _word(passed: bool) -> str:
    return "PASS" if passed else "FAIL"


def _table(header: Sequence[str], rows: Sequence[Sequence[str]]) -> list[str]:
    lines = ["| " + " | ".join(header) + " |", "|" + "---|" * len(header)]
    lines += ["| " + " | ".join(c.replace("|", "\\|") for c in row) + " |" for row in rows]
    return lines


def report_markdown(report: Report) -> str:
    lines = ["# ADR-012 Decision 1: the informed-light population", ""]
    if report.plumbing:
        lines += ["**PLUMBING RUN: not a result.**", ""]
    name = "re-check" if report.round == RECHECK else f"round {report.round}"
    lines += [f"**{name}: {report.selection}**", ""]
    if report.population is not None:
        paths = {
            a: p.relative_to(REPO).as_posix()
            for a, p in population_paths(report.population).items()
        }
        lines += [
            f"**ADR-012 step 8, {report.population}"
            f"{', the one repeat' if report.repeat else ''}: T below is 4c's population "
            f"({paths[REFERENCE]}), not configs/phase4a/T.json; recheck is {paths[RECHECK]}. "
            "Evaluate mode, frozen mixes, no swap.**",
            "",
        ]

    summary = []
    for arm, a in report.arms.items():
        words = [
            _word(all(r.passed is True for r in a.conditions[n]))
            if n in a.conditions
            else "reference"
            for n in (1, 2, 3, 4)
        ]
        qualifies = "not a candidate" if a.qualifies is None else ("yes" if a.qualifies else "no")
        integrity = _word(all(r.passed is True for r in a.integrity))
        summary.append([arm, *words, integrity, qualifies])
    lines += _table(
        ["arm", "1 lighter", "2 anchored", "3 level", "4 stationary", "integrity", "qualifies"],
        summary,
    )

    checks = []
    for arm, a in report.arms.items():
        for n, rows in [("integrity", a.integrity), *a.conditions.items()]:
            for r in rows:
                ci = "-" if r.low is None else f"[{_num(r.low)}, {_num(r.high)}]"
                note = f" [{r.note}]" if r.note else ""
                checks.append(
                    [
                        arm,
                        str(n),
                        r.id,
                        r.statistic + note,
                        _num(r.estimate),
                        ci,
                        r.threshold,
                        _word(r.passed is True),
                    ]
                )
    lines += ["", "## Checks", ""]
    lines += _table(
        ["arm", "condition", "check", "statistic", "estimate", "95% CI", "threshold", "result"],
        checks,
    )

    reported = []
    for arm, a in report.arms.items():
        x = a.reported
        seats = ", ".join(
            f"seat {agent} (lag {x['lag_by_seat'][agent]}): {_num(v)}"
            for agent, v in x["shares_by_seat"].items()
        )
        reported.append(
            [
                arm,
                _num(x["achieved_ratio"]),
                _num(x["informed_shares_per_seed"]),
                _num(x["informed_share_of_volume"]),
                seats,
                _num(x["mean_abs_ref_v"]),
                _num(x["mean_abs_ref_v_quiet"]),
                _num(x["mean_abs_ref_v_stressed"]),
            ]
        )
    lines += ["", "## Reported (steps 1,001-10,000)", ""]
    lines += _table(
        [
            "arm",
            "achieved ratio",
            "informed shares per seed",
            "informed share of volume",
            "informed shares by seat",
            "mean abs(ref - V)",
            "quiet",
            "stressed",
        ],
        reported,
    )
    hashes = ", ".join(f"{arm} {a.config_hash}" for arm, a in report.arms.items())
    lines += [
        "",
        f"- seeds: {report.seeds[0]}..{report.seeds[-1]} ({len(report.seeds)})",
        f"- git_commit: {report.git_commit}",
        f"- config_hash: {hashes}",
    ]
    if report.population is not None:
        for key in ("learn_hash", "mixes_hash"):
            values = ", ".join(f"{arm} {getattr(a, key)}" for arm, a in report.arms.items())
            lines.append(f"- {key}: {values}")
    lines.append("")
    return "\n".join(lines)


# --------------------------------------------------------------------------------------
# Command line (nothing runs on import)
# --------------------------------------------------------------------------------------


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="phase6_light", description=__doc__.split("\n")[0])
    sub = parser.add_subparsers(dest="command", required=True)
    configs = sub.add_parser("configs", help="write the candidate configs")
    configs.add_argument("--out", default=str(LIGHT_DIR))
    run = sub.add_parser("run", help="run T and the round's candidates, or the re-check")
    run.add_argument("--runner", required=True)
    run.add_argument("--out", required=True, help="a new directory")
    run.add_argument(
        "--seeds", help="a..b (default: the round's or re-check's; required with --plumbing)"
    )
    run.add_argument("--plumbing", action="store_true", help="seeds 1900-1949 only")
    run.add_argument("--processes", type=int, default=5)
    analysis = sub.add_parser("analyze", help="apply the selection rule to a run directory")
    analysis.add_argument("--dir", required=True)
    analysis.add_argument("--out", help="path prefix; writes .md and .json")
    analysis.add_argument("--plumbing", action="store_true")
    for name, label in (("reference", "4c's"), ("light", "the light")):
        run.add_argument(f"--{name}-mixes", help=f"--population only: {label} mixes (final.json)")
        run.add_argument(f"--{name}-learn-hash", help="its expected learn hash")
    run.add_argument("--threads", type=int, default=6, help="--population only, per arm")
    for command in (run, analysis):
        which = command.add_mutually_exclusive_group()
        which.add_argument("--round", type=int, choices=sorted(ROUNDS), help="default: 1")
        which.add_argument(
            "--config", help="re-check this light-regime config against T (seeds 3300-3499)"
        )
        which.add_argument(
            "--population", choices=POPULATIONS, help="step 8: re-check a dealer population"
        )
        command.add_argument(
            "--repeat", action="store_true", help="step 8's one repeat: N4, seeds 4100-5099"
        )
    return parser


def main(
    argv: Sequence[str] | None = None,
    *,
    settings: Settings = REAL,
    launcher: meas.Launcher = meas.default_launcher,
) -> int:
    """Exit 0: done; 1: analyze found an integrity failure; 2: an input error, a refused seed
    set or a failed runner. ``settings`` and ``launcher`` are overridden only by the unit tests."""
    args = _parser().parse_args(argv)
    try:
        settings = replace(
            settings,
            round=getattr(args, "round", None) or 1,
            config=getattr(args, "config", None),
            population=getattr(args, "population", None),
            repeat=getattr(args, "repeat", False),
        )
        if args.command == "configs":
            write_light_configs(args.out)
            return 0
        if args.command == "run":
            if args.seeds is None and args.plumbing:
                raise InputError("--plumbing needs --seeds")
            seeds = settings.block if args.seeds is None else pt._seed_pair(args.seeds)
            given = {
                REFERENCE: (args.reference_mixes, args.reference_learn_hash),
                RECHECK: (args.light_mixes, args.light_learn_hash),
            }
            none = all(value is None for pair in given.values() for value in pair)
            run_arms(
                args.runner,
                args.out,
                seeds,
                plumbing=args.plumbing,
                settings=settings,
                processes=args.processes,
                mixes=None if none and settings.population is None else given,
                threads=args.threads,
                launcher=launcher,
            )
            return 0
        report = analyze(args.dir, plumbing=args.plumbing, settings=settings)
    except (InputError, ValueError) as exc:  # SeedRangeError is a ValueError
        print(f"error: {exc}", file=sys.stderr)
        return 2
    text = report_markdown(report)
    sys.stdout.write(text)
    if args.out:
        Path(args.out + ".md").write_text(text, encoding="utf-8", newline="\n")
        Path(args.out + ".json").write_text(report_json(report), encoding="utf-8", newline="\n")
    return 1 if report.integrity_failures else 0


if __name__ == "__main__":
    sys.exit(main())
