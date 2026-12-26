"""Phase 4b parameter measurement and power (ADR-010 s4, s6, s8).

Subcommands:

* ``run``: the runner on B10 and B10-off for seeds 1,000-1,199 (``--log full``, 10,000 steps),
  then ``dealer_tools measure`` once per seed. Refuses any other seed set and any config with a
  dealer seat.
* ``analyze``: pools the per-seed measure lines into the dealer's parameters (beta, sigma prior,
  a prior, gamma) and the A-NULL across-seed sd. It reads only the two ``measure.jsonl`` files;
  it never opens a summary, agents or PnL file, and it never computes or prints the mean of the
  A-NULL statistic (ADR-010 s6, Power).
* ``power``: n from the across-seed sd of the A-NULL statistic and f_max. Exit codes: 0 ok,
  4 n > 200 (the user must confirm), 5 the cap of 500 is exceeded.

ADR-012 step 2 measures the same parameters by the same rules in the light regime (``--regime
light --w-star W --focal F`` on ``run`` and ``analyze``): one arm, ``B-light``, whose config is
generated from the two widths, on seeds 2,400-2,599. It has no off arm and no power calculation.
``analyze`` also reads each seed's ``run_meta.json`` there, to check that the lines come from that
config.
"""

from __future__ import annotations

import argparse
import json
import math
import subprocess
import sys
from collections.abc import Callable, Sequence
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path
from statistics import NormalDist
from typing import Any

import numpy as np

from equilibrium_analysis import phase4a_tune as pt
from equilibrium_analysis import phase4b_configs as configs
from equilibrium_analysis import seeds as seedrange

MEASURE_SEEDS = (1_000, 1_199)
SEED_BLOCKS = {"heavy": MEASURE_SEEDS, "light": (2_400, 2_599)}
STEPS = 10_000
# The preregistered estimator settings (ADR-010 s5): every measure line carries these.
MEASURE_H = 10
MEASURE_W = 10
MEASURE_BURN_IN = 501
MEASURE_VOLUME_MEMORY = 1000.0
ARM_ON = "B10"
ARM_OFF = "B10-off"
ARM_LIGHT = "B-light"
CANONICAL = {ARM_ON: configs.b10, ARM_OFF: configs.b10_off}
# run_meta config_hash of each arm's canonical config at STEPS
ARM_HASHES = {ARM_ON: "244d9613af5306e2", ARM_OFF: "80c2aafb885e0ccd"}
MEASURE_FILE = "measure.jsonl"
ALPHA = 0.05
FAMILY = 3
MIN_N = 200
CAP_N = 500
EXIT_CONFIRM = 4
EXIT_CAP = 5
DEALER_TYPE = "competitive_dealer"

Line = dict[str, Any]
Launcher = Callable[[list[str]], tuple[int, str, str]]


class MeasureError(RuntimeError):
    """The measurement or its analysis refuses to continue."""


# --------------------------------------------------------------------------------------
# Guards
# --------------------------------------------------------------------------------------


def check_run_seeds(got: Sequence[int], regime: str = "heavy") -> None:
    """Exactly the regime's block (1,000-1,199; light 2,400-2,599), each once."""
    block = SEED_BLOCKS[regime]
    want = list(range(block[0], block[1] + 1))
    if sorted(got) != want:
        raise seedrange.SeedRangeError(
            f"measurement needs exactly seeds {want[0]}-{want[-1]} ({len(want)} seeds); "
            f"got {len(got)} seeds"
        )
    seedrange.check_range(got, [block])


def check_widths(regime: str, w_star: int | None, focal: int | None) -> None:
    """The two widths are the light arm's: both are needed there and neither applies to heavy."""
    if regime == "light" and (w_star is None or focal is None):
        raise MeasureError("--regime light needs --w-star and --focal")
    if regime != "light" and (w_star, focal) != (None, None):
        raise MeasureError("--w-star and --focal are for --regime light only")


def check_run_config(
    path: Path, arm: str | None = None, canonical: Callable[[], Line] | None = None
) -> None:
    """Only configs with no dealer seat may be measured; with ``arm``, only that arm's
    canonical config (``canonical`` makes it for an arm not in ``CANONICAL``)."""
    cfg = json.loads(Path(path).read_text(encoding="utf-8"))
    if any(seat.get("type") == DEALER_TYPE for seat in cfg.get("seats", [])):
        raise MeasureError(f"{path}: contains a {DEALER_TYPE} seat; measurement is dealer-free")
    if arm is not None and cfg != (canonical or CANONICAL[arm])():
        raise MeasureError(f"{path}: not the canonical {arm} config")


# --------------------------------------------------------------------------------------
# Pooling
# --------------------------------------------------------------------------------------


def read_measure(path: Path) -> list[Line]:
    text = Path(path).read_text(encoding="utf-8")
    return [json.loads(x) for x in text.splitlines() if x.strip()]


def pooled_beta(lines: Sequence[Line]) -> float:
    """OLS slope of y on x from the summed sufficient statistics."""
    n = sum(x["ols"]["n"] for x in lines)
    sx = sum(x["ols"]["sx"] for x in lines)
    sy = sum(x["ols"]["sy"] for x in lines)
    sxx = sum(x["ols"]["sxx"] for x in lines)
    sxy = sum(x["ols"]["sxy"] for x in lines)
    denom = n * sxx - sx * sx
    if n < 2 or not denom > 0.0:
        raise MeasureError("OLS: x has no variance (or too few observations)")
    return (n * sxy - sx * sy) / denom


def sigma_prior(lines: Sequence[Line]) -> float:
    n = sum(x["sigma"]["n"] for x in lines)
    sq = sum(x["sigma"]["sum_sq"] for x in lines)
    if n < 1 or not sq > 0.0:
        raise MeasureError("sigma prior: no squared first differences")
    return math.sqrt(sq / n)


def a_prior(lines: Sequence[Line]) -> float:
    """Volume-weighted mean over all observations of set "a" (all steps)."""
    shares = sum(x["a"]["sum_shares"] for x in lines)
    if not shares > 0.0:
        raise MeasureError("a prior: no aggressor volume")
    return sum(x["a"]["sum_value_shares"] for x in lines) / shares


def gamma_from(sigma: float, h: int) -> float:
    return 1.0 / (sigma * sigma * h)


def ewma_memory_steps(lines: Sequence[Line]) -> float:
    """N divided by the mean aggressor volume per step. Observations cover steps with
    t + h <= T, so a seed contributes steps - h steps of volume."""
    n_mem = lines[0]["volume_memory"]
    shares = sum(x["a"]["sum_shares"] for x in lines)
    steps = sum(x["steps"] - x["h"] for x in lines)
    if not shares > 0.0 or steps < 1:
        raise MeasureError("EWMA memory: no aggressor volume")
    return n_mem / (shares / steps)


def a_null_statistic(line: Line) -> float:
    """One seed's volume-weighted mean over the burn-in set of "a" (t >= burn-in, t + h <= T)."""
    shares = line["a"]["burnin_sum_shares"]
    if not shares > 0.0:
        raise MeasureError(f"seed {line['seed']}: no burn-in aggressor volume")
    return line["a"]["burnin_sum_value_shares"] / shares


def a_null_sd(lines: Sequence[Line]) -> float:
    """The across-seed standard deviation (ddof 1). The mean is never computed here."""
    if len(lines) < 2:
        raise MeasureError("A-NULL sd needs at least two seeds")
    return float(np.std([a_null_statistic(x) for x in lines], ddof=1))


def consistency_flags(lines: Sequence[Line]) -> dict[str, bool]:
    return {
        "ofi": all(x["ofi_consistent"] for x in lines),
        "volatility": all(x["volatility_consistent"] for x in lines),
        "adverse_selection": all(x["adverse_selection_consistent"] for x in lines),
    }


# --------------------------------------------------------------------------------------
# Analyze
# --------------------------------------------------------------------------------------


@dataclass(frozen=True, kw_only=True)
class Analysis:
    """The three fields of the off arm are ``None`` in the light regime, which has none."""

    beta_ticks: float
    sigma_prior_ticks: float
    a_prior_ticks: float
    gamma: float
    h: int
    ewma_memory_steps: float
    a_null_sd: float | None = None
    n_on: int
    n_off: int | None = None
    flags_on: dict[str, bool]
    flags_off: dict[str, bool] | None = None

    def params(self) -> dict[str, float]:
        return {
            "beta_ticks": self.beta_ticks,
            "gamma": self.gamma,
            "sigma_prior_ticks": self.sigma_prior_ticks,
            "a_prior_ticks": self.a_prior_ticks,
        }

    def to_dict(self) -> dict[str, Any]:
        out = {
            **self.params(),
            "h": self.h,
            "ewma_memory_steps": self.ewma_memory_steps,
            "a_null_sd": self.a_null_sd,
            "n_on": self.n_on,
            "n_off": self.n_off,
            "flags_on": self.flags_on,
            "flags_off": self.flags_off,
        }
        return {k: v for k, v in out.items() if v is not None}


def _check_lines(lines: list[Line], arm: str, regime: str = "heavy") -> None:
    check_run_seeds([x["seed"] for x in lines], regime)
    want = {
        # the light arm's widths are arguments, so its hash is checked against run_meta instead
        **({"config_hash": ARM_HASHES[arm]} if arm in ARM_HASHES else {}),
        "steps": STEPS,
        "h": MEASURE_H,
        "w": MEASURE_W,
        "burn_in_from": MEASURE_BURN_IN,
        "volume_memory": MEASURE_VOLUME_MEMORY,
    }
    for x in lines:
        for key, value in want.items():
            if x[key] != value:
                raise MeasureError(
                    f"{arm}: seed {x['seed']} has {key} {x[key]!r}, expected {value!r}"
                )


def _check_light_runs(arm_dir: Path, lines: Sequence[Line], config: Line) -> None:
    """Every line's run used ``config`` (seed and steps apart) and carries that run's hash."""
    want = pt._strip_run(config)
    for x in lines:
        seed = x["seed"]
        found = list(arm_dir.glob(f"part_*/seed_{seed}/run_meta.json"))
        if len(found) != 1:
            raise MeasureError(f"seed {seed}: {len(found)} run_meta.json under {arm_dir}")
        meta = json.loads(found[0].read_text(encoding="utf-8"))
        if pt._strip_run(meta.get("config", {})) != want:
            raise MeasureError(f"seed {seed}: run_meta config differs from the light arm's")
        if x["config_hash"] != meta.get("config_hash"):
            raise MeasureError(f"seed {seed}: config_hash differs from run_meta's")


def _estimates(on: Sequence[Line]) -> dict[str, Any]:
    """The parameters (ADR-010 s4), from the lines of the arm with informed trading."""
    h = int(on[0]["h"])
    sigma = sigma_prior(on)
    return {
        "beta_ticks": pooled_beta(on),
        "sigma_prior_ticks": sigma,
        "a_prior_ticks": a_prior(on),
        "gamma": gamma_from(sigma, h),
        "h": h,
        "ewma_memory_steps": ewma_memory_steps(on),
        "n_on": len(on),
        "flags_on": consistency_flags(on),
    }


def analyze(
    base: Path, *, regime: str = "heavy", w_star: int | None = None, focal: int | None = None
) -> Analysis:
    """Heavy: read ``<base>/B10/measure.jsonl`` and ``<base>/B10-off/measure.jsonl`` and nothing
    else. Light: ``<base>/B-light/measure.jsonl`` and that arm's ``run_meta.json`` files."""
    check_widths(regime, w_star, focal)
    base = Path(base)
    if regime == "light":
        config = configs.light_arm(w_star, focal)
        on = read_measure(base / ARM_LIGHT / MEASURE_FILE)
        _check_lines(on, ARM_LIGHT, regime)
        _check_light_runs(base / ARM_LIGHT, on, config)
        return Analysis(**_estimates(on))
    on = read_measure(base / ARM_ON / MEASURE_FILE)
    off = read_measure(base / ARM_OFF / MEASURE_FILE)
    _check_lines(on, ARM_ON)
    _check_lines(off, ARM_OFF)
    return Analysis(
        **_estimates(on),
        a_null_sd=a_null_sd(off),
        n_off=len(off),
        flags_off=consistency_flags(off),
    )


def report_markdown(res: Analysis, widths: tuple[int, int] | None = None) -> str:
    """``widths``, the light arm's (w*, focal), makes it the light regime's report."""

    def flags(f: dict[str, bool]) -> str:
        return ", ".join(f"{k}: {'ok' if v else 'FAIL'}" for k, v in f.items())

    if widths is None:
        arm = ARM_ON
        title = "# Phase 4b measurement (ADR-010 s4)"
        intro = f"B10: {res.n_on} seeds (1,000-1,199). B10-off: {res.n_off} seeds. No PnL read."
        off_row = [
            f"| A-NULL statistic, across-seed sd on B10-off (the mean is not read) "
            f"| {res.a_null_sd:.6g} |"
        ]
        off_flags = [f"- B10-off: {flags(res.flags_off)}"]
    else:
        arm = ARM_LIGHT
        title = "# Phase 6 light regime: measurement (ADR-012 step 2, rules of ADR-010 s4)"
        intro = (
            f"{arm} (focal seat at {widths[1]}, the other three makers at w* = {widths[0]}): "
            f"{res.n_on} seeds (2,400-2,599). No PnL read."
        )
        off_row, off_flags = [], []
    return "\n".join(
        [
            title,
            "",
            intro,
            "",
            "| Quantity | Value |",
            "|---|---|",
            f"| beta (pooled OLS slope, {arm}), ticks per unit OFI | {res.beta_ticks:.6g} |",
            f"| sigma_prior (RMS of first differences, {arm}), ticks "
            f"| {res.sigma_prior_ticks:.6g} |",
            f"| a_prior (volume-weighted mean, all steps, {arm}), ticks "
            f"| {res.a_prior_ticks:.6g} |",
            f"| gamma = 1 / (sigma_prior^2 h), h = {res.h} | {res.gamma:.6g} |",
            f"| implied EWMA memory on {arm} volume, steps | {res.ewma_memory_steps:.6g} |",
            *off_row,
            "",
            "Estimator-consistency flags",
            "",
            f"- {arm}: {flags(res.flags_on)}",
            *off_flags,
            "",
        ]
    )


# --------------------------------------------------------------------------------------
# Run
# --------------------------------------------------------------------------------------


def default_launcher(cmd: list[str]) -> tuple[int, str, str]:
    done = subprocess.run(cmd, capture_output=True, text=True, check=False)
    return done.returncode, done.stdout, done.stderr


def _chunks(seeds: Sequence[int], parts: int) -> list[list[int]]:
    parts = max(1, min(parts, len(seeds)))
    size = math.ceil(len(seeds) / parts)
    return [list(seeds[i : i + size]) for i in range(0, len(seeds), size)]


def run_measurement(
    *,
    runner: Sequence[str],
    tools: Sequence[str],
    config_dir: Path,
    out: Path,
    processes: int,
    launcher: Launcher = default_launcher,
    regime: str = "heavy",
    w_star: int | None = None,
    focal: int | None = None,
) -> None:
    """Heavy: the two arms' configs from ``config_dir``. Light (``config_dir`` is not read):
    the one arm's config, generated from the widths into ``out/configs``."""
    check_widths(regime, w_star, focal)
    block = SEED_BLOCKS[regime]
    seeds = list(range(block[0], block[1] + 1))
    check_run_seeds(seeds, regime)
    out = Path(out)
    if regime == "light":

        def light() -> Line:
            return configs.light_arm(w_star, focal)

        arms = {ARM_LIGHT: out / "configs" / f"{ARM_LIGHT}.json"}
        configs.write_text(arms[ARM_LIGHT], configs.canonical_text(light()))
        check_run_config(arms[ARM_LIGHT], ARM_LIGHT, light)
    else:
        arms = {arm: Path(config_dir) / f"{arm}.json" for arm in (ARM_ON, ARM_OFF)}
        for arm, path in arms.items():
            check_run_config(path, arm)  # every config is checked before anything runs
    pool_size = max(1, processes)

    def call(cmd: list[str]) -> str:
        code, stdout, stderr = launcher(cmd)
        if code != 0:
            raise MeasureError(f"exit {code} from {cmd[:2]}: {stderr.strip()[:300]}")
        return stdout

    with ThreadPoolExecutor(max_workers=pool_size) as pool:
        jobs = []
        for arm, path in arms.items():
            for k, part in enumerate(_chunks(seeds, pool_size)):
                part_dir = out / arm / f"part_{k}"
                cmd = [
                    *runner,
                    "--config",
                    str(path),
                    "--out",
                    str(part_dir),
                    "--seeds",
                    f"{part[0]}..{part[-1]}",
                    "--log",
                    "full",
                    "--steps",
                    str(STEPS),
                ]
                jobs.append((arm, part_dir, part, pool.submit(call, cmd)))
        for _, _, _, fut in jobs:
            fut.result()
        measured = []
        for arm, part_dir, part, _ in jobs:
            for seed in part:
                cmd = [
                    *tools,
                    "measure",
                    "--run-dir",
                    str(part_dir / f"seed_{seed}"),
                    "--seed",
                    str(seed),
                ]
                measured.append((arm, seed, pool.submit(call, cmd)))
        by_arm: dict[str, list[tuple[int, str]]] = {arm: [] for arm in arms}
        for arm, seed, fut in measured:
            by_arm[arm].append((seed, fut.result()))
    for arm, rows in by_arm.items():
        rows.sort()
        text = "".join(r.rstrip("\n") + "\n" for _, r in rows)
        target = out / arm / MEASURE_FILE
        target.parent.mkdir(parents=True, exist_ok=True)
        with target.open("w", encoding="utf-8", newline="\n") as handle:
            handle.write(text)


# --------------------------------------------------------------------------------------
# Power
# --------------------------------------------------------------------------------------


@dataclass(frozen=True)
class PowerPlan:
    sd: float
    f_max: float
    z: float
    target_half_width: float
    n_power: int
    n: int
    needs_confirmation: bool
    cap_exceeded: bool
    half_width_at_cap: float


def power_plan(sd: float, f_max: float) -> PowerPlan:
    if not (math.isfinite(sd) and sd > 0.0 and math.isfinite(f_max) and f_max > 0.0):
        raise ValueError("sd and f_max must be finite and positive")
    z = NormalDist().inv_cdf(1.0 - ALPHA / FAMILY)
    target = 0.5 * 0.5 / f_max
    n_power = math.ceil((z * sd / target) ** 2)
    n = max(MIN_N, math.ceil(n_power / 100) * 100)
    return PowerPlan(
        sd=sd,
        f_max=f_max,
        z=z,
        target_half_width=target,
        n_power=n_power,
        n=n,
        needs_confirmation=n > MIN_N,
        cap_exceeded=n > CAP_N,
        half_width_at_cap=z * sd / math.sqrt(CAP_N),
    )


# --------------------------------------------------------------------------------------
# CLI
# --------------------------------------------------------------------------------------


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="phase4b_measure", description=__doc__)
    sub = parser.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("run", help="runner and dealer_tools on B10 and B10-off, seeds 1,000-1,199")
    r.add_argument("--runner", required=True)
    r.add_argument("--dealer-tools", required=True)
    r.add_argument("--configs", default=str(Path("configs") / "phase4b"))
    r.add_argument("--out", required=True)
    r.add_argument("--processes", type=int, default=4)
    a = sub.add_parser("analyze", help="pool the measure lines into params.json and report.md")
    a.add_argument("--dir", required=True, help="the --out of run")
    a.add_argument("--out", required=True)
    for command in (r, a):
        command.add_argument("--regime", choices=list(SEED_BLOCKS), default="heavy")
        command.add_argument("--w-star", type=int, help="light only: the light w*")
        command.add_argument("--focal", type=int, help="light only: the light focal best response")
    p = sub.add_parser("power", help="n from the A-NULL across-seed sd")
    p.add_argument("--sd", type=float, required=True)
    p.add_argument("--f-max", type=float, required=True)
    args = parser.parse_args(argv)

    try:
        if args.cmd == "run":
            run_measurement(
                runner=[args.runner],
                tools=[args.dealer_tools],
                config_dir=Path(args.configs),
                out=Path(args.out),
                processes=args.processes,
                regime=args.regime,
                w_star=args.w_star,
                focal=args.focal,
            )
            return 0
        if args.cmd == "analyze":
            res = analyze(Path(args.dir), regime=args.regime, w_star=args.w_star, focal=args.focal)
            widths = None if args.regime == "heavy" else (args.w_star, args.focal)
            out = Path(args.out)
            out.mkdir(parents=True, exist_ok=True)
            (out / "params.json").write_text(json.dumps(res.params(), indent=2) + "\n", "utf-8")
            (out / "report.md").write_text(report_markdown(res, widths), "utf-8")
            return 0
        plan = power_plan(args.sd, args.f_max)
    except (MeasureError, seedrange.SeedRangeError, ValueError, OSError, KeyError) as err:
        print(f"phase4b_measure: {err}", file=sys.stderr)
        return 2
    print(
        f"sd = {plan.sd:.6g}, f_max = {plan.f_max:g}, z = {plan.z:.4f}, "
        f"target half-width = {plan.target_half_width:.6g}"
    )
    print(f"n_power = {plan.n_power}, n = {plan.n}")
    if plan.cap_exceeded:
        print(
            f"CAP EXCEEDED: n = {plan.n} > {CAP_N}; the half-width achieved at {CAP_N} seeds is "
            f"{plan.half_width_at_cap:.6g} (target {plan.target_half_width:.6g})"
        )
        return EXIT_CAP
    if plan.needs_confirmation:
        print(f"n = {plan.n} > {MIN_N}: the user must confirm before the thresholds file")
        return EXIT_CONFIRM
    return 0


if __name__ == "__main__":
    sys.exit(main())
