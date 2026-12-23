"""Tests for equilibrium_analysis.phase4a_posthoc (report-only WC breakdown, attempt 1, H data).

Synthetic world: T = 5, opening 100, V_1..V_5 = 101, 99, 102, 100, 103, reference at the end of
steps 1..5 = 100.5, 100, 101, 102, 101, so c_1..c_5 = 100, 100.5, 100, 101, 102. Regimes: steps 2
and 3 stressed. Accounts: 0 noise, 1 informed lag 0, 2 institutional, 3 maker w1, 4 maker w2.

Trades (row order = execution order), hand-computed per maker fill as
(class, qty, s(c - p), s(V - c), stressed, swept by same account, swept by any same-side):

maker 3: noise 2 (1, -1, quiet), informed0 4 (1.5, -1.5, stressed),
         noise 1 (1.5, -1.5, stressed), informed0 1 (2, -2, stressed),
         institutional 2 (1, -1, quiet), own_aggression 1 (-2, 1, quiet)
maker 4: noise 3 (2, -1, quiet), informed0 2 (2.5, -1.5, stressed),
         noise 1 (2.5, -1.5, stressed), noise 1 (3, -2, stressed), maker 1 (2, -1, quiet)
"""

from __future__ import annotations

import json
import math
import re
from pathlib import Path

import numpy as np
import pytest

from equilibrium_analysis import phase4a_metrics as pm
from equilibrium_analysis import phase4a_posthoc as ph
from equilibrium_analysis.phase2_sanity import InputError
from equilibrium_analysis.phase3_sanity import Trades

FUND = np.array([101.0, 99.0, 102.0, 100.0, 103.0])
REF = np.array([100.5, 100.0, 101.0, 102.0, 101.0])
REGIME = np.array(["quiet", "stressed", "stressed", "quiet", "quiet"])
# (step, price, qty, aggressor, resting_agent, incoming_agent)
ROWS = [
    (1, 101, 2, "buy", 3, 0),
    (1, 102, 3, "buy", 4, 0),
    (2, 99, 4, "sell", 3, 1),
    (2, 99, 1, "sell", 3, 0),
    (2, 98, 2, "sell", 4, 1),
    (2, 98, 1, "sell", 4, 0),
    (3, 102, 1, "buy", 3, 1),
    (3, 103, 1, "buy", 4, 0),
    (4, 100, 2, "sell", 3, 2),
    (5, 104, 1, "buy", 4, 3),
]
MAKER_SEAT = {"type": "fixed_spread_maker", "quote_qty": 10}


def meta_for(seed: int = 1) -> dict:
    seats = [
        {"type": "informed_trader", "lag_steps": 0, "inventory_cap": 100},
        {"type": "institutional_trader"},
        {**MAKER_SEAT, "half_spread_ticks": 1},
        {**MAKER_SEAT, "half_spread_ticks": 2},
    ]
    return {
        "seed": seed,
        "steps_requested": 5,
        "steps_completed": 5,
        "status": "running",
        "config": {"market": {"opening_price_ticks": 100}, "noise": {}, "seats": seats},
        "seats": [{"agent": i + 1, "type": s["type"]} for i, s in enumerate(seats)],
        "stats": {"trades": 10, "rejected_orders": 0, "rejected_cancels": 0, "maker_marketable": 1},
    }


def market_for() -> dict[str, np.ndarray]:
    return {"fundamental": FUND, "reference_price": REF, "regime": REGIME}


def trades_for() -> Trades:
    return Trades.from_rows(ROWS)


def maker_fills() -> dict[int, ph.MakerFills]:
    return ph.seed_fills(meta_for(), market_for(), trades_for())


# --------------------------------------------------------------------------------------
# Per-fill arrays
# --------------------------------------------------------------------------------------


def test_makers_and_widths_found_by_role() -> None:
    got = maker_fills()
    assert sorted(got) == [3, 4]
    assert got[3].width == 1 and got[4].width == 2


def test_maker3_fill_arrays() -> None:
    f = maker_fills()[3]
    assert f.step.tolist() == [1, 2, 2, 3, 4, 5]
    assert f.qty.tolist() == [2, 4, 1, 1, 2, 1]
    np.testing.assert_allclose(f.spread_ps, [1, 1.5, 1.5, 2, 1, -2])
    np.testing.assert_allclose(f.adverse_ps, [-1, -1.5, -1.5, -2, -1, 1])
    assert [ph.CLASSES[c] for c in f.cls] == [
        "noise",
        "informed_lag0",
        "noise",
        "informed_lag0",
        "institutional",
        "own_aggression",
    ]
    assert f.stressed.tolist() == [False, True, True, True, False, False]
    np.testing.assert_allclose(f.gap, [1, 1.5, 1.5, 2, 1, 1])


def test_maker4_fill_arrays_and_other_maker_class() -> None:
    f = maker_fills()[4]
    assert f.qty.tolist() == [3, 2, 1, 1, 1]
    np.testing.assert_allclose(f.spread_ps, [2, 2.5, 2.5, 3, 2])
    np.testing.assert_allclose(f.adverse_ps, [-1, -1.5, -1.5, -2, -1])
    assert [ph.CLASSES[c] for c in f.cls] == [
        "noise",
        "informed_lag0",
        "noise",
        "noise",
        "maker",
    ]


def test_spread_plus_adverse_ties_to_phase4a_metrics() -> None:
    fills = maker_fills()
    v = pm.v_path(100.0, FUND)
    trades = trades_for()
    for agent, f in fills.items():
        pf = pm.agent_fills(trades, agent)
        d = pm.decomposition_parts(pf, v, REF, 100.0)
        assert float(np.sum(f.qty * f.spread_ps)) == pytest.approx(d.spread)
        assert float(np.sum(f.qty * f.adverse_ps)) == pytest.approx(d.adverse)
        assert float(np.sum(f.qty)) == pytest.approx(d.den)
        total = float(np.sum(f.qty * (f.spread_ps + f.adverse_ps)))
        assert total == pytest.approx(pm.edge(pf, v))


def test_sweep_flags() -> None:
    fills = maker_fills()
    # maker 3 fills are rows 0, 2, 3, 6, 8, 9; maker 4 fills are rows 1, 4, 5, 7, 9
    assert fills[3].swept_account.tolist() == [False, False, False, False, False, False]
    assert fills[3].swept_side.tolist() == [False, False, False, False, False, False]
    assert fills[4].swept_account.tolist() == [True, True, True, False, False]
    assert fills[4].swept_side.tolist() == [True, True, True, True, False]


def test_sweep_requires_strictly_better_price_and_same_side() -> None:
    # step 1: buy at 100 then buy at 100 (equal, not swept), then a sell at 90 (other side)
    # step 2: sell at 100 then sell at 99 (swept); same incoming account throughout
    t = Trades.from_rows(
        [
            (1, 100, 1, "buy", 5, 0),
            (1, 100, 1, "buy", 6, 0),
            (1, 90, 1, "sell", 5, 0),
            (2, 100, 1, "sell", 5, 0),
            (2, 99, 1, "sell", 6, 0),
            (2, 101, 1, "sell", 7, 0),
        ]
    )
    account, side = ph.sweep_flags(t, n_accounts=8)
    assert account.tolist() == [False, False, False, False, True, False]
    assert side.tolist() == [False, False, False, False, True, False]


def test_sweep_flags_do_not_leak_across_steps_or_groups() -> None:
    # a buy at the same price level in a later step must not see an earlier step's better buy
    t = Trades.from_rows(
        [
            (1, 90, 1, "buy", 5, 0),
            (2, 100, 1, "buy", 5, 0),
            (3, 100, 1, "sell", 5, 0),
        ]
    )
    account, side = ph.sweep_flags(t, n_accounts=8)
    assert not account.any() and not side.any()


def test_trades_out_of_step_order_are_refused() -> None:
    t = Trades.from_rows([(2, 100, 1, "buy", 3, 0), (1, 100, 1, "buy", 3, 0)])
    with pytest.raises(InputError):
        ph.sweep_flags(t, n_accounts=5)


def test_unknown_informed_lag_is_refused() -> None:
    meta = meta_for()
    meta["config"]["seats"][0]["lag_steps"] = 3
    with pytest.raises(InputError):
        ph.seed_fills(meta, market_for(), trades_for())


# --------------------------------------------------------------------------------------
# Cells and bootstrap
# --------------------------------------------------------------------------------------


def two_seeds(agent: int) -> list[ph.MakerFills]:
    f = maker_fills()[agent]
    return [f, f]


def test_cell_sums_by_class_and_regime() -> None:
    per_seed = two_seeds(3)
    noise = ph.cell_sums(per_seed, cls="noise")
    assert noise.n.tolist() == [2, 2]
    assert noise.q.tolist() == [3, 3]
    assert noise.spread.tolist() == [2 * 1 + 1 * 1.5] * 2
    assert noise.adverse.tolist() == [2 * -1 + 1 * -1.5] * 2
    stressed = ph.cell_sums(per_seed, regime="stressed")
    assert stressed.n.tolist() == [3, 3]
    quiet_inst = ph.cell_sums(per_seed, cls="institutional", regime="quiet")
    assert quiet_inst.n.tolist() == [1, 1]
    none = ph.cell_sums(per_seed, cls="maker")
    assert none.n.tolist() == [0, 0]


def test_cell_report_point_estimates_and_degenerate_intervals() -> None:
    per_seed = two_seeds(3)
    base = ph.cell_sums(per_seed)
    r = ph.cell_report(ph.cell_sums(per_seed, cls="noise"), base, n_resamples=200)
    assert r["fills"] == 4 and r["shares"] == 6
    assert r["share_of_fills"]["estimate"] == pytest.approx(2 / 6)
    assert r["spread"]["estimate"] == pytest.approx((2 * 1 + 1 * 1.5) / 3)
    assert r["adverse"]["estimate"] == pytest.approx((2 * -1 + 1 * -1.5) / 3)
    assert r["total"]["estimate"] == pytest.approx(
        r["spread"]["estimate"] + r["adverse"]["estimate"]
    )
    # two identical seeds: every resample gives the same ratio
    assert r["spread"]["low"] == pytest.approx(r["spread"]["estimate"])
    assert r["spread"]["high"] == pytest.approx(r["spread"]["estimate"])


def test_cell_report_empty_cell_is_reported_as_empty_not_a_number() -> None:
    per_seed = two_seeds(3)
    base = ph.cell_sums(per_seed)
    r = ph.cell_report(ph.cell_sums(per_seed, cls="maker"), base, n_resamples=50)
    assert r["fills"] == 0 and r["shares"] == 0
    assert r["spread"] is None and r["adverse"] is None and r["total"] is None
    assert r["share_of_fills"]["estimate"] == 0.0


def test_bootstrap_uses_the_project_seed_and_resample_count() -> None:
    rng_values = np.array([1.0, 2.0, 3.0, 4.0])
    den = np.ones(4)
    got = ph.ratio_ci(rng_values, den)
    ref = pm.pooled_ratio_ci(rng_values, den)
    assert (got["estimate"], got["low"], got["high"]) == (ref.estimate, ref.low, ref.high)
    assert ph.pm.BOOTSTRAP_SEED == 20261113 and ph.pm.BOOTSTRAP_RESAMPLES == 10_000


def test_sweep_share_by_width() -> None:
    per_seed = two_seeds(4)
    r = ph.sweep_report(per_seed, n_resamples=100)
    assert r["fills"] == 10
    assert r["same_account"]["estimate"] == pytest.approx(3 / 5)
    assert r["same_side"]["estimate"] == pytest.approx(4 / 5)


def test_stressed_share_of_fills() -> None:
    per_seed = two_seeds(3)
    r = ph.stressed_share(per_seed, n_resamples=100)
    assert r["estimate"] == pytest.approx(3 / 6)


# --------------------------------------------------------------------------------------
# Gap quantiles
# --------------------------------------------------------------------------------------


def test_gap_quantiles_estimate_is_exact_and_interval_brackets_it() -> None:
    per_seed = two_seeds(3)  # gaps 1, 1.5, 1.5, 2, 1, 1 per seed
    r = ph.gap_quantiles(per_seed, n_resamples=200)
    assert r["fills"] == 12
    q = {x["q"]: x for x in r["quantiles"]}
    assert sorted(q) == [25, 50, 75, 90]
    all_gaps = np.tile([1, 1.5, 1.5, 2, 1, 1], 2)
    for p in (25, 50, 75, 90):
        assert q[p]["estimate"] == pytest.approx(
            float(np.quantile(all_gaps, p / 100, method="inverted_cdf"))
        )
        tol = 0.01 * q[p]["estimate"]
        assert q[p]["low"] <= q[p]["estimate"] + tol
        assert q[p]["high"] >= q[p]["estimate"] - tol


def test_gap_quantiles_handle_large_and_zero_gaps() -> None:
    a = maker_fills()[3]
    wide = ph.MakerFills(**{**a.__dict__, "gap": np.array([0.0, 0.5, 40.0, 80.0, 250.0, 900.0])})
    r = ph.gap_quantiles([wide, wide, wide], n_resamples=100)
    q = {x["q"]: x for x in r["quantiles"]}
    assert q[75]["estimate"] == pytest.approx(250.0)
    assert q[75]["low"] == pytest.approx(250.0, rel=0.01)
    assert q[75]["high"] == pytest.approx(250.0, rel=0.01)


def test_gap_quantiles_interval_varies_with_seeds() -> None:
    a = maker_fills()[3]
    b = ph.MakerFills(**{**a.__dict__, "gap": a.gap + 3.0})
    r = ph.gap_quantiles([a, b, a, b], n_resamples=300)
    med = {x["q"]: x for x in r["quantiles"]}[50]
    assert med["low"] < med["high"]


# --------------------------------------------------------------------------------------
# Cap share
# --------------------------------------------------------------------------------------


def test_cap_share_counts_steps_at_the_cap_in_the_window() -> None:
    inventory = np.zeros(12, dtype=np.int64)
    inventory[[1, 4, 5, 6]] = 100  # steps 2, 5, 6, 7 (1-based)
    inventory[8] = -100  # step 9
    # window steps 3..12: steps 5, 6, 7, 9 are at the cap -> 4 of 10
    assert ph.cap_share_of(inventory, cap=100, window=(3, 12)) == pytest.approx(0.4)


def test_cap_report_by_seat_over_seeds() -> None:
    r = ph.cap_report({0: np.array([0.0, 0.2]), 5: np.array([0.0, 0.0])}, {0: 0, 5: 5}, 50)
    assert r["0"]["lag"] == 0 and r["0"]["mean"]["estimate"] == pytest.approx(0.1)
    assert r["0"]["seeds_with_any"] == 1 and r["5"]["seeds_with_any"] == 0


# --------------------------------------------------------------------------------------
# Seed range, rendering, files
# --------------------------------------------------------------------------------------


def test_seed_range_other_than_the_attempt_block_is_refused() -> None:
    ph.check_seed_range(50_300, 50_499)
    for bad in ((50_100, 50_299), (50_300, 50_498), (1, 200), (50_500, 50_699)):
        with pytest.raises(InputError):
            ph.check_seed_range(*bad)


def test_main_refuses_other_seed_ranges(tmp_path: Path) -> None:
    assert ph.main(["--root", str(tmp_path), "--seeds", "50500-50699"]) == 2


def test_run_itself_refuses_other_seed_ranges(tmp_path: Path) -> None:
    for seeds in ([1, 2, 3], [50_300, 50_301], list(range(50_500, 50_700))):
        with pytest.raises(InputError, match="attempt-1 block"):
            ph.run(tmp_path / "data", tmp_path / "out", seeds=seeds, n_resamples=10)
    with pytest.raises(InputError):
        ph.run(tmp_path / "data", tmp_path / "out", seeds=[], n_resamples=10)
    assert not (tmp_path / "out").exists()


def write_seed(root: Path, label: str, seed: int) -> None:
    d = root / label / f"seed_{seed}"
    d.mkdir(parents=True)
    meta = {**meta_for(seed), "config_hash": "x", "git_commit": "y"}
    (d / "run_meta.json").write_text(json.dumps(meta), encoding="utf-8")
    header = "step,fundamental,regime,best_bid,best_ask,mid,spread,reference_price,"
    header += "bid_depth,ask_depth,trades,volume,pre_arrival_ref\n"
    lines = [header]
    for t in range(5):
        lines.append(f"{t + 1},{FUND[t]},{REGIME[t]},99,103,101,4,{REF[t]},20,20,1,1,{REF[t]}\n")
    (d / "market.csv").write_text("".join(lines), encoding="utf-8")
    tl = ["step,seq,price,qty,aggressor,resting_agent,incoming_agent\n"]
    for i, (step, price, qty, aggr, resting, incoming) in enumerate(ROWS):
        tl.append(f"{step},{i + 1},{price},{qty},{aggr},{resting},{incoming}\n")
    (d / "trades.csv").write_text("".join(tl), encoding="utf-8")
    al = ["step,agent,inventory,cash,pnl_mid,pnl_fund,volume,fills\n"]
    for t in range(5):
        for a in range(5):
            inv = 100 if (a == 1 and t >= 2) else 0
            al.append(f"{t + 1},{a},{inv},0,0,0,0,0\n")
    (d / "agents.csv").write_text("".join(al), encoding="utf-8")


def test_end_to_end_writes_markdown_and_json(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(ph, "SEED_RANGE", (1, 3))  # a small block stands in for 50,300-50,499
    root = tmp_path / "data"
    for seed in (1, 2, 3):
        write_seed(root, "H", seed)
    out = tmp_path / "out"
    result = ph.run(
        root,
        out,
        seeds=[1, 2, 3],
        labels=("H",),
        widths=(1, 2),
        cap_window=(2, 5),
        n_resamples=100,
    )
    md = (out / "posthoc.md").read_text(encoding="utf-8")
    js = json.loads((out / "posthoc.json").read_text(encoding="utf-8"))
    assert js["seeds"] == [1, 2, 3]
    assert "informed_lag0" in md and "stressed" in md
    w1 = js["a"]["1"]["noise"]
    assert w1["fills"] == 6  # 2 noise fills x 3 seeds
    assert js["c"]["2"]["fills"] == 15
    # seat 1 (informed lag 0) is at the cap at steps 3, 4, 5 of the window 2..5: 3 of 4
    assert js["e"]["1"]["mean"]["estimate"] == pytest.approx(0.75)
    assert result["e"]["1"]["lag"] == 0
    # no verdict words
    for word in ("PASS", "FAIL", "holds", "fails"):
        assert re.search(rf"{word}", md) is None


def test_estimates_are_finite_numbers_in_json(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(ph, "SEED_RANGE", (1, 2))
    root = tmp_path / "data"
    for seed in (1, 2):
        write_seed(root, "H", seed)
    out = tmp_path / "out"
    ph.run(root, out, seeds=[1, 2], labels=("H",), widths=(1, 2), cap_window=(2, 5), n_resamples=50)
    js = json.loads((out / "posthoc.json").read_text(encoding="utf-8"))
    est = js["a"]["1"]["all"]["total"]["estimate"]
    assert math.isfinite(est)
    assert est == pytest.approx(-1 / 11)


def test_a_rotation_must_hold_its_own_seat_order(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(ph, "SEED_RANGE", (1, 2))
    root = tmp_path / "data"
    for label in ("H", "H-r1"):  # H-r1 is a copy of H under the rotation's name
        for seed in (1, 2):
            write_seed(root, label, seed)
    kw = {"seeds": [1, 2], "labels": ("H", "H-r1"), "widths": (1, 2), "cap_window": (2, 5),
          "n_resamples": 50}  # fmt: skip
    with pytest.raises(InputError, match="maker widths"):
        ph.run(root, tmp_path / "out", **kw)
    for seed in (1, 2):  # the real rotation: the wider maker sits first
        path = root / "H-r1" / f"seed_{seed}" / "run_meta.json"
        meta = json.loads(path.read_text(encoding="utf-8"))
        seats = meta["config"]["seats"]
        seats[2], seats[3] = seats[3], seats[2]
        path.write_text(json.dumps(meta), encoding="utf-8")
    ph.run(root, tmp_path / "out", **kw)
