"""Phase 4b post-hoc analyses (``.10x/decisions.md``, "Post-hoc analyses, expectations written
before computing"). Every output is labelled POST HOC, REPORTED ONLY: nothing here is gated, no
threshold is applied and nothing frozen in 4b changes.

Subcommands:

* ``accounts`` (A): where the D-over-B10 gain comes from. The paired D minus B10 difference in
  ``edge_fund`` (runner ``summary.csv``) for every account, with percentile bootstrap CIs over
  seeds (``metrics.bootstrap_ci``, seed 20,261,113, 10,000 resamples), and the zero sum across
  accounts. The focal seat's shares per seed and E per share (a ratio of means) in D and B10,
  split by the identity

      dE = dShares * ePS_B10 + Shares_D * dePS     (dShares = Shares_D - Shares_B10,
                                                    dePS = ePS_D - ePS_B10)

  which is exact for ratio-of-means ePS. Then, in each arm, the focal seat's V-based markout per
  share by counterparty type (``phase4a_metrics.markout_parts`` at h = 0, and
  ``decomposition_parts`` for the spread and adverse parts), pooled over seeds with a seed-cluster
  bootstrap. Only fills in which the focal seat rested are counterparty-classed; fills in which
  it was the aggressor are reported apart (``own_aggression``, expected 0, DL-POST).
* ``replay`` (B): rebuild each act's dealer inputs from the logs alone and compare them with the
  ``dealers`` export of ``run_meta.json``.

  At the dealer's act in step t (``QuotePolicy::inputs``, ``CompetitiveDealer::record``):

  - ``OFI(t) = (B - S) / (B + S)`` over the aggressor quantities of trade steps t-W .. t-1 of
    ``trades.csv`` (0 when there are none); step t's own trades never count;
  - ``sigma(t)`` is the EWMA of squared first differences of ``pre_arrival_ref`` with the frozen
    prior and half-life: ``var = L var + (1 - L) d^2``, ``L = 2^(-1/half_life)``, ``d =
    ref[t-1] - ref[t-2]`` for t >= 3, so at t = 1 and 2 sigma is the prior;
  - ``q(t)`` is the dealer's inventory at the end of step t-1 (``agents.csv``; 0 at t = 1), in
    lots of ``quote_qty``;
  - ``kappa = s * gamma * sigma^2 * h`` and ``shift = beta * OFI - kappa * q``.

  Per seed the quantiles (5, 50, 95 per cent, ``quantile()`` of ``competitive_dealer.cpp``) of
  ``kappa`` and ``|shift|`` over the acts, and ``sigma_mean``, must equal the export within 1e-9
  relative. The tolerance is not loosened. The run's own config seat must equal the frozen one.
* ``bnull`` (C): the across-seed mean (percentile bootstrap 95% CI) of the A-NULL statistic on
  B10-off, from ``measure.jsonl`` (set "a", burn-in sums: the gate's definition).

Seeds: nothing here runs a simulation except ``replay --plumbing``, which runs configs only on
seeds 1,900-1,999, writes to a temporary directory and deletes it. The other modes read existing
outputs and never rerun anything.
"""

from __future__ import annotations

import argparse
import json
import math
import shutil
import sys
import tempfile
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import numpy as np

from equilibrium_analysis import metrics
from equilibrium_analysis import phase2_sanity as ps
from equilibrium_analysis import phase3_sanity as p3
from equilibrium_analysis import phase4a_metrics as pm
from equilibrium_analysis import phase4a_sanity as sn
from equilibrium_analysis import phase4b_measure as meas
from equilibrium_analysis import seeds as seedrange

REPO = Path(__file__).resolve().parents[3]
BANNER = "POST HOC, REPORTED ONLY (Phase 4b, expectations in .10x/decisions.md; not gated)"
BOOTSTRAP_SEED = 20_261_113
N_RESAMPLES = 10_000
LEVEL = 0.95
REL_TOL = 1e-9
PLUMBING_SEEDS = (1_900, 1_999)
MEASURE_SEEDS = meas.MEASURE_SEEDS
DEFAULT_CONFIG = REPO / "configs" / "phase4b" / "D.json"
DEFAULT_ATTEMPT = REPO / "data" / "sim_results" / "phase4b_attempt1"
DEFAULT_MEASURE = REPO / "data" / "sim_results" / "phase4b_measure"
DEFAULT_RUNNER = REPO / "build" / "gcc-release" / "apps" / "runner" / "runner.exe"
DEALER_TYPE = "competitive_dealer"
MAKER_TYPES = ("fixed_spread_maker", DEALER_TYPE)
DECOMPOSITION_FORMULA = (
    "dE = dShares * ePS_B10 + Shares_D * dePS, with Shares the focal seat's mean shares per seed, "
    "ePS = mean E / mean Shares (ratio of means) and d = D minus B10; exact. "
    "Volume part = dShares * ePS_B10, per-share part = Shares_D * dePS."
)
QUANTILE_KEYS = (
    ("kappa_q05", "kappa", 0.05),
    ("kappa_q50", "kappa", 0.50),
    ("kappa_q95", "kappa", 0.95),
    ("abs_shift_q05", "abs_shift", 0.05),
    ("abs_shift_q50", "abs_shift", 0.50),
    ("abs_shift_q95", "abs_shift", 0.95),
)


class PosthocError(RuntimeError):
    """An input the analysis cannot use."""


# --------------------------------------------------------------------------------------
# Small helpers
# --------------------------------------------------------------------------------------


def quantile(samples: Sequence[float], p: float) -> float:
    """``quantile()`` of ``competitive_dealer.cpp``: linear interpolation between order
    statistics at position ``p (n - 1)``, p clamped to [0, 1], 0 for no samples."""
    if len(samples) == 0:
        return 0.0
    s = sorted(samples)
    pos = min(max(p, 0.0), 1.0) * (len(s) - 1)
    low = math.floor(pos)
    high = math.ceil(pos)
    return s[low] + (pos - low) * (s[high] - s[low])


def load_config(path: Path | str) -> dict[str, Any]:
    try:
        cfg = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise PosthocError(f"cannot read config {path}: {exc}") from None
    if not isinstance(cfg, dict) or not isinstance(cfg.get("seats"), list):
        raise PosthocError(f"{path}: no seats")
    return cfg


def dealer_seat(cfg: dict[str, Any]) -> dict[str, Any]:
    for seat in cfg["seats"]:
        if seat.get("type") == DEALER_TYPE:
            return dict(seat)
    raise PosthocError("config has no competitive_dealer seat")


def _check_not_test(seed: int) -> None:
    if seedrange.is_test(seed):
        raise seedrange.SeedRangeError(f"seed {seed} is a test seed (>= {seedrange.TEST_FROM})")


def _seed_dirs(arm: Path) -> list[tuple[int, Path]]:
    if not arm.is_dir():
        raise PosthocError(f"{arm} is not a directory")
    out = []
    for d in arm.iterdir():
        if d.is_dir() and d.name.startswith("seed_"):
            try:
                out.append((int(d.name[len("seed_") :]), d))
            except ValueError:
                raise PosthocError(f"{d}: directory name is not seed_<integer>") from None
    out.sort()
    if not out:
        raise PosthocError(f"{arm}: no seed_<n> directories")
    for seed, _ in out:
        _check_not_test(seed)
    return out


def _boot(
    arrays: Sequence[np.ndarray], statistic: Callable[..., float], n: int
) -> metrics.Interval:
    return metrics.bootstrap_ci(
        list(arrays), statistic, n_resamples=n, level=LEVEL, seed=BOOTSTRAP_SEED
    )


def mean_diff_boot(a: np.ndarray, b: np.ndarray, *, n_resamples: int = N_RESAMPLES):
    """Paired mean of ``a - b`` with its percentile bootstrap CI over seeds."""
    return _boot(
        [np.asarray(a, float) - np.asarray(b, float)], lambda x: float(np.mean(x)), n_resamples
    )


# --------------------------------------------------------------------------------------
# B: replay of the dealer's inputs
# --------------------------------------------------------------------------------------


@dataclass(frozen=True)
class DealerParams:
    quote_qty: int
    skew_multiplier: float
    gamma: float
    beta: float
    horizon: int
    ofi_window: int
    sigma_prior: float
    half_life: float


def params_from_seat(seat: dict[str, Any]) -> DealerParams:
    try:
        return DealerParams(
            quote_qty=int(seat["quote_qty"]),
            skew_multiplier=float(seat["skew_multiplier"]),
            gamma=float(seat["gamma"]),
            beta=float(seat["beta_ticks"]),
            horizon=int(seat["horizon_steps"]),
            ofi_window=int(seat["ofi_window_steps"]),
            sigma_prior=float(seat["sigma_prior_ticks"]),
            half_life=float(seat["sigma_half_life_steps"]),
        )
    except (KeyError, TypeError, ValueError) as exc:
        raise PosthocError(f"dealer seat is missing a parameter: {exc}") from None


def step_volumes(
    step: np.ndarray, is_buy: np.ndarray, qty: np.ndarray, n_steps: int
) -> tuple[np.ndarray, np.ndarray]:
    """Aggressor buy and sell quantity per step, indexed by step (length ``n_steps + 2``)."""
    size = n_steps + 2
    q = np.asarray(qty, dtype=float)
    s = np.asarray(step, dtype=np.int64)
    b = np.asarray(is_buy, dtype=bool)
    if s.size and not (s.min() >= 1 and s.max() <= n_steps):
        raise PosthocError(f"a trade at a step outside 1..{n_steps}")
    buy = np.bincount(s[b], weights=q[b], minlength=size)[:size].astype(float)
    sell = np.bincount(s[~b], weights=q[~b], minlength=size)[:size].astype(float)
    return buy, sell


def ofi_value(buy: np.ndarray, sell: np.ndarray, t: int, window: int) -> float:
    """``(B - S) / (B + S)`` over steps ``t - window .. t - 1`` (0 when there is no volume)."""
    lo = max(1, t - window)
    hi = t - 1
    if hi < lo:
        return 0.0
    b = float(np.sum(buy[lo : hi + 1]))
    s = float(np.sum(sell[lo : hi + 1]))
    total = b + s
    return (b - s) / total if total > 0.0 else 0.0


@dataclass
class Replay:
    kappa: list[float] = field(default_factory=list)
    abs_shift: list[float] = field(default_factory=list)
    sigma: list[float] = field(default_factory=list)


def replay_inputs(
    params: DealerParams,
    ref: np.ndarray,
    buy: np.ndarray,
    sell: np.ndarray,
    inventory: np.ndarray,
) -> Replay:
    """The dealer's sigma, kappa and |shift| at each act t = 1..T. ``ref[i]`` is
    ``pre_arrival_ref`` of step i + 1; ``inventory[i]`` is the dealer's inventory at the end of
    step i + 1."""
    n = len(ref)
    lam = 2.0 ** (-1.0 / params.half_life)
    var = params.sigma_prior * params.sigma_prior
    out = Replay()
    for t in range(1, n + 1):
        if t >= 3:
            d = float(ref[t - 2]) - float(ref[t - 3])
            var = lam * var + (1.0 - lam) * d * d
        sigma = math.sqrt(var)
        ofi = ofi_value(buy, sell, t, params.ofi_window)
        inv = 0 if t == 1 else int(inventory[t - 2])
        q_lots = float(inv) / float(params.quote_qty)
        kappa = params.skew_multiplier * params.gamma * sigma * sigma * float(params.horizon)
        shift = params.beta * ofi - kappa * q_lots
        out.sigma.append(sigma)
        if math.isfinite(kappa) and math.isfinite(shift):
            out.kappa.append(kappa)
            out.abs_shift.append(abs(shift))
    return out


def rel_diff(a: float, b: float) -> float:
    # first: max(1.0, nan) and nan > REL_TOL would let a NaN through
    if not (math.isfinite(a) and math.isfinite(b)):
        return math.inf
    if a == b:
        return 0.0
    return abs(a - b) / max(abs(a), abs(b))


@dataclass
class SeedReplay:
    seed: int
    passed: bool
    max_rel: float
    failed_keys: list[str]
    rows: list[tuple[str, float, float | None, float]]  # key, replayed, exported, rel


def _replay_dealer(
    d: ps.SeedData,
    trades: p3.Trades,
    entry: dict[str, Any],
    params: DealerParams | None,
    config_seat: dict[str, Any] | None,
) -> SeedReplay:
    seat_index = int(entry["seat_index"])
    agent = int(entry["agent_id"])
    run_seat = d.meta["config"]["seats"][seat_index]
    if params is None:
        params = params_from_seat(run_seat)
    failed: list[str] = []
    if config_seat is not None and run_seat != config_seat:
        failed.append("config")
    ref = d.market.get("pre_arrival_ref")
    if ref is None or not np.all(np.isfinite(ref)):
        raise PosthocError(f"seed {d.seed}: market.csv has no usable pre_arrival_ref")
    buy, sell = step_volumes(trades.step, trades.buy, trades.qty, d.n_steps)
    rep = replay_inputs(params, ref, buy, sell, d.inventory[:, agent])
    rows: list[tuple[str, float, float | None, float]] = []
    max_rel = 0.0

    def compare(key: str, got: float, want: Any, *, exact: bool = False) -> None:
        nonlocal max_rel
        if not isinstance(want, int | float) or isinstance(want, bool):
            rows.append((key, got, None, math.inf))
            failed.append(key)
            max_rel = math.inf
            return
        r = rel_diff(got, float(want))
        rows.append((key, got, float(want), r))
        if not exact:
            max_rel = max(max_rel, r)
        if r > (0.0 if exact else REL_TOL):
            failed.append(key)

    compare("steps_acted", float(len(rep.sigma)), entry.get("steps_acted"), exact=True)
    compare("sigma_mean", sum(rep.sigma) / len(rep.sigma), entry.get("sigma_mean"))
    for key, series, p in QUANTILE_KEYS:
        samples = rep.kappa if series == "kappa" else rep.abs_shift
        compare(key, quantile(samples, p), entry.get(key))
    return SeedReplay(d.seed, not failed, max_rel, failed, rows)


def replay_arm(
    arm: Path, params: DealerParams | None, config_seat: dict[str, Any] | None
) -> list[SeedReplay]:
    """Replay every dealer of every ``seed_<n>`` directory of ``arm`` (re-read only)."""
    out: list[SeedReplay] = []
    for seed, directory in _seed_dirs(Path(arm)):
        d = ps.load_seed_dir(directory)
        if d.seed != seed:
            raise PosthocError(f"{directory}: run_meta says seed {d.seed}")
        dealers = d.meta.get("dealers")
        if not isinstance(dealers, list) or not dealers:
            raise PosthocError(f"{directory}: run_meta.json has no dealers export")
        trades = p3.load_trades(directory / "trades.csv")
        for entry in dealers:
            out.append(_replay_dealer(d, trades, entry, params, config_seat))
    return out


def replay_plumbing(
    runner: Sequence[str],
    config: Path,
    seeds: Sequence[int],
    params: DealerParams | None,
    *,
    launcher: Callable[[list[str]], tuple[int, str, str]] = meas.default_launcher,
    work_root: Path | None = None,
    steps: int = 10_000,
    check_config: bool = True,
) -> list[SeedReplay]:
    """Run ``config`` (full log) on plumbing seeds in a temporary directory, replay, delete."""
    got = sorted(seeds)
    seedrange.check_range(got, [PLUMBING_SEEDS])
    if got != list(range(got[0], got[-1] + 1)):
        raise PosthocError("plumbing seeds must be one contiguous range")
    if work_root is not None:
        Path(work_root).mkdir(parents=True, exist_ok=True)
    work = Path(tempfile.mkdtemp(prefix="phase4b_posthoc_", dir=work_root))
    try:
        out = work / "run"
        cmd = [
            *runner, "--config", str(config), "--out", str(out),
            "--seeds", f"{got[0]}..{got[-1]}", "--steps", str(steps), "--log", "full",
        ]  # fmt: skip
        rc, _, err = launcher(cmd)
        if rc != 0:
            raise PosthocError(f"runner exited {rc}: {err.strip()[:300]}")
        seat = dealer_seat(load_config(config)) if check_config else None
        made = _seed_dirs(out)
        if [s for s, _ in made] != got:
            raise PosthocError(
                f"runner produced seeds {[s for s, _ in made][:5]}, not {got[0]}..{got[-1]}"
            )
        for seed, directory in made:
            done = ps._load_meta(directory)["steps_completed"]
            if done != steps:
                raise PosthocError(f"seed {seed}: {done} steps completed, not {steps}")
        return replay_arm(out, params, seat)
    finally:
        shutil.rmtree(work, ignore_errors=True)


# --------------------------------------------------------------------------------------
# A: accounts, the focal split, the markout by counterparty
# --------------------------------------------------------------------------------------


@dataclass
class AccountRow:
    agent: int
    label: str
    e_d: float
    e_b: float
    diff: metrics.Interval


@dataclass
class FocalSplit:
    shares_d: pm.Boot
    shares_b: pm.Boot
    eps_d: pm.Boot
    eps_b: pm.Boot
    d_e: pm.Boot
    volume_part: pm.Boot
    per_share_part: pm.Boot


@dataclass
class MarkoutRow:
    label: str
    shares_per_seed: float
    m0: pm.Boot
    spread: pm.Boot
    adverse: pm.Boot


@dataclass
class AccountsResult:
    n_seeds: int
    accounts: list[AccountRow]
    sum_of_diffs: float
    max_abs_seed_sum_d: float
    max_abs_seed_sum_b: float
    focal_agent: int
    focal: FocalSplit
    markout_d: list[MarkoutRow]
    markout_b: list[MarkoutRow]
    markout_tie_max_abs_diff_d: float | None
    markout_tie_max_abs_diff_b: float | None


def _read_edges(arm_dir: Path) -> tuple[dict[int, dict[int, float]], dict[int, float]]:
    """``edge_fund`` by seed and account, and the focal-agnostic ``volume`` by seed/account."""
    try:
        rows = sn.read_summary(arm_dir)
    except ps.InputError as exc:
        raise PosthocError(str(exc)) from None
    edges: dict[int, dict[int, float]] = {}
    vols: dict[int, dict[int, float]] = {}
    for seed, rs in rows.items():
        edges[seed] = {int(r["agent"]): float(r["edge_fund"]) for r in rs}
        vols[seed] = {int(r["agent"]): float(r["volume"]) for r in rs}
    return edges, vols  # type: ignore[return-value]


def account_labels(meta: dict[str, Any]) -> dict[int, str]:
    labels = {0: "noise"}
    for i, seat in enumerate(meta["config"]["seats"]):
        kind = seat["type"]
        if kind == "informed_trader":
            labels[i + 1] = f"informed_lag{int(seat['lag_steps'])}"
        elif kind == "institutional_trader":
            labels[i + 1] = "institutional"
        elif kind in MAKER_TYPES:
            labels[i + 1] = "maker"
        else:
            labels[i + 1] = kind
    return labels


def _focal_agent(meta: dict[str, Any]) -> int:
    for i, seat in enumerate(meta["config"]["seats"]):
        if seat["type"] == DEALER_TYPE:
            return i + 1
    raise PosthocError("the D arm has no competitive_dealer seat")


def markout_by_counterparty(
    arm_dir: Path,
    seeds: Sequence[int],
    focal: int,
    *,
    n_resamples: int,
    edges: dict[int, dict[int, float]] | None = None,
) -> tuple[list[MarkoutRow], float | None]:
    """The focal seat's V-based markout per share (h = 0) and its spread and adverse parts, by
    the counterparty (the aggressor's account) of each fill in which the focal seat rested.
    Also the largest |sum of the classes' h = 0 numerators - summary ``edge_fund``| over seeds
    (the edge recomputed from the log), None without ``edges``."""
    per_seed: list[dict[str, tuple[float, float, float, float]]] = []
    labels: dict[int, str] = {}
    order: list[str] = []
    tie = 0.0 if edges is not None else None
    for seed in seeds:
        d = ps.load_seed_dir(arm_dir / f"seed_{seed}")
        trades = p3.load_trades(arm_dir / f"seed_{seed}" / "trades.csv")
        if not labels:
            labels = account_labels(d.meta)
            for k in sorted(labels):
                if k != focal and labels[k] not in order:
                    order.append(labels[k])
            order.append("own_aggression")
        opening = sn._opening(d.meta)
        v = pm.v_path(opening, d.market["fundamental"])
        ref = d.market["reference_price"]
        passive = trades.resting == focal
        cls = np.array([labels.get(int(a), "other") for a in trades.incoming], dtype=object)
        cls[trades.incoming == focal] = "own_aggression"
        keep_all = passive | (trades.incoming == focal)
        rows: dict[str, tuple[float, float, float, float]] = {}
        total_num = 0.0
        for label in order:
            mask = keep_all & (cls == label)
            # the focal's sign: it bought when the aggressor sold (it rested), or when it was
            # itself the aggressor and bought
            bought = np.where(trades.incoming == focal, trades.buy, ~trades.buy)[mask]
            fills = pm.Fills(
                step=trades.step[mask].astype(np.int64),
                price=trades.price[mask].astype(float),
                qty=trades.qty[mask].astype(float),
                sign=np.where(bought, 1.0, -1.0),
            )
            m0 = pm.markout_parts(fills, v, 0)
            dec = pm.decomposition_parts(fills, v, ref, opening)
            rows[label] = (m0.num, dec.spread, dec.adverse, m0.den)
            total_num += m0.num
        if edges is not None and tie is not None:
            tie = max(tie, abs(total_num - edges[seed][focal]))
        per_seed.append(rows)
    out: list[MarkoutRow] = []
    for label in order:
        arr = np.array([r[label] for r in per_seed], dtype=float)
        num, sp, adv, den = arr[:, 0], arr[:, 1], arr[:, 2], arr[:, 3]
        out.append(
            MarkoutRow(
                label,
                float(np.mean(den)),
                pm.pooled_ratio_ci(num, den, n_resamples=n_resamples, seed=BOOTSTRAP_SEED),
                pm.pooled_ratio_ci(sp, den, n_resamples=n_resamples, seed=BOOTSTRAP_SEED),
                pm.pooled_ratio_ci(adv, den, n_resamples=n_resamples, seed=BOOTSTRAP_SEED),
            )
        )
    return out, tie


def _split(sd: np.ndarray, ed: np.ndarray, sb: np.ndarray, eb: np.ndarray, n: int) -> FocalSplit:
    def ratio(e: np.ndarray, s: np.ndarray) -> float:
        total = float(np.sum(s))
        return math.nan if total == 0.0 else float(np.sum(e)) / total

    def boot(arrays: Sequence[np.ndarray], statistic: Callable[..., float]) -> pm.Boot:
        # the same seed-index draws as _boot; an undefined resample is dropped and counted
        return pm.cluster_bootstrap(
            arrays, statistic, n_resamples=n, level=LEVEL, seed=BOOTSTRAP_SEED
        )

    return FocalSplit(
        shares_d=boot([sd], lambda x: float(np.mean(x))),
        shares_b=boot([sb], lambda x: float(np.mean(x))),
        eps_d=boot([ed, sd], ratio),
        eps_b=boot([eb, sb], ratio),
        d_e=boot([ed, eb], lambda a, b: float(np.mean(a) - np.mean(b))),
        volume_part=boot(
            [sd, sb, eb],
            lambda x, y, e: (float(np.mean(x)) - float(np.mean(y))) * ratio(e, y),
        ),
        per_share_part=boot(
            [sd, ed, sb, eb],
            lambda x, e1, y, e0: float(np.mean(x)) * (ratio(e1, x) - ratio(e0, y)),
        ),
    )


def accounts_analysis(
    root: Path, arm_d: str = "D", arm_b: str = "B10", *, n_resamples: int = N_RESAMPLES
) -> AccountsResult:
    root = Path(root)
    edges_d, vols_d = _read_edges(root / arm_d)
    edges_b, vols_b = _read_edges(root / arm_b)
    dirs_d = {s for s, _ in _seed_dirs(root / arm_d)}
    dirs_b = {s for s, _ in _seed_dirs(root / arm_b)}
    sets = {frozenset(edges_d), frozenset(edges_b), frozenset(dirs_d), frozenset(dirs_b)}
    if len(sets) != 1:
        raise PosthocError(
            f"the seed sets of {arm_d} and {arm_b} (summary and directories) are not identical"
        )
    seeds = sorted(edges_d)
    if len(seeds) < 2:
        raise PosthocError("need at least 2 seeds")
    meta_d = ps.load_seed_dir(root / arm_d / f"seed_{seeds[0]}").meta
    labels = account_labels(meta_d)
    focal = _focal_agent(meta_d)
    agents = sorted(edges_d[seeds[0]])
    for s in seeds:
        if sorted(edges_d[s]) != agents or sorted(edges_b[s]) != agents:
            raise PosthocError(f"seed {s}: accounts differ between the arms")

    def column(table: dict[int, dict[int, float]], agent: int) -> np.ndarray:
        return np.array([table[s][agent] for s in seeds], dtype=float)

    rows: list[AccountRow] = []
    for a in agents:
        ed, eb = column(edges_d, a), column(edges_b, a)
        name = labels.get(a, str(a))
        if a == focal:
            name = "focal (dealer in D, fixed maker 10 in B10)"
        rows.append(
            AccountRow(a, name, float(np.mean(ed)), float(np.mean(eb)),
                       mean_diff_boot(ed, eb, n_resamples=n_resamples))
        )  # fmt: skip
    sum_d = np.sum([column(edges_d, a) for a in agents], axis=0)
    sum_b = np.sum([column(edges_b, a) for a in agents], axis=0)
    split = _split(
        column(vols_d, focal), column(edges_d, focal),
        column(vols_b, focal), column(edges_b, focal), n_resamples,
    )  # fmt: skip
    mo_d, tie_d = markout_by_counterparty(
        root / arm_d, seeds, focal, n_resamples=n_resamples, edges=edges_d
    )
    mo_b, tie_b = markout_by_counterparty(
        root / arm_b, seeds, focal, n_resamples=n_resamples, edges=edges_b
    )
    return AccountsResult(
        n_seeds=len(seeds),
        accounts=rows,
        sum_of_diffs=float(sum(r.diff.estimate for r in rows)),
        max_abs_seed_sum_d=float(np.max(np.abs(sum_d))),
        max_abs_seed_sum_b=float(np.max(np.abs(sum_b))),
        focal_agent=focal,
        focal=split,
        markout_d=mo_d,
        markout_b=mo_b,
        markout_tie_max_abs_diff_d=tie_d,
        markout_tie_max_abs_diff_b=tie_b,
    )


# --------------------------------------------------------------------------------------
# C: the A-NULL statistic on B10-off
# --------------------------------------------------------------------------------------


@dataclass
class BnullResult:
    n: int
    mean: pm.Boot
    sd: float
    minimum: float
    maximum: float


def a_null_value(line: dict[str, Any]) -> float:
    """One seed's statistic, the gate's definition (``phase4b_measure.a_null_statistic``)."""
    return meas.a_null_statistic(line)


def bnull_analysis(
    root: Path,
    *,
    n_resamples: int = N_RESAMPLES,
    expected_seeds: tuple[int, int] | None = MEASURE_SEEDS,
) -> BnullResult:
    path = Path(root) / meas.ARM_OFF / meas.MEASURE_FILE
    try:
        lines = meas.read_measure(path)
    except (OSError, json.JSONDecodeError) as exc:
        raise PosthocError(f"cannot read {path}: {exc}") from None
    if expected_seeds is not None:
        lo, hi = expected_seeds
        got = sorted(int(x["seed"]) for x in lines)
        if got != list(range(lo, hi + 1)):
            raise PosthocError(f"{path}: the seeds are not exactly {lo}-{hi}")
    try:
        values = np.array([a_null_value(x) for x in lines], dtype=float)
    except meas.MeasureError as exc:
        raise PosthocError(str(exc)) from None
    if values.size < 2:
        raise PosthocError("need at least 2 seeds")
    return BnullResult(
        n=int(values.size),
        mean=pm.mean_ci(values, level=LEVEL, n_resamples=n_resamples, seed=BOOTSTRAP_SEED),
        sd=float(np.std(values, ddof=1)),
        minimum=float(values.min()),
        maximum=float(values.max()),
    )


# --------------------------------------------------------------------------------------
# Rendering and the command line
# --------------------------------------------------------------------------------------


def _ci(i: metrics.Interval | pm.Boot) -> str:
    if isinstance(i, pm.Boot) and i.unevaluable and math.isfinite(i.estimate):
        return f"{i.estimate:+.4f} [unevaluable: {i.dropped} of {i.n_resamples} dropped]"
    return f"{i.estimate:+.4f} [{i.low:+.4f}, {i.high:+.4f}]"


def render_accounts(res: AccountsResult, n_resamples: int) -> str:
    out = [
        BANNER,
        "",
        f"A. Where the D-over-B10 gain comes from: {res.n_seeds} seeds, paired by seed.",
        f"E = runner summary edge_fund. 95% percentile bootstrap over seeds "
        f"(metrics.bootstrap_ci, seed {BOOTSTRAP_SEED}, {n_resamples} resamples).",
        "",
        "Paired difference D minus B10 in E, per account:",
        f"{'account':<46}{'mean E (D)':>14}{'mean E (B10)':>14}   D - B10 [95% CI]",
    ]
    for r in res.accounts:
        out.append(f"{r.agent:>2} {r.label:<43}{r.e_d:>14.1f}{r.e_b:>14.1f}   {_ci(r.diff)}")
    out += [
        "",
        f"Sum over accounts of the mean D - B10 differences: {res.sum_of_diffs:+.3e}",
        f"Largest |sum of E over accounts| in any seed: D {res.max_abs_seed_sum_d:.3e}, "
        f"B10 {res.max_abs_seed_sum_b:.3e}  (zero-sum check)",
        "",
        f"Focal seat (account {res.focal_agent}): shares and E per share.",
        f"Decomposition: {DECOMPOSITION_FORMULA}",
        f"  Shares per seed, D     : {_ci(res.focal.shares_d)}",
        f"  Shares per seed, B10   : {_ci(res.focal.shares_b)}",
        f"  E per share, D         : {_ci(res.focal.eps_d)}",
        f"  E per share, B10       : {_ci(res.focal.eps_b)}",
        f"  dE (D - B10)           : {_ci(res.focal.d_e)}",
        f"  volume part            : {_ci(res.focal.volume_part)}",
        f"  per-share part         : {_ci(res.focal.per_share_part)}",
        f"  parts sum to dE        : "
        f"{res.focal.volume_part.estimate + res.focal.per_share_part.estimate:+.4f} "
        f"(dE {res.focal.d_e.estimate:+.4f})",
    ]
    for tag, rows, tie in (
        ("D", res.markout_d, res.markout_tie_max_abs_diff_d),
        ("B10", res.markout_b, res.markout_tie_max_abs_diff_b),
    ):
        out += [
            "",
            f"{tag}: focal V-based markout per share (h = 0) by counterparty, fills in which the "
            "focal seat rested",
            "  m0 = spread part + adverse part per share; seed-cluster bootstrap of the pooled "
            "ratio of sums.",
            f"  {'counterparty':<16}{'shares/seed':>12}   {'m0 per share [95% CI]':<34}"
            f"{'spread part':<34}adverse part",
        ]
        for r in rows:
            out.append(
                f"  {r.label:<16}{r.shares_per_seed:>12.2f}   {_ci(r.m0):<34}"
                f"{_ci(r.spread):<34}{_ci(r.adverse)}"
            )
        out.append(
            f"  tie: max |sum of class numerators - summary edge_fund| over seeds = {tie:.3e}"
        )
    return "\n".join(out) + "\n"


def render_replay(results: Sequence[SeedReplay], label: str) -> str:
    n_pass = sum(1 for r in results if r.passed)
    out = [
        BANNER,
        "",
        f"B. Replay of the dealer's shift inputs from public logs: {label}",
        f"Tolerance {REL_TOL:g} relative on sigma_mean and the kappa and |shift| quantiles; "
        "steps_acted exact.",
        "",
        f"{'seed':>8}  {'result':<6}  {'max rel error':>14}  failed keys",
    ]
    for r in results:
        out.append(
            f"{r.seed:>8}  {'PASS' if r.passed else 'FAIL':<6}  {r.max_rel:>14.3e}  "
            f"{', '.join(r.failed_keys) if r.failed_keys else '-'}"
        )
    worst = max((r.max_rel for r in results), default=0.0)
    out += [
        "",
        f"{n_pass} of {len(results)} PASS; largest relative error over all seeds {worst:.3e}",
        f"OVERALL {'PASS' if n_pass == len(results) else 'FAIL'}",
    ]
    for r in results:
        if not r.passed:
            out.append(f"seed {r.seed}:")
            for key, got, want, rel in r.rows:
                out.append(f"  {key:<16} replayed {got!r}  exported {want!r}  rel {rel:.3e}")
    return "\n".join(out) + "\n"


def render_bnull(res: BnullResult, n_resamples: int) -> str:
    return (
        "\n".join(
            [
                BANNER,
                "",
                "C. A-NULL statistic on B10-off (dealer-free), set a, burn-in sums "
                "(t >= 501, t + h <= T), the gate's definition.",
                f"Seeds: {res.n}. 95% percentile bootstrap of the across-seed mean "
                f"(seed {BOOTSTRAP_SEED}, {n_resamples} resamples).",
                f"  mean [95% CI]   : {_ci(res.mean)} ticks",
                f"  across-seed sd  : {res.sd:.4f}",
                f"  min, max        : {res.minimum:.4f}, {res.maximum:.4f}",
            ]
        )
        + "\n"
    )


def _parse_seed_range(text: str) -> list[int]:
    try:
        lo_s, hi_s = text.split("-")
        lo, hi = int(lo_s), int(hi_s)
    except ValueError:
        raise PosthocError(f"--seeds expects LO-HI, got {text!r}") from None
    if hi < lo:
        raise PosthocError(f"--seeds {text}: empty range")
    return list(range(lo, hi + 1))


def _parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="phase4b_posthoc", description=BANNER)
    sub = p.add_subparsers(dest="command", required=True)
    a = sub.add_parser("accounts", help="A: paired D - B10 differences by account")
    a.add_argument("--root", type=Path, default=DEFAULT_ATTEMPT)
    a.add_argument("--resamples", type=int, default=N_RESAMPLES)
    r = sub.add_parser("replay", help="B: replay the dealer's shift inputs from public logs")
    r.add_argument("--arm-dir", type=Path, default=DEFAULT_ATTEMPT / "D",
                   help="re-read an existing arm directory (default: attempt 1, D)")  # fmt: skip
    r.add_argument("--plumbing", action="store_true",
                   help="run the config on plumbing seeds in a temp dir")  # fmt: skip
    r.add_argument("--seeds", default="1900-1909", help="plumbing seeds LO-HI (1900-1999)")
    r.add_argument("--steps", type=int, default=10_000)
    r.add_argument("--runner", type=Path, default=DEFAULT_RUNNER)
    r.add_argument("--config", default=str(DEFAULT_CONFIG),
                   help="the frozen D config; '-' takes each run's own seat and skips the "
                   "equality check")  # fmt: skip
    b = sub.add_parser("bnull", help="C: the A-NULL statistic mean on B10-off")
    b.add_argument("--root", type=Path, default=DEFAULT_MEASURE)
    b.add_argument("--resamples", type=int, default=N_RESAMPLES)
    return p


def main(argv: Sequence[str] | None = None) -> int:
    """Exit 0 ok; 1 a replay seed failed; 2 an input error or a refused seed range."""
    args = _parser().parse_args(argv)
    try:
        if args.command == "accounts":
            res = accounts_analysis(args.root, n_resamples=args.resamples)
            sys.stdout.write(render_accounts(res, args.resamples))
            return 0
        if args.command == "bnull":
            res_b = bnull_analysis(args.root, n_resamples=args.resamples)
            sys.stdout.write(render_bnull(res_b, args.resamples))
            return 0
        frozen = args.config != "-"
        cfg = load_config(args.config) if frozen else None
        params = params_from_seat(dealer_seat(cfg)) if cfg is not None else None
        if args.plumbing:
            seeds = _parse_seed_range(args.seeds)
            results = replay_plumbing(
                [str(args.runner)], Path(args.config), seeds, params,
                steps=args.steps, check_config=frozen,
            )  # fmt: skip
            label = (
                f"plumbing seeds {seeds[0]}-{seeds[-1]}, {args.steps} steps, config {args.config}"
            )
        else:
            seat = dealer_seat(cfg) if cfg is not None else None
            results = replay_arm(args.arm_dir, params, seat)
            label = f"re-read of {args.arm_dir}"
        sys.stdout.write(render_replay(results, label))
        return 0 if all(r.passed for r in results) else 1
    except (PosthocError, seedrange.SeedRangeError, ps.InputError, OSError) as exc:
        sys.stderr.write(f"{BANNER}\nerror: {exc}\n")
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
