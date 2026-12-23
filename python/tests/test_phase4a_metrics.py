"""Tests for equilibrium_analysis.phase4a_metrics. Every expected number is worked by hand.

World (T = 5, opening price 100): V_1..V_5 = 101, 99, 102, 100, 103, so v = [100, 101, 99, 102,
100, 103]. reference_price at the end of steps 1..5 = 100.5, 100, 101, 102, 101.
Agent 1 ("A") fills: step 1 sold 2 at 100 (resting); step 2 bought 3 at 98 (resting); step 4
bought 1 at 101 (incoming). Inventory after steps 1..5 = -2, +1, +1, +2, +2.
"""

from __future__ import annotations

import math

import numpy as np
import pytest

from equilibrium_analysis import phase4a_metrics as pm
from equilibrium_analysis.phase3_sanity import Trades

OPENING = 100.0
V = np.array([100.0, 101.0, 99.0, 102.0, 100.0, 103.0])
REF = np.array([100.5, 100.0, 101.0, 102.0, 101.0])
A = 1
Q = np.array([-2.0, 1.0, 1.0, 2.0, 2.0])


def world_trades() -> Trades:
    rows = [
        (1, 100, 2, "buy", A, 9),  # aggressor buys, A resting: A sold
        (2, 98, 3, "sell", A, 9),  # aggressor sells, A resting: A bought
        (4, 101, 1, "buy", 7, A),  # A incoming buy: A bought
        (3, 105, 4, "buy", 7, 9),  # not A's; out of step order on purpose
    ]
    return Trades.from_rows(rows)


def a_fills() -> pm.Fills:
    return pm.agent_fills(world_trades(), A)


def test_agent_fills_signs_and_order() -> None:
    f = a_fills()
    assert f.step.tolist() == [1, 2, 4]
    assert f.price.tolist() == [100.0, 98.0, 101.0]
    assert f.qty.tolist() == [2.0, 3.0, 1.0]
    assert f.sign.tolist() == [-1.0, 1.0, 1.0]
    # agent 9 is incoming in steps 1 (buy), 2 (sell), 3 (buy); sorted by step
    g = pm.agent_fills(world_trades(), 9)
    assert g.step.tolist() == [1, 2, 3]
    assert g.sign.tolist() == [1.0, -1.0, 1.0]


def test_v_path() -> None:
    assert pm.v_path(100.0, np.array([101.0, 99.0])).tolist() == [100.0, 101.0, 99.0]


def test_edge_hand_computed() -> None:
    # -1*2*(101-100) + 1*3*(99-98) + 1*1*(100-101) = -2 + 3 - 1
    assert pm.edge(a_fills(), V) == 0.0
    b = pm.agent_fills(world_trades(), 7)  # resting in steps 3 and 4, aggressor buys: 7 sold
    assert b.step.tolist() == [3, 4]
    assert b.sign.tolist() == [-1.0, -1.0]
    # step 3: -1*4*(102-105) = 12 ; step 4: -1*1*(100-101) = 1
    assert pm.edge(b, V) == 13.0


def test_inventory_term_hand_computed() -> None:
    # q0=0: 0*(101-100) + (-2)(99-101) + 1(102-99) + 1(100-102) + 2(103-100) = 0+4+3-2+6
    assert pm.inventory_term(Q, V) == 11.0


def test_terminal_pnl_identity_edge_plus_inventory() -> None:
    f = a_fills()
    # -1*2*(103-100) + 3*(103-98) + 1*(103-101) = -6 + 15 + 2
    assert pm.terminal_pnl_from_fills(f, V) == 11.0
    assert pm.edge(f, V) + pm.inventory_term(Q, V) == 11.0
    # cash = 200 - 294 - 101 = -195; cash + q_T V_T = -195 + 2*103
    assert -195 + 2 * 103 == 11


def test_markout_hand_computed() -> None:
    m1 = pm.markout_parts(a_fills(), V, 1)
    assert (m1.num, m1.den, m1.dropped_fills, m1.dropped_qty) == (16.0, 6.0, 0, 0.0)
    assert m1.value == pytest.approx(16.0 / 6.0)
    # step 1: -1*2*(V_2-100) = 2 ; step 2: 3*(V_3-98) = 12 ; step 4: 1*(V_5-101) = 2
    m2 = pm.markout_parts(a_fills(), V, 2)  # the step-4 fill has 4 + 2 > 5: dropped, counted
    assert (m2.num, m2.den, m2.dropped_fills, m2.dropped_qty) == (2.0, 5.0, 1, 1.0)
    # step 1: -2*(V_3-100) = -4 ; step 2: 3*(V_4-98) = 6
    m0 = pm.markout_parts(a_fills(), V, 0)
    assert (m0.num, m0.den) == (0.0, 6.0)  # h = 0 is the edge
    assert m0.num == pm.edge(a_fills(), V)
    m5 = pm.markout_parts(a_fills(), V, 5)  # every fill censored
    assert (m5.num, m5.den, m5.dropped_fills, m5.dropped_qty) == (0.0, 0.0, 3, 6.0)
    assert math.isnan(m5.value)
    with pytest.raises(ValueError):
        pm.markout_parts(a_fills(), V, -1)


def test_censoring_boundary_is_inclusive() -> None:
    # step 4 with h = 1: t + h = 5 = T, kept
    assert pm.markout_parts(a_fills(), V, 1).dropped_fills == 0


def test_post_fill_move_hand_computed() -> None:
    total, dropped = pm.post_fill_move(a_fills(), V, 1)
    # -1*2*(99-101) + 3*(102-99) + 1*(103-100) = 4 + 9 + 3
    assert (total, dropped) == (16.0, 0)
    total, dropped = pm.post_fill_move(a_fills(), V, 2)
    # -1*2*(102-101) + 3*(100-99); the step-4 fill is dropped
    assert (total, dropped) == (1.0, 1)


def test_reference_markout_hand_computed() -> None:
    r = pm.ref_markout_parts(a_fills(), REF, 2)
    # step 1: -1*2*(ref_3 - 100) = -2 ; step 2: 3*(ref_4 - 98) = 12 ; step 4 dropped
    assert (r.num, r.den, r.dropped_fills) == (10.0, 5.0, 1)
    r1 = pm.ref_markout_parts(a_fills(), REF, 1)
    # step 1: -2*(100-100) = 0 ; step 2: 3*(101-98) = 9 ; step 4: 1*(101-101) = 0
    assert (r1.num, r1.den, r1.dropped_fills) == (9.0, 6.0, 0)


def test_decomposition_hand_computed() -> None:
    d = pm.decomposition_parts(a_fills(), V, REF, OPENING)
    # c_1 = opening 100, c_2 = ref_1 = 100.5, c_4 = ref_3 = 101
    # spread s q (c - p): -2*(100-100) + 3*(100.5-98) + 1*(101-101) = 7.5
    # adverse s q (V - c): -2*(101-100) + 3*(99-100.5) + 1*(100-101) = -2 - 4.5 - 1 = -7.5
    assert (d.spread, d.adverse, d.den) == (7.5, -7.5, 6.0)
    assert d.spread + d.adverse == pm.edge(a_fills(), V)


def test_empty_fills_are_zero_not_error() -> None:
    f = pm.agent_fills(world_trades(), 42)
    assert pm.edge(f, V) == 0.0
    m = pm.markout_parts(f, V, 1)
    assert (m.num, m.den, m.dropped_fills) == (0.0, 0.0, 0)
    assert pm.post_fill_move(f, V, 1) == (0.0, 0)
    d = pm.decomposition_parts(f, V, REF, OPENING)
    assert (d.spread, d.adverse, d.den) == (0.0, 0.0, 0.0)


def test_step_outside_run_is_an_error() -> None:
    bad = Trades.from_rows([(6, 100, 1, "buy", A, 9)])
    with pytest.raises(ValueError):
        pm.markout_parts(pm.agent_fills(bad, A), V, 0)


# --------------------------------------------------------------------------------------
# Accounting tolerance
# --------------------------------------------------------------------------------------


def test_acct_tolerance_formula() -> None:
    # 1e-6 * max(1, |cash| + |qV| + |E| + |H|)
    assert pm.acct_tolerance(-195.0, 206.0, 0.0, 11.0) == pytest.approx(1e-6 * 412.0)
    assert pm.acct_tolerance(0.0, 0.0, 0.0, 0.0) == pytest.approx(1e-6)  # the max(1, .) floor


def test_acct_account_ok() -> None:
    assert pm.acct_account_ok(11.0, 11.0 + 4e-4, -195.0, 206.0, 0.0, 11.0)  # 4e-4 <= 4.12e-4
    assert not pm.acct_account_ok(11.0, 11.0 + 5e-4, -195.0, 206.0, 0.0, 11.0)
    assert pm.acct_account_ok(0.0, 0.0, 0.0, 0.0, 0.0, 0.0)
    assert not pm.acct_account_ok(0.0, 2e-6, 0.0, 0.0, 0.0, 0.0)  # floor 1e-6


def test_acct_sum_ok() -> None:
    assert pm.acct_sum_ok(np.array([3.0, -3.0, 1e-7]), np.array([100.0, 200.0, 0.0]))
    assert not pm.acct_sum_ok(np.array([1.0, -0.9996]), np.array([100.0, 200.0]))  # 4e-4 > 3e-4
    assert pm.acct_sum_ok(np.array([5e-7]), np.array([0.0]))  # floor 1e-6
    assert not pm.acct_sum_ok(np.array([5e-6]), np.array([0.0]))


def _row(agent: int, cash: float, inv: int, pnl: float, e: float, h: float) -> dict:
    return {
        "agent": agent,
        "final_cash": cash,
        "final_inventory": inv,
        "final_pnl_fund": pnl,
        "edge_fund": e,
        "inventory_fund": h,
    }


def test_acct_problems_summary_rows() -> None:
    ok = [_row(0, 195.0, -2, -11.0, -0.0, -11.0), _row(1, -195.0, 2, 11.0, 0.0, 11.0)]
    assert pm.acct_problems_summary(ok, seed=1) == []
    bad_identity = [_row(0, 195.0, -2, -11.0, 0.0, -11.0), _row(1, -195.0, 2, 11.0, 1.0, 11.0)]
    problems = pm.acct_problems_summary(bad_identity, seed=1)
    assert any("edge_fund + inventory_fund" in p for p in problems)
    assert any("sum of edge_fund" in p for p in problems)
    assert not any("sum of inventory_fund" in p for p in problems)
    bad_h = [_row(0, 195.0, -2, -11.0, 0.0, -11.0), _row(1, -195.0, 2, 11.0, 0.0, 12.0)]
    assert any("sum of inventory_fund" in p for p in pm.acct_problems_summary(bad_h, seed=1))


def test_acct_problems_full_python_edge_and_terminal() -> None:
    f = a_fills()
    e, h = pm.edge(f, V), pm.inventory_term(Q, V)

    def run(pnl: float, runner_edge: float) -> list[str]:
        return pm.acct_problems_full(
            f,
            V,
            Q,
            final_cash=-195.0,
            final_pnl_fund=pnl,
            runner_edge=runner_edge,
            runner_inventory=h,
            label="A",
        )

    assert run(11.0, e) == []
    assert any("runner edge_fund" in p for p in run(11.0, e + 1.0))
    assert any("final_pnl_fund" in p for p in run(12.0, e))


# --------------------------------------------------------------------------------------
# Bootstrap
# --------------------------------------------------------------------------------------


def manual_indices(n: int, resamples: int) -> list[np.ndarray]:
    rng = np.random.default_rng(20261113)
    return [rng.integers(0, n, size=n) for _ in range(resamples)]


def test_bonferroni_level() -> None:
    assert pm.bonferroni_level(1) == pytest.approx(0.95)
    assert pm.bonferroni_level(4) == pytest.approx(1 - 0.05 / 4)
    with pytest.raises(ValueError):
        pm.bonferroni_level(0)


def test_ratio_of_sums() -> None:
    assert pm.ratio_of_sums(np.array([1.0, 3.0]), np.array([2.0, 2.0])) == 1.0
    assert math.isnan(pm.ratio_of_sums(np.array([1.0]), np.array([0.0])))


def test_pooled_ratio_ci_matches_manual_resampling() -> None:
    num = np.array([1.0, 2.0, 6.0, -1.0, 4.0, 3.0])
    den = np.array([1.0, 2.0, 2.0, 1.0, 4.0, 2.0])
    res = pm.pooled_ratio_ci(num, den, n_resamples=200)
    vals = [num[i].sum() / den[i].sum() for i in manual_indices(6, 200)]
    low, high = np.quantile(vals, [0.025, 0.975])
    assert res.estimate == pytest.approx(15.0 / 12.0)  # ratio of sums, not mean of ratios
    assert (res.low, res.high) == pytest.approx((low, high))
    assert res.dropped == 0 and not res.unevaluable and res.n_resamples == 200


def test_ratio_difference_uses_same_resampled_indices() -> None:
    na = np.array([1.0, 2.0, 6.0, 1.0, 4.0])
    da = np.array([1.0, 2.0, 2.0, 1.0, 4.0])
    nb = np.array([2.0, 2.0, 1.0, 5.0, 1.0])
    db = np.array([1.0, 3.0, 2.0, 2.0, 2.0])
    res = pm.pooled_ratio_diff_ci(na, da, nb, db, n_resamples=150)
    vals = [na[i].sum() / da[i].sum() - nb[i].sum() / db[i].sum() for i in manual_indices(5, 150)]
    assert res.estimate == pytest.approx(14.0 / 10.0 - 11.0 / 10.0)
    assert (res.low, res.high) == pytest.approx(tuple(np.quantile(vals, [0.025, 0.975])))


def test_bonferroni_level_in_interval() -> None:
    x = np.arange(10.0)
    wide = pm.mean_ci(x, level=pm.bonferroni_level(4), n_resamples=300)
    narrow = pm.mean_ci(x, n_resamples=300)
    vals = [x[i].mean() for i in manual_indices(10, 300)]
    low, high = np.quantile(vals, [0.05 / 8, 1 - 0.05 / 8])
    assert (wide.low, wide.high) == pytest.approx((low, high))
    assert wide.low <= narrow.low and wide.high >= narrow.high
    assert wide.level == pytest.approx(1 - 0.05 / 4)


def test_mean_diff_ci_paired() -> None:
    a = np.array([3.0, 5.0, 4.0, 8.0])
    b = np.array([1.0, 4.0, 4.0, 5.0])
    res = pm.mean_diff_ci(a, b, n_resamples=100)
    vals = [(a[i] - b[i]).mean() for i in manual_indices(4, 100)]
    assert res.estimate == pytest.approx(1.5)
    assert (res.low, res.high) == pytest.approx(tuple(np.quantile(vals, [0.025, 0.975])))


def test_zero_volume_resample_dropped_and_counted() -> None:
    # one of two seeds has zero denominator: resamples drawing only it are undefined
    num = np.array([2.0, 0.0])
    den = np.array([4.0, 0.0])
    expected_dropped = sum(1 for i in manual_indices(2, 400) if den[i].sum() == 0.0)
    assert expected_dropped > 4  # about a quarter
    res = pm.pooled_ratio_ci(num, den, n_resamples=400, max_dropped_fraction=0.5)
    assert res.dropped == expected_dropped
    assert not res.unevaluable
    assert res.estimate == 0.5
    assert res.low == pytest.approx(0.5) and res.high == pytest.approx(0.5)
    # default rule: more than 1% dropped is unevaluable
    strict = pm.pooled_ratio_ci(num, den, n_resamples=400)
    assert strict.unevaluable and strict.dropped == expected_dropped
    assert math.isnan(strict.low) and math.isnan(strict.high)


def test_no_drop_is_evaluable() -> None:
    res = pm.pooled_ratio_ci(np.array([1.0, 1.0]), np.array([2.0, 2.0]), n_resamples=50)
    assert res.dropped == 0 and not res.unevaluable


def test_estimate_undefined_is_unevaluable() -> None:
    res = pm.pooled_ratio_ci(np.zeros(5), np.zeros(5), n_resamples=20)
    assert res.unevaluable
    assert res.dropped == 20


def test_bootstrap_input_checks() -> None:
    with pytest.raises(ValueError):
        pm.mean_ci(np.array([1.0]), n_resamples=10)
    with pytest.raises(ValueError):
        pm.pooled_ratio_ci(np.ones(3), np.ones(4), n_resamples=10)
    with pytest.raises(ValueError):
        pm.mean_ci(np.ones(3), level=1.0, n_resamples=10)
    with pytest.raises(ValueError):
        pm.mean_ci(np.array([1.0, np.nan]), n_resamples=10)


def test_default_resamples_and_seed_constants() -> None:
    assert pm.BOOTSTRAP_SEED == 20261113
    assert pm.BOOTSTRAP_RESAMPLES == 10_000


@pytest.mark.parametrize("bad", [math.inf, -math.inf, math.nan])
def test_acct_checks_fail_on_nonfinite_values(bad) -> None:
    # inf <= inf is true: an infinite tolerance must not pass anything
    assert not pm.acct_account_ok(bad, bad, 0.0, bad, 0.0, 0.0)
    assert not pm.acct_account_ok(bad, 0.0, 0.0, 0.0, bad, 0.0)
    assert not pm.acct_sum_ok(np.array([bad, 0.0]), np.array([abs(bad), 0.0]))
    assert not pm.acct_sum_ok(np.array([0.0, 0.0]), np.array([abs(bad), 0.0]))
    row = {"agent": 1, "final_cash": 0.0, "final_pnl_fund": 0.0, "edge_fund": bad,
           "inventory_fund": 0.0}  # fmt: skip
    assert pm.acct_problems_summary([row], seed=1)


META = {"seats": [{"agent": 1}, {"agent": 2}]}  # accounts 0, 1, 2


def test_account_set_is_one_row_for_each_account() -> None:
    rows = [{"agent": 2.0}, {"agent": 0.0}, {"agent": 1.0}]
    assert pm.account_set_problem(rows, META) is None


@pytest.mark.parametrize(
    "agents", [[1, 2], [0, 1], [0, 1, 1, 2], [0, 1, 3], [0, 1, 1.5], [0, 1, 2, 3], []]
)
def test_account_set_problem_names_missing_extra_and_repeated_accounts(agents) -> None:
    problem = pm.account_set_problem([{"agent": float(a)} for a in agents], META)
    assert problem is not None and "0..2" in problem


def test_account_set_problem_without_a_seat_list() -> None:
    assert "seats" in pm.account_set_problem([{"agent": 0.0}], {})


@pytest.mark.parametrize("bad", [math.inf, -math.inf])
def test_cluster_bootstrap_with_an_infinite_statistic_is_unevaluable(bad) -> None:
    b = pm.cluster_bootstrap([[1.0, 2.0, 3.0]], lambda x: bad, n_resamples=50)
    assert b.unevaluable and math.isnan(b.low) and math.isnan(b.high)
    # finite estimate, infinite resamples only
    b = pm.cluster_bootstrap(
        [[1.0, 2.0, 3.0]],
        lambda x: bad if len(set(x.tolist())) == 1 else float(x.mean()),
        n_resamples=1_000,
    )
    assert b.unevaluable
