"""Phase 4a tuning harness (ADR-009 s4 and s7; thresholds file, "Tuning").

Plans and runs the deviation matrix (and the N = 1 profile) with the runner, reads the
``summary.csv`` of each cell, and computes the tuned field by ADR-009 s4's rule: ``ebar(w', w)``
is the mean over seeds of the first maker seat's ``edge_fund`` (seat index 4, account 5) with the
deviator at w' and the other three makers at w; ``g(w) = max_w' ebar(w', w) - ebar(w, w)``;
``w* = argmin g`` with exact ties to the smaller w.

Seed guard: the matrix and the N = 1 profile accept seeds 701-900 only, timing and plumbing
901-999 only, and every use refuses 50,000-50,999 and 1,000,000 and up. Nothing here runs by
itself: ``main`` has three subcommands (``timing``, ``run``, ``analyze``).

ADR-012 step 1 repeats the tuning in the light regime (``--regime light`` on ``run`` and
``analyze``): the same grid, rule and report with the light trader seats in every cell, on seeds
2,200-2,399 in place of 701-900. Timing and plumbing stay on 901-999.

Per run, MK4 (from ``run_meta.json``: status ``running``, all steps completed, the three
expected-zero counters 0) and the summary-mode ACCT parts are applied; any failure makes
``analyze_matrix`` and ``analyze_n1`` refuse to compute g (a halted run stops tuning).
"""

from __future__ import annotations

import argparse
import copy
import csv
import json
import math
import subprocess
import sys
import time
from collections.abc import Mapping, Sequence
from concurrent.futures import FIRST_COMPLETED, Future, ThreadPoolExecutor, wait
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np

from equilibrium_analysis import phase4a_configs as pc
from equilibrium_analysis import phase4a_metrics as pm
from equilibrium_analysis import seeds as seedrange

GRID = (1, 2, 3, 4, 5, 6, 8, 10, 12, 16, 20)
EXTENSION = (24, 32, 48)
EXTENDED_GRID = (*GRID, *EXTENSION)
FOCAL_GAP = (17, 18, 19, 64)  # ADR-012 step 1c, chosen after the light matrix was seen
GRID24 = (*range(1, 21), 24, 32, 48, 64)  # every Phase 6 baseline (headline plan)
GRID24_HAVE = {  # the w* column's widths that were already run, by run directory
    "heavy": {"matrix": GRID},
    "light": {"extension": EXTENDED_GRID, "focal": FOCAL_GAP},
}
TUNE_SEEDS = (701, 900)
LIGHT_TUNE_SEEDS = (2_200, 2_399)
RECHECK_SEEDS = (3_300, 3_499)  # ADR-012 step 1b
PLUMBING_SEEDS = (901, 999)
FIELD7_SEEDS = (2_900, 3_299)  # ADR-012 step 7, both regimes' blocks
FIELD7_PLUMBING_SEEDS = (1_600, 1_699)  # evaluate --plumbing
TEST_SEEDS_FROM = seedrange.TEST_FROM
FIRST_MAKER_AGENT = 5  # four trader seats (indices 0-3) are accounts 1-4; maker seat 4 is account 5
TUNE_STEPS = 10_000
SIX_HOURS = 6 * 3600.0
RUN_DIR_DEFAULT = Path("data") / "sim_results" / "phase4a_tune"
T_CONFIG = pc.BASE_CONFIG.parent / "phase4a" / "T.json"
INFORMED_AGENTS = (1, 2, 3)
LIGHT_RUN_DIR_DEFAULT = Path("data") / "sim_results" / "phase4a_tune_light"

_USES = {
    "matrix": TUNE_SEEDS,
    "n1": TUNE_SEEDS,
    "recheck": RECHECK_SEEDS,
    "field7": FIELD7_SEEDS,
    "field7_plumbing": FIELD7_PLUMBING_SEEDS,
    "timing": PLUMBING_SEEDS,
    "plumbing": PLUMBING_SEEDS,
}


class SeedRangeError(ValueError):
    """A seed range that the use is not allowed to touch."""


class RefusedError(RuntimeError):
    """The analysis refuses to compute: a failed run, a missing cell, inconsistent inputs."""


def check_seed_range(use: str, lo: int, hi: int, regime: str = "heavy") -> None:
    if regime not in pc.REGIME_BASES:
        raise ValueError(f"unknown regime {regime!r}")
    if use not in _USES:
        raise SeedRangeError(f"unknown seed use {use!r}; expected one of {sorted(_USES)}")
    if lo > hi:
        raise SeedRangeError(f"seed range {lo}..{hi} is empty")
    if hi >= TEST_SEEDS_FROM:
        raise SeedRangeError(f"seeds {lo}..{hi} reach the test seeds (>= {TEST_SEEDS_FROM})")
    if seedrange.range_overlaps_reserved(lo, hi):
        raise SeedRangeError(
            f"seeds {lo}..{hi} overlap the reserved blocks {list(seedrange.RESERVED)}"
        )
    light_tuning = regime == "light" and use in ("matrix", "n1")
    allowed = LIGHT_TUNE_SEEDS if light_tuning else _USES[use]
    if lo < allowed[0] or hi > allowed[1]:
        raise SeedRangeError(f"{use} accepts seeds {allowed[0]}-{allowed[1]} only, got {lo}..{hi}")


# --------------------------------------------------------------------------------------
# Reading one cell
# --------------------------------------------------------------------------------------


@dataclass
class CellResult:
    """One config's first-maker numbers per seed, plus any MK4 or ACCT problems found."""

    seeds: np.ndarray
    edge: np.ndarray
    pnl_fund: np.ndarray
    problems: list[str]


def mk4_problems(meta: Mapping[str, Any], seed: int) -> list[str]:
    problems: list[str] = []
    if meta.get("status") != "running":
        problems.append(f"seed {seed}: status {meta.get('status')!r}")
    if meta.get("steps_completed") != meta.get("steps_requested"):
        problems.append(
            f"seed {seed}: steps_completed {meta.get('steps_completed')} "
            f"< steps_requested {meta.get('steps_requested')}"
        )
    stats = meta.get("stats", {})
    for key in ("maker_marketable", "rejected_orders", "rejected_cancels"):
        if stats.get(key) != 0:
            problems.append(f"seed {seed}: {key} = {stats.get(key)}")
    return problems


def _strip_run(cfg: Mapping[str, Any]) -> dict[str, Any]:
    """A config without ``run.seed`` and ``run.steps`` (the second is checked through
    ``steps_requested``), as ``phase4a_sanity`` does before comparing configs."""
    out = copy.deepcopy(dict(cfg))
    run = out.get("run")
    if isinstance(run, dict):
        run.pop("seed", None)
        run.pop("steps", None)
    return out


def load_cell(
    run_dir: str | Path,
    *,
    maker_agent: int = FIRST_MAKER_AGENT,
    use: str = "matrix",
    steps: int | None = TUNE_STEPS,
    expected_config: Mapping[str, Any] | None = None,
    regime: str = "heavy",
) -> CellResult:
    """Read ``summary.csv`` and the per-seed ``run_meta.json`` of one run directory.

    The seeds must lie in ``use``'s range in ``regime`` (``SeedRangeError`` otherwise). Each seed's
    ``steps_requested`` must be ``steps`` (``None`` skips this) and, when ``expected_config`` is
    given (the generator's config for the cell), its ``run_meta`` config must equal it apart from
    ``run.seed`` and ``run.steps``; a mismatch is a problem, so the analysis refuses."""
    root = Path(run_dir)
    path = root / "summary.csv"
    if not path.is_file():
        raise RefusedError(f"{root}: no summary.csv")
    with path.open(newline="", encoding="utf-8") as handle:
        reader = csv.DictReader(handle)
        fields = reader.fieldnames or []
        for col in ("seed", "agent", "final_cash", "final_pnl_fund", "edge_fund", "inventory_fund"):
            if col not in fields:
                raise RefusedError(
                    f"{path}: column {col!r} missing (edge_fund needs the 4a runner)"
                )
        rows: dict[int, list[dict[str, float]]] = {}
        for raw in reader:
            rows.setdefault(int(raw["seed"]), []).append(
                {k: float(raw[k]) for k in fields if k != "status"}
            )
    seeds = sorted(rows)
    if not seeds:
        raise RefusedError(f"{path}: no rows")
    check_seed_range(use, seeds[0], seeds[-1], regime)
    made = {int(d.name[5:]) for d in root.glob("seed_*") if d.is_dir() and d.name[5:].isdigit()}
    if made - set(seeds):
        raise RefusedError(
            f"{path}: seed directories with no summary rows: {sorted(made - set(seeds))[:5]}"
        )
    want = None if expected_config is None else _strip_run(expected_config)
    problems: list[str] = []
    edge, pnl = [], []
    for seed in seeds:
        meta_path = root / f"seed_{seed}" / "run_meta.json"
        meta = None
        try:
            meta = json.loads(meta_path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            problems.append(f"seed {seed}: cannot read {meta_path}")
        else:
            if meta.get("seed") != seed:
                raise RefusedError(
                    f"{meta_path}: run_meta.json says seed {meta.get('seed')!r}, summary.csv {seed}"
                )
            problems += mk4_problems(meta, seed)
            if steps is not None and meta.get("steps_requested") != steps:
                problems.append(
                    f"seed {seed}: steps_requested {meta.get('steps_requested')} != {steps}"
                )
            if want is not None:
                got = meta.get("config")
                if not isinstance(got, dict) or _strip_run(got) != want:
                    problems.append(f"seed {seed}: run_meta config differs from the generator's")
        problems += pm.acct_problems_summary(rows[seed], seed)
        mine = [r for r in rows[seed] if int(r["agent"]) == maker_agent]
        if len(mine) != 1:
            raise RefusedError(f"{path}: seed {seed} has {len(mine)} rows for agent {maker_agent}")
        if meta is not None:
            problem = pm.account_set_problem(rows[seed], meta)
            if problem is not None:
                raise RefusedError(f"{path}: seed {seed}: {problem}")
        edge.append(mine[0]["edge_fund"])
        pnl.append(mine[0]["final_pnl_fund"])
    return CellResult(np.array(seeds), np.array(edge), np.array(pnl), problems)


# --------------------------------------------------------------------------------------
# Analysis
# --------------------------------------------------------------------------------------


def edge_rule(w_star: int, best_responses_to_star: Sequence[int], stage: str) -> str:
    """ADR-009 s4. Base grid: ``"extend"`` if w* or a best response to w* is 20. Extended grid:
    ``"stop"`` if w* or a best response to w* is 48. Otherwise ``"none"``."""
    hit = {w_star, *best_responses_to_star}
    if stage == "base":
        return "extend" if 20 in hit else "none"
    if stage == "extended":
        return "stop" if 48 in hit else "none"
    raise ValueError(f"stage must be 'base' or 'extended', got {stage!r}")


def _interval(boot: pm.Boot) -> dict[str, float]:
    return {"estimate": boot.estimate, "low": boot.low, "high": boot.high, "level": boot.level}


def _regime_entry(regime: str) -> dict[str, str]:
    """The report's regime key: absent for heavy, so that heavy reports are as before."""
    return {} if regime == "heavy" else {"regime": regime}


def _refuse_on_problems(cells: Mapping[Any, CellResult]) -> None:
    bad = [f"{key}: {p}" for key, c in cells.items() for p in c.problems]
    if bad:
        raise RefusedError(
            f"{len(bad)} MK4/ACCT problem(s); g is not computed. First: {'; '.join(bad[:5])}"
        )


def _check_cell_seeds(cells: Mapping[Any, CellResult], use: str, regime: str) -> None:
    for key, c in cells.items():
        if c.seeds.size == 0:
            raise RefusedError(f"cell {key}: no seeds")
        check_seed_range(use, int(c.seeds.min()), int(c.seeds.max()), regime)


def _check_same_seeds(cells: Mapping[Any, CellResult]) -> None:
    ref = next(iter(cells.values())).seeds
    for key, c in cells.items():
        if not np.array_equal(c.seeds, ref):
            raise RefusedError(f"cell {key}: seeds differ from the others")


def analyze_matrix(
    cells: Mapping[tuple[int, int], CellResult],
    grid: Sequence[int],
    *,
    n_resamples: int = pm.BOOTSTRAP_RESAMPLES,
    stage: str = "base",
    use: str = "matrix",
    regime: str = "heavy",
) -> dict[str, Any]:
    """The deviation matrix: ``cells[(w', w)]`` is the config with the first maker at w' and the
    other three at w. The cells' seeds must lie in ``use``'s range. The report names the light
    regime (a heavy report names none)."""
    grid = tuple(grid)
    missing = [(a, b) for a in grid for b in grid if (a, b) not in cells]
    if missing:
        raise RefusedError(f"missing cells {missing[:5]} ({len(missing)} in all)")
    used = {k: cells[k] for k in ((a, b) for a in grid for b in grid)}
    _check_cell_seeds(used, use, regime)
    _check_same_seeds(used)
    _refuse_on_problems(used)
    k = len(grid) - 1  # deviations per column
    level = pm.bonferroni_level(k) if k >= 1 else pm.BOOTSTRAP_LEVEL
    ebar = {key: float(np.mean(c.edge)) for key, c in used.items()}

    g: dict[int, float] = {}
    best_response: dict[int, list[int]] = {}
    deviation: dict[tuple[int, int], dict[str, float] | None] = {}
    not_rejected: list[int] = []
    for w in grid:
        column = {wp: ebar[(wp, w)] for wp in grid}
        top = max(column.values())
        g[w] = top - ebar[(w, w)]
        best_response[w] = [wp for wp in grid if column[wp] == top]
        rejected = False
        for wp in grid:
            if wp == w:
                deviation[(wp, w)] = None
                continue
            boot = pm.mean_diff_ci(
                used[(wp, w)].edge,
                used[(w, w)].edge,
                level=level,
                n_resamples=n_resamples,
            )
            deviation[(wp, w)] = _interval(boot)
            if not boot.unevaluable and boot.low > 0.0:
                rejected = True
        if not rejected:
            not_rejected.append(w)
    smallest = min(g.values())
    w_star = min(w for w in grid if g[w] == smallest)
    star = used[(w_star, w_star)]
    diag = {w: ebar[(w, w)] for w in grid}
    best_diag = max(diag.values())
    return {
        **_regime_entry(regime),
        "stage": stage,
        "grid": list(grid),
        "n_seeds": int(star.seeds.size),
        "ebar": ebar,
        "g": g,
        "best_response": best_response,
        "w_star": w_star,
        "n_deviations": k,
        "deviation": deviation,
        "not_rejected": not_rejected,
        "ebar_star": _interval(pm.mean_ci(star.edge, n_resamples=n_resamples)),
        "pnl_star": _interval(pm.mean_ci(star.pnl_fund, n_resamples=n_resamples)),
        "collusive": min(w for w in grid if diag[w] == best_diag),
        "edge_rule": edge_rule(w_star, best_response[w_star], stage),
    }


def analyze_n1(
    cells: Mapping[int, CellResult],
    grid: Sequence[int],
    *,
    n_resamples: int = pm.BOOTSTRAP_RESAMPLES,
    use: str = "n1",
    regime: str = "heavy",
) -> dict[str, Any]:
    """The single-maker profile (reported only). The seeds must lie in ``use``'s range."""
    grid = tuple(grid)
    missing = [w for w in grid if w not in cells]
    if missing:
        raise RefusedError(f"missing N=1 cells {missing}")
    used = {w: cells[w] for w in grid}
    _check_cell_seeds(used, use, regime)
    _check_same_seeds(used)
    _refuse_on_problems(used)
    ebar = {w: float(np.mean(used[w].edge)) for w in grid}
    pnl_mean = {w: float(np.mean(used[w].pnl_fund)) for w in grid}
    return {
        **_regime_entry(regime),
        "grid": list(grid),
        "ebar": ebar,
        "edge": {w: _interval(pm.mean_ci(used[w].edge, n_resamples=n_resamples)) for w in grid},
        "pnl": {w: _interval(pm.mean_ci(used[w].pnl_fund, n_resamples=n_resamples)) for w in grid},
        "best_edge_width": min(w for w in grid if ebar[w] == max(ebar.values())),
        "best_pnl_width": min(w for w in grid if pnl_mean[w] == max(pnl_mean.values())),
    }


# --------------------------------------------------------------------------------------
# Planning and running the runner
# --------------------------------------------------------------------------------------


def matrix_name(w_dev: int, w: int) -> str:
    return f"m_{w_dev}_{w}"


def n1_name(w: int) -> str:
    return f"n1_{w}"


@dataclass(frozen=True)
class Job:
    name: str
    config_path: Path
    out_dir: Path


def _plan(run_dir: Path, items: Sequence[tuple[str, pc.Config]]) -> list[Job]:
    jobs = []
    for name, cfg in items:
        path = pc.write_config(cfg, run_dir / "configs" / f"{name}.json")
        jobs.append(Job(name, path, run_dir / name))
    return jobs


def plan_matrix(
    run_dir: str | Path, grid: Sequence[int], *, kind: str = "matrix", regime: str = "heavy"
) -> list[Job]:
    """Write one config per cell (w', w) through the generator and return the jobs."""
    if kind != "matrix":
        raise ValueError(f"kind must be 'matrix', got {kind!r}")
    base = pc.regime_base(regime)
    items = [(matrix_name(a, b), pc.matrix_cell(a, b, base=base)) for a in grid for b in grid]
    return _plan(Path(run_dir), items)


def plan_n1(run_dir: str | Path, grid: Sequence[int], *, regime: str = "heavy") -> list[Job]:
    base = pc.regime_base(regime)
    return _plan(Path(run_dir), [(n1_name(w), pc.N1(w, base=base)) for w in grid])


def plan_focal(run_dir: str | Path, w_star: int, *, regime: str) -> list[Job]:
    """ADR-012 step 1c: the first maker at each width of ``FOCAL_GAP``, the others at w*."""
    return _plan_column(run_dir, FOCAL_GAP, w_star, regime)


def plan_grid24(run_dir: str | Path, w_star: int, *, regime: str) -> list[Job]:
    """The widths of ``GRID24`` not yet run against three makers at w*."""
    have = {w for widths in GRID24_HAVE[regime].values() for w in widths}
    return _plan_column(run_dir, [w for w in GRID24 if w not in have], w_star, regime)


def _plan_column(run_dir: str | Path, widths: Sequence[int], w_star: int, regime: str) -> list[Job]:
    base = pc.regime_base(regime)
    items = [(matrix_name(w, w_star), pc.matrix_cell(w, w_star, base=base)) for w in widths]
    return _plan(Path(run_dir), items)


def _run_one(runner: Sequence[str], job: Job, seeds: tuple[int, int]) -> None:
    cmd = [
        *runner,
        "--config",
        str(job.config_path),
        "--out",
        str(job.out_dir),
        "--seeds",
        f"{seeds[0]}..{seeds[1]}",
        "--log",
        "summary",
    ]
    done = subprocess.run(cmd, capture_output=True, text=True, check=False)
    if done.returncode != 0:
        raise RefusedError(
            f"runner exit {done.returncode} on {job.name}: {done.stderr.strip()[:300]}"
        )


def run_jobs(
    runner: Sequence[str],
    jobs: Sequence[Job],
    *,
    seeds: tuple[int, int],
    use: str,
    processes: int,
    regime: str = "heavy",
) -> None:
    """Run every job with ``--log summary`` in up to ``processes`` parallel subprocesses. The
    seed guard runs first; any non-zero exit (a halted run included) stops tuning."""
    check_seed_range(use, seeds[0], seeds[1], regime)
    if processes < 1:
        raise ValueError("processes must be >= 1")
    existing = [j.name for j in jobs if j.out_dir.exists()]
    if existing:
        raise RefusedError(f"output directories already exist: {existing[:3]}")
    todo = iter(jobs)
    failure: BaseException | None = None
    with ThreadPoolExecutor(max_workers=processes) as pool:
        running: set[Future[None]] = set()
        while True:
            while failure is None and len(running) < processes:
                job = next(todo, None)
                if job is None:
                    break
                running.add(pool.submit(_run_one, runner, job, seeds))
            if not running:
                break
            done, running = wait(running, return_when=FIRST_COMPLETED)
            for future in done:
                failure = failure or future.exception()
    if failure is not None:
        raise failure


# --------------------------------------------------------------------------------------
# Timing and projection
# --------------------------------------------------------------------------------------


def workload_runs(n_seeds: int) -> dict[str, int]:
    """Seed-runs of the whole tuning workload: the 11 x 11 matrix, the full 14 x 14 extension
    rerun, and the 11 N = 1 configs."""
    g, e = len(GRID), len(EXTENDED_GRID)
    out = {"matrix": g * g * n_seeds, "extension": e * e * n_seeds, "n1": g * n_seeds}
    out["total"] = out["matrix"] + out["extension"] + out["n1"]
    return out


def project_wall(*, seconds_per_run: float, processes: int, n_seeds: int) -> dict[str, Any]:
    """Wall time of the workload at ``processes`` parallel runner processes, given the cost of
    one seed-run in one process."""
    runs = workload_runs(n_seeds)
    seconds = runs["total"] * seconds_per_run / processes
    return {
        "processes": processes,
        "n_seeds": n_seeds,
        "runs": runs,
        "seconds_per_run": seconds_per_run,
        "total_seconds": seconds,
        "total_hours": seconds / 3600.0,
        "exceeds_6h": seconds > SIX_HOURS,
    }


def timing(
    runner: Sequence[str],
    run_dir: str | Path,
    *,
    processes: int,
    seeds: tuple[int, int] = PLUMBING_SEEDS,
    n_cells: int | None = None,
    n_projection_seeds: int = 200,
) -> dict[str, Any]:
    """Run a few diagonal cells on plumbing seeds and project the whole workload."""
    check_seed_range("timing", seeds[0], seeds[1])
    count = n_cells if n_cells is not None else processes
    items = [(matrix_name(w, w), pc.matrix_cell(w, w)) for w in EXTENDED_GRID[:count]]
    jobs = _plan(Path(run_dir), items)
    start = time.perf_counter()
    run_jobs(runner, jobs, seeds=seeds, use="timing", processes=processes)
    wall = time.perf_counter() - start
    runs = len(jobs) * (seeds[1] - seeds[0] + 1)
    workers = min(processes, len(jobs))
    per_run = wall * workers / runs
    return {
        "measured_runs": runs,
        "wall_seconds": wall,
        "seconds_per_run": per_run,
        "projection": project_wall(
            seconds_per_run=per_run, processes=processes, n_seeds=n_projection_seeds
        ),
    }


# --------------------------------------------------------------------------------------
# Reports
# --------------------------------------------------------------------------------------


def _jsonable(obj: Any) -> Any:
    if isinstance(obj, dict):
        return {
            (",".join(str(x) for x in k) if isinstance(k, tuple) else str(k)): _jsonable(v)
            for k, v in obj.items()
        }
    if isinstance(obj, (list, tuple)):
        return [_jsonable(x) for x in obj]
    if isinstance(obj, np.generic):
        return obj.item()
    if isinstance(obj, float) and math.isnan(obj):
        return None
    return obj


def report_json(report: Mapping[str, Any]) -> str:
    return json.dumps(_jsonable(report), indent=2) + "\n"


def report_markdown(report: Mapping[str, Any]) -> str:
    grid = report["grid"]
    star = report["w_star"]
    regime = "light regime, " if report.get("regime") == "light" else ""
    lines = [
        f"# Phase 4a tuning ({regime}{report['stage']} grid, n = {report['n_seeds']} seeds)",
        "",
        f"w* = {star}; collusive benchmark (argmax of the diagonal) = {report['collusive']}; "
        f"edge rule: {report['edge_rule']}.",
        "",
        "| w | g(w) | best response(s) |",
        "|---|---|---|",
        *(f"| {w} | {report['g'][w]:.6g} | {report['best_response'][w]} |" for w in grid),
        "",
        f"Not rejected as equilibria (Bonferroni over {report['n_deviations']} deviations): "
        f"{report['not_rejected']}",
        "",
        "ebar(w*, w*) = {estimate:.6g} [{low:.6g}, {high:.6g}]".format(**report["ebar_star"]),
        "",
        "mean pnl_fund at (w*, w*) = {estimate:.6g} [{low:.6g}, {high:.6g}]".format(
            **report["pnl_star"]
        ),
        "",
        "ebar(w', w), rows w', columns w:",
        "",
        "| w' \\ w | " + " | ".join(str(w) for w in grid) + " |",
        "|---|" + "---|" * len(grid),
        *(
            f"| {wp} | " + " | ".join(f"{report['ebar'][(wp, w)]:.4g}" for w in grid) + " |"
            for wp in grid
        ),
        "",
    ]
    return "\n".join(lines)


# --------------------------------------------------------------------------------------
# Command line (nothing runs on import)
# --------------------------------------------------------------------------------------


def analyze_dir(
    run_dir: str | Path, grid: Sequence[int], *, stage: str = "base", regime: str = "heavy"
) -> dict[str, Any]:
    root, base = Path(run_dir), pc.regime_base(regime)
    cells = {
        (a, b): load_cell(
            root / matrix_name(a, b),
            expected_config=pc.matrix_cell(a, b, base=base),
            regime=regime,
        )
        for a in grid
        for b in grid
    }
    return analyze_matrix(cells, grid, stage=stage, regime=regime)


def analyze_n1_dir(
    run_dir: str | Path, grid: Sequence[int], *, regime: str = "heavy"
) -> dict[str, Any]:
    root, base = Path(run_dir), pc.regime_base(regime)
    cells = {
        w: load_cell(
            root / n1_name(w), use="n1", expected_config=pc.N1(w, base=base), regime=regime
        )
        for w in grid
    }
    return analyze_n1(cells, grid, regime=regime)


def analyze_focal_dir(root: str | Path, w_star: int, *, regime: str) -> dict[str, Any]:
    """ADR-012 step 1c: the focal fixed-spread baseline against three makers at w*, the largest
    mean edge over the extension's column (``extension/``) and ``FOCAL_GAP`` (``focal/``), ties
    to the smaller width. A winner at the edge of the grid is accepted."""
    parts = dict.fromkeys(EXTENDED_GRID, "extension") | dict.fromkeys(FOCAL_GAP, "focal")
    return _analyze_column(root, parts, w_star, regime)


def analyze_grid24_dir(root: str | Path, w_star: int, *, regime: str) -> dict[str, Any]:
    """The same rule over ``GRID24``: the widths already run and those in ``grid24/``."""
    parts = dict.fromkeys(GRID24, "grid24")
    for part, widths in GRID24_HAVE[regime].items():
        parts |= dict.fromkeys(widths, part)
    return _analyze_column(root, parts, w_star, regime)


def _analyze_column(
    root: str | Path, parts: Mapping[int, str], w_star: int, regime: str
) -> dict[str, Any]:
    base = pc.regime_base(regime)
    cells = {}
    for w in sorted(parts):
        cells[w] = load_cell(
            Path(root) / parts[w] / matrix_name(w, w_star),
            expected_config=pc.matrix_cell(w, w_star, base=base),
            regime=regime,
        )
    _check_same_seeds(cells)
    _refuse_on_problems(cells)
    ebar = {w: float(np.mean(c.edge)) for w, c in cells.items()}
    best = max(ebar.values())
    return {
        "regime": regime,
        "w_star": w_star,
        "n_seeds": int(cells[w_star].seeds.size),
        "focal": min(w for w in cells if ebar[w] == best),
        "edge": {w: _interval(pm.mean_ci(c.edge)) for w, c in cells.items()},
    }


def width_table(edge: Mapping[int, Mapping[str, float]]) -> list[str]:
    """One row per width: mean E and its interval."""
    return [
        "| w' | mean E | 95% CI |",
        "|---|---|---|",
        *(
            f"| {w} | {e['estimate']:.6g} | [{e['low']:.6g}, {e['high']:.6g}] |"
            for w, e in edge.items()
        ),
    ]


def focal_markdown(
    report: Mapping[str, Any], title: str = "ADR-012 step 1c: focal baseline"
) -> str:
    lines = [
        f"# {title} against three makers at {report['w_star']} "
        f"({report['regime']} regime, n = {report['n_seeds']} seeds)",
        "",
        f"focal baseline = {report['focal']}",
        "",
        *width_table(report["edge"]),
    ]
    return "\n".join(lines) + "\n"


def informed_cost(run_dir: str | Path, config: Mapping[str, Any]) -> dict[str, Any]:
    """ADR-012 step 1b, reported only: C, the mean over seeds of the informed seats' summed edge,
    in ``T/`` and ``recheck/`` (runs of ``config``), by seat, and the paired ratio to T."""
    t = pc.load_base(T_CONFIG)
    edges: dict[str, dict[int, np.ndarray]] = {}
    for arm, cfg in (("T", t), ("recheck", config)):
        cells = {
            a: load_cell(Path(run_dir) / arm, maker_agent=a, use="recheck", expected_config=cfg)
            for a in INFORMED_AGENTS
        }
        _refuse_on_problems(cells)
        edges[arm] = {a: c.edge for a, c in cells.items()}
        edges[arm][0] = cells[INFORMED_AGENTS[0]].seeds  # compared across arms, then dropped
    if not np.array_equal(edges["T"].pop(0), edges["recheck"].pop(0)):
        raise RefusedError("the two arms have different seeds")
    total = {arm: np.sum(list(by.values()), axis=0) for arm, by in edges.items()}
    return {
        "by_seat": {
            arm: {a: float(np.mean(e)) for a, e in by.items()} for arm, by in edges.items()
        },
        "C": {arm: float(np.mean(x)) for arm, x in total.items()},
        "ratio": _interval(pm.pooled_ratio_ci(total["recheck"], total["T"])),
    }


def _seed_pair(text: str) -> tuple[int, int]:
    lo, _, hi = text.partition("..")
    return int(lo), int(hi)


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="phase4a_tune", description=__doc__.split("\n")[0])
    sub = parser.add_subparsers(dest="command", required=True)
    t = sub.add_parser("timing", help="time a few cells on 901-999 and project the workload")
    t.add_argument("--runner", required=True)
    t.add_argument("--processes", type=int, required=True)
    t.add_argument("--out", default=str(RUN_DIR_DEFAULT / "timing"))
    r = sub.add_parser("run", help="run the matrix, the extension or the N = 1 profile")
    r.add_argument("kind", choices=["matrix", "extension", "n1", "focal", "grid24"])
    r.add_argument("--runner", required=True)
    r.add_argument("--processes", type=int, required=True)
    r.add_argument("--seeds", required=True, help="a..b")
    r.add_argument("--out", help=f"default: {RUN_DIR_DEFAULT}; light: {LIGHT_RUN_DIR_DEFAULT}")
    a = sub.add_parser("analyze", help="read a run directory and write the report")
    a.add_argument("kind", choices=["matrix", "extension", "n1", "focal", "grid24"])
    a.add_argument("--dir", required=True)
    a.add_argument("--report", required=True, help="path prefix; writes .json and .md")
    for command in (r, a):
        command.add_argument("--regime", choices=list(pc.REGIME_BASES), default="heavy")
        command.add_argument("--w-star", type=int, help="focal and grid24: the field's width")
    c = sub.add_parser("cost", help="ADR-012 step 1b: the informed seats' edge against T")
    c.add_argument("--dir", required=True, help="the --out of phase6_light run --config")
    c.add_argument("--config", required=True)
    c.add_argument("--report", required=True, help="path prefix; writes .json")
    args = parser.parse_args(argv)
    try:
        focal = getattr(args, "kind", None) in ("focal", "grid24")
        if args.command != "timing" and focal != (getattr(args, "w_star", None) is not None):
            raise RefusedError("--w-star is needed by focal and grid24, and by nothing else")
        if args.command == "timing":
            out = timing([args.runner], args.out, processes=args.processes)
            print(json.dumps(out, indent=2))
        elif args.command == "run":
            grid = GRID if args.kind != "extension" else EXTENDED_GRID
            default = LIGHT_RUN_DIR_DEFAULT if args.regime == "light" else RUN_DIR_DEFAULT
            root = Path(args.out or default) / args.kind
            use = "n1" if args.kind == "n1" else "matrix"
            if focal:
                column = plan_focal if args.kind == "focal" else plan_grid24
                jobs = column(root, args.w_star, regime=args.regime)
            else:
                plan = plan_n1 if args.kind == "n1" else plan_matrix
                jobs = plan(root, grid, regime=args.regime)
            run_jobs(
                [args.runner],
                jobs,
                seeds=_seed_pair(args.seeds),
                use=use,
                processes=args.processes,
                regime=args.regime,
            )
        elif args.command == "cost":
            cost = informed_cost(args.dir, json.loads(Path(args.config).read_text("utf-8")))
            Path(args.report + ".json").write_text(report_json(cost), encoding="utf-8")
        else:
            root = Path(args.dir)
            if args.kind == "focal":
                rep = analyze_focal_dir(root, args.w_star, regime=args.regime)
                text, md = report_json(rep), focal_markdown(rep)
            elif args.kind == "grid24":
                rep = analyze_grid24_dir(root, args.w_star, regime=args.regime)
                title = "Phase 6 headline plan, 24-width grid: focal baseline"
                text, md = report_json(rep), focal_markdown(rep, title)
            elif args.kind == "n1":
                rep: dict[str, Any] = analyze_n1_dir(root, GRID, regime=args.regime)
                text = report_json(rep)
                md = text
            else:
                grid = GRID if args.kind == "matrix" else EXTENDED_GRID
                stage = "base" if args.kind == "matrix" else "extended"
                rep = analyze_dir(root, grid, stage=stage, regime=args.regime)
                text, md = report_json(rep), report_markdown(rep)
            Path(args.report + ".json").write_text(text, encoding="utf-8")
            Path(args.report + ".md").write_text(md, encoding="utf-8")
    except (SeedRangeError, RefusedError) as exc:
        print(f"phase4a_tune: {exc}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
