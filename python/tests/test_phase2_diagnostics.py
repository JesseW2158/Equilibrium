"""Tests for equilibrium_analysis.phase2_diagnostics (synthetic run directories only)."""

import json
from pathlib import Path

import numpy as np
import pytest

from equilibrium_analysis import phase2_diagnostics as pd_

OPEN = 100.0


def write_seed(
    root: Path,
    seed: int,
    q,
    v,
    ref,
    *,
    pnl_fund_delta: float | None = None,
    opening: float = OPEN,
) -> None:
    """Write one seed: noise account 0 mirrors maker account 1.

    pnl_mid_T is 7.0 for the maker; pnl_fund_T = pnl_mid_T + q_T (V_T - ref_T) unless
    ``pnl_fund_delta`` overrides the difference.
    """
    q = np.asarray(q, dtype=np.int64)
    v = np.asarray(v, dtype=float)
    ref = np.asarray(ref, dtype=float)
    n = len(q)
    directory = root / f"seed_{seed}"
    directory.mkdir(parents=True)
    meta = {
        "seed": seed,
        "steps_requested": n,
        "steps_completed": n,
        "status": "running",
        "config": {"market": {"opening_price_ticks": opening}, "seats": [{}]},
        "config_hash": "h",
        "git_commit": "c",
        "seats": [{"agent": 1, "type": "fixed_spread_maker"}],
        "stats": {
            "trades": 1,
            "rejected_orders": 0,
            "rejected_cancels": 0,
            "maker_marketable": 0,
        },
    }
    (directory / "run_meta.json").write_text(json.dumps(meta), encoding="utf-8")
    header = (
        "step,fundamental,regime,best_bid,best_ask,mid,spread,reference_price,"
        "bid_depth,ask_depth,trades,volume,pre_arrival_ref"
    )
    lines = [header]
    for t in range(n):
        r = float(ref[t])
        lines.append(f"{t + 1},{float(v[t])!r},quiet,99,101,100,2,{r!r},1,1,1,1,{r!r}")
    (directory / "market.csv").write_text("\n".join(lines) + "\n", encoding="utf-8")
    gap = float(q[-1] * (v[-1] - ref[-1])) if pnl_fund_delta is None else pnl_fund_delta
    lines = ["step,agent,inventory,cash,pnl_mid,pnl_fund,volume,fills"]
    for t in range(n):
        last = t == n - 1
        pm = 7.0 if last else 0.0
        pf = pm + gap if last else 0.0
        lines.append(f"{t + 1},0,{-q[t]},0,{-pm!r},{-pf!r},0,0")
        lines.append(f"{t + 1},1,{q[t]},0,{pm!r},{pf!r},0,0")
    (directory / "agents.csv").write_text("\n".join(lines) + "\n", encoding="utf-8")


def rng_series(n=60, seed=0):
    return np.random.default_rng(seed).integers(-5, 6, size=n)


def load(root: Path):
    return pd_.load_batch(root)


def row(rows, id_):
    found = [r for r in rows if r.id == id_]
    assert len(found) == 1
    return found[0]


# ---- D1 ------------------------------------------------------------------------------


def test_d1_identity_passes_and_fails(tmp_path):
    # 3 steps: q_T = 2, V_T = 105, ref_T = 101 -> pnl_fund - pnl_mid = 2 * 4 = 8.
    root = tmp_path / "b"
    write_seed(root, 1, [0, 1, 2], [100, 103, 105], [100, 101, 101])
    write_seed(root, 2, [0, 1, 2], [100, 103, 105], [100, 101, 101], pnl_fund_delta=9.0)
    seeds = load(root)
    failures, worst = pd_.d1_identity(seeds, 1)
    assert failures == [2]
    # seed 2: |9 - 8| = 1 against 1e-6 * max(1, 16) = 1.6e-5 -> relative 1/16.
    assert worst == pytest.approx(1.0 / 16.0)


def test_d1_all_pass(tmp_path):
    root = tmp_path / "b"
    write_seed(root, 1, [0, 1, 2], [100, 103, 105], [100, 101, 101])
    failures, worst = pd_.d1_identity(load(root), 1)
    assert failures == []
    assert worst == pytest.approx(0.0, abs=1e-9)


# ---- D2, D3 --------------------------------------------------------------------------


def test_d2_d3_hand_computed(tmp_path):
    root = tmp_path / "b"
    # seed 1: q_T=2, V_T=105, ref_T=101, V_0=ref_0=100 -> D2 = 2*5 = 10, D3 = -2*1 = -2
    write_seed(root, 1, [0, 1, 2], [100, 103, 105], [100, 101, 101])
    # seed 2: q_T=-3, V_T=98, ref_T=104 -> D2 = -3*(-2) = 6, D3 = 3*4 = 12
    write_seed(root, 2, [0, -1, -3], [100, 99, 98], [100, 102, 104])
    seeds = load(root)
    d2, d3, gap = pd_.terminal_terms(seeds, 1)
    assert d2.tolist() == [10.0, 6.0]
    assert d3.tolist() == [-2.0, 12.0]
    # gaps: 2*(105-101) = 8 ; -3*(98-104) = 18
    assert gap.tolist() == [8.0, 18.0]


def test_opening_price_used(tmp_path):
    root = tmp_path / "b"
    write_seed(root, 1, [0, 1, 2], [100, 103, 105], [100, 101, 101], opening=95.0)
    d2, d3, _ = pd_.terminal_terms(load(root), 1)
    assert d2.tolist() == [2 * (105 - 95.0)]
    assert d3.tolist() == [-2 * (101 - 95.0)]


# ---- lag alignment -------------------------------------------------------------------


def lagged_batch(tmp_path, ref_from):
    """Three seeds. ref changes are built from q so exactly one lag relation holds."""
    root = tmp_path / "b"
    for s in (1, 2, 3):
        q = rng_series(60, s)
        v = np.full(60, 100.0)
        dq = np.diff(q, prepend=q[0])  # dq[t] = q_t - q_{t-1}, index shifted by array position
        dref = ref_from(q, dq)
        ref = 100.0 + np.cumsum(dref)
        write_seed(root, s, q, v, ref)
    return load(root)


def test_d7_aligned_d6_d0_not(tmp_path):
    # Delta ref_t = Delta q_{t-1}: array index t has dref[t] = dq[t-1].
    def f(q, dq):
        out = np.zeros(len(q))
        out[2:] = dq[1:-1]
        return out

    seeds = lagged_batch(tmp_path, f)
    d7 = pd_.per_seed_corr(seeds, 1, "D7")
    assert np.all(d7 > 0.999)
    # q_{t-2} is correlated with dq_{t-1} only weakly at best: far from 1
    assert np.all(np.abs(pd_.per_seed_corr(seeds, 1, "D6")) < 0.9)


def test_d6_aligned(tmp_path):
    # Delta ref_t = q_{t-2}
    def f(q, dq):
        out = np.zeros(len(q))
        out[2:] = q[:-2]
        return out

    seeds = lagged_batch(tmp_path, f)
    assert np.all(pd_.per_seed_corr(seeds, 1, "D6") > 0.999)
    assert np.all(np.abs(pd_.per_seed_corr(seeds, 1, "D0")) < 0.9)


def test_d0_aligned(tmp_path):
    # Delta ref_t = q_{t-1}
    def f(q, dq):
        out = np.zeros(len(q))
        out[1:] = q[:-1]
        return out

    seeds = lagged_batch(tmp_path, f)
    assert np.all(pd_.per_seed_corr(seeds, 1, "D0") > 0.999)
    assert np.all(np.abs(pd_.per_seed_corr(seeds, 1, "D6")) < 0.9)


def test_d4_aligned(tmp_path):
    # V_t = V_{t-1} + dq_t exactly -> corr(dq_t, dV_t) = 1
    root = tmp_path / "b"
    for s in (1, 2):
        q = rng_series(60, s)
        v = 100.0 + (q - q[0])
        write_seed(root, s, q, v, np.full(60, 100.0))
    d4 = pd_.per_seed_corr(load(root), 1, "D4")
    assert np.all(d4 > 0.999)


def test_d4_lag_misaligned_is_not_one(tmp_path):
    root = tmp_path / "b"
    q = rng_series(60, 5)
    dv = np.zeros(60)
    dv[1:-1] = np.diff(q)[1:]  # dV_t = dq_{t+1}
    write_seed(root, 1, q, 100.0 + np.cumsum(dv), np.full(60, 100.0))
    assert abs(pd_.per_seed_corr(load(root), 1, "D4")[0]) < 0.9


# ---- exclusion -----------------------------------------------------------------------


def test_zero_variance_seed_excluded(tmp_path):
    root = tmp_path / "b"
    write_seed(root, 1, rng_series(60, 1), np.full(60, 100.0), 100 + rng_series(60, 2))
    write_seed(root, 2, np.zeros(60), np.full(60, 100.0), 100 + rng_series(60, 3))
    write_seed(root, 3, rng_series(60, 4), np.full(60, 100.0), 100 + rng_series(60, 5))
    seeds = load(root)
    corr = pd_.per_seed_corr(seeds, 1, "D0")
    assert np.isnan(corr[1]) and np.isfinite(corr[[0, 2]]).all()
    rows = pd_.run(seeds, 1, n_resamples=100)
    r0 = row(rows, "D0")
    assert r0.excluded == 1
    # constant V: D4 undefined in every seed -> nothing to estimate, no filled-in value
    r4 = row(rows, "D4")
    assert r4.excluded == 3
    assert r4.estimate is None
    assert r4.result == "NOT as expected"


# ---- run / render --------------------------------------------------------------------


def test_run_rows_and_results(tmp_path):
    root = tmp_path / "b"
    for s in range(1, 6):
        write_seed(
            root,
            s,
            rng_series(60, s),
            np.full(60, 100.0) + rng_series(60, s + 9) * 0.0,
            100 + np.cumsum(rng_series(60, s + 20) * 0.1),
        )
    rows = pd_.run(load(root), 1, n_resamples=200)
    assert [r.id for r in rows] == ["D0", "D1", "D2", "D3", "D4", "D5", "D6", "D7"]
    assert row(rows, "D5").result == "report only"
    assert row(rows, "D1").result == "as expected"
    text = pd_.render_text(rows)
    assert "expectation" in text and "D7" in text


# ---- CLI -----------------------------------------------------------------------------


def test_cli_malformed_exit_2(tmp_path, capsys):
    bad = tmp_path / "bad"
    (bad / "seed_1").mkdir(parents=True)
    (bad / "seed_1" / "run_meta.json").write_text("{not json", encoding="utf-8")
    assert pd_.main(["--maker", str(bad)]) == 2
    assert "error" in capsys.readouterr().err
    assert pd_.main(["--maker", str(tmp_path / "missing")]) == 2


def test_cli_ok_exit_0_and_report(tmp_path, capsys):
    root = tmp_path / "b"
    for s in range(1, 4):
        write_seed(
            root,
            s,
            rng_series(60, s),
            np.full(60, 100.0),
            100 + np.cumsum(rng_series(60, s + 20) * 0.1),
        )
    report = tmp_path / "r.md"
    assert pd_.main(["--maker", str(root), "--report", str(report)]) == 0
    assert "D7" in capsys.readouterr().out
    assert report.read_text(encoding="utf-8").startswith("# Phase 2 exit diagnostics")


def test_cli_bad_agent_exit_2(tmp_path):
    root = tmp_path / "b"
    write_seed(root, 1, rng_series(60, 1), np.full(60, 100.0), np.full(60, 100.0))
    assert pd_.main(["--maker", str(root), "--agent", "7"]) == 2


@pytest.mark.parametrize("field", ["pnl_mid", "pnl_fund"])
@pytest.mark.parametrize("bad", [float("nan"), float("inf")])
def test_d1_identity_fails_a_nonfinite_terminal_value(tmp_path, field, bad):
    root = tmp_path / "b"
    write_seed(root, 1, [0, 1, 2], [100, 103, 105], [100, 101, 101])
    seeds = load(root)
    getattr(seeds[0], field)[-1, 1] = bad
    failures, worst = pd_.d1_identity(seeds, 1)
    assert failures == [1] and worst == float("inf")
