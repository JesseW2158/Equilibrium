"""Post-hoc, report-only WC breakdown on the Phase 4a attempt-1 H data (seeds 50,300-50,499).

No new seeds are run and nothing here has a gate role: there are no thresholds and no verdicts.
The expectations were written in ``.10x/decisions.md`` ("Advisor exit review 6") before this
module was run.

Definitions (ADR-009 s6, ``phase4a_metrics.decomposition_parts``): for a maker fill at step t with
sign ``s`` (+1 the maker bought, -1 it sold), price ``p``, ``V_t`` the step's fundamental and
``c_t`` the reference price at the end of step t - 1 (``c_1`` the opening price), per share

    s (V_t - p) = s (c_t - p)   [spread part]   +   s (V_t - c_t)   [adverse part].

Every statistic is a ratio of sums over fills (share-weighted) pooled over the four rotations of
H, with the seed as the bootstrap cluster (``phase4a_metrics.cluster_bootstrap``: 10,000
resamples, seed 20261113, equal-tailed percentile 95% interval). One cluster holds a seed's fills
from all four rotations.

* Counterparty (the incoming account of the trade): ``noise`` (account 0), ``informed_lag<L>``,
  ``institutional``, ``maker`` (another maker aggresses), ``own_aggression`` (the maker itself was
  the incoming account; it is the aggressor, not a resting order).
* Regime at step t is the ``regime`` column of ``market.csv`` at step t.
* Sweep indicator, two readings (the trade log has no order ids, and all noise orders share
  account 0): ``same_account`` is true when an earlier trade of the same step and the same
  aggressor side, by the same incoming account, was at a strictly better price for the aggressor
  (lower for a buy, higher for a sell); ``same_side`` drops the same-account condition.
* ``|V_t - c_t|`` quantiles are per fill (not share-weighted). The estimate is
  ``numpy.quantile`` with method ``inverted_cdf`` (the smallest value whose cumulative share is
  at least q) on the pooled fills. The interval comes from the same seed-cluster bootstrap run
  on a histogram of geometric bins (ratio 1.005 from 0.01 to 100,000 ticks; values below 0.01 fall
  in the first bin, the last bin absorbs the rest), so it carries a relative discretisation of at
  most 0.5%.
"""

from __future__ import annotations

import argparse
import json
import math
import sys
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np

from equilibrium_analysis import phase2_sanity as ps
from equilibrium_analysis import phase3_sanity as p3
from equilibrium_analysis import phase4a_metrics as pm
from equilibrium_analysis import phase4a_roles as pr
from equilibrium_analysis.phase2_sanity import InputError
from equilibrium_analysis.phase3_sanity import Trades

SEED_RANGE = (50_300, 50_499)
LABELS = ("H", "H-r1", "H-r2", "H-r3")
WIDTHS = (1, 2, 4, 8)
CLASSES = (
    "noise",
    "informed_lag0",
    "informed_lag5",
    "informed_lag20",
    "institutional",
    "maker",
    "own_aggression",
)
ALL = "all"
REGIMES = ("quiet", "stressed")
QUANTILES = (25, 50, 75, 90)
GAP_RATIO = 1.005
GAP_MIN = 0.01
GAP_TOP = 100_000.0
CAP_WINDOW = (1_001, 10_000)
DEFAULT_ROOT = Path("data/sim_results/phase4a_attempt1")


# --------------------------------------------------------------------------------------
# Per-fill arrays
# --------------------------------------------------------------------------------------


@dataclass(frozen=True)
class MakerFills:
    """One maker's fills in one run, in execution order (arrays of equal length)."""

    agent: int
    width: int
    step: np.ndarray  # int64
    qty: np.ndarray  # float64
    spread_ps: np.ndarray  # s (c_t - p), per share
    adverse_ps: np.ndarray  # s (V_t - c_t), per share
    cls: np.ndarray  # int64 index into CLASSES
    stressed: np.ndarray  # bool
    swept_account: np.ndarray  # bool
    swept_side: np.ndarray  # bool
    gap: np.ndarray  # |V_t - c_t|


def _check_step_order(trades: Trades) -> None:
    if trades.step.size > 1 and np.any(np.diff(trades.step) < 0):
        raise InputError("trades are not in step order")


def _swept(key: np.ndarray, u: np.ndarray) -> np.ndarray:
    """True where an earlier row of the same ``key`` group has ``u`` strictly below this row's.
    Rows keep their original (execution) order within a group."""
    n = key.size
    if n == 0:
        return np.zeros(0, dtype=bool)
    order = np.argsort(key, kind="stable")
    k, uu = key[order], u[order]
    group = np.concatenate([[0], np.cumsum(k[1:] != k[:-1])]).astype(np.int64)
    big = int(uu.max() - uu.min()) + 1
    shifted = uu - group * big  # later groups sit strictly below every earlier group
    running = np.minimum.accumulate(shifted)
    earlier = np.concatenate([[np.iinfo(np.int64).max], running[:-1]])
    flags = np.empty(n, dtype=bool)
    flags[order] = earlier < shifted
    return flags


def sweep_flags(trades: Trades, n_accounts: int) -> tuple[np.ndarray, np.ndarray]:
    """(same_account, same_side) sweep flags per trade, in trade order."""
    _check_step_order(trades)
    buy = trades.buy.astype(np.int64)
    u = np.where(trades.buy, 1, -1).astype(np.int64) * trades.price.astype(np.int64)
    side_key = trades.step.astype(np.int64) * 2 + buy
    account_key = side_key * int(n_accounts) + trades.incoming.astype(np.int64)
    return _swept(account_key, u), _swept(side_key, u)


def _class_codes(meta: dict[str, Any]) -> dict[int, int]:
    roles = pr.roles_of(meta)
    codes = {0: CLASSES.index("noise")}
    for seat in roles.informed:
        name = f"informed_lag{int(p3._param(seat, 'lag_steps'))}"
        if name not in CLASSES:
            raise InputError(f"seat {seat.agent}: informed lag outside {CLASSES}: {name}")
        codes[seat.agent] = CLASSES.index(name)
    for seat in roles.institutional:
        codes[seat.agent] = CLASSES.index("institutional")
    for seat in roles.makers:
        codes[seat.agent] = CLASSES.index("maker")
    return codes


def seed_fills(
    meta: dict[str, Any], market: dict[str, np.ndarray], trades: Trades
) -> dict[int, MakerFills]:
    """Every maker's fills of one run, keyed by account id."""
    roles = pr.roles_of(meta)
    try:
        opening = float(meta["config"]["market"]["opening_price_ticks"])
    except (KeyError, TypeError, ValueError):
        raise InputError("run_meta.json has no config.market.opening_price_ticks") from None
    fundamental = np.asarray(market["fundamental"], dtype=float)
    ref = np.asarray(market["reference_price"], dtype=float)
    n_steps = fundamental.size
    if ref.size != n_steps or len(market["regime"]) != n_steps:
        raise InputError("market columns have different lengths")
    if trades.step.size and (trades.step.min() < 1 or trades.step.max() > n_steps):
        raise InputError(f"a trade step is outside 1..{n_steps}")
    c = np.concatenate([[opening], ref[:-1]])
    stressed_by_step = np.asarray(market["regime"]) == "stressed"
    codes = _class_codes(meta)
    unknown = sorted(set(trades.incoming.tolist()) - set(codes) - {s.agent for s in roles.makers})
    if unknown:
        raise InputError(f"trades have incoming accounts with no role: {unknown}")
    swept_account, swept_side = sweep_flags(trades, 1 + len(meta["seats"]))
    out: dict[int, MakerFills] = {}
    for seat in roles.makers:
        a = seat.agent
        mine = (trades.resting == a) | (trades.incoming == a)
        step = trades.step[mine]
        bought = (trades.incoming[mine] == a) == trades.buy[mine]
        s = np.where(bought, 1.0, -1.0)
        ct, vt = c[step - 1], fundamental[step - 1]
        cls = np.array(
            [
                CLASSES.index("own_aggression") if inc == a else codes[int(inc)]
                for inc in trades.incoming[mine]
            ],
            dtype=np.int64,
        )
        out[a] = MakerFills(
            agent=a,
            width=int(p3._param(seat, "half_spread_ticks")),
            step=step.astype(np.int64),
            qty=trades.qty[mine].astype(float),
            spread_ps=s * (ct - trades.price[mine]),
            adverse_ps=s * (vt - ct),
            cls=cls,
            stressed=stressed_by_step[step - 1],
            swept_account=swept_account[mine],
            swept_side=swept_side[mine],
            gap=np.abs(vt - ct),
        )
    return out


def merge_fills(parts: Sequence[MakerFills]) -> MakerFills:
    """Concatenate one seed's fills of the same width from several rotations."""
    first = parts[0]
    if any(p.width != first.width for p in parts):
        raise ValueError("cannot merge fills of different widths")
    fields = ("step", "qty", "spread_ps", "adverse_ps", "cls", "stressed")
    fields += ("swept_account", "swept_side", "gap")
    return MakerFills(
        agent=first.agent,
        width=first.width,
        **{f: np.concatenate([getattr(p, f) for p in parts]) for f in fields},
    )


# --------------------------------------------------------------------------------------
# Bootstrap wrappers
# --------------------------------------------------------------------------------------


def _clean(x: float) -> float | None:
    return None if math.isnan(x) else float(x)


def boot_dict(b: pm.Boot) -> dict[str, Any]:
    return {
        "estimate": _clean(b.estimate),
        "low": _clean(b.low),
        "high": _clean(b.high),
        "level": b.level,
        "n_resamples": b.n_resamples,
        "dropped": b.dropped,
        "unevaluable": b.unevaluable,
    }


def ratio_ci(num: np.ndarray, den: np.ndarray, **kw: Any) -> dict[str, Any]:
    """Pooled ratio of sums over seed clusters with the project bootstrap."""
    return boot_dict(pm.pooled_ratio_ci(num, den, **kw))


@dataclass(frozen=True)
class CellSums:
    """Per-seed sums over the fills of one cell (arrays of one entry per seed)."""

    n: np.ndarray  # fills
    q: np.ndarray  # shares
    spread: np.ndarray  # sum q s (c - p)
    adverse: np.ndarray  # sum q s (V - c)


def cell_sums(
    per_seed: Sequence[MakerFills], *, cls: str | None = None, regime: str | None = None
) -> CellSums:
    if cls is not None and cls != ALL and cls not in CLASSES:
        raise ValueError(f"unknown class {cls!r}")
    if regime is not None and regime not in REGIMES:
        raise ValueError(f"unknown regime {regime!r}")
    n, q, sp, ad = [], [], [], []
    for f in per_seed:
        m = np.ones(f.qty.size, dtype=bool)
        if cls is not None and cls != ALL:
            m &= f.cls == CLASSES.index(cls)
        if regime is not None:
            m &= f.stressed == (regime == "stressed")
        n.append(float(m.sum()))
        q.append(float(f.qty[m].sum()))
        sp.append(float(np.sum(f.qty[m] * f.spread_ps[m])))
        ad.append(float(np.sum(f.qty[m] * f.adverse_ps[m])))
    return CellSums(np.array(n), np.array(q), np.array(sp), np.array(ad))


def cell_report(cell: CellSums, base: CellSums, **kw: Any) -> dict[str, Any]:
    """Counts, the cell's share of the base cell's fills, and the per-share parts."""
    fills = int(round(float(cell.n.sum())))
    shares = int(round(float(cell.q.sum())))
    if fills == 0:
        share: dict[str, Any] | None = (
            {"estimate": 0.0, "low": 0.0, "high": 0.0, "unevaluable": False}
            if base.n.sum() > 0
            else None
        )
        return {
            "fills": 0,
            "shares": 0,
            "share_of_fills": share,
            "spread": None,
            "adverse": None,
            "total": None,
        }
    return {
        "fills": fills,
        "shares": shares,
        "share_of_fills": ratio_ci(cell.n, base.n, **kw) if base.n.sum() > 0 else None,
        "spread": ratio_ci(cell.spread, cell.q, **kw),
        "adverse": ratio_ci(cell.adverse, cell.q, **kw),
        "total": ratio_ci(cell.spread + cell.adverse, cell.q, **kw),
    }


def sweep_report(per_seed: Sequence[MakerFills], **kw: Any) -> dict[str, Any]:
    n = np.array([float(f.qty.size) for f in per_seed])
    acc = np.array([float(f.swept_account.sum()) for f in per_seed])
    side = np.array([float(f.swept_side.sum()) for f in per_seed])
    fills = int(n.sum())
    if fills == 0:
        return {"fills": 0, "same_account": None, "same_side": None}
    return {
        "fills": fills,
        "same_account": ratio_ci(acc, n, **kw),
        "same_side": ratio_ci(side, n, **kw),
    }


def stressed_share(per_seed: Sequence[MakerFills], **kw: Any) -> dict[str, Any] | None:
    n = np.array([float(f.qty.size) for f in per_seed])
    s = np.array([float(f.stressed.sum()) for f in per_seed])
    return ratio_ci(s, n, **kw) if n.sum() > 0 else None


# --------------------------------------------------------------------------------------
# |V - c| quantiles
# --------------------------------------------------------------------------------------


def gap_quantiles(per_seed: Sequence[MakerFills], **kw: Any) -> dict[str, Any]:
    gaps = [f.gap for f in per_seed]
    pooled = np.concatenate(gaps) if gaps else np.zeros(0)
    if pooled.size == 0:
        return {"fills": 0, "quantiles": []}
    n_bins = int(math.ceil(math.log(GAP_TOP / GAP_MIN) / math.log(GAP_RATIO)))
    edges = GAP_MIN * GAP_RATIO ** np.arange(n_bins + 1)
    mid = np.sqrt(edges[:-1] * edges[1:])
    counts = np.zeros((len(gaps), n_bins))
    for i, g in enumerate(gaps):
        idx = np.clip(np.searchsorted(edges, g, side="right") - 1, 0, n_bins - 1)
        counts[i] = np.bincount(idx, minlength=n_bins)
    n_seeds = len(gaps)
    out = []
    for p in QUANTILES:

        def stat(picked: np.ndarray, p: int = p) -> float:
            weights = np.bincount(picked.astype(np.int64), minlength=n_seeds)
            cum = np.cumsum(weights @ counts)
            total = cum[-1]
            if total == 0:
                return math.nan
            j = int(np.searchsorted(cum, p / 100.0 * total, side="left"))
            return float(mid[min(j, n_bins - 1)])

        b = pm.cluster_bootstrap([np.arange(n_seeds, dtype=float)], stat, **kw)
        out.append(
            {
                "q": p,
                "estimate": float(np.quantile(pooled, p / 100.0, method="inverted_cdf")),
                "low": _clean(b.low),
                "high": _clean(b.high),
                "unevaluable": b.unevaluable,
            }
        )
    return {"fills": int(pooled.size), "quantiles": out}


# --------------------------------------------------------------------------------------
# Cap share
# --------------------------------------------------------------------------------------


def cap_share_of(inventory: np.ndarray, cap: float, window: tuple[int, int]) -> float:
    """Share of steps ``window[0]..window[1]`` (1-based, inclusive) with ``|q| >= cap``."""
    inv = np.abs(np.asarray(inventory)[window[0] - 1 : window[1]])
    return float(np.mean(inv >= cap)) if inv.size else math.nan


def cap_report(
    shares: dict[int, np.ndarray], lags: dict[int, int], n_resamples: int | None = None
) -> dict[str, Any]:
    kw: dict[str, Any] = {} if n_resamples is None else {"n_resamples": n_resamples}
    out: dict[str, Any] = {}
    for agent, values in sorted(shares.items()):
        out[str(agent)] = {
            "lag": lags[agent],
            "mean": boot_dict(pm.mean_ci(values, **kw)),
            "seeds_with_any": int(np.sum(values > 0)),
            "max": float(np.max(values)),
            "seeds": int(values.size),
        }
    return out


# --------------------------------------------------------------------------------------
# Breakdown
# --------------------------------------------------------------------------------------


def breakdown(by_width: dict[int, list[MakerFills]], **kw: Any) -> dict[str, dict[str, Any]]:
    a: dict[str, Any] = {}
    b: dict[str, Any] = {}
    c: dict[str, Any] = {}
    d: dict[str, Any] = {}
    for w, per_seed in sorted(by_width.items()):
        base = cell_sums(per_seed)
        a[str(w)] = {
            name: cell_report(cell_sums(per_seed, cls=name), base, **kw) for name in (*CLASSES, ALL)
        }
        regimes: dict[str, Any] = {}
        for reg in REGIMES:
            rbase = cell_sums(per_seed, regime=reg)
            regimes[reg] = {
                name: cell_report(cell_sums(per_seed, cls=name, regime=reg), rbase, **kw)
                for name in (*CLASSES, ALL)
            }
        regimes["stressed_share_of_fills"] = stressed_share(per_seed, **kw)
        b[str(w)] = regimes
        c[str(w)] = sweep_report(per_seed, **kw)
        d[str(w)] = gap_quantiles(per_seed, **kw)
    return {"a": a, "b": b, "c": c, "d": d}


# --------------------------------------------------------------------------------------
# Loading and running
# --------------------------------------------------------------------------------------


def check_seed_range(lo: int, hi: int) -> None:
    if (lo, hi) != SEED_RANGE:
        raise InputError(
            f"this module reads only the attempt-1 block {SEED_RANGE[0]}-{SEED_RANGE[1]}, "
            f"got {lo}-{hi}"
        )


def load_light(directory: Path) -> tuple[dict[str, Any], dict[str, np.ndarray], Trades]:
    """``run_meta.json``, the market columns used here and ``trades.csv`` of one seed."""
    meta = ps._load_meta(directory)
    rows = ps._read_table(directory / "market.csv", ps.MARKET_HEADER)
    path = directory / "market.csv"
    market = {
        "fundamental": np.array(ps._column(rows, ps.MARKET_HEADER, "fundamental", float, path)),
        "reference_price": np.array(
            ps._column(rows, ps.MARKET_HEADER, "reference_price", float, path)
        ),
        "regime": np.array(ps._column(rows, ps.MARKET_HEADER, "regime", str, path)),
    }
    if market["fundamental"].size != meta["steps_completed"]:
        raise InputError(f"{path}: {market['fundamental'].size} steps != steps_completed")
    bad = sorted(set(market["regime"].tolist()) - set(REGIMES))
    if bad:
        raise InputError(f"{path}: unknown regime values {bad}")
    return meta, market, p3.load_trades(directory / "trades.csv")


def run(
    root: Path,
    out_dir: Path,
    *,
    seeds: Sequence[int],
    labels: Sequence[str] = LABELS,
    widths: Sequence[int] = WIDTHS,
    cap_window: tuple[int, int] = CAP_WINDOW,
    n_resamples: int | None = None,
) -> dict[str, Any]:
    """Read the runs, compute (a)-(e), write ``posthoc.md`` and ``posthoc.json``."""
    if not seeds:
        raise InputError("no seeds given")
    check_seed_range(min(seeds), max(seeds))
    kw: dict[str, Any] = {} if n_resamples is None else {"n_resamples": n_resamples}
    root, out_dir = Path(root), Path(out_dir)
    pooled: dict[int, list[list[MakerFills]]] = {w: [[] for _ in seeds] for w in widths}
    cap_shares: dict[int, list[float]] = {}
    lags: dict[int, int] = {}
    for label in labels:
        for i, seed in enumerate(seeds):
            directory = root / label / f"seed_{seed}"
            if label == "H":
                data = ps.load_seed_dir(directory)
                meta, market = data.meta, data.market
                trades = p3.load_trades(directory / "trades.csv")
                for seat in pr.roles_of(meta).informed:
                    cap = p3._param(seat, "inventory_cap")
                    share = cap_share_of(data.inventory[:, seat.agent], cap, cap_window)
                    cap_shares.setdefault(seat.agent, []).append(share)
                    lags[seat.agent] = int(p3._param(seat, "lag_steps"))
            else:
                meta, market, trades = load_light(directory)
            if int(meta["seed"]) != seed:
                raise InputError(f"{directory}: run_meta.json says seed {meta['seed']}")
            fills = seed_fills(meta, market, trades)
            got = [fills[agent].width for agent in sorted(fills)]  # in seat order
            r = LABELS.index(label)  # H-r<r> is H with its widths rotated left by r
            want = [*widths[r:], *widths[:r]]
            if got != want:
                raise InputError(f"{directory}: maker widths are {got}, expected {want}")
            for f in fills.values():
                pooled[f.width][i].append(f)
    by_width = {w: [merge_fills(parts) for parts in pooled[w]] for w in widths}
    result: dict[str, Any] = {
        "seeds": list(seeds),
        "labels": list(labels),
        "widths": list(widths),
        "bootstrap": {
            "seed": pm.BOOTSTRAP_SEED,
            "resamples": n_resamples or pm.BOOTSTRAP_RESAMPLES,
            "level": pm.BOOTSTRAP_LEVEL,
            "cluster": "seed",
        },
        "cap_window": list(cap_window),
        **breakdown(by_width, **kw),
    }
    if cap_shares:
        result["e"] = cap_report({a: np.array(v) for a, v in cap_shares.items()}, lags, n_resamples)
    else:
        result["e"] = {}
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "posthoc.json").write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    (out_dir / "posthoc.md").write_text(render_markdown(result), encoding="utf-8")
    return result


# --------------------------------------------------------------------------------------
# Rendering
# --------------------------------------------------------------------------------------


def _num(x: float | None, digits: int = 4, sign: bool = True) -> str:
    if x is None:
        return "n/a"
    return f"{x:+.{digits}f}" if sign else f"{x:.{digits}f}"


def _fmt(b: dict[str, Any] | None, digits: int = 4, sign: bool = True) -> str:
    if b is None or b.get("estimate") is None:
        return "n/a"
    if b.get("low") is None:
        return f"{_num(b['estimate'], digits, sign)} [unevaluable]"
    lo, hi = _num(b["low"], digits, sign), _num(b["high"], digits, sign)
    return f"{_num(b['estimate'], digits, sign)} [{lo}, {hi}]"


def _table(rows: dict[str, Any]) -> list[str]:
    lines = [
        "| counterparty | fills | shares | share of fills [95% CI] | spread s(c-p) [95% CI] "
        "| adverse s(V-c) [95% CI] | total [95% CI] |",
        "|---|---:|---:|---|---|---|---|",
    ]
    for name in (*CLASSES, ALL):
        r = rows[name]
        lines.append(
            f"| {name} | {r['fills']} | {r['shares']} | {_fmt(r['share_of_fills'], 4, False)} "
            f"| {_fmt(r['spread'])} | {_fmt(r['adverse'])} | {_fmt(r['total'])} |"
        )
    return lines


def render_markdown(r: dict[str, Any]) -> str:
    seeds = r["seeds"]
    lines = [
        "# Phase 4a attempt 1: post-hoc WC breakdown (H data, report only)",
        "",
        f"Seeds {seeds[0]}-{seeds[-1]} (n = {len(seeds)}), runs {', '.join(r['labels'])} pooled "
        "by maker width. Per-share values are ratios of sums over share-weighted fills; "
        f"intervals are seed-cluster percentile bootstraps ({r['bootstrap']['resamples']} "
        f"resamples, seed {r['bootstrap']['seed']}, level {r['bootstrap']['level']}). "
        "No thresholds, no verdicts, no gate role. c_t is the reference price at the end of "
        "step t - 1 (c_1 the opening price); spread = s(c_t - p), adverse = s(V_t - c_t), "
        "s = +1 when the maker bought.",
        "",
        "## (a) By width and incoming counterparty",
    ]
    for w in r["widths"]:
        lines += ["", f"### Width {w}", ""] + _table(r["a"][str(w)])
    lines += ["", "## (b) By regime at step t"]
    for w in r["widths"]:
        block = r["b"][str(w)]
        lines += [
            "",
            f"### Width {w}",
            "",
            f"Share of fills in stressed steps: {_fmt(block['stressed_share_of_fills'], 4, False)}",
        ]
        for reg in REGIMES:
            lines += ["", f"Regime {reg} (share of fills is within the regime)", ""]
            lines += _table(block[reg])
    lines += [
        "",
        "## (c) Sweep indicator (share of a width's fills)",
        "",
        "same_account: an earlier same-step trade of the same incoming account and side at a "
        "strictly better price for the aggressor. same_side: the same without the "
        "same-account condition (account 0 stands for all noise orders).",
        "",
        "| width | fills | same_account [95% CI] | same_side [95% CI] |",
        "|---:|---:|---|---|",
    ]
    for w in r["widths"]:
        c = r["c"][str(w)]
        lines.append(
            f"| {w} | {c['fills']} | {_fmt(c['same_account'], 4, False)} "
            f"| {_fmt(c['same_side'], 4, False)} |"
        )
    lines += [
        "",
        "## (d) Quantiles of |V_t - c_t| at fills (per fill, pooled)",
        "",
        "Estimates are exact; intervals use geometric bins (relative width 0.5%).",
        "",
        "| width | fills | q25 [95% CI] | q50 [95% CI] | q75 [95% CI] | q90 [95% CI] |",
        "|---:|---:|---|---|---|---|",
    ]
    for w in r["widths"]:
        d = r["d"][str(w)]
        cells = [_fmt(q, 3, False) for q in d["quantiles"]] or ["n/a"] * 4
        lines.append(f"| {w} | {d['fills']} | " + " | ".join(cells) + " |")
    lines += [
        "",
        f"## (e) Informed seats' share of steps {r['cap_window'][0]}-{r['cap_window'][1]} "
        "at |q| = inventory_cap (H)",
        "",
        "| seat (account) | lag | mean share over seeds [95% CI] | max over seeds "
        "| seeds with any step at the cap |",
        "|---:|---:|---|---:|---:|",
    ]
    for agent, e in r["e"].items():
        lines.append(
            f"| {agent} | {e['lag']} | {_fmt(e['mean'], 6, False)} | {e['max']:.6f} "
            f"| {e['seeds_with_any']} of {e['seeds']} |"
        )
    return "\n".join(lines) + "\n"


# --------------------------------------------------------------------------------------
# CLI
# --------------------------------------------------------------------------------------


def _parse_range(text: str) -> tuple[int, int]:
    try:
        lo, hi = text.split("-")
        return int(lo), int(hi)
    except ValueError:
        raise InputError(f"--seeds must look like 50300-50499, got {text!r}") from None


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--root", type=Path, default=DEFAULT_ROOT)
    parser.add_argument("--out", type=Path, default=None)
    parser.add_argument("--seeds", default=f"{SEED_RANGE[0]}-{SEED_RANGE[1]}")
    args = parser.parse_args(argv)
    try:
        lo, hi = _parse_range(args.seeds)
        check_seed_range(lo, hi)
        out = args.out if args.out is not None else args.root / "posthoc"
        result = run(args.root, out, seeds=list(range(lo, hi + 1)))
    except InputError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    print(render_markdown(result))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
