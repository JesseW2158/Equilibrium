"""Tests for equilibrium_analysis.phase3_sanity.

Synthetic data only; the expected numbers are worked out in comments. The small ``Settings``
exist only so the CLI tests run on tiny inputs (the real gate always uses ``REAL``).
"""

from __future__ import annotations

import json
import math
from collections.abc import Callable
from dataclasses import replace
from pathlib import Path

import numpy as np
import pytest

from equilibrium_analysis import phase2_sanity as ps
from equilibrium_analysis import phase3_sanity as p3
from equilibrium_analysis.phase2_sanity import AGENTS_HEADER, MARKET_HEADER, InputError, SeedData

SMALL = p3.Settings(
    steps=20,
    window_a=(3, 8),
    window_b=(13, 18),
    window_full=(3, 20),
    min_seeds=3,
    n_resamples=200,
    act_mean_fills_min=5.0,
    attempt_seeds=(50_100, 50_101, 50_102, 50_103),
)
FAST = p3.Settings(n_resamples=100)  # real windows, T = 10,000

# --------------------------------------------------------------------------------------
# Synthetic world builder: consistent market, agents, trades and parents
# --------------------------------------------------------------------------------------

MAKER = {"type": "fixed_spread_maker", "half_spread_ticks": 2, "quote_qty": 10}


def informed(lag=0, entry=3.0, exit_=1.0, cap=1000, qty=20):
    return {
        "type": "informed_trader",
        "entry_threshold_ticks": entry,
        "exit_threshold_ticks": exit_,
        "inventory_cap": cap,
        "order_qty": qty,
        "lag_steps": lag,
    }


INST = {
    "type": "institutional_trader",
    "parent_qty": 10,
    "duration_steps": 4,
    "slices": 2,
    "gap_steps": 2,
    "limit_offset_ticks": 2.0,
}
# a_0 = gap + 1 = 3, a_1 = 3 + 4 + 2 = 9, a_2 = 15 (steps 3-6, 9-12, 15-18)


def parent(agent, start, end, qty, filled, notional=0, side="buy", ref=100.0, unfilled=None):
    return p3.Parent(
        agent,
        start,
        end,
        side,
        qty,
        filled,
        notional,
        ref,
        qty - filled if unfilled is None else unfilled,
    )


def build_seed(
    seed: int,
    seats: list[dict],
    trades: list[tuple] = (),
    *,
    T: int = 20,
    V=None,
    ref=None,
    bid=None,
    ask=None,
    parents: list | None = None,
    opening: float = 100.0,
    arrival_rate: float = 2.0,
    config_hash: str = "h",
    commit: str = "abc",
    **meta_overrides,
):
    """Return (SeedData, Trades, parents). ``trades`` rows are
    (step, price, qty, aggressor, resting_agent, incoming_agent); accounts follow from them,
    so CONS holds unless a test breaks it."""
    n_acc = 1 + len(seats)
    V = np.full(T, 100.0) if V is None else np.array(V, dtype=float)
    ref = V.copy() if ref is None else np.array(ref, dtype=float)
    bid = np.full(T, 98.0) if bid is None else np.array(bid, dtype=float)
    ask = np.full(T, 102.0) if ask is None else np.array(ask, dtype=float)
    inv = np.zeros((T, n_acc), dtype=np.int64)
    cash = np.zeros((T, n_acc))
    vol = np.zeros((T, n_acc), dtype=np.int64)
    fills = np.zeros((T, n_acc), dtype=np.int64)
    ntr = np.zeros(T)
    for step, price, qty, aggressor, resting, incoming in sorted(trades):
        buyer, seller = (incoming, resting) if aggressor == "buy" else (resting, incoming)
        for arr, who, sign in ((inv, buyer, 1), (inv, seller, -1)):
            arr[step - 1 :, who] += sign * qty
        cash[step - 1 :, buyer] -= price * qty
        cash[step - 1 :, seller] += price * qty
        for who in (buyer, seller):
            vol[step - 1 :, who] += qty
            fills[step - 1 :, who] += 1
        ntr[step - 1] += 1
    cash = np.rint(cash).astype(np.int64)
    pnl_fund = cash + inv * V[:, None]
    pnl_mid = cash + inv * ref[:, None]
    n = np.arange(1, T + 1)
    market = {
        "step": n.astype(np.int64),
        "fundamental": V,
        "regime": np.full(T, "quiet"),
        "best_bid": bid,
        "best_ask": ask,
        "mid": (bid + ask) / 2,
        "spread": ask - bid,
        "reference_price": ref,
        "bid_depth": np.full(T, 10.0),
        "ask_depth": np.full(T, 10.0),
        "trades": ntr,
        "volume": ntr.copy(),
        "pre_arrival_ref": ref,
    }
    meta = {
        "seed": seed,
        "steps_requested": T,
        "steps_completed": T,
        "status": "running",
        "log": "full",
        "config": {
            "run": {"seed": seed, "steps": T},
            "market": {"opening_price_ticks": opening},
            "noise": {"arrival_rate": arrival_rate},
            "seats": [dict(s) for s in seats],
        },
        "config_hash": config_hash,
        "git_commit": commit,
        "version": "0",
        "seats": [{"agent": i + 1, "type": s["type"]} for i, s in enumerate(seats)],
        "stats": {
            "orders_submitted": 1,
            "trades": len(trades),
            "noise_orders": 1,
            "noise_dropped_price": 0,
            "noise_expired": 0,
            "rejected_orders": 0,
            "rejected_cancels": 0,
            "maker_marketable": 0,
        },
    }
    for key, value in meta_overrides.items():
        if key in meta["stats"]:
            meta["stats"][key] = value
        else:
            meta[key] = value
    data = SeedData(seed, meta, market, inv, cash, pnl_mid, pnl_fund, vol, fills)
    return data, p3.Trades.from_rows(list(trades)), list(parents or [])


# --- the five-config world used by the gate tests -------------------------------------

IDS = (50_100, 50_101, 50_102, 50_103)
PX = "tweak"


def world_items(label: str, ids=IDS, tweak: Callable | None = None):
    """Seeds of one config that satisfy every gate check with SMALL settings."""
    out = []
    for i, seed in enumerate(ids):
        q = 2 + i
        if label == "A":
            seats = [MAKER, informed()]
            trades = [(5, 96, q, "buy", 1, 2), (10, 96, q, "buy", 1, 2)]
            kw = {"arrival_rate": 0.0}
            args = {}
        elif label in ("P-on", "P-off"):
            entry = 10_000.0 if label == "P-off" else 3.0
            seats = [MAKER, informed(entry=entry)]
            trades = [] if label == "P-off" else [(5, 96, q, "buy", 1, 2)]
            kw = {}
            args = {"ref": np.full(20, 102.0 if label == "P-off" else 100.5)}
        elif label == "F":
            seats = [MAKER, informed(0), informed(5), informed(20), INST]
            trades = [
                (5, 96, q, "buy", 1, 2),
                (6, 96, q, "buy", 1, 3),
                (7, 96, q, "buy", 1, 4),
                (4, 101, 4, "buy", 1, 5),
                (5, 101, 4, "buy", 1, 5),
                (16, 101, 10, "buy", 1, 5),
            ]
            kw = {}
            args = {
                "ref": np.full(20, 100.5),
                "parents": [
                    parent(5, 3, 6, 10, 8, 8 * 101),
                    parent(5, 9, 12, 10, 0),
                    parent(5, 15, 18, 10, 10, 1010),
                ],
            }
        else:  # M
            seats = [MAKER]
            trades = []
            for t in range(2, 20):
                if t % 2 == 0:
                    trades.append((t, 99, i + 1, "sell", 1, 0))  # maker buys
                else:
                    trades.append((t, 101, i + 1, "buy", 1, 0))  # maker sells
            kw = {}
            args = {}
        item = build_seed(seed, seats, trades, config_hash=f"hash{label}", **kw, **args)
        if tweak is not None:
            tweak(label, *item)
        out.append(item)
    return out


LABELS = ("A", "P-on", "P-off", "F", "M")


def world(tweak=None, settings=SMALL, ids=IDS):
    return {
        label: p3.reduce_config(
            label, world_items(label, ids, tweak), settings, with_maker=label != "P-off"
        )
        for label in LABELS
    }


def by_id(report, id_, config=None):
    found = [r for r in report.results if r.id == id_ and (config is None or r.config == config)]
    assert len(found) == 1, (id_, config, [(r.id, r.config) for r in report.results])
    return found[0]


# --------------------------------------------------------------------------------------
# Serialisation (mirrors the runner's layout)
# --------------------------------------------------------------------------------------


def _num(x) -> str:
    if isinstance(x, float | np.floating):
        return "" if math.isnan(x) else repr(float(x))
    return str(int(x))


def write_item(root: Path, item) -> Path:
    data, trades, parents = item
    d = root / f"seed_{data.seed}"
    d.mkdir(parents=True)
    (d / "run_meta.json").write_text(json.dumps(data.meta), encoding="utf-8")
    lines = [",".join(MARKET_HEADER)]
    for i in range(data.n_steps):
        lines.append(
            ",".join(
                str(data.market[c][i]) if c == "regime" else _num(data.market[c][i])
                for c in MARKET_HEADER
            )
        )
    (d / "market.csv").write_text("\n".join(lines) + "\n", encoding="utf-8")
    lines = [",".join(AGENTS_HEADER)]
    for i in range(data.n_steps):
        for a in range(data.n_accounts):
            cells = [
                i + 1,
                a,
                data.inventory[i, a],
                data.cash[i, a],
                repr(float(data.pnl_mid[i, a])),
                repr(float(data.pnl_fund[i, a])),
                data.volume[i, a],
                data.fills[i, a],
            ]
            lines.append(",".join(str(c) for c in cells))
    (d / "agents.csv").write_text("\n".join(lines) + "\n", encoding="utf-8")
    lines = [",".join(p3.TRADES_HEADER)]
    for k in range(len(trades.step)):
        lines.append(
            f"{trades.step[k]},{k + 1},{int(trades.price[k])},{trades.qty[k]},"
            f"{'buy' if trades.buy[k] else 'sell'},{trades.resting[k]},{trades.incoming[k]}"
        )
    (d / "trades.csv").write_text("\n".join(lines) + "\n", encoding="utf-8")
    lines = [",".join(p3.PARENTS_HEADER)]
    for p in parents:
        lines.append(
            f"{p.agent},{p.start_step},{p.end_step},{p.side},{p.parent_qty},{p.filled_qty},"
            f"{p.filled_notional},{p.arrival_reference!r},{p.unfilled_qty}"
        )
    (d / "parents.csv").write_text("\n".join(lines) + "\n", encoding="utf-8")
    return d


def write_world(root: Path, tweak=None, ids=IDS, labels=LABELS) -> dict[str, Path]:
    dirs = {}
    for label in labels:
        dirs[label] = root / label
        dirs[label].mkdir(parents=True)
        for item in world_items(label, ids, tweak):
            write_item(dirs[label], item)
    return dirs


def gate_args(dirs):
    return [
        "gate",
        "--a",
        str(dirs["A"]),
        "--pon",
        str(dirs["P-on"]),
        "--poff",
        str(dirs["P-off"]),
        "--f",
        str(dirs["F"]),
        "--m",
        str(dirs["M"]),
    ]


# --------------------------------------------------------------------------------------
# Loaders
# --------------------------------------------------------------------------------------


def test_parents_header_matches_parent_record():
    # core/include/equilibrium/agent.hpp struct ParentRecord, plus unfilled_qty.
    assert p3.PARENTS_HEADER == [
        "agent",
        "start_step",
        "end_step",
        "side",
        "parent_qty",
        "filled_qty",
        "filled_notional",
        "arrival_reference",
        "unfilled_qty",
    ]
    assert p3.TRADES_HEADER == [
        "step",
        "seq",
        "price",
        "qty",
        "aggressor",
        "resting_agent",
        "incoming_agent",
    ]


def test_loaders_roundtrip(tmp_path):
    item = build_seed(
        50_100,
        [MAKER, INST],
        [(4, 101, 4, "buy", 1, 2), (5, 99, 3, "sell", 1, 2)],
        parents=[parent(2, 3, 6, 10, 7, 707)],
    )
    d = write_item(tmp_path, item)
    trades = p3.load_trades(d / "trades.csv")
    assert trades.step.tolist() == [4, 5]
    assert trades.price.tolist() == [101.0, 99.0]
    assert trades.qty.tolist() == [4, 3]
    assert trades.buy.tolist() == [True, False]
    assert trades.resting.tolist() == [1, 1] and trades.incoming.tolist() == [2, 2]
    parents = p3.load_parents(d / "parents.csv")
    assert parents == [parent(2, 3, 6, 10, 7, 707)]


def test_loaders_accept_empty_tables_and_reject_bad_ones(tmp_path):
    item = build_seed(50_100, [MAKER, INST], [])
    d = write_item(tmp_path, item)
    assert len(p3.load_trades(d / "trades.csv").step) == 0
    assert p3.load_parents(d / "parents.csv") == []
    (d / "parents.csv").write_text("agent,start\n", encoding="utf-8")
    with pytest.raises(InputError, match="header"):
        p3.load_parents(d / "parents.csv")
    (d / "parents.csv").unlink()
    with pytest.raises(InputError, match="cannot read"):
        p3.load_parents(d / "parents.csv")
    (d / "trades.csv").write_text(",".join(p3.TRADES_HEADER) + "\n1,1,x,1,buy,1,0\n")
    with pytest.raises(InputError, match="price"):
        p3.load_trades(d / "trades.csv")


# --------------------------------------------------------------------------------------
# INF-PX
# --------------------------------------------------------------------------------------


def infpx(trades, seats, V=None, opening=100.0, T=20):
    data, tr, _ = build_seed(50_100, seats, trades, V=V, opening=opening, T=T)
    informed_seats = [s for s in p3.seats_of(data.meta) if s.type == "informed_trader"]
    return p3.inf_px_problems(data, tr, informed_seats)


def test_infpx_lag0_boundary_is_not_strict():
    # lag 0, V = 100, exit 1: a buy at 101 (= s + exit) passes, at 102 fails.
    seats = [MAKER, informed(0)]
    assert infpx([(5, 101, 1, "buy", 1, 2)], seats)[0] == []
    assert len(infpx([(5, 102, 1, "buy", 1, 2)], seats)[0]) == 1
    # a sell at 99 (= s - exit) passes, at 98 fails.
    assert infpx([(5, 99, 1, "sell", 1, 2)], seats)[0] == []
    assert len(infpx([(5, 98, 1, "sell", 1, 2)], seats)[0]) == 1


def test_infpx_no_tolerance():
    seats = [MAKER, informed(0)]
    assert len(infpx([(5, 101.0000001, 1, "buy", 1, 2)], seats)[0]) == 1
    # a fractional exit threshold is compared exactly in double
    seats = [MAKER, informed(0, exit_=0.5)]
    assert infpx([(5, 100, 1, "buy", 1, 2)], seats)[0] == []
    assert len(infpx([(5, 101, 1, "buy", 1, 2)], seats)[0]) == 1


def test_infpx_lagged_signal_uses_v_t_minus_k():
    # lag 5, V_t = 100 + t (V_1 = 101 ... V_20 = 120), opening 100 = V_0.
    V = 100.0 + np.arange(1, 21)
    seats = [MAKER, informed(5)]
    # step 8: s = V_3 = 103, so a buy passes up to 104 and fails at 105.
    assert infpx([(8, 104, 1, "buy", 1, 2)], seats, V=V)[0] == []
    assert len(infpx([(8, 105, 1, "buy", 1, 2)], seats, V=V)[0]) == 1
    # a sell needs price >= s - exit = 102
    assert infpx([(8, 102, 1, "sell", 1, 2)], seats, V=V)[0] == []
    assert len(infpx([(8, 101, 1, "sell", 1, 2)], seats, V=V)[0]) == 1


def test_infpx_before_the_lag_uses_the_opening_price():
    # t = 3 < lag = 5: s = V_0 = opening = 100 (NOT V_1 = 101 or V_3 = 103).
    V = 100.0 + np.arange(1, 21)
    seats = [MAKER, informed(5)]
    assert infpx([(3, 101, 1, "buy", 1, 2)], seats, V=V)[0] == []
    assert len(infpx([(3, 102, 1, "buy", 1, 2)], seats, V=V)[0]) == 1
    # t = 5 = lag: s = V_0 as well (max(0, 0) = 0).
    assert len(infpx([(5, 102, 1, "buy", 1, 2)], seats, V=V)[0]) == 1
    # a different opening price moves s
    assert infpx([(3, 106, 1, "buy", 1, 2)], seats, V=V, opening=105.0)[0] == []


def test_infpx_informed_as_resting_agent_fails():
    seats = [MAKER, informed(0)]
    problems, _ = infpx([(5, 100, 1, "buy", 2, 1)], seats)  # informed rests, maker aggresses
    assert len(problems) == 1 and "resting" in problems[0]


def test_infpx_ignores_other_agents_and_counts_fills_inside_entry():
    seats = [MAKER, informed(0, entry=3.0)]
    # noise (agent 0) buying at 150 is not an informed fill
    problems, inside = infpx([(5, 150, 1, "buy", 1, 0)], seats)
    assert problems == [] and inside == 0
    # informed buys at 98 (|98 - 100| = 2 < entry 3) and at 96 (4 >= 3)
    problems, inside = infpx([(5, 98, 1, "buy", 1, 2), (6, 96, 1, "buy", 1, 2)], seats)
    assert problems == [] and inside == 1


def test_infpx_aggregate_result():
    data, tr, _ = build_seed(50_100, [MAKER, informed()], [(5, 104, 1, "buy", 1, 2)])
    s = p3.summarize(data, tr, [], "A", SMALL, with_maker=False)
    r = p3.check_inf_px([s], "A")
    assert r.id == "INF-PX" and r.config == "A" and r.in_gate and r.passed is False
    ok, tr2, _ = build_seed(50_100, [MAKER, informed()], [(5, 96, 1, "buy", 1, 2)])
    assert p3.check_inf_px([p3.summarize(ok, tr2, [], "A", SMALL, with_maker=False)], "A").passed


# --------------------------------------------------------------------------------------
# CAP
# --------------------------------------------------------------------------------------


def test_cap_boundary():
    seats = [MAKER, informed(0, cap=10)]
    for qty, expected in ((10, True), (11, False)):
        data, tr, _ = build_seed(50_100, seats, [(5, 96, qty, "buy", 1, 2)])
        s = p3.summarize(data, tr, [], "A", SMALL, with_maker=False)
        assert p3.check_cap([s], "A").passed is expected
    # short side too
    data, tr, _ = build_seed(50_100, seats, [(5, 104, 11, "sell", 1, 2)])
    s = p3.summarize(data, tr, [], "A", SMALL, with_maker=False)
    assert p3.check_cap([s], "A").passed is False


def test_cap_is_checked_at_every_step_not_just_the_end():
    seats = [MAKER, informed(0, cap=10)]
    trades = [(5, 96, 12, "buy", 1, 2), (8, 104, 12, "sell", 1, 2)]  # back to 0 at the end
    data, tr, _ = build_seed(50_100, seats, trades)
    s = p3.summarize(data, tr, [], "A", SMALL, with_maker=False)
    assert data.inventory[-1, 2] == 0
    assert p3.check_cap([s], "A").passed is False


# --------------------------------------------------------------------------------------
# PAR
# --------------------------------------------------------------------------------------


def par(parents, trades, seed=50_100, T=20):
    data, tr, _ = build_seed(seed, [MAKER, INST], trades, T=T)
    inst = [s for s in p3.seats_of(data.meta) if s.type == "institutional_trader"][0]
    return p3.parent_problems(parents, tr, inst, data.n_steps)


GOOD_TRADES = [(4, 101, 4, "buy", 1, 2), (5, 101, 4, "buy", 1, 2), (16, 101, 10, "buy", 1, 2)]


def test_par_identity_and_schedule_pass():
    parents = [parent(2, 3, 6, 10, 8), parent(2, 9, 12, 10, 0), parent(2, 15, 18, 10, 10)]
    assert par(parents, GOOD_TRADES) == []


def test_par_accepts_exactly_the_parents_that_closed_within_the_run():
    # the parent over steps 3-6 closed; the one over 9-12 is still open when the run stops
    assert par([parent(2, 3, 6, 10, 8)], GOOD_TRADES[:2], T=8) == []
    assert par([parent(2, 3, 6, 10, 8)], GOOD_TRADES[:2], T=11) == []
    assert par([], [], T=5) == []  # no parent has closed by step 5


def test_par_missing_closed_parents_are_problems():
    # by step 20 the parents over 3-6, 9-12 and 15-18 have closed
    full = [parent(2, 3, 6, 10, 8), parent(2, 9, 12, 10, 0), parent(2, 15, 18, 10, 10)]
    assert any("closed" in p for p in par(full[:2], GOOD_TRADES))  # the last record is lost
    assert any("closed" in p for p in par([], GOOD_TRADES))  # parents.csv is only a header
    assert any("closed" in p for p in par([], [], T=6))  # the first closes at the end of step 6


def test_par_end_step_follows_the_duration():
    assert any("end step" in p for p in par([parent(2, 3, 7, 10, 8)], GOOD_TRADES[:2], T=8))


def test_par_filled_plus_unfilled_must_equal_parent_qty():
    parents = [parent(2, 3, 6, 10, 8, unfilled=3)]
    problems = par(parents, GOOD_TRADES[:2], T=8)
    assert any("unfilled" in p for p in problems)


def test_par_filled_must_equal_trade_log_quantity_in_the_parent_steps():
    # the log says 8 shares traded in steps 3-6; the record claims 7
    problems = par([parent(2, 3, 6, 10, 7)], GOOD_TRADES[:2], T=8)
    assert any("trade log" in p for p in problems)
    # a fill outside the parent's steps does not count: step 7 is after end_step 6
    problems = par([parent(2, 3, 6, 10, 8)], [*GOOD_TRADES[:2], (7, 101, 5, "buy", 1, 2)], T=8)
    assert problems == []


def test_par_trades_of_other_agents_do_not_count():
    problems = par([parent(2, 3, 6, 10, 8)], [*GOOD_TRADES[:2], (5, 101, 5, "buy", 1, 0)], T=8)
    assert problems == []


def test_par_start_steps_follow_the_schedule():
    # a_0 = gap + 1 = 3, a_1 = 3 + 4 + 2 = 9, a_2 = 15
    assert par([parent(2, 4, 7, 10, 8)], GOOD_TRADES[:2], T=8) != []  # first parent starts at 3
    bad = [parent(2, 3, 6, 10, 8), parent(2, 10, 13, 10, 0)]  # second must start at 9
    assert any("start" in p for p in par(bad, GOOD_TRADES[:2], T=14))
    ok = [parent(2, 3, 6, 10, 8), parent(2, 9, 12, 10, 0)]
    assert par(ok, GOOD_TRADES[:2], T=14) == []


def test_par_record_must_belong_to_the_institutional_seat():
    assert any("agent" in p for p in par([parent(1, 3, 6, 10, 8)], GOOD_TRADES[:2], T=8))


def test_par_aggregate_result():
    data, tr, _ = build_seed(50_100, [MAKER, INST], GOOD_TRADES[:2], T=8)
    good = p3.summarize(data, tr, [parent(2, 3, 6, 10, 8)], "F", SMALL, with_maker=False)
    bad = p3.summarize(data, tr, [parent(2, 3, 6, 10, 5)], "F", SMALL, with_maker=False)
    assert p3.check_par([good], "F").passed is True
    r = p3.check_par([good, bad], "F")
    assert r.passed is False and r.id == "PAR" and r.in_gate


# --------------------------------------------------------------------------------------
# CONS and MK4 (reused from Phase 2)
# --------------------------------------------------------------------------------------


def test_cons_and_mk4_aggregate_over_seeds():
    good = build_seed(50_100, [MAKER], [(5, 99, 1, "sell", 1, 0)])
    broken = build_seed(50_101, [MAKER], [(5, 99, 1, "sell", 1, 0)])
    broken[0].inventory[3, 1] += 1
    s = [p3.summarize(*it, "M", SMALL, with_maker=False) for it in (good, broken)]
    r = p3.check_cons(s, "M")
    assert r.passed is False and r.id == "CONS"
    assert r.detail["violations"] == [(50_101, 4)]
    assert p3.check_cons(s[:1], "M").passed is True
    bad_meta = build_seed(50_102, [MAKER], [], rejected_orders=3)
    s2 = p3.summarize(*bad_meta, "M", SMALL, with_maker=False)
    assert p3.check_mk4([s[0]], "M").passed is True
    assert p3.check_mk4([s[0], s2], "M").passed is False


# --------------------------------------------------------------------------------------
# ACT-A0, ACT-OFF, ACT-A, P1, P2
# --------------------------------------------------------------------------------------


def summ(seed, **kw):
    return p3.Summary(seed=seed, **kw)


def test_act_a0_and_act_off_and_act_a():
    ok = [summ(1, act0_fills=0), summ(2, act0_fills=0)]
    bad = [summ(1, act0_fills=0), summ(2, act0_fills=3)]
    assert p3.check_act_a0(ok).passed is True
    assert p3.check_act_a0(bad).passed is False
    inf = lambda fills: {2: p3.InformedStats(2, 0, 3.0, 100, fills, 0, 0.0, 0.0, 0.0)}  # noqa: E731
    off_ok = [summ(1, informed=inf(0)), summ(2, informed=inf(0))]
    off_bad = [summ(1, informed=inf(0)), summ(2, informed=inf(1))]
    assert p3.check_act_off(off_ok).passed is True
    assert p3.check_act_off(off_bad).passed is False
    a_ok = [summ(1, informed=inf(1)), summ(2, informed=inf(5))]
    a_bad = [summ(1, informed=inf(1)), summ(2, informed=inf(0))]
    assert p3.check_act_a(a_ok).passed is True
    assert p3.check_act_a(a_bad).passed is False
    assert p3.check_act_a0(ok).id == "ACT-A0" and p3.check_act_off(off_ok).id == "ACT-OFF"
    assert p3.check_act_a(a_ok).id == "ACT-A"


def maker_summary(seed, pnl_fund, **kw):
    m = p3.MakerStats(
        pnl_mid=kw.pop("pnl_mid", pnl_fund),
        pnl_fund=pnl_fund,
        volume=kw.pop("volume", 10),
        fills=5,
        inv_component=0.0,
        spread_component=0.0,
        corr_d0=math.nan,
        corr_d6=math.nan,
        e=0.0,
        h=0.0,
        e_volume=10,
        eh_residual=0.0,
    )
    return summ(seed, maker=m, **kw)


def test_p1_negative_ci_passes_and_nonnegative_fails():
    neg = [maker_summary(i, -10.0 - i) for i in range(20)]
    r = p3.check_p1(neg, SMALL)
    assert r.id == "P1" and r.passed is True and r.high < 0 and r.in_gate
    mixed = [maker_summary(i, float(i - 10)) for i in range(20)]
    assert p3.check_p1(mixed, SMALL).passed is False
    pos = [maker_summary(i, 5.0 + i) for i in range(20)]
    assert p3.check_p1(pos, SMALL).passed is False


def test_p2_is_the_mean_of_per_seed_log_ratios_not_a_ratio_of_means():
    # seed 1: on 1, off 2 -> d = ln(0.5); seed 2: on 4, off 2 -> d = ln 2. Mean d = 0 exactly;
    # a ratio of the means would be ln(5/4) = 0.223.
    on = [summ(1, err_ref=1.0), summ(2, err_ref=4.0)]
    off = [summ(1, err_ref=2.0), summ(2, err_ref=2.0)]
    r = p3.check_p2(on, off, SMALL)
    assert r.id == "P2" and r.in_gate
    assert r.estimate == pytest.approx(0.0, abs=1e-12)
    assert r.passed is False  # CI is not strictly below 0


def test_p2_pass_and_fail():
    on = [summ(i, err_ref=1.0 + 0.1 * i) for i in range(20)]
    off = [summ(i, err_ref=3.0) for i in range(20)]
    r = p3.check_p2(on, off, SMALL)
    assert r.passed is True and r.high < 0
    assert p3.check_p2(off, on, SMALL).passed is False


def test_p2_pairs_by_seed_and_rejects_mismatched_seeds():
    on = [summ(1, err_ref=1.0), summ(2, err_ref=1.0)]
    off = [summ(1, err_ref=2.0), summ(3, err_ref=2.0)]
    with pytest.raises(InputError, match="seed"):
        p3.check_p2(on, off, SMALL)


def test_p2_with_a_zero_error_arm_is_unevaluable_and_failed():
    on = [summ(1, err_ref=0.0), summ(2, err_ref=1.0)]
    off = [summ(1, err_ref=2.0), summ(2, err_ref=2.0)]
    r = p3.check_p2(on, off, SMALL)
    assert r.passed is False and "not evaluable" in r.note


def test_p2_reported_variants():
    on = [summ(i, err_ref=1.0, err_mid=1.0 + 0.1 * i, both_share=1.0) for i in range(10)]
    off = [summ(i, err_ref=2.0, err_mid=4.0, both_share=0.99) for i in range(10)]
    rows = p3.p2_variants(on, off, SMALL)
    ids = {(r.id, r.config) for r in rows}
    assert ("P2-MID", "P-on/P-off") in ids  # the spec's wording: mid over two-sided steps
    assert all(r.passed is None or not r.in_gate for r in rows)  # reported, not gated
    mid = [r for r in rows if r.id == "P2-MID"][0]
    assert mid.estimate < 0
    assert any(r.id == "ERR" and r.config == "P-on" for r in rows)
    assert any(r.id == "ERR" and r.config == "P-off" for r in rows)
    on_err = [r for r in rows if r.id == "ERR" and r.config == "P-on"][0]
    assert on_err.estimate == pytest.approx(1.0)


# --------------------------------------------------------------------------------------
# E + H identity (A mechanism)
# --------------------------------------------------------------------------------------


def test_e_plus_h_equals_pnl_fund_hand_example():
    # T = 6, V = 100,101,103,102,104,105. Maker (agent 1) sells 2 at 99 in step 2 (informed buys)
    # and buys 1 at 104 in step 5.
    V = [100, 101, 103, 102, 104, 105]
    trades = [(2, 99, 2, "buy", 1, 2), (5, 104, 1, "sell", 1, 2)]
    data, tr, _ = build_seed(50_100, [MAKER, informed(0)], trades, T=6, V=V)
    m = p3.maker_stats(data, tr)
    # E = (-2)(V_2 - 99) + (+1)(V_5 - 104) = -2 * 2 + 0 = -4
    assert m.e == pytest.approx(-4.0)
    # q: 0,-2,-2,-2,-1,-1 ; H = sum_{t=2..6} q_{t-1}(V_t - V_{t-1})
    #   = 0*1 + (-2)(2) + (-2)(-1) + (-2)(2) + (-1)(1) = -4 + 2 - 4 - 1 = -7
    assert m.h == pytest.approx(-7.0)
    # pnl_fund_T = cash + q V_T = (2*99 - 104) + (-1)(105) = 94 - 105 = -11
    assert m.pnl_fund == pytest.approx(-11.0)
    assert m.e + m.h == pytest.approx(m.pnl_fund)
    assert m.eh_residual == pytest.approx(0.0, abs=1e-9)
    assert m.e_volume == 3


def test_e_plus_h_identity_on_random_synthetic_data():
    rng = np.random.default_rng(3)
    T = 200
    V = 100 + np.cumsum(rng.normal(0, 1, T))
    rows = []
    for t in range(1, T + 1):
        if rng.random() < 0.4:
            side = "buy" if rng.random() < 0.5 else "sell"
            rows.append((t, int(rng.integers(95, 106)), int(rng.integers(1, 9)), side, 1, 2))
    data, tr, _ = build_seed(50_100, [MAKER, informed(0)], rows, T=T, V=V)
    m = p3.maker_stats(data, tr)
    assert abs(m.e + m.h - m.pnl_fund) < 1e-6
    assert m.eh_residual < 1e-6


def test_eh_report_rows_and_expectations():
    seeds = [p3.summarize(*it, "A", SMALL, with_maker=True) for it in world_items("A")]
    rows = p3.report_mechanism(seeds, SMALL)
    ids = {r.id for r in rows}
    assert {"EH-E", "EH-H", "EH-ID", "EH-EVOL", "EH-INSIDE"} <= ids
    ident = [r for r in rows if r.id == "EH-ID"][0]
    assert ident.passed is True
    # every maker fill is an informed entry at 96 vs V = 100: E / volume = -4 <= -entry (-3)
    evol = [r for r in rows if r.id == "EH-EVOL"][0]
    assert evol.estimate == pytest.approx(-4.0)
    inside = [r for r in rows if r.id == "EH-INSIDE"][0]
    assert inside.estimate == 0.0
    assert not any(r.in_gate for r in rows)


def test_eh_identity_failure_is_reported_as_a_failure():
    s = maker_summary(1, -5.0)
    s.maker = replace(s.maker, eh_residual=1.0)
    rows = p3.report_mechanism([s, maker_summary(2, -4.0)], SMALL)
    assert [r for r in rows if r.id == "EH-ID"][0].passed is False


# --------------------------------------------------------------------------------------
# ANCHOR-F
# --------------------------------------------------------------------------------------


def anchor_seeds(path_fn, n=40, seed0=1):
    out = []
    for i in range(n):
        rng = np.random.default_rng(seed0 + i)
        T = 10_000
        V = np.full(T, 100.0)
        data, tr, _ = build_seed(50_100 + i, [MAKER], [], T=T, V=V, ref=100.0 + path_fn(rng, T))
        out.append(p3.summarize(data, tr, [], "F", FAST, with_maker=False))
    return out


def test_anchor_on_a_diffusing_path_gives_about_0_63_and_fails():
    seeds = anchor_seeds(lambda rng, T: np.cumsum(rng.normal(0, 1, T)))
    r = p3.check_anchor(seeds, "F", FAST)
    assert r.id == "ANCHOR-F" and r.in_gate
    assert 0.40 < r.estimate < 0.85  # ln(92.0 / 49.2) = 0.626
    assert r.passed is False


def test_anchor_on_a_stationary_path_passes():
    def ar1(rng, T):
        x = np.zeros(T)
        e = rng.normal(0, 1, T)
        for t in range(1, T):
            x[t] = 0.9 * x[t - 1] + e[t]
        return x

    seeds = anchor_seeds(ar1)
    r = p3.check_anchor(seeds, "F", FAST)
    assert abs(r.estimate) < 0.1 and r.high <= 0.15 and r.passed is True


def test_anchor_threshold_is_an_upper_bound_only():
    # d = ln(2) in every seed: fails; d = ln(0.5): passes (a falling error is not a failure)
    up = [summ(i, err_a=1.0, err_b=2.0) for i in range(10)]
    down = [summ(i, err_a=2.0, err_b=1.0) for i in range(10)]
    assert p3.check_anchor(up, "F", SMALL).passed is False
    assert p3.check_anchor(down, "F", SMALL).passed is True
    just_in = [summ(i, err_a=1.0, err_b=math.exp(0.149)) for i in range(10)]
    just_out = [summ(i, err_a=1.0, err_b=math.exp(0.151)) for i in range(10)]
    assert p3.check_anchor(just_in, "F", SMALL).passed is True  # d = 0.149 <= 0.15
    assert p3.check_anchor(just_out, "F", SMALL).passed is False  # d = 0.151 > 0.15


def test_anchor_reported_for_p_on_and_p_off_is_not_gated():
    up = [summ(i, err_a=1.0, err_b=2.0) for i in range(10)]
    r = p3.check_anchor(up, "P-off", SMALL, gated=False)
    assert r.id == "ANCHOR" and r.in_gate is False


def test_anchor_zero_window_is_unevaluable_and_failed():
    s = [summ(i, err_a=0.0, err_b=1.0) for i in range(5)]
    r = p3.check_anchor(s, "F", SMALL)
    assert r.passed is False and "not evaluable" in r.note


def test_window_errors_use_the_phase2_windows():
    T = 10_000
    ref = np.full(T, 100.0)
    ref[1_000:4_000] += 2.0  # steps 1,001-4,000
    ref[7_000:10_000] += 3.0  # steps 7,001-10,000
    data, tr, _ = build_seed(50_100, [MAKER], [], T=T, ref=ref)
    s = p3.summarize(data, tr, [], "F", FAST, with_maker=False)
    assert s.err_a == pytest.approx(2.0) and s.err_b == pytest.approx(3.0)
    assert s.err_ref == pytest.approx((2.0 * 3000 + 3.0 * 3000) / 9000)


# --------------------------------------------------------------------------------------
# MK2-A/P/F and the M regression reuse Phase 2
# --------------------------------------------------------------------------------------


def test_mk2_config_matches_phase2_on_the_same_data():
    items = world_items("M")
    sums = [p3.summarize(*it, "M", SMALL, with_maker=True) for it in items]
    mine = p3.check_mk2_config(sums, "M", "MK2-M", SMALL)
    ref = ps.check_mk2([it[0] for it in items], SMALL.ps())
    assert (mine.estimate, mine.low, mine.high, mine.passed) == (
        ref.estimate,
        ref.low,
        ref.high,
        ref.passed,
    )
    assert mine.id == "MK2-M" and mine.in_gate


def test_mk2_breach_fails():
    # maker earns 5 ticks per share (bound 2.5): a bug signature.
    data, tr, _ = build_seed(
        50_100, [MAKER], [(5, 95, 2, "sell", 1, 0)]
    )  # maker buys at 95, ref 100
    sums = [p3.summarize(data, tr, [], "M", SMALL, with_maker=True)] * 2
    sums = [replace(sums[0], seed=1), replace(sums[1], seed=2)]
    assert p3.check_mk2_config(sums, "M", "MK2-A", SMALL).passed is False


def test_streamed_stationarity_equals_phase2_on_the_same_seeds():
    items = world_items("F")
    cfg = p3.reduce_config("F", items, SMALL, with_maker=False)
    seeds = [it[0] for it in items]
    for name, mine in (
        ("st1", p3.check_st_f(cfg, "ST1-F", SMALL)),
        ("st2", p3.check_st_f(cfg, "ST2-F", SMALL)),
        ("st3", p3.check_st_f(cfg, "ST3-F", SMALL)),
    ):
        ref = getattr(ps, f"check_{name}")(seeds, "F", SMALL.ps())
        assert mine.estimate == ref.estimate and mine.passed == ref.passed
        assert mine.config == "F" and mine.in_gate


# --------------------------------------------------------------------------------------
# Gate composition and verdicts
# --------------------------------------------------------------------------------------

EXPECTED_GATE = (
    {("CONS", c) for c in LABELS}
    | {("MK4", c) for c in LABELS}
    | {("CAP", c) for c in ("A", "P-on", "P-off", "F")}
    | {("INF-PX", c) for c in ("A", "P-on", "P-off", "F")}
    | {("PAR", "F")}
    | {("ACT-A", "A"), ("ACT-A0", "A"), ("P1", "A"), ("ACT-OFF", "P-off")}
    | {("P2", "P-on/P-off")}
    | {("MK2-A", "A"), ("MK2-P", "P-on"), ("MK2-F", "F")}
    | {(f"{i}-F", "F") for i in ("ST1", "ST2", "ST3", "ANCHOR")}
    | {(f"{i}-M", "M") for i in ("ST1", "ST2", "ST3", "ACT", "MK1b", "MK2", "MK3")}
)


def test_gate_list_composition():
    report = p3.evaluate_gate(world(), SMALL)
    gated = [(r.id, r.config) for r in report.results if r.in_gate]
    assert len(gated) == len(set(gated))
    assert set(gated) == EXPECTED_GATE
    assert set(p3.GATE_CHECKS) == EXPECTED_GATE and len(p3.GATE_CHECKS) == len(EXPECTED_GATE)
    # MK1 is reported only, in every config
    mk1 = [r for r in report.results if r.id.startswith("MK1-") or r.id == "MK1"]
    assert mk1 and not any(r.in_gate for r in mk1)


def test_happy_gate_passes():
    report = p3.evaluate_gate(world(), SMALL)
    failing = [(r.id, r.config, r.note) for r in report.results if r.in_gate and not r.passed]
    assert failing == []
    assert report.passed is True and report.void is False and report.void_reasons == []


def test_reported_numbers_are_present():
    report = p3.evaluate_gate(world(), SMALL)
    ids = {(r.id, r.config) for r in report.results}
    for expected in (
        ("P2-MID", "P-on/P-off"),
        ("ERR", "P-on"),
        ("ERR", "P-off"),
        ("ST3", "P-on"),
        ("ST3", "P-off"),
        ("ANCHOR", "P-on"),
        ("ANCHOR", "P-off"),
        ("CAPSHARE", "P-on"),
        ("PNL-MID", "A"),
        ("PNL-FUND-INF", "A"),
        ("EH-E", "A"),
        ("EH-H", "A"),
        ("EH-ID", "A"),
        ("EH-INSIDE", "A"),
        ("LAG-RATIO", "F"),
        ("LAG-DIFF-5", "F"),
        ("LAG-DIFF-20", "F"),
        ("PARENTS", "F"),
        ("SHORTFALL", "F"),
        ("CORR-Q1", "M"),
        ("CORR-Q2", "M"),
        ("CORR-Q1", "F"),
        ("CORR-Q2", "F"),
        ("MK1", "F"),
        ("MK1b", "F"),
        ("I", "F"),
        ("MK1", "A"),
        ("MK1", "P-on"),
    ):
        assert expected in ids, expected


def test_lag_ordering_numbers():
    report = p3.evaluate_gate(world(), SMALL)
    ratios = [r for r in report.results if r.id == "LAG-RATIO"]
    assert len(ratios) == 3  # one per informed seat (lags 0, 5, 20)
    for r in report.results:
        if r.id in ("LAG-DIFF-5", "LAG-DIFF-20"):
            assert r.passed is None and not r.in_gate


def test_lag_difference_recomputes_ratios_inside_the_resample():
    # seat 0: pnl/volume = 3/1 and 1/1 (mean 2 / mean 1 = 2); seat 1: 1/1 -> ratio 1; diff = 1.
    def inf(agent, lag, pnl, vol):
        return p3.InformedStats(agent, lag, 3.0, 100, 5, vol, pnl, 0.0, 0.0)

    s = [
        summ(1, informed={2: inf(2, 0, 3.0, 1), 3: inf(3, 5, 1.0, 1), 4: inf(4, 20, 1.0, 2)}),
        summ(2, informed={2: inf(2, 0, 1.0, 1), 3: inf(3, 5, 1.0, 1), 4: inf(4, 20, 1.0, 2)}),
    ]
    rows = p3.report_lag_ordering(s, SMALL)
    d5 = [r for r in rows if r.id == "LAG-DIFF-5"][0]
    d20 = [r for r in rows if r.id == "LAG-DIFF-20"][0]
    assert d5.estimate == pytest.approx(2.0 - 1.0)
    assert d20.estimate == pytest.approx(2.0 - 0.5)


def test_integrity_failure_voids_the_attempt():
    def tweak(label, data, trades, parents):
        if label == "F":
            data.inventory[5, 1] += 1  # break CONS in F

    report = p3.evaluate_gate(world(tweak), SMALL)
    assert report.void is True and "CONS" in report.void_reasons
    assert report.passed is False
    assert by_id(report, "CONS", "F").passed is False
    # the other numbers are still reported
    assert any(r.id == "P1" for r in report.results)
    text = p3.render_markdown(report)
    assert "VOID" in text


@pytest.mark.parametrize("which", ["CAP", "INF-PX", "PAR", "MK4", "ACT-OFF", "ACT-A0"])
def test_each_bug_class_voids_the_attempt(which):
    def tweak(label, data, trades, parents):
        if which == "CAP" and label == "A":
            data.meta["config"]["seats"][1]["inventory_cap"] = 1
        if which == "INF-PX" and label == "A":
            trades.price[0] = 105.0
        if which == "PAR" and label == "F":
            parents[0] = replace(parents[0], filled_qty=7, unfilled_qty=3)
        if which == "MK4" and label == "M":
            data.meta["stats"]["rejected_orders"] = 1
        if which == "ACT-OFF" and label == "P-off":
            data.fills[:, 2] = 1
        if which == "ACT-A0" and label == "A":
            data.fills[:, 0] = 1

    report = p3.evaluate_gate(world(tweak), SMALL)
    assert report.void is True and which in report.void_reasons
    assert report.passed is False


def test_act_a0_failure_makes_p1_unevaluable_and_failed():
    def tweak(label, data, trades, parents):
        if label == "A":
            data.fills[:, 0] = 1

    report = p3.evaluate_gate(world(tweak), SMALL)
    p1 = by_id(report, "P1")
    assert p1.passed is False and "not evaluable" in p1.note and p1.estimate is None
    assert by_id(report, "ACT-A0").passed is False


def test_act_a_failure_makes_p1_unevaluable_and_failed():
    def tweak(label, data, trades, parents):
        if label == "A" and data.seed == IDS[0]:
            data.fills[:, 2] = 0  # informed seat never filled in one seed

    report = p3.evaluate_gate(world(tweak), SMALL)
    assert by_id(report, "ACT-A").passed is False
    p1 = by_id(report, "P1")
    assert p1.passed is False and "not evaluable" in p1.note
    assert report.void is False  # ACT-A is a result, not a bug class


def test_act_off_failure_makes_p2_unevaluable_and_failed():
    def tweak(label, data, trades, parents):
        if label == "P-off":
            data.fills[:, 2] = 4

    report = p3.evaluate_gate(world(tweak), SMALL)
    p2 = by_id(report, "P2")
    assert p2.passed is False and "not evaluable" in p2.note and p2.estimate is None
    assert by_id(report, "ACT-OFF").passed is False


def test_a_real_failure_is_not_void():
    # swap the arms' reference errors: P2 fails but nothing is a bug
    def tweak(label, data, trades, parents):
        if label == "P-on":
            data.market["reference_price"][:] = 104.0
        if label == "P-off":
            data.market["reference_price"][:] = 100.5

    report = p3.evaluate_gate(world(tweak), SMALL)
    assert by_id(report, "P2").passed is False
    assert report.void is False and report.passed is False


def test_incomplete_run_is_reported_not_crashed():
    def tweak(label, data, trades, parents):
        pass

    items = world_items("M")
    short = build_seed(50_104, [MAKER], [], T=10, status="running", steps_requested=20)
    short[0].meta["steps_requested"] = 20
    cfg = p3.reduce_config("M", [*items, short], SMALL, with_maker=True)
    w = world()
    w["M"] = cfg
    report = p3.evaluate_gate(w, SMALL)
    assert report.passed is False and report.void is True and "MK4" in report.void_reasons


def test_incomplete_run_keeps_the_activity_checks_that_have_their_data():
    # only one M seed stops early: ACT-A0, ACT-A and ACT-OFF have their data and did not fail
    items = world_items("M")
    short = build_seed(50_104, [MAKER], [], T=10, steps_requested=20)
    w = world()
    w["M"] = p3.reduce_config("M", [*items, short], SMALL, with_maker=True)
    report = p3.evaluate_gate(w, SMALL)
    for id_ in ("ACT-A0", "ACT-A", "ACT-OFF"):
        assert by_id(report, id_).passed is True
    assert by_id(report, "P1").passed is False
    assert report.void is True and report.void_reasons == ["MK4"]


def test_incomplete_config_has_no_activity_check_and_is_not_a_void_reason():
    items = world_items("P-off")
    short = build_seed(
        50_104, [MAKER, informed(entry=10_000.0)], [], T=10, steps_requested=20,
        config_hash="hashP-off",
    )  # fmt: skip
    w = world()
    w["P-off"] = p3.reduce_config("P-off", [*items, short], SMALL, with_maker=False)
    report = p3.evaluate_gate(w, SMALL)
    assert by_id(report, "ACT-OFF").passed is False  # needs a complete run
    assert "ACT-OFF" not in report.void_reasons and report.void_reasons == ["MK4"]


def test_incomplete_run_without_an_observed_violation_stays_void():
    # every seed ran, but to fewer steps than the settings require: nothing else is violated
    report = p3.evaluate_gate(world(), replace(SMALL, steps=21))
    assert report.void is True and report.passed is False


# --------------------------------------------------------------------------------------
# Trade-log completeness (shared by the phase 3, 4a and 4b reducers)
# --------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    "damage", ["header_only", "row_lost", "seq_gap", "seq_repeated", "no_count"]
)
def test_load_trades_requires_a_complete_log(tmp_path, damage):
    item = build_seed(50_100, [MAKER, informed()], [(5, 96, 1, "buy", 1, 2)] * 3)
    d = write_item(tmp_path, item)
    meta = json.loads((d / "run_meta.json").read_text(encoding="utf-8"))
    path = d / "trades.csv"
    assert len(p3.load_trades(path, meta=meta).step) == 3
    lines = path.read_text(encoding="utf-8").splitlines()
    if damage == "header_only":
        lines = lines[:1]
    elif damage == "row_lost":
        del lines[2]
    elif damage == "seq_gap":
        lines[3] = lines[3].replace("5,3,", "5,4,", 1)
    elif damage == "seq_repeated":
        lines[3] = lines[3].replace("5,3,", "5,2,", 1)
    else:
        del meta["stats"]["trades"]
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    with pytest.raises(InputError, match="trades"):
        p3.load_trades(path, meta=meta)


def test_load_trades_of_a_halted_run_may_lack_the_unlogged_last_step(tmp_path):
    item = build_seed(50_100, [MAKER, informed()], [(5, 96, 1, "buy", 1, 2)] * 3)
    d = write_item(tmp_path, item)
    meta = json.loads((d / "run_meta.json").read_text(encoding="utf-8"))
    meta["status"] = "ledger_overflow"
    meta["stats"]["trades"] = 5  # two more trades in the step that halted: no snapshot of it
    assert len(p3.load_trades(d / "trades.csv", meta=meta).step) == 3
    meta["stats"]["trades"] = 2  # more rows than trades is never right
    with pytest.raises(InputError, match="trades"):
        p3.load_trades(d / "trades.csv", meta=meta)


def test_cli_truncated_trade_log_is_an_input_error(tmp_path, capsys):
    dirs = write_world(tmp_path / "w")
    path = dirs["A"] / "seed_50101" / "trades.csv"
    header = path.read_text(encoding="utf-8").splitlines()[0]
    path.write_text(header + "\n", encoding="utf-8")
    assert p3.main(gate_args(dirs), settings=SMALL) == 2
    assert "trades" in capsys.readouterr().err


# --------------------------------------------------------------------------------------
# F reports and exploration target
# --------------------------------------------------------------------------------------


def test_informed_seat_report_rows():
    cfg = world()["F"]
    rows = p3.report_informed(cfg.summaries, SMALL)
    ids = [r.id for r in rows]
    for i in ("INF-FILLS", "INF-ABSINV", "INF-CAPSHARE", "INF-PNL"):
        assert ids.count(i) == 3, i  # one per informed seat


def test_institutional_report():
    cfg = world()["F"]
    rows = p3.report_institutional(cfg.summaries)
    parents = [r for r in rows if r.id == "PARENTS"][0]
    # 3 completed parents in each of 4 seeds
    assert parents.estimate == 3.0 and parents.detail["total"] == 12
    # shortfall per parent: 2/10, 10/10, 0/10 -> mean 0.4
    short = [r for r in rows if r.id == "SHORTFALL"][0]
    assert short.estimate == pytest.approx(12.0 / 30.0)


def test_cap_share_uses_the_post_burn_in_window():
    cfg = world(settings=SMALL)["P-on"]
    # informed (cap 1000) is never near the cap
    s = cfg.summaries[0]
    assert s.informed[2].cap_share == 0.0
    seats = [MAKER, informed(0, cap=5)]
    data, tr, _ = build_seed(50_100, seats, [(2, 96, 5, "buy", 1, 2)], T=20)
    st = p3.summarize(data, tr, [], "P-on", SMALL, with_maker=False).informed[2]
    # inventory 5 (= cap) from step 2 on; window 3-20 -> 18 of 18 steps
    assert st.cap_share == 1.0 and st.mean_abs_inv == 5.0


def test_explore_target_met_and_not_met():
    items = world_items("F")
    cfg = p3.reduce_config("F", items, SMALL, with_maker=False)
    report = p3.evaluate_explore(cfg, SMALL)
    ids = {r.id for r in report.results}
    assert {"ST1-F", "ST2-F", "ST3-F", "ANCHOR-F", "CONS", "MK4", "CAP", "INF-PX", "PAR"} <= ids
    assert {"T-FILLS", "T-CAPSHARE", "T-SHORTFALL"} <= ids
    # shortfall 0.4 >= 0.2 in the world: target not met
    assert by_id(report, "T-SHORTFALL").passed is False
    assert report.passed is False
    # fills per seat are tiny in the synthetic world (fills >= 100 fails)
    assert all(r.passed is False for r in report.results if r.id == "T-FILLS")


def test_explore_target_all_met_with_relaxed_numbers():
    items = world_items("F")
    cfg = p3.reduce_config("F", items, SMALL, with_maker=False)
    relaxed = replace(SMALL, explore_min_fills=1.0, explore_max_shortfall=0.5)
    report = p3.evaluate_explore(cfg, relaxed)
    failing = [(r.id, r.config) for r in report.results if r.in_gate and not r.passed]
    assert failing == []
    assert report.passed is True


MAKER_FUNCTIONS_PS = (
    "decompose",
    "maker_agent",
    "maker_half_spread_ticks",
    "check_act",
    "check_mk1",
    "check_mk1b",
    "check_mk2",
    "check_mk3",
    "report_maker",
    "run_gate",
    "run_explore",
)
MAKER_FUNCTIONS_P3 = (
    "maker_stats",
    "check_p1",
    "check_p2",
    "p2_variants",
    "check_mk2_config",
    "report_mechanism",
    "report_adverse",
    "report_maker_rows",
    "report_lag_ordering",
    "evaluate_gate",
)


def _boom_all(monkeypatch):
    def boom(*_a, **_k):
        raise AssertionError("explore reached a maker, P1, P2 or A/P-on/P-off function")

    for name in MAKER_FUNCTIONS_PS:
        monkeypatch.setattr(ps, name, boom)
    for name in MAKER_FUNCTIONS_P3:
        assert hasattr(p3, name), name
        monkeypatch.setattr(p3, name, boom)


def test_explore_cannot_compute_a_maker_number(monkeypatch, tmp_path, capsys):
    items = world_items("F", ids=(401, 402, 403))
    d = tmp_path / "F"
    d.mkdir()
    for it in items:
        write_item(d, it)
    _boom_all(monkeypatch)
    assert p3.main(["explore", "--f", str(d), "--seeds", "401-403"], settings=SMALL) == 0
    out = capsys.readouterr().out
    for word in ("P1", "P2", "MK2", "MK1", "pnl", "LAG-RATIO"):
        assert word not in out, word
    cfg = p3.reduce_config("F", items, SMALL, with_maker=False)
    assert all(s.maker is None for s in cfg.summaries)
    assert p3.evaluate_explore(cfg, SMALL).results


def test_explore_summary_has_no_maker_data():
    item = world_items("F")[0]
    s = p3.summarize(*item, "F", SMALL, with_maker=False)
    assert s.maker is None


# --------------------------------------------------------------------------------------
# Input validation and the CLI
# --------------------------------------------------------------------------------------


def test_cli_gate_passes_and_writes_report(tmp_path, capsys):
    dirs = write_world(tmp_path / "w")
    out = tmp_path / "report.md"
    code = p3.main([*gate_args(dirs), "--out", str(out)], settings=SMALL)
    text = capsys.readouterr().out
    assert code == 0, text
    assert "GATE: PASS" in text
    assert out.read_text().startswith("# Phase 3 sanity gate")


def test_cli_gate_failure_exit_code_1(tmp_path, capsys):
    def tweak(label, data, trades, parents):
        if label == "P-on":
            data.market["reference_price"][:] = 104.0

    dirs = write_world(tmp_path / "w", tweak)
    assert p3.main(gate_args(dirs), settings=SMALL) == 1
    text = capsys.readouterr().out
    assert "GATE: FAIL" in text and "VOID" not in text


def test_cli_void_attempt_exit_code_1_and_marked(tmp_path, capsys):
    def tweak(label, data, trades, parents):
        if label == "A":
            trades.price[0] = 105.0

    dirs = write_world(tmp_path / "w", tweak)
    assert p3.main(gate_args(dirs), settings=SMALL) == 1
    assert "VOID" in capsys.readouterr().out


@pytest.mark.parametrize(
    "problem",
    [
        "seed_outside_block",
        "seeds_differ",
        "dirty",
        "commit_differs_across_configs",
        "two_hashes",
        "wrong_steps",
        "a_has_noise",
        "poff_entry",
        "f_lags",
        "m_has_informed",
        "pon_poff_differ",
        "maker_params",
    ],
)
def test_cli_input_errors_exit_2(tmp_path, capsys, problem):
    ids = (50_100, 50_101, 50_102)
    settings = replace(SMALL, attempt_seeds=ids)
    if problem == "seed_outside_block":
        ids = (49_999, 50_000, 50_001)  # the block is still 50,100-50,102 for these settings

    def tweak(label, data, trades, parents):
        if problem == "dirty" and label == "F":
            data.meta["git_commit"] = "abc-dirty"
        if problem == "commit_differs_across_configs" and label == "M":
            data.meta["git_commit"] = "def5678"  # uniform within M, unlike the other configs
        if problem == "two_hashes" and label == "M" and data.seed == 50_101:
            data.meta["config_hash"] = "other"
        if problem == "wrong_steps" and label == "A":
            data.meta["steps_requested"] = 21
        if problem == "a_has_noise" and label == "A":
            data.meta["config"]["noise"]["arrival_rate"] = 2.0
        if problem == "poff_entry" and label == "P-off":
            data.meta["config"]["seats"][1]["entry_threshold_ticks"] = 3.0
        if problem == "f_lags" and label == "F":
            data.meta["config"]["seats"][3]["lag_steps"] = 10
        if problem == "m_has_informed" and label == "M":
            data.meta["config"]["seats"].append(informed())
            data.meta["seats"].append({"agent": 2, "type": "informed_trader"})
        if problem == "pon_poff_differ" and label == "P-off":
            data.meta["config"]["seats"][1]["inventory_cap"] = 7
        if problem == "maker_params" and label == "A":
            data.meta["config"]["seats"][0]["half_spread_ticks"] = 3

    dirs = write_world(tmp_path / "w", tweak, ids=ids)
    if problem == "seeds_differ":
        (dirs["M"] / "seed_50102").rename(dirs["M"] / "seed_50109")
        meta = json.loads((dirs["M"] / "seed_50109" / "run_meta.json").read_text())
        meta["seed"] = 50_109
        (dirs["M"] / "seed_50109" / "run_meta.json").write_text(json.dumps(meta))
    code = p3.main(gate_args(dirs), settings=settings)
    err = capsys.readouterr().err
    assert code == 2, err
    assert err.startswith("error:")


def test_cli_input_errors_too_few_seeds_and_missing_dir(tmp_path, capsys):
    dirs = write_world(tmp_path / "w", ids=(50_100, 50_101))
    assert p3.main(gate_args(dirs), settings=SMALL) == 2  # the block has 4 seeds
    capsys.readouterr()
    dirs["A"] = tmp_path / "nope"
    assert p3.main(gate_args(dirs), settings=SMALL) == 2


def test_cli_real_settings_require_10000_steps(tmp_path, capsys):
    dirs = write_world(tmp_path / "w")
    assert p3.main(gate_args(dirs)) == 2  # REAL: 10,000 steps, 200 seeds
    capsys.readouterr()


# --- the gate takes exactly one attempt block (ADR-006; thresholds file, revision) ------


def test_attempt_blocks_are_the_two_reserved_blocks():
    assert list(p3.ATTEMPT_SEEDS) == list(range(50_100, 50_300))
    assert p3.ATTEMPT_BLOCKS["1"] == p3.ATTEMPT_SEEDS
    assert list(p3.ATTEMPT_BLOCKS["1r"]) == list(range(50_300, 50_500))
    assert set(p3.ATTEMPT_BLOCKS) == {"1", "1r"}
    assert p3.MIN_SEEDS == 200


@pytest.mark.parametrize(
    ("seeds", "ok"),
    [
        (list(range(50_100, 50_300)), True),
        (list(range(50_000, 50_100)), False),  # Phase 2's block
        (list(range(50_100, 50_250)), False),  # a short batch of 150
        (list(range(50_100, 50_299)), False),  # one short
        (list(range(50_100, 50_300)) + [50_300], False),  # one extra
        (list(range(50_101, 50_301)), False),  # shifted by one
        (list(range(50_300, 50_500)), False),  # the void-rerun block, not asked for
        ([], False),
    ],
)
def test_seed_set_problems_require_exactly_the_block(seeds, ok):
    problems = p3.seed_set_problems("A", seeds, p3.ATTEMPT_SEEDS)
    assert (problems == []) is ok, problems
    if not ok:
        assert "50100-50299" in problems[0]


def test_seed_set_problems_accept_the_rerun_block_only_when_asked():
    rerun = p3.ATTEMPT_BLOCKS["1r"]
    assert p3.seed_set_problems("A", list(rerun), rerun) == []
    assert p3.seed_set_problems("A", list(p3.ATTEMPT_SEEDS), rerun) != []


@pytest.mark.parametrize(("attempt", "block"), [(None, "50100-50299"), ("1r", "50300-50499")])
def test_cli_gate_names_the_attempt_block(tmp_path, capsys, attempt, block):
    dirs = write_world(tmp_path / "w")
    extra = [] if attempt is None else ["--attempt", attempt]
    assert p3.main([*gate_args(dirs), *extra], settings=p3.REAL) == 2
    assert block in capsys.readouterr().err


def test_cli_gate_rejects_an_unknown_attempt(tmp_path, capsys):
    dirs = write_world(tmp_path / "w")
    with pytest.raises(SystemExit):
        p3.main([*gate_args(dirs), "--attempt", "2"], settings=SMALL)
    capsys.readouterr()


def explore_dir(root: Path, ids, tweak=None, label="F") -> Path:
    root.mkdir(parents=True)
    for it in world_items(label, ids=ids, tweak=tweak):
        write_item(root, it)
    return root


def test_explore_inputs(tmp_path, capsys):
    ok = explore_dir(tmp_path / "ok", (401, 402, 403))
    assert p3.main(["explore", "--f", str(ok), "--seeds", "401-403"], settings=SMALL) == 0
    capsys.readouterr()
    # the gate block is not an exploration block, and 400 is already used
    for ids in ((50_100, 50_101, 50_102), (400, 401, 402)):
        d = explore_dir(tmp_path / f"bad{ids[0]}", ids)
        spec = f"{ids[0]}-{ids[-1]}"
        assert p3.main(["explore", "--f", str(d), "--seeds", spec], settings=SMALL) == 2
        capsys.readouterr()
    # the explore seat layout is F's
    d = explore_dir(tmp_path / "m", (401, 402, 403), label="M")
    assert p3.main(["explore", "--f", str(d), "--seeds", "401-403"], settings=SMALL) == 2


def test_explore_requires_seeds_and_the_batch_must_equal_them(tmp_path, capsys):
    d = explore_dir(tmp_path / "F", (401, 402, 403))
    with pytest.raises(SystemExit):
        p3.main(["explore", "--f", str(d)], settings=SMALL)  # --seeds is required
    capsys.readouterr()
    for spec in ("401-402", "402-403", "401-404", "400-403", "401-1000", "403-401", "401", "a-b"):
        assert p3.main(["explore", "--f", str(d), "--seeds", spec], settings=SMALL) == 2, spec
        capsys.readouterr()
    assert p3.main(["explore", "--f", str(d), "--seeds", "401-403"], settings=SMALL) == 0
    capsys.readouterr()
    # a gap inside the range is a different seed set
    gap = explore_dir(tmp_path / "gap", (401, 403, 404))
    assert p3.main(["explore", "--f", str(gap), "--seeds", "401-404"], settings=SMALL) == 2
    capsys.readouterr()


def test_explore_seed_bounds_are_401_to_900(tmp_path, capsys):
    # 901-999 are plumbing only (thresholds revision note): explore refuses them
    top = explore_dir(tmp_path / "top", (898, 899, 900))
    assert p3.main(["explore", "--f", str(top), "--seeds", "898-900"], settings=SMALL) == 0
    capsys.readouterr()
    over = explore_dir(tmp_path / "over", (899, 900, 901))
    assert p3.main(["explore", "--f", str(over), "--seeds", "899-901"], settings=SMALL) == 2
    capsys.readouterr()
    plumbing = explore_dir(tmp_path / "plumbing", (997, 998, 999))
    assert p3.main(["explore", "--f", str(plumbing), "--seeds", "997-999"], settings=SMALL) == 2
    capsys.readouterr()


def test_f_informed_seats_share_everything_but_lag():
    def meta_with(tweak):
        item = world_items("F", ids=(401,))[0]
        tweak(item[0].meta["config"]["seats"])
        return item[0].meta

    assert p3.layout_problems("F", meta_with(lambda seats: None)) == []
    for key, value in (
        ("max_participation", 0.5),
        ("inventory_cap", 7),
        ("order_qty", 5),
        ("entry_threshold_ticks", 4.0),
        ("exit_threshold_ticks", 0.5),
    ):
        problems = p3.layout_problems(
            "F", meta_with(lambda seats, k=key, v=value: seats[3].__setitem__(k, v))
        )
        assert any("informed seats" in p for p in problems), (key, problems)

    # the same value on all three seats is fine, and so is a different lag only
    def all_three(seats):
        for seat in seats[1:4]:
            seat["max_participation"] = 0.5

    assert p3.layout_problems("F", meta_with(all_three)) == []


def test_config_consistency_rejects_a_differing_max_participation():
    first = {
        label: world_items(label, ids=(50_100,))[0][0].meta
        for label in ("A", "P-on", "P-off", "F", "M")
    }
    assert p3._config_consistency(first) == []
    for label in ("A", "P-on", "P-off", "F"):
        seats = first[label]["config"]["seats"]
        informed_seats = [s for s in seats if s["type"] == "informed_trader"]
        for seat in informed_seats:
            seat["max_participation"] = 0.5
        assert p3._config_consistency(first) != [], label
        for seat in informed_seats:
            del seat["max_participation"]
        assert p3._config_consistency(first) == []
    # all configs sharing one value is consistent
    for label in ("A", "P-on", "P-off", "F"):
        for seat in first[label]["config"]["seats"]:
            if seat["type"] == "informed_trader":
                seat["max_participation"] = 0.5
    assert p3._config_consistency(first) == []
    # one seat of F differing from the others is also caught
    first["F"]["config"]["seats"][2]["max_participation"] = 0.25
    assert p3._config_consistency(first) != []


def test_explore_accepts_a_modified_informed_parameter_set(tmp_path, capsys):
    # re-tuning changes inventory_cap etc.; explore must not insist on the defaults
    def tweak(label, data, trades, parents):
        for seat in data.meta["config"]["seats"]:
            if seat["type"] == "informed_trader":
                seat["inventory_cap"] = 500

    d = tmp_path / "F"
    d.mkdir()
    for it in world_items("F", ids=(401, 402, 403), tweak=tweak):
        write_item(d, it)
    assert p3.main(["explore", "--f", str(d), "--seeds", "401-403"], settings=SMALL) == 0
    capsys.readouterr()


def test_explore_reports_target_text(tmp_path, capsys):
    d = tmp_path / "F"
    d.mkdir()
    for it in world_items("F", ids=(401, 402, 403)):
        write_item(d, it)
    out = tmp_path / "e.md"
    assert (
        p3.main(["explore", "--f", str(d), "--seeds", "401-403", "--out", str(out)], settings=SMALL)
        == 0
    )
    text = capsys.readouterr().out
    assert "TARGET:" in text
    assert out.read_text().startswith("# Phase 3 exploration")


def test_cli_requires_a_subcommand(capsys):
    with pytest.raises(SystemExit):
        p3.main([])
    capsys.readouterr()
