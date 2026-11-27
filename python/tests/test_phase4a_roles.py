"""Tests for equilibrium_analysis.phase4a_roles: Phase 2/3 definitions by role, not seat 0.

Synthetic world (T = 5, opening 100, V_1..V_5 = 101, 99, 102, 100, 103; reference 100.5, 100,
101, 102, 101). Seats: informed lag 0 (agent 1), maker w2 (agent 2), maker w4 (agent 3). Agent 3
has the fills of test_phase4a_metrics' agent A: E = 0, H = 11, pnl_fund = 11, volume 6.
Agent 2: step 3 sold 4 at 103 to the informed seat: E = -1*4*(102-103) = 4.
"""

from __future__ import annotations

import copy
import json
from pathlib import Path

import numpy as np
import pytest

from equilibrium_analysis import phase2_sanity as ps
from equilibrium_analysis import phase3_sanity as p3
from equilibrium_analysis import phase4a_configs as pc
from equilibrium_analysis import phase4a_roles as pr
from equilibrium_analysis.phase2_sanity import InputError, SeedData
from equilibrium_analysis.phase3_sanity import Trades

SMALL = p3.Settings(
    steps=5,
    window_a=(2, 3),
    window_b=(4, 5),
    window_full=(2, 5),
    min_seeds=2,
    n_resamples=100,
)
FUND = np.array([101.0, 99.0, 102.0, 100.0, 103.0])
REF = np.array([100.5, 100.0, 101.0, 102.0, 101.0])
TRADE_ROWS = [
    (1, 100, 2, "buy", 3, 1),
    (2, 98, 3, "sell", 3, 1),
    (3, 103, 4, "buy", 2, 1),
    (4, 101, 1, "sell", 3, 1),
]
INFORMED = {
    "type": "informed_trader",
    "entry_threshold_ticks": 3.0,
    "exit_threshold_ticks": 1.0,
    "inventory_cap": 100,
    "order_qty": 10,
    "lag_steps": 0,
    "max_participation": 0.5,
}


def world(seed: int = 1, config_seats: list[dict] | None = None) -> tuple[SeedData, Trades]:
    cfg_seats = config_seats or [
        INFORMED,
        pc.maker_seat(2),
        pc.maker_seat(4),
    ]
    n_acc = 1 + len(cfg_seats)
    trades = Trades.from_rows(TRADE_ROWS)
    inv = np.zeros((5, n_acc), dtype=np.int64)
    cash = np.zeros((5, n_acc), dtype=np.int64)
    vol = np.zeros((5, n_acc), dtype=np.int64)
    fills = np.zeros((5, n_acc), dtype=np.int64)
    for t in range(5):
        if t > 0:
            inv[t], cash[t], vol[t], fills[t] = inv[t - 1], cash[t - 1], vol[t - 1], fills[t - 1]
        for k in range(len(trades.step)):
            if trades.step[k] != t + 1:
                continue
            s_in = 1 if trades.buy[k] else -1
            q, p = int(trades.qty[k]), int(trades.price[k])
            for agent, sg in ((int(trades.incoming[k]), s_in), (int(trades.resting[k]), -s_in)):
                inv[t, agent] += sg * q
                cash[t, agent] -= sg * q * p
                vol[t, agent] += q
                fills[t, agent] += 1
    pnl_fund = cash + inv * FUND[:, None]
    pnl_mid = cash + inv * REF[:, None]
    market = {
        "step": np.arange(1, 6),
        "fundamental": FUND,
        "regime": np.array(["quiet"] * 5),
        "best_bid": np.full(5, 99.0),
        "best_ask": np.full(5, 103.0),
        "mid": np.full(5, 101.0),
        "spread": np.full(5, 4.0),
        "reference_price": REF,
        "bid_depth": np.full(5, 20.0),
        "ask_depth": np.full(5, 20.0),
        "trades": np.ones(5),
        "volume": np.ones(5),
        "pre_arrival_ref": REF,
    }
    meta = {
        "seed": seed,
        "steps_requested": 5,
        "steps_completed": 5,
        "status": "running",
        "config": {
            "market": {"opening_price_ticks": 100},
            "noise": {"arrival_rate": 2.0},
            "seats": cfg_seats,
        },
        "seats": [{"agent": i + 1, "type": s["type"]} for i, s in enumerate(cfg_seats)],
        "stats": {
            "trades": 4,
            "rejected_orders": 0,
            "rejected_cancels": 0,
            "maker_marketable": 0,
        },
    }
    data = SeedData(seed, meta, market, inv, cash, pnl_mid, pnl_fund, vol, fills)
    return data, trades


def f_meta(widths: list[int], seed: int = 7) -> dict:
    cfg = pc.field(widths)
    return {
        "seed": seed,
        "config": cfg,
        "seats": [{"agent": i + 1, "type": s["type"]} for i, s in enumerate(cfg["seats"])],
    }


# --------------------------------------------------------------------------------------
# Roles
# --------------------------------------------------------------------------------------


def test_roles_in_traders_first_layout() -> None:
    meta = f_meta([2, 4, 4, 8])
    assert pr.maker_agents(meta) == [5, 6, 7, 8]
    assert pr.maker_half_spreads(meta) == [2.0, 4.0, 4.0, 8.0]
    roles = pr.roles_of(meta)
    assert [s.agent for s in roles.informed] == [1, 2, 3]
    assert [s.agent for s in roles.institutional] == [4]
    assert [s.agent for s in roles.makers] == [5, 6, 7, 8]


def test_roles_with_maker_first_layout_still_found() -> None:
    f = json.loads((Path(pc.BASE_CONFIG)).read_text(encoding="utf-8"))
    meta = {
        "seed": 1,
        "config": f,
        "seats": [{"agent": i + 1, "type": s["type"]} for i, s in enumerate(f["seats"])],
    }
    assert pr.maker_agents(meta) == [1]
    assert pr.maker_half_spreads(meta) == [2.0]


# --------------------------------------------------------------------------------------
# Layout
# --------------------------------------------------------------------------------------


def test_layout_valid_and_width_check() -> None:
    meta = f_meta([1, 2, 4, 8])
    assert pr.layout_problems(meta) == []
    assert pr.layout_problems(meta, widths=[1, 2, 4, 8]) == []
    assert any("widths" in p for p in pr.layout_problems(meta, widths=[2, 1, 4, 8]))


def test_layout_rejects_makers_first_and_changed_traders_and_quote_qty() -> None:
    meta = f_meta([2])
    seats = meta["config"]["seats"]
    swapped = copy.deepcopy(meta)
    swapped["config"]["seats"] = [seats[-1], *seats[:-1]]
    swapped["seats"] = [
        {"agent": i + 1, "type": s["type"]} for i, s in enumerate(swapped["config"]["seats"])
    ]
    assert pr.layout_problems(swapped)

    changed = copy.deepcopy(meta)
    changed["config"]["seats"][1]["max_participation"] = 0.4
    assert any("trader" in p for p in pr.layout_problems(changed))

    qty = copy.deepcopy(meta)
    qty["config"]["seats"][4]["quote_qty"] = 9
    assert any("quote_qty" in p for p in pr.layout_problems(qty))

    none = copy.deepcopy(meta)
    none["config"]["seats"] = none["config"]["seats"][:4]
    none["seats"] = none["seats"][:4]
    assert any("maker" in p for p in pr.layout_problems(none))


def test_layout_rejects_changed_noise_block() -> None:
    meta = f_meta([2])
    meta["config"]["noise"]["arrival_rate"] = 1.0
    assert any("noise" in p for p in pr.layout_problems(meta))


# --------------------------------------------------------------------------------------
# Maker numbers by agent
# --------------------------------------------------------------------------------------


def test_decompose_agent_matches_phase2_on_single_maker() -> None:
    data, _ = world(config_seats=[INFORMED, INFORMED, pc.maker_seat(4)])  # one maker: agent 3
    a = pr.decompose_agent(data, 3)
    b = ps.decompose(data)
    assert a == b


def test_maker_stats_agent_hand_computed() -> None:
    data, trades = world()
    m3 = pr.maker_stats_agent(data, trades, 3)
    # cash = 200 - 294 - 101 = -195, q_T = 2 : pnl_fund = -195 + 206 = 11, pnl_mid = -195 + 202 = 7
    assert (m3.pnl_fund, m3.pnl_mid, m3.volume, m3.fills) == (11.0, 7.0, 6, 3)
    assert m3.e == 0.0 and m3.h == 11.0 and m3.eh_residual == 0.0 and m3.e_volume == 6
    m2 = pr.maker_stats_agent(data, trades, 2)
    # sold 4 at 103 at step 3: E = 4; q = 0,0,-4,-4,-4: H = -4*(100-102) - 4*(103-100) = -4
    assert m2.e == 4.0
    assert m2.h == -4.0
    assert m2.pnl_fund == 0.0  # 412 - 4*103
    assert m2.eh_residual == 0.0
    assert (m2.volume, m2.fills) == (4, 1)


def test_maker_stats_by_agent_covers_every_maker() -> None:
    data, trades = world()
    out = pr.maker_stats_by_agent(data, trades)
    assert sorted(out) == [2, 3]
    assert out[3].e == 0.0 and out[2].e == 4.0


def test_check_mk2_agent_bound_per_maker() -> None:
    d1, t1 = world(1)
    d2, t2 = world(2)
    stats = [
        pr.maker_stats_agent(d1, t1, 3),
        pr.maker_stats_agent(d2, t2, 3),
    ]
    res = pr.check_mk2_agent(stats, half_spread=4.0, config="T", id_="MK2-T3", settings=SMALL)
    # pnl_mid 7 over volume 6 each seed
    assert res.estimate == pytest.approx(7.0 / 6.0)
    assert "4.5" in res.threshold and res.passed is True
    res = pr.check_mk2_agent(stats, half_spread=0.5, config="T", id_="MK2-T3", settings=SMALL)
    assert res.passed is False  # 7/6 > 1.0


# --------------------------------------------------------------------------------------
# Summaries, integrity and population items by role
# --------------------------------------------------------------------------------------


def test_summarize_roles_multi_maker_and_checks() -> None:
    items = [world(1), world(2)]
    cfg = pr.reduce_roles("T", ((d, t, []) for d, t in items), SMALL)
    assert cfg.seeds == [1, 2]
    results = {(r.id): r for r in pr.integrity_checks(cfg.summaries, "T")}
    for id_ in ("CONS", "MK4", "CAP", "INF-PX"):
        assert results[id_].passed is True, id_
    assert "PAR" not in results  # no institutional seat in this world


def test_inf_px_violation_is_found_with_two_makers() -> None:
    data, trades = world()
    bad = Trades.from_rows([(3, 110, 4, "buy", 2, 1)] + TRADE_ROWS[:2] + TRADE_ROWS[3:])
    s = pr.summarize_roles(data, bad, [], SMALL)
    assert s.infpx_problems  # buy at 110 with s = 102, exit 1


def test_check_book() -> None:
    data, _ = world()
    assert pr.check_book([data], "T").passed is True
    data.market["best_bid"][2] = 104.0  # crossed at step 3
    res = pr.check_book([data], "T")
    assert res.passed is False and res.estimate == 1.0


def test_population_checks_names_and_capshare() -> None:
    items = [world(1), world(2), world(3)]
    cfg = pr.reduce_roles("T", ((d, t, []) for d, t in items), SMALL)
    out = {r.id: r for r in pr.population_checks(cfg, SMALL)}
    assert set(out) == {"ANCHOR-T", "ST1-T", "ST2-T", "ST3-T", "CAPSHARE-T"}
    assert out["ST3-T"].passed is True  # both sides at every step
    assert out["CAPSHARE-T"].passed is True  # cap 100, inventory never reaches it
    assert out["CAPSHARE-T"].detail["shares"] == {1: 0.0}


def test_capshare_fails_when_a_seat_sits_at_cap() -> None:
    data, trades = world()
    data.inventory[:, 1] = 100  # pinned at cap 100 from step 1
    s = pr.summarize_roles(data, trades, [], SMALL)
    res = pr.check_capshare_t([s])
    assert res.passed is False and res.detail["shares"][1] == 1.0


# --------------------------------------------------------------------------------------
# Regression against the reported Phase 3 values (skipped without the data)
# --------------------------------------------------------------------------------------

F_DIR = Path(__file__).resolve().parents[2] / "data" / "sim_results" / "phase3_attempt1" / "F"


@pytest.mark.skipif(not F_DIR.is_dir(), reason="Phase 3 attempt-1 config F data not present")
def test_reproduces_phase3_f_values() -> None:
    seeds = sorted(F_DIR.glob("seed_*"))
    assert len(seeds) == 200

    def items():
        for d in seeds:
            yield (
                ps.load_seed_dir(d),
                p3.load_trades(d / "trades.csv"),
                p3.load_parents(d / "parents.csv"),
            )

    cfg = pr.reduce_roles("F", items(), p3.REAL, with_makers=True)
    results = {r.id: r for r in pr.integrity_checks(cfg.summaries, "F")}
    assert results["INF-PX"].estimate == 0.0 and results["INF-PX"].passed is True
    pop = {r.id: r for r in pr.population_checks(cfg, p3.REAL)}
    assert pop["ANCHOR-T"].estimate == pytest.approx(0.0537617, abs=5e-7)
    assert pop["ST3-T"].estimate == pytest.approx(0.981153, abs=5e-7)
    assert pop["CAPSHARE-T"].detail["shares"] == {2: 0.0, 3: 0.0, 4: 0.0}
    stats = [s.maker_by_agent[1] for s in cfg.summaries]
    mk2 = pr.check_mk2_agent(stats, half_spread=2.0, config="F", id_="MK2-F", settings=p3.REAL)
    assert mk2.estimate == pytest.approx(-4.41975, abs=5e-6)


def test_input_error_when_no_seat_info() -> None:
    with pytest.raises(InputError):
        pr.roles_of({"seed": 1})
