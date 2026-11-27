"""Phase 2 and Phase 3 definitions generalised to roles (ADR-009 s9).

``phase3_sanity`` and ``phase2_sanity`` assume one maker at seat 0 (``layout_problems``,
``_maker_half_spread``, ``maker_agent``). Phase 4a configs list F's four trader seats first and
then N >= 1 maker seats, so everything here finds seats by ``type`` in ``run_meta.json`` and takes
the maker's account as an argument. The Phase 2 and 3 modules are not changed and their
definitions (CONS, MK4, CAP, INF-PX, PAR, ANCHOR, ST1-ST3, CAPSHARE, MK2) are reused as they are
wherever they were already role-based.

Seat ``i`` of ``config.seats`` is account ``i + 1`` (account 0 is the exchange).
"""

from __future__ import annotations

import math
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field, replace
from typing import Any

import numpy as np

from equilibrium_analysis import phase2_sanity as ps
from equilibrium_analysis import phase3_sanity as p3
from equilibrium_analysis import phase4a_configs as pc
from equilibrium_analysis.phase2_sanity import CheckResult, InputError, SeedData
from equilibrium_analysis.phase3_sanity import ConfigData, MakerStats, Parent, Seat, Trades

CAPSHARE_MAX = 0.50  # CAPSHARE-T: each informed seat's pooled share must be below this


# --------------------------------------------------------------------------------------
# Roles and layout
# --------------------------------------------------------------------------------------


@dataclass(frozen=True)
class Roles:
    informed: list[Seat]
    institutional: list[Seat]
    makers: list[Seat]


def roles_of(meta: dict[str, Any]) -> Roles:
    seats = p3.seats_of(meta)
    return Roles(
        informed=p3._of_type(seats, p3.INFORMED_TYPE),
        institutional=p3._of_type(seats, p3.INSTITUTIONAL_TYPE),
        makers=p3._of_type(seats, p3.MAKER_TYPE),
    )


def maker_agents(meta: dict[str, Any]) -> list[int]:
    """Account ids of the maker seats, in seat order."""
    return [s.agent for s in roles_of(meta).makers]


def maker_half_spreads(meta: dict[str, Any]) -> list[float]:
    return [p3._param(s, "half_spread_ticks") for s in roles_of(meta).makers]


def layout_problems(
    meta: dict[str, Any],
    *,
    widths: Sequence[int] | None = None,
    base: pc.Config | None = None,
) -> list[str]:
    """Phase 4a layout of one seed against the thresholds file: market and noise blocks as F's,
    F's trader seats first and unchanged, then at least one maker seat with ``quote_qty`` 10
    (and exactly ``widths``, in order, when given)."""
    where = f"seed {meta.get('seed')}"
    try:
        seats = p3.seats_of(meta)
        config = meta["config"]
    except (InputError, KeyError, TypeError) as exc:
        return [f"{where}: {exc}"]
    base = base if base is not None else pc.load_base()
    f_traders = [s for s in base["seats"] if s.get("type") != pc.MAKER_TYPE]
    problems: list[str] = []
    for block in ("market", "noise"):
        if config.get(block) != base[block]:
            problems.append(f"{where}: {block} block differs from population F's")
    n = len(f_traders)
    if [s.cfg for s in seats[:n]] != f_traders:
        problems.append(f"{where}: the first {n} seats are not F's trader seats, unchanged")
    makers = seats[n:]
    if not makers:
        problems.append(f"{where}: no maker seats after the trader seats")
    for s in makers:
        if s.type != pc.MAKER_TYPE:
            problems.append(f"{where}: seat {s.agent} after the traders is {s.type}, not a maker")
        elif s.cfg.get("quote_qty") != pc.QUOTE_QTY:
            problems.append(f"{where}: maker seat {s.agent} quote_qty is not {pc.QUOTE_QTY}")
    if widths is not None and not problems:
        got = [s.cfg.get("half_spread_ticks") for s in makers]
        if got != list(widths):
            problems.append(f"{where}: maker widths are {got}, expected {list(widths)}")
    return problems


# --------------------------------------------------------------------------------------
# Maker numbers by account
# --------------------------------------------------------------------------------------


def decompose_agent(seed: SeedData, agent: int) -> ps.Decomposition:
    """``ps.decompose`` for the given account instead of 'the one maker'."""
    q = seed.inventory[:, agent].astype(float)
    ref = seed.market["reference_price"]
    dref = np.diff(ref)
    q_prev = q[:-1]
    inventory_component = float(np.sum(q_prev * dref))
    pnl_final = float(seed.pnl_mid[-1, agent])
    if q_prev.size >= 2 and np.std(q_prev) > 0.0 and np.std(dref) > 0.0:
        correlation = float(np.corrcoef(q_prev, dref)[0, 1])
    else:
        correlation = math.nan
    return ps.Decomposition(
        inventory_component=inventory_component,
        spread_component=pnl_final - inventory_component,
        pnl_mid_final=pnl_final,
        pnl_fund_final=float(seed.pnl_fund[-1, agent]),
        inventory_final=int(seed.inventory[-1, agent]),
        volume_final=int(seed.volume[-1, agent]),
        fills_final=int(seed.fills[-1, agent]),
        correlation=correlation,
    )


def maker_stats_agent(data: SeedData, trades: Trades, agent: int) -> MakerStats:
    """``phase3_sanity.maker_stats`` for one maker account."""
    d = decompose_agent(data, agent)
    v = data.market["fundamental"]
    ref = data.market["reference_price"]
    q = data.inventory[:, agent].astype(float)
    mine = (trades.incoming == agent) | (trades.resting == agent)
    maker_buys = (trades.incoming == agent) == trades.buy
    sign = np.where(maker_buys, 1.0, -1.0)[mine]
    qty = trades.qty[mine].astype(float)
    step = trades.step[mine]
    e = float(np.sum(sign * qty * (v[step - 1] - trades.price[mine])))
    h = float(np.sum(q[:-1] * np.diff(v)))
    dref = np.diff(ref)
    if q.size >= 3 and np.std(q[:-2]) > 0.0 and np.std(dref[1:]) > 0.0:
        corr_d6 = float(np.corrcoef(q[:-2], dref[1:])[0, 1])
    else:
        corr_d6 = math.nan
    return MakerStats(
        pnl_mid=d.pnl_mid_final,
        pnl_fund=d.pnl_fund_final,
        volume=d.volume_final,
        fills=d.fills_final,
        inv_component=d.inventory_component,
        spread_component=d.spread_component,
        corr_d0=d.correlation,
        corr_d6=corr_d6,
        e=e,
        h=h,
        e_volume=int(trades.qty[mine].sum()),
        eh_residual=abs(e + h - d.pnl_fund_final),
    )


def maker_stats_by_agent(data: SeedData, trades: Trades) -> dict[int, MakerStats]:
    return {a: maker_stats_agent(data, trades, a) for a in maker_agents(data.meta)}


def check_mk2_agent(
    stats: Sequence[MakerStats],
    *,
    half_spread: float,
    config: str,
    id_: str,
    settings: p3.Settings,
) -> CheckResult:
    """MK2 for one maker over seeds (Phase 3 definition): ``mean(pnl_mid_T) / mean(volume)``,
    upper end of the 95% CI ``<= half_spread + 0.5``. A heuristic bound in a multi-maker field
    (ADR-009 s10), so callers report it rather than gate on it."""
    bound = half_spread + ps.MK2_MARGIN
    pnl = np.array([m.pnl_mid for m in stats])
    volume = np.array([float(m.volume) for m in stats])
    threshold = f"upper end of 95% CI <= half_spread_ticks + 0.5 = {bound:g}"
    statistic = "mean(pnl_mid_T) / mean(maker volume), ticks per share traded"
    if float(np.mean(volume)) == 0.0:
        return p3._unev(id_, config, statistic, threshold, "mean maker volume is 0")
    interval = p3._boot_ratio(pnl, volume, settings)
    return CheckResult(
        id_,
        config,
        statistic,
        interval.estimate,
        interval.low,
        interval.high,
        threshold,
        bool(interval.high <= bound),
        True,
    )


# --------------------------------------------------------------------------------------
# Per-seed reduction and checks
# --------------------------------------------------------------------------------------


@dataclass
class RoleSummary(p3.Summary):
    """A Phase 3 ``Summary`` plus the stats of every maker account (when requested)."""

    maker_by_agent: dict[int, MakerStats] = field(default_factory=dict)


def summarize_roles(
    data: SeedData,
    trades: Trades,
    parents: Sequence[Parent],
    settings: p3.Settings,
    *,
    with_makers: bool = False,
) -> RoleSummary:
    """Reduce one seed with Phase 3's definitions. Label "F" selects the market-only thin
    columns the reused ST checks need; the Phase 4a label is applied to the results."""
    base = p3.summarize(data, trades, parents, "F", settings, with_maker=False)
    out = RoleSummary(**{f: getattr(base, f) for f in base.__dataclass_fields__})
    if with_makers:
        out.maker_by_agent = maker_stats_by_agent(data, trades)
    return out


def reduce_roles(
    label: str,
    items: Iterable[tuple[SeedData, Trades, Sequence[Parent]]],
    settings: p3.Settings,
    *,
    with_makers: bool = False,
) -> ConfigData:
    summaries: list[RoleSummary] = []
    thin: list[SeedData] = []
    for data, trades, parents in items:
        s = summarize_roles(data, trades, parents, settings, with_makers=with_makers)
        if s.thin is not None:
            thin.append(s.thin)
            s.thin = None
        summaries.append(s)
    order = sorted(range(len(summaries)), key=lambda i: summaries[i].seed)
    return ConfigData(
        label, [summaries[i] for i in order], [thin[i] for i in order] if thin else []
    )


def check_book(seeds: Sequence[SeedData], config: str) -> CheckResult:
    """BOOK: ``best_bid < best_ask`` whenever both exist, every step (from ``market.csv``)."""
    bad: list[tuple[int, int]] = []
    for s in seeds:
        bid, ask = s.market["best_bid"], s.market["best_ask"]
        both = np.isfinite(bid) & np.isfinite(ask)
        crossed = np.nonzero(both & (bid >= ask))[0]
        bad.extend((s.seed, int(t) + 1) for t in crossed)
    return CheckResult(
        "BOOK",
        config,
        "steps with best_bid >= best_ask when both exist",
        float(len(bad)),
        None,
        None,
        "0 violations in every seed and step",
        not bad,
        True,
        "" if not bad else f"first {bad[:5]}",
        {"violations": bad},
    )


def integrity_checks(summaries: Sequence[p3.Summary], config: str) -> list[CheckResult]:
    """CONS, MK4, CAP, INF-PX and (when an institutional seat exists) PAR, by the Phase 3
    definitions, which are already role-based."""
    out = [
        p3.check_cons(summaries, config),
        p3.check_mk4(summaries, config),
        p3.check_cap(summaries, config),
        p3.check_inf_px(summaries, config),
    ]
    if any(roles_of(s.meta).institutional for s in summaries):
        out.append(p3.check_par(summaries, config))
    return out


def check_capshare_t(summaries: Sequence[p3.Summary], config: str = "T") -> CheckResult:
    """CAPSHARE-T: each informed seat's share of steps 1,001-10,000 at ``|q| = inventory_cap``,
    pooled over seeds, below 0.50 for every seat."""
    per_seat: dict[int, list[float]] = {}
    for s in summaries:
        for agent, st in s.informed.items():
            per_seat.setdefault(agent, []).append(st.cap_share)
    shares = {a: float(np.mean(v)) for a, v in sorted(per_seat.items())}
    worst = max(shares.values()) if shares else math.nan
    return CheckResult(
        "CAPSHARE-T",
        config,
        "each informed seat's share of steps at its cap (pooled over seeds)",
        worst,
        None,
        None,
        f"< {CAPSHARE_MAX} for every seat",
        bool(shares) and all(v < CAPSHARE_MAX for v in shares.values()),
        True,
        f"shares by agent {shares}",
        {"shares": shares},
    )


def population_checks(cfg: ConfigData, settings: p3.Settings) -> list[CheckResult]:
    """POP-T items with Phase 3's definitions: ANCHOR-T, ST1-T, ST2-T, ST3-T, CAPSHARE-T."""
    config = cfg.label
    pset = settings.ps()
    anchor = p3.check_anchor(cfg.summaries, config, settings, gated=True)
    out = [replace(anchor, id="ANCHOR-T")]
    for name, fn in (("ST1", ps.check_st1), ("ST2", ps.check_st2), ("ST3", ps.check_st3)):
        out.append(replace(fn(cfg.thin, config, pset), id=f"{name}-T"))
    out.append(check_capshare_t(cfg.summaries, config))
    return out
