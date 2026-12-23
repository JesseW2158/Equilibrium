"""Tests for equilibrium_analysis.phase4b_posthoc. Synthetic data only."""

from __future__ import annotations

import json
import math
from pathlib import Path

import numpy as np
import pytest

from equilibrium_analysis import phase4b_posthoc as ph
from equilibrium_analysis import seeds as seedrange

MARKET_HEADER = (
    "step,fundamental,regime,best_bid,best_ask,mid,spread,reference_price,bid_depth,"
    "ask_depth,trades,volume,pre_arrival_ref"
)
AGENTS_HEADER = "step,agent,inventory,cash,pnl_mid,pnl_fund,volume,fills"
TRADES_HEADER = "step,seq,price,qty,aggressor,resting_agent,incoming_agent"
SUMMARY_HEADER = (
    "seed,agent,final_inventory,final_cash,final_pnl_mid,final_pnl_fund,max_drawdown_fund,"
    "mean_sq_inventory,volume,fills,steps,status,edge_fund,inventory_fund"
)

# The hand case of the module docstring: W = 2, h = 2, half-life 1 (lambda 1/2), gamma 1/2,
# s = 1, beta = 1, quote_qty = 10, sigma prior 2.
PARAMS = ph.DealerParams(
    quote_qty=10,
    skew_multiplier=1.0,
    gamma=0.5,
    beta=1.0,
    horizon=2,
    ofi_window=2,
    sigma_prior=2.0,
    half_life=1.0,
)
REF = [100.0, 102.0, 101.0, 101.0, 105.0]
# (step, aggressor, qty)
HAND_TRADES = [(1, "buy", 10), (2, "sell", 30), (4, "buy", 20), (4, "sell", 10)]
# End-of-step inventory of the dealer, steps 1..5.
HAND_INV = [0, 10, 10, -20, -20]
SIGMA = [2.0, 2.0, 2.0, math.sqrt(2.5), math.sqrt(1.25)]
KAPPA = [4.0, 4.0, 4.0, 2.5, 1.25]
ABS_SHIFT = [0.0, 1.0, 4.5, 3.5, 2.5 + 1.0 / 3.0]


# --------------------------------------------------------------------------------------
# World builder
# --------------------------------------------------------------------------------------


def seat_dicts(focal: str) -> list[dict]:
    focal_cfg = (
        {
            "type": "competitive_dealer",
            "quote_qty": 10,
            "skew_multiplier": 1.0,
            "gamma": 0.5,
            "beta_ticks": 1.0,
            "horizon_steps": 2,
            "ofi_window_steps": 2,
            "sigma_prior_ticks": 2.0,
            "sigma_half_life_steps": 1.0,
        }
        if focal == "dealer"
        else {"type": "fixed_spread_maker", "half_spread_ticks": 10, "quote_qty": 10}
    )
    return [
        {"type": "informed_trader", "lag_steps": 0},
        {"type": "informed_trader", "lag_steps": 5},
        {"type": "institutional_trader"},
        focal_cfg,
        {"type": "fixed_spread_maker", "half_spread_ticks": 16, "quote_qty": 10},
    ]


FOCAL = 4  # account of the focal seat (seat index 3)


def write_seed(
    arm_dir: Path,
    seed: int,
    *,
    focal: str,
    trades: list[tuple],
    fundamental: list[float],
    ref: list[float],
    inventory: list[int],
    dealers: list[dict] | None = None,
    steps_completed: int | None = None,
) -> None:
    """trades rows: (step, price, qty, aggressor, resting, incoming)."""
    d = arm_dir / f"seed_{seed}"
    d.mkdir(parents=True, exist_ok=True)
    n = len(fundamental)
    seats = seat_dicts(focal)
    meta = {
        "seed": seed,
        "steps_requested": n,
        "steps_completed": n if steps_completed is None else steps_completed,
        "status": "running",
        "config": {"market": {"opening_price_ticks": 100}, "seats": seats},
        "config_hash": "x",
        "git_commit": "x",
        "seats": [{"agent": i + 1, "type": s["type"]} for i, s in enumerate(seats)],
        "stats": {
            "trades": len(trades),
            "rejected_orders": 0,
            "rejected_cancels": 0,
            "maker_marketable": 0,
        },
    }
    if dealers is not None:
        meta["dealers"] = dealers
    (d / "run_meta.json").write_text(json.dumps(meta), encoding="utf-8")
    m = [MARKET_HEADER]
    for t in range(1, n + 1):
        v = fundamental[t - 1]
        m.append(f"{t},{v},quiet,99,101,100,2,{ref[t - 1]},5,5,0,0,{ref[t - 1]}")
    (d / "market.csv").write_text("\n".join(m) + "\n", encoding="utf-8")
    a = [AGENTS_HEADER]
    for t in range(1, n + 1):
        for agent in range(len(seats) + 1):
            inv = inventory[t - 1] if agent == FOCAL else 0
            a.append(f"{t},{agent},{inv},0,0,0,0,0")
    (d / "agents.csv").write_text("\n".join(a) + "\n", encoding="utf-8")
    tr = [TRADES_HEADER]
    for i, (step, price, qty, aggressor, resting, incoming) in enumerate(trades, start=1):
        tr.append(f"{step},{i},{price},{qty},{aggressor},{resting},{incoming}")
    (d / "trades.csv").write_text("\n".join(tr) + "\n", encoding="utf-8")


def write_summary(arm_dir: Path, rows: list[dict]) -> None:
    arm_dir.mkdir(parents=True, exist_ok=True)
    lines = [SUMMARY_HEADER]
    for r in rows:
        lines.append(
            f"{r['seed']},{r['agent']},0,0,0,{r['edge']},0,0,{r['volume']},0,10,running,"
            f"{r['edge']},0"
        )
    (arm_dir / "summary.csv").write_text("\n".join(lines) + "\n", encoding="utf-8")


def dealer_export(**over) -> list[dict]:
    q = ph.quantile
    d = {
        "seat_index": 3,
        "agent_id": FOCAL,
        "steps_acted": 5,
        "sigma_mean": sum(SIGMA) / 5,
        "kappa_q05": q(KAPPA, 0.05),
        "kappa_q50": q(KAPPA, 0.5),
        "kappa_q95": q(KAPPA, 0.95),
        "abs_shift_q05": q(ABS_SHIFT, 0.05),
        "abs_shift_q50": q(ABS_SHIFT, 0.5),
        "abs_shift_q95": q(ABS_SHIFT, 0.95),
    }
    d.update(over)
    return [d]


def hand_rows() -> list[tuple]:
    # The dealer (account 4) is never the aggressor; the counterparties are other accounts.
    return [(s, 100, qty, side, FOCAL, 0) for s, side, qty in HAND_TRADES]


# --------------------------------------------------------------------------------------
# quantile and the replay maths
# --------------------------------------------------------------------------------------


def test_quantile_follows_the_cpp_rule():
    assert ph.quantile([], 0.5) == 0.0
    assert ph.quantile([4.0, 1.0, 3.0, 2.0], 0.5) == 2.5
    assert ph.quantile([1.0, 2.0, 3.0, 4.0, 5.0], 0.05) == pytest.approx(1.2)
    assert ph.quantile([1.0, 2.0], -3.0) == 1.0
    assert ph.quantile([1.0, 2.0], 7.0) == 2.0


def test_replay_matches_the_hand_case():
    buy, sell = ph.step_volumes(
        np.array([r[0] for r in HAND_TRADES]),
        np.array([r[1] == "buy" for r in HAND_TRADES]),
        np.array([r[2] for r in HAND_TRADES]),
        5,
    )
    rep = ph.replay_inputs(PARAMS, np.array(REF), buy, sell, np.array(HAND_INV))
    assert rep.sigma == pytest.approx(SIGMA, rel=1e-14)
    assert rep.kappa == pytest.approx(KAPPA, rel=1e-14)
    assert rep.abs_shift == pytest.approx(ABS_SHIFT, rel=1e-14)


def test_ofi_window_excludes_the_current_step_and_older_than_w():
    buy = np.zeros(8)
    sell = np.zeros(8)
    buy[3] = 10.0  # step 3
    sell[4] = 30.0  # step 4
    # W = 2: at t = 4 the window is steps 2..3; step 4's own trades never count.
    assert ph.ofi_value(buy, sell, 4, 2) == 1.0
    # at t = 5 the window is steps 3..4
    assert ph.ofi_value(buy, sell, 5, 2) == pytest.approx(-0.5)
    # at t = 6 only step 4 remains; step 3 has dropped out
    assert ph.ofi_value(buy, sell, 6, 2) == -1.0
    assert ph.ofi_value(buy, sell, 7, 2) == 0.0
    assert ph.ofi_value(buy, sell, 1, 2) == 0.0


def test_the_first_acts_use_the_prior_sigma():
    # no update before t = 3
    rep = ph.replay_inputs(PARAMS, np.array(REF), np.zeros(6), np.zeros(6), np.zeros(5))
    assert rep.sigma[:3] == [2.0, 2.0, 2.0]


def test_params_from_the_committed_config():
    cfg = ph.load_config(Path(ph.DEFAULT_CONFIG))
    seat = ph.dealer_seat(cfg)
    p = ph.params_from_seat(seat)
    assert p.sigma_prior == pytest.approx(3.1681709401025966)
    assert p.half_life == 100.0
    assert p.horizon == 10 and p.ofi_window == 10 and p.quote_qty == 10


# --------------------------------------------------------------------------------------
# replay on directories
# --------------------------------------------------------------------------------------


def make_replay_root(tmp_path: Path, **over) -> Path:
    arm = tmp_path / "D"
    write_seed(
        arm,
        7,
        focal="dealer",
        trades=hand_rows(),
        fundamental=[100.0] * 5,
        ref=REF,
        inventory=HAND_INV,
        dealers=dealer_export(**over),
    )
    return arm


def test_replay_passes_when_the_export_matches(tmp_path):
    arm = make_replay_root(tmp_path)
    res = ph.replay_arm(arm, PARAMS, config_seat=None)
    assert [r.seed for r in res] == [7]
    assert res[0].passed
    assert res[0].max_rel < 1e-12


def test_replay_fails_on_a_tampered_export_beyond_1e9(tmp_path):
    exported = dealer_export()[0]["kappa_q50"]
    arm = make_replay_root(tmp_path, kappa_q50=exported * (1.0 + 1e-8))
    res = ph.replay_arm(arm, PARAMS, config_seat=None)
    assert not res[0].passed
    assert "kappa_q50" in res[0].failed_keys


def test_replay_tolerance_is_not_loosened(tmp_path):
    exported = dealer_export()[0]["sigma_mean"]
    # 5e-10 relative is inside 1e-9
    arm = make_replay_root(tmp_path, sigma_mean=exported * (1.0 + 5e-10))
    assert ph.replay_arm(arm, PARAMS, config_seat=None)[0].passed


def test_replay_fails_when_steps_acted_differs(tmp_path):
    arm = make_replay_root(tmp_path, steps_acted=4)
    res = ph.replay_arm(arm, PARAMS, config_seat=None)
    assert not res[0].passed and "steps_acted" in res[0].failed_keys


def test_replay_fails_when_the_run_config_differs_from_the_frozen_one(tmp_path):
    arm = make_replay_root(tmp_path)
    seat = dict(seat_dicts("dealer")[3])
    seat["gamma"] = 0.25
    res = ph.replay_arm(arm, PARAMS, config_seat=seat)
    assert not res[0].passed and "config" in res[0].failed_keys


def test_replay_passes_when_the_run_config_equals_the_frozen_one(tmp_path):
    arm = make_replay_root(tmp_path)
    res = ph.replay_arm(arm, PARAMS, config_seat=seat_dicts("dealer")[3])
    assert res[0].passed


def test_replay_refuses_a_run_without_a_dealers_export(tmp_path):
    arm = tmp_path / "B10"
    write_seed(
        arm, 7, focal="maker", trades=hand_rows(), fundamental=[100.0] * 5, ref=REF,
        inventory=HAND_INV,
    )  # fmt: skip
    with pytest.raises(ph.PosthocError, match="dealers"):
        ph.replay_arm(arm, PARAMS, config_seat=None)


def test_replay_refuses_test_seeds(tmp_path):
    arm = tmp_path / "D"
    write_seed(
        arm, 1_000_001, focal="dealer", trades=hand_rows(), fundamental=[100.0] * 5, ref=REF,
        inventory=HAND_INV, dealers=dealer_export(),
    )  # fmt: skip
    with pytest.raises(seedrange.SeedRangeError):
        ph.replay_arm(arm, PARAMS, config_seat=None)


def test_plumbing_runs_in_a_temp_dir_and_deletes_it(tmp_path):
    seen: dict = {}

    def launcher(cmd: list[str]):
        out = Path(cmd[cmd.index("--out") + 1])
        seen["cmd"] = cmd
        seen["out"] = out
        for s in range(1_900, 1_903):
            write_seed(
                out, s, focal="dealer", trades=hand_rows(), fundamental=[100.0] * 5, ref=REF,
                inventory=HAND_INV, dealers=dealer_export(),
            )  # fmt: skip
        return 0, "", ""

    res = ph.replay_plumbing(
        ["runner"], Path(ph.DEFAULT_CONFIG), list(range(1_900, 1_903)), PARAMS,
        launcher=launcher, work_root=tmp_path, steps=5, check_config=False,
    )  # fmt: skip
    assert [r.seed for r in res] == [1_900, 1_901, 1_902]
    assert all(r.passed for r in res)
    assert "--seeds" in seen["cmd"] and "1900..1902" in seen["cmd"]
    assert seen["cmd"][seen["cmd"].index("--log") + 1] == "full"
    assert not seen["out"].exists()
    assert list(tmp_path.iterdir()) == []


def test_plumbing_refuses_seeds_outside_1900_1999(tmp_path):
    for bad in ([1_000], [1_899, 1_900], [51_000], [1_000_000], []):
        with pytest.raises(seedrange.SeedRangeError):
            ph.replay_plumbing(
                ["runner"], Path(ph.DEFAULT_CONFIG), bad, PARAMS,
                launcher=lambda c: (0, "", ""), work_root=tmp_path,
            )  # fmt: skip


def test_plumbing_deletes_the_dir_when_the_runner_fails(tmp_path):
    with pytest.raises(ph.PosthocError, match="runner"):
        ph.replay_plumbing(
            ["runner"], Path(ph.DEFAULT_CONFIG), [1_900], PARAMS,
            launcher=lambda c: (3, "", "boom"), work_root=tmp_path,
        )  # fmt: skip
    assert list(tmp_path.iterdir()) == []


# --------------------------------------------------------------------------------------
# accounts
# --------------------------------------------------------------------------------------

# Accounts 0..5. Per seed i: E in B10 and D, zero sum in each arm.
N_ACCOUNTS = 6


def e_rows(seed: int, e: list[float], shares: float) -> list[dict]:
    return [
        {"seed": seed, "agent": a, "edge": e[a], "volume": shares if a == FOCAL else 0}
        for a in range(N_ACCOUNTS)
    ]


def make_accounts_root(tmp_path: Path) -> Path:
    root = tmp_path / "attempt"
    seeds = [1, 2, 3, 4]
    d_rows: list[dict] = []
    b_rows: list[dict] = []
    for i, s in enumerate(seeds):
        # B10: focal earns 2 per share on 100 shares; D: 3 per share on 150 shares (+ i)
        b_e = [-10.0, 1.0, 2.0, 3.0, 200.0 + i, -196.0 - i]
        sb = 100.0
        sd = 150.0 + i
        d_focal = 3.0 * sd
        d_noise = -10.0 - 20.0 - i
        rest = -(d_noise + d_focal)
        d_e = [d_noise, 1.0, 2.0, 3.0, d_focal, rest - 6.0]
        d_rows += e_rows(s, d_e, sd)
        b_rows += e_rows(s, b_e, sb)
    for arm, rows, focal in (("D", d_rows, "dealer"), ("B10", b_rows, "maker")):
        arm_dir = root / arm
        write_summary(arm_dir, rows)
        for s in seeds:
            # markout world: focal buys 10 at 99 from noise (V_2 = 100) and sells 5 at 100 to
            # informed lag-0 (V_3 = 105).
            write_seed(
                arm_dir, s, focal=focal,
                trades=[
                    (2, 99, 10, "sell", FOCAL, 0),
                    (3, 100, 5, "buy", FOCAL, 1),
                ],
                fundamental=[100.0, 100.0, 105.0, 105.0, 105.0],
                ref=REF, inventory=[0, 10, 5, 5, 5],
            )  # fmt: skip
    return root


def test_accounts_paired_difference_and_zero_sum(tmp_path):
    root = make_accounts_root(tmp_path)
    res = ph.accounts_analysis(root, "D", "B10", n_resamples=500)
    by = {r.agent: r for r in res.accounts}
    # account 0 (noise): D - B10 = (-30 - i) - (-10) = -20 - i; mean over i = 0..3 is -21.5
    assert by[0].diff.estimate == pytest.approx(-21.5)
    assert by[1].diff.estimate == pytest.approx(0.0)
    assert by[4].diff.low <= by[4].diff.estimate <= by[4].diff.high
    # the sum of the per-account mean differences is zero, and so is every seed's sum
    assert res.sum_of_diffs == pytest.approx(0.0, abs=1e-9)
    assert res.max_abs_seed_sum_d == pytest.approx(0.0, abs=1e-9)
    assert res.max_abs_seed_sum_b == pytest.approx(0.0, abs=1e-9)
    assert res.n_seeds == 4


def test_accounts_bootstrap_uses_the_fixed_seed_and_resamples():
    from equilibrium_analysis import metrics

    vals = np.array([1.0, 2.0, 4.0, 8.0, 16.0])
    a = ph.mean_diff_boot(vals, np.zeros(5), n_resamples=2_000)
    b = metrics.bootstrap_ci(
        [vals - np.zeros(5)], lambda x: float(np.mean(x)), n_resamples=2_000, seed=20261113
    )
    assert (a.low, a.high) == (b.low, b.high)
    assert ph.BOOTSTRAP_SEED == 20261113 and ph.N_RESAMPLES == 10_000


def test_focal_decomposition_is_exact_and_uses_the_stated_formula(tmp_path):
    root = make_accounts_root(tmp_path)
    res = ph.accounts_analysis(root, "D", "B10", n_resamples=500)
    f = res.focal
    # shares: B10 100; D 150 + i, mean 151.5
    assert f.shares_b.estimate == pytest.approx(100.0)
    assert f.shares_d.estimate == pytest.approx(151.5)
    # E per share (ratio of means): B10 200+1.5 over 100; D 3 per share
    assert f.eps_b.estimate == pytest.approx(2.015)
    assert f.eps_d.estimate == pytest.approx(3.0)
    d_e = 3.0 * 151.5 - 201.5
    assert f.d_e.estimate == pytest.approx(d_e)
    assert f.volume_part.estimate == pytest.approx((151.5 - 100.0) * 2.015)
    assert f.per_share_part.estimate == pytest.approx(151.5 * (3.0 - 2.015))
    assert f.volume_part.estimate + f.per_share_part.estimate == pytest.approx(d_e)
    assert "dShares * ePS_B10 + Shares_D * dePS" in ph.DECOMPOSITION_FORMULA


def test_markout_by_counterparty_matches_a_hand_case(tmp_path):
    root = make_accounts_root(tmp_path)
    res = ph.accounts_analysis(root, "D", "B10", n_resamples=500)
    rows = {r.label: r for r in res.markout_d}
    # noise: the focal bought 10 at 99, V_2 = 100: +1 per share; opening price 100 makes
    # c_2 = 100 (the step-1 reference is 100), so the spread part is +1 and the adverse 0.
    assert rows["noise"].m0.estimate == pytest.approx(1.0)
    assert rows["noise"].spread.estimate == pytest.approx(1.0)
    # informed lag 0: sold 5 at 100, V_3 = 105: -5 per share; c_3 = 102 (ref at end of step 2)
    assert rows["informed_lag0"].m0.estimate == pytest.approx(-5.0)
    assert rows["informed_lag0"].spread.estimate == pytest.approx(-2.0)
    assert rows["informed_lag0"].adverse.estimate == pytest.approx(-3.0)
    assert rows["informed_lag0"].shares_per_seed == pytest.approx(5.0)
    assert rows["institutional"].shares_per_seed == 0.0
    # the classes sum to the focal's edge from the log: 10 - 25 = -15 per seed
    assert res.markout_tie_max_abs_diff_d is not None


def test_markout_fills_against_the_focal_aggressing_are_counted_apart(tmp_path):
    arm = tmp_path / "D"
    for s in (1, 2):
        write_seed(
            arm, s, focal="dealer",
            trades=[(2, 99, 10, "buy", 1, FOCAL)],  # the focal is the aggressor: never expected
            fundamental=[100.0] * 5, ref=REF, inventory=[0, 10, 10, 10, 10],
        )  # fmt: skip
    rows, _ = ph.markout_by_counterparty(arm, [1, 2], FOCAL, n_resamples=100)
    assert {r.label: r.shares_per_seed for r in rows}["own_aggression"] == 10.0


def test_accounts_refuse_mismatched_seed_sets(tmp_path):
    root = make_accounts_root(tmp_path)
    rows = [{"seed": 99, "agent": a, "edge": 0.0, "volume": 0} for a in range(N_ACCOUNTS)]
    write_summary(root / "B10", rows)
    with pytest.raises(ph.PosthocError, match="seed"):
        ph.accounts_analysis(root, "D", "B10", n_resamples=100)


# --------------------------------------------------------------------------------------
# bnull
# --------------------------------------------------------------------------------------


def measure_line(seed: int, num: float, den: float) -> dict:
    return {
        "seed": seed,
        "a": {"burnin_sum_value_shares": num, "burnin_sum_shares": den},
    }


def test_bnull_mean_and_ci(tmp_path):
    base = tmp_path / "measure"
    (base / "B10-off").mkdir(parents=True)
    vals = [1.0, 2.0, 3.0, 4.0]
    lines = [measure_line(1_000 + i, v * 100.0, 100.0) for i, v in enumerate(vals)]
    (base / "B10-off" / "measure.jsonl").write_text(
        "\n".join(json.dumps(x) for x in lines) + "\n", encoding="utf-8"
    )
    res = ph.bnull_analysis(base, n_resamples=1_000, expected_seeds=None)
    assert res.n == 4
    assert res.mean.estimate == pytest.approx(2.5)
    assert res.mean.low <= 2.5 <= res.mean.high
    assert res.sd == pytest.approx(float(np.std(vals, ddof=1)))


def test_bnull_uses_the_same_definition_as_the_gate(tmp_path):
    from equilibrium_analysis import phase4b_measure as bm

    line = measure_line(1_000, 30.0, 90.0)
    assert ph.a_null_value(line) == bm.a_null_statistic(line)


def test_bnull_refuses_a_missing_block_of_seeds(tmp_path):
    base = tmp_path / "measure"
    (base / "B10-off").mkdir(parents=True)
    (base / "B10-off" / "measure.jsonl").write_text(
        json.dumps(measure_line(1_000, 1.0, 1.0)) + "\n", encoding="utf-8"
    )
    with pytest.raises(ph.PosthocError, match="1000-1199"):
        ph.bnull_analysis(base, n_resamples=100)


# --------------------------------------------------------------------------------------
# Output labelling and the command line
# --------------------------------------------------------------------------------------


def test_every_output_is_labelled_post_hoc(tmp_path, capsys):
    root = make_accounts_root(tmp_path)
    assert ph.main(["accounts", "--root", str(root), "--resamples", "200"]) == 0
    out = capsys.readouterr().out
    assert out.splitlines()[0] == ph.BANNER
    assert "POST HOC, REPORTED ONLY" in ph.BANNER

    arm = make_replay_root(tmp_path)
    assert ph.main(["replay", "--arm-dir", str(arm), "--config", "-"]) == 0
    out = capsys.readouterr().out
    assert out.splitlines()[0] == ph.BANNER
    assert "PASS" in out

    base = tmp_path / "measure"
    (base / "B10-off").mkdir(parents=True)
    lines = [measure_line(1_000 + i, 100.0, 100.0) for i in range(200)]
    (base / "B10-off" / "measure.jsonl").write_text(
        "\n".join(json.dumps(x) for x in lines) + "\n", encoding="utf-8"
    )
    assert ph.main(["bnull", "--root", str(base), "--resamples", "200"]) == 0
    assert capsys.readouterr().out.splitlines()[0] == ph.BANNER


def test_replay_exit_code_is_1_on_a_failed_seed(tmp_path, capsys):
    arm = make_replay_root(tmp_path, sigma_mean=99.0)
    assert ph.main(["replay", "--arm-dir", str(arm), "--config", "-"]) == 1
    assert "FAIL" in capsys.readouterr().out


def test_refuses_test_seed_directories_in_plumbing_arguments(capsys):
    assert ph.main(["replay", "--plumbing", "--seeds", "1000000-1000001"]) == 2


# --------------------------------------------------------------------------------------
# Damaged input and undefined resamples
# --------------------------------------------------------------------------------------


@pytest.mark.parametrize("bad", [math.nan, math.inf, -math.inf])
def test_rel_diff_of_a_nonfinite_value_is_infinite(bad):
    for a, b in ((1.0, bad), (bad, 1.0), (bad, bad)):
        assert ph.rel_diff(a, b) == math.inf


@pytest.mark.parametrize("step", [0, -1, 6, 7])
def test_step_volumes_refuses_a_trade_outside_the_run(step):
    with pytest.raises(ph.PosthocError, match="step"):
        ph.step_volumes(np.array([1, step]), np.array([True, False]), np.array([1, 1]), 5)


def split_of(sd):
    sd = np.asarray(sd, float)
    sb = np.full(sd.size, 100.0)
    return ph._split(sd, 3.0 * sd, sb, 2.0 * sb, 10_000)


def test_split_drops_the_rare_undefined_resample():
    f = split_of([0.0, 0.0, 10.0, 20.0, 30.0, 40.0])  # all-zero draws: (1/3)^6 of them
    for part in (f.eps_d, f.per_share_part):
        assert 0 < part.dropped <= 100 and not part.unevaluable
        assert math.isfinite(part.low) and math.isfinite(part.high)
    assert f.eps_d.low == pytest.approx(3.0) and f.eps_d.high == pytest.approx(3.0)


def test_split_is_unevaluable_and_says_so_when_too_many_resamples_are_undefined():
    f = split_of([0.0, 10.0])
    assert f.eps_d.unevaluable and math.isnan(f.eps_d.low)
    assert "unevaluable" in ph._ci(f.eps_d)


def test_split_of_a_class_with_no_volume_renders_as_it_always_did():
    # the recorded report has such rows (maker, own aggression): no number exists to annotate
    f = split_of([0.0, 0.0])
    assert ph._ci(f.eps_d) == "+nan [+nan, +nan]"


def test_split_intervals_are_those_of_the_plain_bootstrap():
    from equilibrium_analysis import metrics

    sd = np.array([150.0, 151.0, 152.0, 153.0, 170.0])
    f = split_of(sd)
    want = metrics.bootstrap_ci([sd], np.mean, n_resamples=10_000, seed=ph.BOOTSTRAP_SEED)
    assert (f.shares_d.low, f.shares_d.high) == (want.low, want.high)


def plumbing(tmp_path, seeds, n_steps):
    def launcher(cmd):
        out = Path(cmd[cmd.index("--out") + 1])
        for s in seeds:
            write_seed(
                out, s, focal="dealer", trades=hand_rows(), fundamental=[100.0] * 5, ref=REF,
                inventory=HAND_INV, dealers=dealer_export(),
            )  # fmt: skip
        return 0, "", ""

    return ph.replay_plumbing(
        ["runner"], Path(ph.DEFAULT_CONFIG), [1_900, 1_901], PARAMS,
        launcher=launcher, work_root=tmp_path, steps=n_steps, check_config=False,
    )  # fmt: skip


@pytest.mark.parametrize("seeds", [[1_900], [1_900, 1_901, 1_902]])
def test_plumbing_refuses_other_seeds_than_the_requested_ones(tmp_path, seeds):
    with pytest.raises(ph.PosthocError, match="seed"):
        plumbing(tmp_path, seeds, 5)


def test_plumbing_refuses_a_run_that_stopped_early(tmp_path):
    with pytest.raises(ph.PosthocError, match="steps"):
        plumbing(tmp_path, [1_900, 1_901], 6)
