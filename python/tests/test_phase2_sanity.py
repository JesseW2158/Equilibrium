"""Tests for equilibrium_analysis.phase2_sanity.

Synthetic data only; every expected number is worked out by hand in a comment. Tests that
need the real windows build T = 10,000 steps with numpy; the CLI tests use a small ``Settings``
(the real gate never does).
"""

import json
import math
from dataclasses import replace
from pathlib import Path

import numpy as np
import pytest

from equilibrium_analysis import phase2_sanity as ps
from equilibrium_analysis.phase2_sanity import (
    AGENTS_HEADER,
    MARKET_HEADER,
    CheckResult,
    InputError,
    SeedData,
    Settings,
)

SMALL = Settings(
    steps=20,
    window_a=(3, 8),
    window_b=(13, 18),
    window_full=(3, 20),
    min_seeds=3,
    n_resamples=200,
    act_mean_fills_min=5.0,
    gate_block=(1, 999),  # the synthetic seeds; the real block is 50,000-50,099
)
FAST = Settings(n_resamples=50)  # real windows and T = 10,000, few resamples

# --------------------------------------------------------------------------------------
# Synthetic data
# --------------------------------------------------------------------------------------


def make_seed(
    seed: int = 1,
    T: int = 20,
    *,
    maker: bool = True,
    bid=None,
    ask=None,
    bid_depth=None,
    ask_depth=None,
    ref=None,
    maker_inv=None,
    maker_cash=None,
    fills=None,
    volume=None,
    k: float = 1.0,
    config_hash: str = "hash",
    commit: str = "abc123",
    **meta_overrides,
) -> SeedData:
    """Noise account 0, optionally a maker account 1 mirroring it (so CONS holds).

    Default maker: inventory alternates 0,1,0,1..., terminal pnl_mid = 20 * k at T = 20
    (cash = k * t - inventory * ref), fills = volume = k * t.
    """
    n = np.arange(1, T + 1)
    bid = np.full(T, 100.0) if bid is None else np.array(bid, dtype=float)
    ask = np.full(T, 104.0) if ask is None else np.array(ask, dtype=float)
    ref = np.full(T, 100.0) if ref is None else np.array(ref, dtype=float)
    market = {
        "step": n.astype(np.int64),
        "fundamental": np.full(T, 100.0),
        "regime": np.full(T, "quiet"),
        "best_bid": bid,
        "best_ask": ask,
        "mid": (bid + ask) / 2,
        "spread": ask - bid,
        "reference_price": ref,
        "bid_depth": np.full(T, 10.0) if bid_depth is None else np.array(bid_depth, dtype=float),
        "ask_depth": np.full(T, 10.0) if ask_depth is None else np.array(ask_depth, dtype=float),
        "trades": np.ones(T),
        "volume": np.ones(T),
        "pre_arrival_ref": ref,
    }
    if maker:
        inv = (n % 2 == 0).astype(np.int64) if maker_inv is None else np.array(maker_inv)
        inv = inv.astype(np.int64)
        if maker_cash is None:
            cash = np.rint(k * n - inv * ref).astype(np.int64)
        else:
            cash = np.array(maker_cash, dtype=np.int64)
        pnl = cash + inv * ref
        fl = np.rint(k * n).astype(np.int64) if fills is None else np.array(fills, dtype=np.int64)
        vol = (
            np.rint(k * n).astype(np.int64) if volume is None else np.array(volume, dtype=np.int64)
        )
        inventory = np.stack([-inv, inv], axis=1)
        cash2 = np.stack([-cash, cash], axis=1)
        pnl_mid = np.stack([-pnl, pnl], axis=1)
        pnl_fund = np.stack([-0.5 * n, 0.5 * n], axis=1)
        volumes = np.stack([vol, vol], axis=1)
        fill_counts = np.stack([fl, fl], axis=1)
        seats = [{"agent": 1, "type": ps.MAKER_TYPE}]
        config_seats = [{"type": ps.MAKER_TYPE, "half_spread_ticks": 2, "quote_qty": 10}]
    else:
        zero = np.zeros((T, 1), dtype=np.int64)
        inventory, cash2, volumes, fill_counts = zero, zero.copy(), zero.copy(), zero.copy()
        pnl_mid = np.zeros((T, 1))
        pnl_fund = np.zeros((T, 1))
        seats, config_seats = [], []
    meta = {
        "seed": seed,
        "steps_requested": T,
        "steps_completed": T,
        "status": "running",
        "log": "full",
        "config": {"seats": config_seats},
        "config_hash": config_hash,
        "git_commit": commit,
        "version": "0",
        "seats": seats,
        "stats": {
            "orders_submitted": 1,
            "trades": 1,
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
    return SeedData(seed, meta, market, inventory, cash2, pnl_mid, pnl_fund, volumes, fill_counts)


def _num(x) -> str:
    if isinstance(x, float | np.floating):
        return "" if math.isnan(x) else repr(float(x))
    return str(int(x))


def write_seed_dir(root: Path, sd: SeedData) -> Path:
    """Serialise ``sd`` in the runner's format under ``root/seed_<n>``."""
    directory = root / f"seed_{sd.seed}"
    directory.mkdir(parents=True)
    (directory / "run_meta.json").write_text(json.dumps(sd.meta), encoding="utf-8")
    lines = [",".join(MARKET_HEADER)]
    for i in range(sd.n_steps):
        lines.append(
            ",".join(
                str(sd.market[c][i]) if c == "regime" else _num(sd.market[c][i])
                for c in MARKET_HEADER
            )
        )
    (directory / "market.csv").write_text("\n".join(lines) + "\n", encoding="utf-8")
    lines = [",".join(AGENTS_HEADER)]
    for i in range(sd.n_steps):
        for a in range(sd.n_accounts):
            cells = [
                i + 1,
                a,
                sd.inventory[i, a],
                sd.cash[i, a],
                repr(float(sd.pnl_mid[i, a])),
                repr(float(sd.pnl_fund[i, a])),
                sd.volume[i, a],
                sd.fills[i, a],
            ]
            lines.append(",".join(str(c) for c in cells))
    (directory / "agents.csv").write_text("\n".join(lines) + "\n", encoding="utf-8")
    return directory


def write_batch(root: Path, seeds: list[SeedData]) -> Path:
    root.mkdir(parents=True, exist_ok=True)
    for sd in seeds:
        write_seed_dir(root, sd)
    return root


def noise_seeds(ids=(1, 2, 3), **kw) -> list[SeedData]:
    return [make_seed(i, maker=False, config_hash="hashN", **kw) for i in ids]


def maker_seeds(ids=(1, 2, 3), **kw) -> list[SeedData]:
    return [make_seed(i, k=float(i), config_hash="hashM", **kw) for i in ids]


def result(results: list[CheckResult], id_: str, config: str | None = None) -> CheckResult:
    found = [r for r in results if r.id == id_ and (config is None or r.config == config)]
    assert len(found) == 1, (id_, config, [(r.id, r.config) for r in results])
    return found[0]


# --------------------------------------------------------------------------------------
# Loaders
# --------------------------------------------------------------------------------------


def test_loader_roundtrip(tmp_path):
    sd = make_seed(7, T=6, bid=[100, 100, np.nan, 100, 100, 100])
    d = write_seed_dir(tmp_path, sd)
    loaded = ps.load_seed_dir(d)
    assert loaded.seed == 7 and loaded.n_steps == 6 and loaded.n_accounts == 2
    np.testing.assert_array_equal(loaded.inventory, sd.inventory)
    np.testing.assert_array_equal(loaded.cash, sd.cash)
    np.testing.assert_array_equal(loaded.fills, sd.fills)
    np.testing.assert_allclose(loaded.pnl_mid, sd.pnl_mid)
    assert math.isnan(loaded.market["best_bid"][2])
    assert loaded.market["regime"][0] == "quiet"


def test_loader_missing_step(tmp_path):
    d = write_seed_dir(tmp_path, make_seed(1, T=5))
    lines = (d / "market.csv").read_text().splitlines()
    del lines[3]  # drops step 3
    (d / "market.csv").write_text("\n".join(lines) + "\n")
    with pytest.raises(InputError, match="contiguous"):
        ps.load_seed_dir(d)


def test_loader_missing_account(tmp_path):
    d = write_seed_dir(tmp_path, make_seed(1, T=5))
    lines = (d / "agents.csv").read_text().splitlines()
    del lines[5]  # one account row of step 2
    (d / "agents.csv").write_text("\n".join(lines) + "\n")
    with pytest.raises(InputError, match="missing"):
        ps.load_seed_dir(d)


def test_loader_wrong_header(tmp_path):
    d = write_seed_dir(tmp_path, make_seed(1, T=5))
    text = (d / "agents.csv").read_text().replace("pnl_fund", "pnl_fundamental", 1)
    (d / "agents.csv").write_text(text)
    with pytest.raises(InputError, match="header"):
        ps.load_seed_dir(d)
    d2 = write_seed_dir(tmp_path, make_seed(2, T=5))
    text = (d2 / "market.csv").read_text().replace("mid,spread", "spread,mid", 1)
    (d2 / "market.csv").write_text(text)
    with pytest.raises(InputError, match="header"):
        ps.load_seed_dir(d2)


def test_loader_steps_completed_must_match_rows(tmp_path):
    d = write_seed_dir(tmp_path, make_seed(1, T=5, steps_completed=4))
    with pytest.raises(InputError, match="steps_completed"):
        ps.load_seed_dir(d)


def test_load_batch_seed_name_must_match_meta(tmp_path):
    d = write_seed_dir(tmp_path, make_seed(1, T=5))
    d.rename(tmp_path / "seed_9")
    with pytest.raises(InputError, match="seed 1"):
        ps.load_batch(tmp_path)


# --------------------------------------------------------------------------------------
# CONS and MK4
# --------------------------------------------------------------------------------------


def test_cons_passes_and_catches_one_bad_step():
    seeds = maker_seeds()
    assert ps.check_cons(seeds, "M").passed
    seeds[1].cash[7, 0] += 1  # one step of one seed: cash sums to 1
    r = ps.check_cons(seeds, "M")
    assert not r.passed
    assert r.detail["violations"] == [(2, 8)]
    seeds[1].cash[7, 0] -= 1
    seeds[2].inventory[0, 1] += 1
    assert ps.check_cons(seeds, "M").detail["violations"] == [(3, 1)]


def test_mk4_passes_clean_run():
    assert ps.check_mk4(maker_seeds(), "M").passed


@pytest.mark.parametrize(
    "override",
    [
        {"maker_marketable": 1},
        {"rejected_orders": 2},
        {"rejected_cancels": 1},
        {"status": "ledger_overflow"},
        {"steps_requested": 25},
    ],
)
def test_mk4_catches_each_failure(override):
    seeds = maker_seeds()
    seeds[0] = make_seed(1, k=1.0, **override)
    r = ps.check_mk4(seeds, "M")
    assert not r.passed and r.in_gate


# --------------------------------------------------------------------------------------
# Decomposition
# --------------------------------------------------------------------------------------


def hand_seed() -> SeedData:
    # 4 steps. ref = 100, 102, 101, 101. Maker inventory q = 1, 1, -1, 0.
    # Step 1 buys 1 @100 (cash -100); step 3 sells 2 @103 (cash -100 + 206 = 106);
    # step 4 buys 1 @101 (cash 5).  pnl_mid = cash + q * ref = 0, 2, 5, 5.
    # I = q1*(102-100) + q2*(101-102) + q3*(101-101) = 2 - 1 + 0 = 1.  S = 5 - 1 = 4.
    return make_seed(
        1,
        T=4,
        ref=[100, 102, 101, 101],
        maker_inv=[1, 1, -1, 0],
        maker_cash=[-100, -100, 106, 5],
        fills=[1, 1, 2, 3],
        volume=[1, 1, 3, 4],
    )


def test_decompose_hand_example():
    d = ps.decompose(hand_seed())
    assert d.pnl_mid_final == 5.0
    assert d.inventory_component == 1.0
    assert d.spread_component == 4.0
    assert d.inventory_component + d.spread_component == d.pnl_mid_final
    assert (d.inventory_final, d.volume_final, d.fills_final) == (0, 4, 3)
    # corr of q_prev = (1, 1, -1) with dref = (2, -1, 0): means 1/3 and 1/3;
    # deviations (2/3, 2/3, -4/3) and (5/3, -4/3, -1/3); cov sum = (10 - 8 + 4)/9 = 6/9;
    # var sums = (4+4+16)/9 = 24/9 and (25+16+1)/9 = 42/9; r = 6 / sqrt(24 * 42)
    assert d.correlation == pytest.approx(6 / math.sqrt(24 * 42))


def test_identity_holds_on_random_paths():
    rng = np.random.default_rng(3)
    T = 50
    ref = 1000 + np.cumsum(rng.integers(-3, 4, T))
    inv = np.cumsum(rng.integers(-2, 3, T))
    cash = rng.integers(-500, 500, T)
    sd = make_seed(1, T=T, ref=ref, maker_inv=inv, maker_cash=cash)
    d = ps.decompose(sd)
    assert d.inventory_component + d.spread_component == pytest.approx(d.pnl_mid_final)
    assert d.pnl_mid_final == pytest.approx(cash[-1] + inv[-1] * ref[-1])


def test_decompose_requires_exactly_one_maker():
    with pytest.raises(InputError, match="exactly one"):
        ps.decompose(make_seed(1, maker=False))


# --------------------------------------------------------------------------------------
# Stationarity
# --------------------------------------------------------------------------------------


def three(**kw):
    return [make_seed(i, T=10_000, maker=False, **kw) for i in (1, 2, 3)]


def widened_ask(step: int) -> np.ndarray:
    ask = np.full(10_000, 104.0)
    ask[step - 1] = 4_104.0  # spread 4,004 in that one step
    return ask


@pytest.mark.parametrize(
    ("step", "inside"),
    [(1_000, False), (1_001, True), (4_000, True), (4_001, False), (7_000, False),
     (7_001, True), (10_000, True)],
)  # fmt: skip
def test_st1_window_boundaries(step, inside):
    r = ps.check_st1(three(ask=widened_ask(step)), "N", FAST)
    if inside:
        assert r.estimate != 0.0
    else:
        assert r.estimate == 0.0


@pytest.mark.parametrize(
    ("step", "inside"),
    [(1_000, False), (1_001, True), (4_000, True), (4_001, False), (7_000, False),
     (7_001, True), (10_000, True)],
)  # fmt: skip
def test_st2_window_boundaries(step, inside):
    depth = np.full(10_000, 10.0)
    depth[step - 1] = 4_010.0
    r = ps.check_st2(three(bid_depth=depth), "N", FAST)
    assert (r.estimate != 0.0) is inside


def test_st1_value_and_band():
    # Window A spread 4 throughout; window B spread 5 throughout: d = ln(5/4) = 0.2231 > band.
    ask = np.full(10_000, 104.0)
    ask[7_000:] = 105.0
    r = ps.check_st1(three(ask=ask), "N", FAST)
    assert r.estimate == pytest.approx(math.log(5 / 4))
    assert not r.passed
    # Spread 4 vs 4.12 (3% of window B steps one tick wider is ~0.75% change): inside the band.
    ask = np.full(10_000, 104.0)
    ask[7_000:7_100] = 105.0  # B mean = 4 + 100/3000 = 4.0333; d = ln(1.00833)
    r = ps.check_st1(three(ask=ask), "N", FAST)
    assert r.estimate == pytest.approx(math.log((4 + 100 / 3000) / 4))
    assert r.passed


def test_st1_ignores_steps_with_a_missing_side():
    ask = np.full(10_000, 104.0)
    ask[1_500] = np.nan  # step 1,501 has no ask: excluded from the spread mean
    bid = np.full(10_000, 100.0)
    bid[1_600] = 0.0
    ask[1_600] = np.nan  # a missing side, even with a junk bid, is excluded
    r = ps.check_st1(three(ask=ask, bid=bid), "N", FAST)
    assert r.estimate == 0.0  # remaining A spreads all 4, B all 4


def test_st_checks_raise_when_t_is_not_the_window_length():
    with pytest.raises(InputError, match="windows apply only"):
        ps.check_st1([make_seed(i, maker=False) for i in (1, 2, 3)], "N", FAST)


def seeds_with_missing(counts: list[int]) -> list[SeedData]:
    out = []
    for i, missing in enumerate(counts):
        ask = np.full(10_000, 104.0)
        ask[1_000 : 1_000 + missing] = np.nan  # inside steps 1,001-10,000
        out.append(make_seed(i + 1, T=10_000, maker=False, ask=ask))
    return out


def test_st3_per_seed_failure_with_pooled_pass():
    # Window has 9,000 steps. Seed 1 misses 540 -> 0.94 < 0.95. Others miss 0.
    seeds = seeds_with_missing([540] + [0] * 9)
    r = ps.check_st3(seeds, "N", FAST)
    assert r.estimate == pytest.approx((9 + 0.94) / 10)  # 0.994 >= 0.99
    assert r.estimate >= 0.99
    assert r.passed is False


def test_st3_pooled_failure():
    # Every seed at 0.98: each >= 0.95, pooled 0.98 < 0.99.
    r = ps.check_st3(seeds_with_missing([180] * 4), "N", FAST)
    assert r.estimate == pytest.approx(0.98)
    assert r.passed is False


def test_st3_pass_and_burn_in_excluded():
    seeds = seeds_with_missing([80] * 4)
    # A one-sided stretch inside the burn-in must not count.
    for sd in seeds:
        sd.market["best_ask"][:1_000] = np.nan
    r = ps.check_st3(seeds, "N", FAST)
    assert r.estimate == pytest.approx(1 - 80 / 9_000)
    assert r.passed is True


# --------------------------------------------------------------------------------------
# Maker checks
# --------------------------------------------------------------------------------------


def test_act_passes_on_active_makers():
    assert ps.check_act(maker_seeds(), SMALL).passed


def test_act_fails_for_constant_inventory_even_with_high_mean_fills():
    seeds = maker_seeds()
    seeds[1] = make_seed(2, k=2.0, maker_inv=np.ones(20, dtype=int))
    seeds[1].fills[:] = 1_000  # mean fills is far above the minimum
    r = ps.check_act(seeds, SMALL)
    assert r.estimate > SMALL.act_mean_fills_min
    assert not r.passed
    assert any("seed 2" in p and "constant" in p for p in r.detail["failing"])


def test_act_inventory_constant_only_after_burn_in_counts_as_constant():
    inv = np.zeros(20, dtype=int)
    inv[0] = 1  # moves only in step 1, which is burn-in for SMALL (window starts at step 3)
    seeds = maker_seeds()
    seeds[0] = make_seed(1, k=1.0, maker_inv=inv)
    assert not ps.check_act(seeds, SMALL).passed


def test_act_fails_on_zero_fills_and_on_low_mean():
    seeds = maker_seeds()
    seeds[2].fills[:] = 0
    r = ps.check_act(seeds, SMALL)
    assert not r.passed and any("no fills" in p for p in r.detail["failing"])
    low = [make_seed(i, k=0.1) for i in (1, 2, 3)]  # final fills 2 < 5
    assert not ps.check_act(low, SMALL).passed


def test_mk3_not_interpretable_when_mean_s_is_not_positive():
    seeds = [make_seed(i, k=-1.0) for i in (1, 2, 3)]  # pnl_T = -20, I = 0, so S = -20
    r = ps.check_mk3(seeds, SMALL)
    assert r.passed is False and "not interpretable" in r.note and r.in_gate


def test_mk3_passes_and_fails_on_ratio():
    # constant ref: I = 0, ratio 0, CI [0, 0]
    r = ps.check_mk3(maker_seeds(), SMALL)
    assert r.estimate == 0.0 and r.passed
    # ref rises 1 per step while the maker holds 1 half the time: I is about +10 per seed
    ref = 100.0 + np.arange(20)
    seeds = []
    for i in (1, 2, 3):
        inv = np.ones(20, dtype=int)
        inv[0] = 0
        # cash chosen so pnl_T = 20 (I = sum q_{t-1} * 1 = 18, so S = 2): ratio 9
        cash = np.zeros(20, dtype=int)
        cash[-1] = 20 - 119
        seeds.append(make_seed(i, ref=ref, maker_inv=inv, maker_cash=cash))
    r = ps.check_mk3(seeds, SMALL)
    assert r.estimate == pytest.approx(9.0)
    assert not r.passed


def test_mk1b_and_mk1_are_ci_above_zero():
    seeds = maker_seeds()
    assert ps.check_mk1b(seeds, SMALL).passed
    assert ps.check_mk1(seeds, SMALL).passed
    assert ps.check_mk1b(seeds, SMALL).in_gate
    assert not ps.check_mk1(seeds, SMALL).in_gate
    negative = [make_seed(i, k=-1.0) for i in (1, 2, 3)]
    assert not ps.check_mk1b(negative, SMALL).passed


def test_mk2_bound_from_seat_config():
    seeds = maker_seeds()  # pnl_T = 20k, volume = 20k, ratio 1 <= 2 + 0.5
    r = ps.check_mk2(seeds, SMALL)
    assert r.estimate == pytest.approx(1.0) and r.passed
    assert "2.5" in r.threshold
    heavy = [make_seed(i, k=1.0, volume=np.full(20, 5)) for i in (1, 2, 3)]  # 20 / 5 = 4 > 2.5
    r = ps.check_mk2(heavy, SMALL)
    assert r.estimate == pytest.approx(4.0) and not r.passed


def test_mk2_ratio_is_recomputed_per_resample_with_joint_resampling():
    # Two seeds: (pnl, vol) = (10, 10) and (0, 1000). Ratio of means = 10 / 1010.
    # Joint resampling can draw {s1, s1}: ratio 1; drawing {s2, s2}: ratio 0.
    a = make_seed(1, k=1.0, maker_cash=np.r_[np.zeros(19), 10].astype(int),
                  maker_inv=np.zeros(20, dtype=int), volume=np.full(20, 10))  # fmt: skip
    b = make_seed(2, k=1.0, maker_cash=np.zeros(20, dtype=int),
                  maker_inv=np.zeros(20, dtype=int), volume=np.full(20, 1000))  # fmt: skip
    r = ps.check_mk2([a, b], Settings(steps=20, n_resamples=500))
    assert r.estimate == pytest.approx(10 / 1010)
    assert r.high == pytest.approx(1.0)  # the {s1, s1} resample is in the 97.5th percentile


def test_report_maker_numbers():
    rows = ps.report_maker([hand_seed(), hand_seed()], Settings(steps=4, n_resamples=50))
    by_name = {r.statistic: r for r in rows}
    assert by_name["mean S (spread component)"].estimate == 4.0
    assert by_name["mean I (inventory component)"].estimate == 1.0
    assert by_name["mean terminal maker inventory"].estimate == 0.0
    assert by_name["mean maker volume"].estimate == 4.0
    assert by_name["mean maker fills"].estimate == 3.0
    assert by_name["mean terminal maker pnl_fund"].estimate == 0.5 * 4
    assert all(r.passed is None and not r.in_gate for r in rows)


# --------------------------------------------------------------------------------------
# Gate verdict and exploration
# --------------------------------------------------------------------------------------


def _res(id_: str, passed: bool, in_gate: bool = True) -> CheckResult:
    return CheckResult(id_, "", "", None, None, None, "", passed, in_gate)


def test_gate_verdict_ignores_mk1():
    assert ps.gate_passed([_res("ST1", True), _res("MK1", False, in_gate=False)])
    assert not ps.gate_passed([_res("ST1", True), _res("MK1b", False)])
    assert not ps.gate_passed([_res("ST1", True), _res("X", None)])  # type: ignore[arg-type]


def test_run_gate_marks_mk1_as_not_gated_and_passes_clean_data():
    report = ps.run_gate(noise_seeds(), maker_seeds(), SMALL)
    assert report.passed is True
    mk1 = result(report.results, "MK1")
    assert mk1.in_gate is False
    gated = {r.id for r in report.results if r.in_gate}
    assert gated == {"CONS", "MK4", "ST1", "ST2", "ST3", "ACT", "MK1b", "MK2", "MK3"}
    for id_ in ("CONS", "MK4", "ST1", "ST2", "ST3"):
        assert {r.config for r in report.results if r.id == id_} == {"N", "M"}


def test_run_gate_fails_on_a_failed_gated_check_not_on_mk1():
    bad = maker_seeds()
    bad[0] = make_seed(1, k=1.0, config_hash="hashM", maker_marketable=3)
    assert ps.run_gate(noise_seeds(), bad, SMALL).passed is False


def test_run_gate_incomplete_run_fails_instead_of_raising():
    bad = maker_seeds()
    bad[0] = make_seed(
        1, T=10, k=1.0, config_hash="hashM", steps_requested=20, status="ledger_overflow"
    )
    report = ps.run_gate(noise_seeds(), bad, SMALL)
    assert report.passed is False
    assert not result(report.results, "MK4", "M").passed


def test_gate_requires_min_seeds_and_matching_seed_sets():
    with pytest.raises(InputError, match="at least"):
        ps.run_gate(noise_seeds((1, 2)), maker_seeds((1, 2)), SMALL)
    with pytest.raises(InputError, match="same seed set"):
        ps.run_gate(noise_seeds((1, 2, 3)), maker_seeds((1, 2, 4)), SMALL)


def test_gate_rejects_mixed_hashes_commits_and_dirty():
    mixed = maker_seeds()
    mixed[1] = make_seed(2, k=2.0, config_hash="other")
    with pytest.raises(InputError, match="config_hash"):
        ps.run_gate(noise_seeds(), mixed, SMALL)
    mixed = maker_seeds()
    mixed[1] = make_seed(2, k=2.0, config_hash="hashM", commit="def456")
    with pytest.raises(InputError, match="git_commit"):
        ps.run_gate(noise_seeds(), mixed, SMALL)
    dirty = [make_seed(i, k=float(i), config_hash="hashM", commit="abc-dirty") for i in (1, 2, 3)]
    with pytest.raises(InputError, match="dirty"):
        ps.run_gate(noise_seeds(), dirty, SMALL)


def test_explore_has_no_maker_output_and_cannot_reach_maker_functions(monkeypatch):
    def boom(*_a, **_k):
        raise AssertionError("explore reached a maker function")

    for name in ("decompose", "maker_agent", "check_act", "check_mk1", "check_mk2",
                 "check_mk3", "report_maker"):  # fmt: skip
        monkeypatch.setattr(ps, name, boom)
    report = ps.run_explore(noise_seeds(), maker_seeds(), SMALL)
    assert report.passed is None
    ids = {r.id for r in report.results}
    assert ids <= {"CONS", "MK4", "ST1", "ST2", "ST3", "REP", "TRD"}
    assert {"ST1", "ST2", "ST3", "CONS", "MK4", "TRD"} <= ids
    text = ps.render_text(report).lower()
    for word in ("pnl", "fills", "inventory", "mk1", "mk2", "mk3", "act ", "gate:"):
        assert word not in text
    trd = result(report.results, "TRD", "N")
    assert trd.passed is True and ">= 0.2" in trd.threshold  # trades per step is 1 here


# --------------------------------------------------------------------------------------
# CLI
# --------------------------------------------------------------------------------------


def test_cli_gate_exit_codes(tmp_path, capsys):
    n_dir = write_batch(tmp_path / "n", noise_seeds())
    m_dir = write_batch(tmp_path / "m", maker_seeds())
    report = tmp_path / "report.md"
    code = ps.main(
        ["gate", "--noise", str(n_dir), "--maker", str(m_dir), "--report", str(report)],
        settings=SMALL,
    )
    out = capsys.readouterr().out
    assert code == 0
    assert "GATE: PASS" in out and "hashN" in out and "hashM" in out and "abc123" in out
    md = report.read_text(encoding="utf-8")
    assert md.startswith("# Phase 2 sanity gate") and "**Gate: PASS**" in md and "| MK3 |" in md
    assert "\r" not in md

    # a failing gate: maker with one fill per seed (ACT fails)
    weak = write_batch(
        tmp_path / "weak",
        [make_seed(i, k=1.0, config_hash="hashM", fills=np.ones(20)) for i in (1, 2, 3)],
    )
    code = ps.main(["gate", "--noise", str(n_dir), "--maker", str(weak)], settings=SMALL)
    out = capsys.readouterr().out
    assert code == 1 and "GATE: FAIL" in out


def test_cli_gate_input_errors_exit_2(tmp_path, capsys):
    n_dir = write_batch(tmp_path / "n", noise_seeds())
    m_dir = write_batch(tmp_path / "m", maker_seeds())
    assert (
        ps.main(["gate", "--noise", str(n_dir), "--maker", str(tmp_path / "nope")], settings=SMALL)
        == 2
    )
    assert "error:" in capsys.readouterr().err
    mixed = noise_seeds()
    mixed[2] = make_seed(3, maker=False, config_hash="different")
    mixed_dir = write_batch(tmp_path / "mixed", mixed)
    assert ps.main(["gate", "--noise", str(mixed_dir), "--maker", str(m_dir)], settings=SMALL) == 2
    assert "config_hash" in capsys.readouterr().err
    # the real minimum (100 seeds) applies when no override is given
    assert ps.main(["gate", "--noise", str(n_dir), "--maker", str(m_dir)]) == 2
    assert "at least 100" in capsys.readouterr().err


def test_cli_explore(tmp_path, capsys):
    n_dir = write_batch(tmp_path / "n", noise_seeds())
    assert ps.main(["explore", "--noise", str(n_dir)], settings=SMALL) == 0
    out = capsys.readouterr().out
    assert "ST1" in out and "TRD" in out
    assert "pnl" not in out.lower()

    # warns, does not stop, on a dirty or mixed batch
    dirty = write_batch(
        tmp_path / "d",
        [make_seed(i, maker=False, config_hash="h", commit="x-dirty") for i in (1, 2)],
    )
    assert ps.main(["explore", "--noise", str(dirty)], settings=SMALL) == 0
    assert "WARNING" in capsys.readouterr().out

    # reserved seeds are refused
    reserved = write_batch(tmp_path / "r", [make_seed(i, maker=False) for i in (50_000, 50_001)])
    assert ps.main(["explore", "--noise", str(reserved)], settings=SMALL) == 2
    assert "1-999" in capsys.readouterr().err


def test_real_settings_are_the_thresholds_file_values():
    assert ps.REAL == Settings(
        steps=10_000,
        window_a=(1_001, 4_000),
        window_b=(7_001, 10_000),
        window_full=(1_001, 10_000),
        min_seeds=100,
        n_resamples=10_000,
        act_mean_fills_min=500.0,
        gate_block=(50_000, 50_099),
    )
    assert ps.BOOTSTRAP_SEED == 20261113 and ps.BOOTSTRAP_LEVEL == 0.95


def test_loader_reads_pre_arrival_ref_as_the_last_market_column(tmp_path):
    """ADR-010 s1: market.csv ends with pre_arrival_ref, and the loader returns it."""
    assert MARKET_HEADER[-1] == "pre_arrival_ref"
    sd = make_seed(1, T=5)
    sd.market["pre_arrival_ref"] = sd.market["reference_price"] + 0.5
    write_seed_dir(tmp_path, sd)
    loaded = ps.load_seed_dir(tmp_path / f"seed_{sd.seed}")
    assert np.array_equal(loaded.market["pre_arrival_ref"], sd.market["pre_arrival_ref"])
    assert not np.array_equal(loaded.market["pre_arrival_ref"], loaded.market["reference_price"])


def test_loader_accepts_a_market_csv_without_pre_arrival_ref(tmp_path):
    """Data written before ADR-010 has 12 market columns; pre_arrival_ref reads as NaN."""
    sd = make_seed(1, T=5)
    d = write_seed_dir(tmp_path, sd)
    lines = (d / "market.csv").read_text().splitlines()
    legacy = [line.rsplit(",", 1)[0] for line in lines]
    (d / "market.csv").write_text("\n".join(legacy) + "\n")
    loaded = ps.load_seed_dir(d)
    assert np.all(np.isnan(loaded.market["pre_arrival_ref"]))
    assert np.array_equal(loaded.market["reference_price"], sd.market["reference_price"])


# --------------------------------------------------------------------------------------
# Seeds, provenance and the maker's account
# --------------------------------------------------------------------------------------


def gate_of(ids, block):
    return ps.run_gate(noise_seeds(ids), maker_seeds(ids), replace(SMALL, gate_block=block))


@pytest.mark.parametrize("ids", [(1, 2, 3), (50_100, 50_101, 50_102), (49_999, 50_000, 50_001)])
def test_gate_refuses_seeds_outside_the_block(ids):
    with pytest.raises(InputError, match="50000-50099"):
        gate_of(ids, ps.REAL.gate_block)


def test_gate_accepts_its_block():
    assert gate_of((50_000, 50_001, 50_002), ps.REAL.gate_block).passed is not None


def test_gate_refuses_test_seeds_even_inside_an_overridden_block():
    with pytest.raises(InputError, match="test seed"):
        gate_of((1_000_000, 1_000_001, 1_000_002), (1_000_000, 1_000_099))


@pytest.mark.parametrize(
    ("noise_commit", "maker_commit"),
    [("abc123", "def456"), ("", ""), ("unknown", "unknown")],
)
def test_gate_needs_one_clean_commit_over_both_configs(noise_commit, maker_commit):
    noise = noise_seeds(commit=noise_commit)
    maker = maker_seeds(commit=maker_commit)
    with pytest.raises(InputError, match="git_commit"):
        ps.run_gate(noise, maker, SMALL)


@pytest.mark.parametrize("agent", [0, 2])
def test_maker_account_is_the_one_of_its_seat(agent):
    seed = make_seed(1)
    seed.meta["seats"][0]["agent"] = agent
    with pytest.raises(InputError, match="maker agent"):
        ps.maker_agent(seed)


def test_run_explore_refuses_seeds_outside_its_range():
    with pytest.raises(InputError, match="1-999"):
        ps.run_explore(noise_seeds((1, 50_000)), None, SMALL)
    with pytest.raises(InputError, match="1-999"):
        ps.run_explore(noise_seeds(), maker_seeds((1, 2, 1_000_000)), SMALL)


def test_explore_needs_two_seeds(tmp_path, capsys):
    with pytest.raises(InputError, match="at least 2"):
        ps.run_explore(noise_seeds((1,)), None, SMALL)
    one = write_batch(tmp_path / "one", noise_seeds((1,)))
    assert ps.main(["explore", "--noise", str(one)], settings=SMALL) == 2
    assert "at least 2" in capsys.readouterr().err


@pytest.mark.parametrize("where", ["directory", "run_meta"])
def test_explore_reads_no_log_of_a_refused_seed(tmp_path, capsys, monkeypatch, where):
    batch = write_batch(tmp_path / "b", noise_seeds((1, 2)))
    if where == "directory":
        (batch / "seed_2").rename(batch / "seed_50000")
    else:
        path = batch / "seed_2" / "run_meta.json"
        meta = json.loads(path.read_text(encoding="utf-8"))
        meta["seed"] = 50_000
        path.write_text(json.dumps(meta), encoding="utf-8")

    def boom(*_a, **_k):
        raise AssertionError("a log was read")

    monkeypatch.setattr(ps, "_read_table", boom)
    assert ps.main(["explore", "--noise", str(batch)], settings=SMALL) == 2
    assert "1-999" in capsys.readouterr().err
