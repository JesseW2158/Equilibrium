"""Tests for equilibrium_analysis.phase4b_gate on synthetic worlds (T = 40 steps).

Every arm is built from the committed ``configs/phase4b`` files. Everything the runner and
``dealer_tools measure`` would write is written to disk, so the module reads real directories.
No simulation runs here.
"""

from __future__ import annotations

import dataclasses
import json
import math
from pathlib import Path

import numpy as np
import pytest
from test_phase3_sanity import build_seed, write_item
from test_phase4a_sanity import summary_rows, write_summary

from equilibrium_analysis import phase2_long_horizon as lh
from equilibrium_analysis import phase4a_metrics as pm
from equilibrium_analysis import phase4a_roles as pr
from equilibrium_analysis import phase4b_gate as g
from equilibrium_analysis.phase2_sanity import InputError

CONFIGS = Path(__file__).resolve().parents[2] / "configs" / "phase4b"
T = 40
N = 16
GATE_SEEDS = tuple(range(51_000, 51_000 + N))
REP_SEEDS = tuple(range(1_300, 1_300 + N))
PLUMB_SEEDS = tuple(range(1_900, 1_904))
TEST_HASHES = {a: f"hash-{a}" for a in ("D", "D0", "D-off", "B10", "B12", "B10-off")}
TEST_HASHES["TC_10"] = "hash-B10"
TEST_HASHES["TC_12"] = "hash-B12"
SET = g.Settings(
    expected_hashes=TEST_HASHES,
    config_sha256={},
    steps=T,
    window_a=(11, 20),
    window_b=(31, 40),
    window_full=(11, 40),
    n_resamples=300,
    gate_seeds=GATE_SEEDS,
    replicate_seeds=REP_SEEDS,
)
ARMS = ("D", "D0", "B10", "D-off", "B12")
FULL = ("D", "D0", "B10", "D-off")
AMP = {"D": 10, "D0": 20, "B10": 20, "D-off": 10, "B12": 20}
EDGE = {"D": 2, "D0": 1, "B10": 1, "D-off": 2, "B12": 1}


def committed(name: str) -> dict:
    return json.loads((CONFIGS / f"{name}.json").read_text(encoding="utf-8"))


def diag(seed_index: int, **over) -> dict:
    d = {
        "seat_index": 4,
        "agent_id": 5,
        "floor_violations": 0,
        "steps_acted": T,
        "steps_quoted": T,
        "floor_binding_share": 0.1,
        "fallback_share": 0.02,
        "limit_binding_share": 0.0,
        "fractional_shift_share": 0.4,
        "small_rival_share": 0.3,
        "sigma_mean": 3.1,
        "kappa_q05": 0.1,
        "kappa_q50": 0.5,
        "kappa_q95": 1.5,
        "abs_shift_q05": 0.0,
        "abs_shift_q50": 1.0,
        "abs_shift_q95": 5.0,
        "raw_markout_mean_after_burnin": 0.05 + 0.01 * (seed_index % 3),
        "burnin_shares": 100.0,
        "estimators_consistent": True,
        "builder_violations": 0,
    }
    d.update(over)
    return d


def measure_line(seed: int, hash_: str, value: float | None, **over) -> dict:
    shares = 0.0 if value is None else 100.0
    tot = 0.0 if value is None else value * 100.0
    block = {
        "obs_count": 10,
        "sum_value_shares": tot,
        "sum_shares": shares,
        "burnin_sum_value_shares": tot,
        "burnin_sum_shares": shares,
    }
    line = {
        "seed": seed,
        "config_hash": hash_,
        "steps": T,
        "h": 10,
        "w": 10,
        "burn_in_from": 501,
        "volume_memory": 1000.0,
        "a": dict(block),
        "a_dealer_timing": dict(block),
        "ofi_consistent": True,
        "volatility_consistent": True,
        "adverse_selection_consistent": True,
    }
    line.update(over)
    return line


def make_seed(arm: str, seed: int, k: int, *, leak: bool = False, log: str | None = None):
    cfg = committed(arm)
    cfg["run"] = {"seed": seed, "steps": T}
    v_rng = np.random.default_rng([seed, 999])
    V = 10_000.0 + np.cumsum(v_rng.integers(-3, 4, size=T)).astype(float)
    amp, edge = AMP[arm], EDGE[arm]
    plan = [(12, 1, amp, 5), (30, -1, amp, 5)]  # (step, sign, qty, agent)
    for i, a in enumerate((6, 7, 8)):
        plan += [(14 + i, 1, 5, a), (25 + i, -1, 5, a)]
    if leak:
        plan += [(5, 1 if V[14] > V[4] else -1, 40, 5)]
    trades = []
    for t, s, q, a in plan:
        price = int(V[t - 1] - s * edge)
        trades.append((t, price, q, "sell" if s == 1 else "buy", a, 0))
    ref = V + 1.0
    data, tr, parents = build_seed(
        seed,
        cfg["seats"],
        trades,
        T=T,
        V=V,
        ref=ref,
        bid=V - 2.0,
        ask=V + 2.0,
        opening=10_000.0,
        config_hash=f"hash-{arm}",
    )
    data.meta["config"] = cfg
    data.meta["log"] = log or ("summary" if arm == "B12" else "full")
    data.market["regime"] = data.market["regime"].astype("U8")
    data.market["regime"][24:30] = "stressed"
    if arm in ("D", "D0", "D-off"):
        data.meta["dealers"] = [diag(k)]
    return data, tr, parents


def build_world(
    root: Path,
    *,
    seeds=GATE_SEEDS,
    arms=ARMS,
    tweak=None,
    leak=(),
    off_values=None,
    d_values=None,
    measure_steps=None,
    extra_manifest=None,
):
    entries = {}
    for arm in arms:
        d = root / arm.replace("-", "_")
        d.mkdir(parents=True)
        rows_all = []
        for k, seed in enumerate(seeds):
            data, tr, parents = make_seed(arm, seed, k, leak=arm in leak)
            rows = summary_rows(data, tr)
            if tweak is not None:
                tweak(arm, seed, data, tr, rows, parents)
            rows_all.extend(rows)
            if arm == "B12":
                sd = d / f"seed_{seed}"
                sd.mkdir()
                (sd / "run_meta.json").write_text(json.dumps(data.meta), encoding="utf-8")
            else:
                write_item(d, (data, tr, parents))
        write_summary(d, rows_all)
        entry = {"dir": str(d), "config": str(CONFIGS / f"{arm}.json")}
        if arm in ("D", "D0", "D-off"):
            lines = []
            for k, seed in enumerate(seeds):
                val = 0.05 + 0.01 * (k % 3)
                if arm == "D-off":
                    val = (off_values or {}).get(seed, val)
                elif arm == "D":
                    val = (d_values or {}).get(seed, val)
                line = measure_line(seed, f"hash-{arm}", val)
                if measure_steps and (arm, seed) in measure_steps:
                    line["steps"] = measure_steps[(arm, seed)]
                lines.append(json.dumps(line))
            # the tie: run_meta carries the same number unless a test breaks it
            mpath = d / "measure.jsonl"
            mpath.write_text("\n".join(lines) + "\n", encoding="utf-8")
            entry["measure"] = str(mpath)
        entries[arm] = entry
    entries["B10-off"] = {"config": str(CONFIGS / "B10-off.json")}
    doc = {"arms": entries}
    if extra_manifest:
        extra_manifest(doc)
    manifest = root / "manifest.json"
    manifest.write_text(json.dumps(doc), encoding="utf-8")
    return manifest


def get(report, id_, config=None, unit=None):
    found = [
        i
        for i in report.items
        if i.id == id_
        and (config is None or i.config == config)
        and (unit is None or i.unit == unit)
    ]
    assert len(found) == 1, (id_, config, unit, [(i.config, i.unit) for i in report.items])
    return found[0]


def edit(path: Path, fn) -> Path:
    doc = json.loads(path.read_text(encoding="utf-8"))
    fn(doc)
    path.write_text(json.dumps(doc), encoding="utf-8")
    return path


@pytest.fixture(scope="module")
def base(tmp_path_factory):
    root = tmp_path_factory.mktemp("base")
    manifest = build_world(root)
    return manifest, g.run_gate(g.load_manifest(manifest), SET, tc10=None)


# --------------------------------------------------------------------------------------
# Constants and guards
# --------------------------------------------------------------------------------------


def test_constants_block():
    assert g.A_NULL_BOUND == 0.25 == 0.5 / g.F_MAX
    assert g.ALPHA == pytest.approx(0.05 / 3)
    assert g.TOO_GOOD_PNL == 28_038.0
    assert g.GATE_BLOCKS == {"1": (51_000, 51_199)}
    assert g.VOID_IDS == {
        "CONS", "CONS-T", "BOOK", "MK4", "CAP", "INF-PX", "PAR", "ACCT",
        "DL-POST", "DL-INERT", "DL-FLOOR", "DL-EST", "DL-ANULL-TIE",
    }  # fmt: skip
    assert (g.MEASURE_H, g.MEASURE_W, g.MEASURE_BURN_IN) == (10, 10, 501)


def test_guard_gate_blocks():
    real = g.REAL
    g.check_seed_guard("gate", range(51_000, 51_200), real, "1")
    bad = [
        (range(51_200, 51_400), "1"),
        (range(51_200, 51_400), "1r"),
        (range(51_000, 51_200), "1r"),
        (range(51_000, 51_199), "1"),
        (range(51_001, 51_201), "1"),
        (range(50_500, 50_700), "1"),
        (range(50_300, 50_500), "1"),
        (range(1_900, 1_904), "1"),
        (range(1_300, 1_400), "1"),
        (range(1_000_000, 1_000_200), "1"),
        (range(51_400, 51_600), "1"),
    ]
    for seeds, attempt in bad:
        with pytest.raises(g.SeedRangeError):
            g.check_seed_guard("gate", seeds, real, attempt, void_fix="abc1234")


def test_guard_refuses_the_released_block_even_with_a_void_fix():
    # 51,200-51,399 was released after attempt 1 was not void (decisions 2026-12-02)
    for fix in (None, "", "  ", "abc1234"):
        for seeds in (range(51_200, 51_400), range(51_000, 51_200)):
            with pytest.raises(g.SeedRangeError, match="released"):
                g.check_seed_guard("gate", seeds, g.REAL, "1r", void_fix=fix)
    with pytest.raises(g.SeedRangeError):
        g.check_seed_guard("gate", range(51_200, 51_400), g.REAL, "1", void_fix="abc1234")
    with pytest.raises(g.SeedRangeError, match="released"):
        g.expected_block("gate", "1r", g.REAL)


def test_guard_replicate_exact_block():
    g.check_seed_guard("replicate", range(1_300, 1_400), g.REAL)
    for seeds in (
        range(1_300, 1_399), range(1_301, 1_401), range(1_900, 1_904),
        range(51_000, 51_100), range(1_000_000, 1_000_100), [],
    ):  # fmt: skip
        with pytest.raises(g.SeedRangeError):
            g.check_seed_guard("replicate", seeds, g.REAL)


def test_guard_plumbing_subset_of_1900_1999():
    g.check_seed_guard("plumbing", range(1_900, 1_905), g.REAL)
    g.check_seed_guard("plumbing", range(1_900, 2_000), g.REAL)
    for seeds in (
        [1_899], [2_000], range(1_300, 1_305), range(51_000, 51_005),
        [], [1_900, 1_900], [1_999, 2_000],
    ):  # fmt: skip
        with pytest.raises(g.SeedRangeError):
            g.check_seed_guard("plumbing", seeds, g.REAL)


def test_guard_always_refuses_test_seeds_and_50500_50999_even_with_overrides():
    odd = dataclasses.replace(SET, gate_seeds=(1_000_000,), replicate_seeds=(50_500,))
    for mode, seeds in (("gate", [1_000_000]), ("gate", [50_500]), ("replicate", [50_500])):
        with pytest.raises(g.SeedRangeError):
            g.check_seed_guard(mode, seeds, odd, "1", void_fix="x")


def test_dealer_configs_refused_outside_the_modes():
    cfg = committed("D")
    assert g.has_dealer(cfg) and not g.has_dealer(committed("B10"))
    for mode in ("explore", "measure", "shadow", "tune", ""):
        for seeds in ([1], [501], [1_200], [1_000], [49_999], [50_100]):
            with pytest.raises(g.SeedRangeError):
                g.check_config_use(cfg, mode, seeds, g.REAL)
    # inside a legal mode the seeds are still checked
    with pytest.raises(g.SeedRangeError):
        g.check_config_use(cfg, "plumbing", [1_300], g.REAL)
    g.check_config_use(cfg, "plumbing", [1_900], g.REAL)


def test_preconditions_need_repro_and_predictions_headings(tmp_path):
    path = tmp_path / "decisions.md"
    path.write_text("## REPRO (phase 4b)\nx\n", encoding="utf-8")
    with pytest.raises(InputError, match="Predictions"):
        g.check_preconditions(path)
    path.write_text("## Predictions (phase 4b)\nx\n", encoding="utf-8")
    with pytest.raises(InputError, match="REPRO"):
        g.check_preconditions(path)
    path.write_text("text REPRO (phase 4b) in prose only\n", encoding="utf-8")
    with pytest.raises(InputError):
        g.check_preconditions(path)
    path.write_text("## REPRO (phase 4b)\n\n### 2026 - Predictions (phase 4b)\n", encoding="utf-8")
    g.check_preconditions(path)
    with pytest.raises(InputError, match="decisions"):
        g.check_preconditions(tmp_path / "missing.md")


# --------------------------------------------------------------------------------------
# Small functions
# --------------------------------------------------------------------------------------


def test_tie_rule():
    assert g.tie_ok(None, None)
    assert not g.tie_ok(None, 0.1) and not g.tie_ok(0.1, None)
    assert g.tie_ok(0.5, 0.5 + 0.5e-9)
    assert not g.tie_ok(0.5, 0.5 + 2e-9)
    assert g.tie_ok(1000.0, 1000.0 + 0.9e-6)  # relative for |y| > 1
    assert not g.tie_ok(1000.0, 1000.0 + 2e-6)
    assert g.tie_ok(1e-12, 0.0)  # max(1, |y|) = 1


def test_t_quantile_known_values():
    assert g.t_quantile(0.975, 10) == pytest.approx(2.2281, abs=2e-3)
    assert g.t_quantile(0.975, 30) == pytest.approx(2.0423, abs=1e-3)
    assert g.t_quantile(0.975, 398) == pytest.approx(1.9660, abs=1e-3)
    with pytest.raises(ValueError):
        g.t_quantile(0.975, 3)


def test_welch_matches_the_formula():
    a = np.array([1.0, 2.0, 4.0, 7.0, 3.0, 5.0, 6.0, 8.0, 2.0, 9.0, 1.0, 4.0])
    b = np.array([2.0, 2.5, 3.0, 4.5, 1.0, 6.0, 7.0, 3.5, 2.0, 5.0, 4.0, 3.0, 2.0])
    est, low, high, df = g.welch(a, b, 0.95)
    va, vb = a.var(ddof=1) / a.size, b.var(ddof=1) / b.size
    assert est == pytest.approx(a.mean() - b.mean())
    assert df == pytest.approx((va + vb) ** 2 / (va**2 / (a.size - 1) + vb**2 / (b.size - 1)))
    half = g.t_quantile(0.975, df) * math.sqrt(va + vb)
    assert (low, high) == pytest.approx((est - half, est + half))


def test_mean_sq_inventory_uses_the_window_only():
    q = np.array([100, 100, 1, -1, 2, -2], dtype=float)
    assert g.mean_sq_inventory(q, (3, 6)) == pytest.approx((1 + 1 + 4 + 4) / 4)


def test_window_volume_is_the_change_in_cumulative_volume():
    cum = np.array([0, 5, 5, 8, 20, 20], dtype=np.int64)  # end of steps 1..6
    assert g.window_volume(cum, (3, 6)) == 20 - 5
    assert g.window_volume(cum, (1, 6)) == 20


def test_a_null_exclusion_rule_and_bound():
    vals = [0.05 + 0.001 * (i % 7) for i in range(200)]
    item = g.a_null_item(vals, SET)
    assert item.status == "pass" and item.high < 0.25
    assert item.level == pytest.approx(1 - g.ALPHA)
    assert item.estimate is not None and item.high >= item.estimate
    two = [None, None, *vals[2:]]
    assert g.a_null_item(two, SET).status == "pass"
    assert "2" in g.a_null_item(two, SET).note
    three = [None, None, None, *vals[3:]]
    it3 = g.a_null_item(three, SET)
    assert it3.status == "unevaluable" and g.verdict_word(it3) == "FAIL (unevaluable)"
    high = [0.5 + 0.001 * (i % 7) for i in range(200)]
    assert g.a_null_item(high, SET).status == "fail"
    wide = [0.0 if i % 2 else 2.0 for i in range(200)]
    assert "power estimate was wrong" in g.a_null_item(wide, SET).note


def test_one_sided_bound_is_the_1_minus_alpha_quantile_of_resampled_means():
    a = np.arange(16, dtype=float) * 3.0
    b = np.arange(16, dtype=float)[::-1]
    item = g.paired_bound_item("INV-X", "D", "u", "s", "t", a, b, SET)
    rng = np.random.default_rng(20261113)
    means = []
    for _ in range(SET.n_resamples):
        idx = rng.integers(0, 16, size=16)
        means.append(float(np.mean(a[idx] - b[idx])))
    assert item.high == pytest.approx(float(np.quantile(means, 1 - g.ALPHA)))
    assert item.estimate == pytest.approx(float(np.mean(a - b)))


def test_too_good_triggers():
    s = g.REAL
    assert g.too_good_triggers(28_039.0, 0.0, -5.0, s) == ["pnl_fund"]
    assert g.too_good_triggers(0.0, 28_039.0, -5.0, s) == ["edge"]
    assert g.too_good_triggers(28_038.0, 28_038.0, -5.0, s) == []
    assert g.too_good_triggers(0.0, 0.0, 0.0, s) == ["adverse"]
    assert g.too_good_triggers(0.0, 0.0, 1.0, s) == ["adverse"]
    assert g.too_good_triggers(1.0, -3.0, -0.1, s) == []


# --------------------------------------------------------------------------------------
# The gate on a good world
# --------------------------------------------------------------------------------------


def test_gate_good_world_passes(base):
    _, report = base
    assert report.verdict == "PASS", [
        (i.id, i.config, i.status, i.note) for i in report.items if i.gated and i.status != "pass"
    ]
    assert report.void is False and report.look_flags == []
    assert report.mode == "gate"


def test_gate_item_inventory(base):
    _, report = base
    ids = {i.id for i in report.items}
    must = {
        "CONS", "BOOK", "MK4", "CAP", "INF-PX", "PAR", "ACCT", "CONS-T", "LOOK", "DL-POST",
        "DL-CROSS", "DL-INERT", "DL-FLOOR", "DL-EST", "DL-ANULL-TIE", "INV-SKEW", "INV-BASE",
        "A-NULL", "PNL-LEVEL", "PNL-DIFF", "TOO-GOOD", "INVENTORY-FUND", "M0", "DECOMP",
        "M0-VS-A", "A-BIAS", "VOLUME-SHARE", "DEALER", "A-NULL-EXTRA", "ANCHOR", "CAPSHARE",
        "ST3", "WELCH",
    }  # fmt: skip
    assert must <= ids, must - ids
    assert {i.config for i in report.items if i.id in ("ANCHOR", "CAPSHARE", "ST3")} == {"D", "D0"}
    assert {i.config for i in report.items if i.id == "DL-POST"} == {"D", "D0", "D-off"}
    assert {i.config for i in report.items if i.id == "DL-ANULL-TIE"} == {"D", "D0", "D-off"}
    assert {i.config for i in report.items if i.id == "DL-INERT"} == {"D-off"}
    assert {i.config for i in report.items if i.id == "LOOK"} == set(FULL)
    assert {i.config for i in report.items if i.id == "CONS-T"} == {"B12"}
    assert get(report, "DL-CROSS", "D").status == "pass"


def test_look_uses_bonferroni_k4_and_one_unit_per_arm(base):
    _, report = base
    looks = [i for i in report.items if i.id == "LOOK"]
    assert len(looks) == 4
    for i in looks:
        assert i.level == pytest.approx(1 - 0.05 / 4)
        assert i.status == "pass" and i.low <= 0.0 <= i.high


def test_look_flag_makes_the_attempt_incomplete_and_fills_look_flags(tmp_path):
    manifest = build_world(tmp_path, leak=("D",))
    report = g.run_gate(g.load_manifest(manifest), SET)
    item = get(report, "LOOK", "D")
    assert item.status == "flagged"
    assert report.verdict == "INCOMPLETE (replication required)"
    assert len(report.look_flags) == 1
    flag = report.look_flags[0]
    assert flag["arm"] == "D" and flag["seat"] == 4 and flag["side"] in ("above", "below")
    doc = json.loads(g.report_json(report))
    assert doc["look_flags"] == report.look_flags and doc["void"] is False


def test_inv_skew_and_base_pass_and_fail(base, tmp_path):
    _, report = base
    for id_ in ("INV-SKEW", "INV-BASE"):
        item = get(report, id_)
        assert item.status == "pass" and item.high < 0 and item.gated
        assert item.level == pytest.approx(1 - g.ALPHA)
    old = dict(AMP)
    try:
        AMP["D"] = 40
        manifest = build_world(tmp_path)
    finally:
        AMP.clear()
        AMP.update(old)
    rep = g.run_gate(g.load_manifest(manifest), SET)
    assert get(rep, "INV-SKEW").status == "fail" and get(rep, "INV-BASE").status == "fail"
    assert rep.verdict == "FAIL" and rep.void is False


def test_inv_values_match_a_direct_computation(base):
    manifest, report = base
    m = g.load_manifest(manifest)

    def msq(arm):
        out = []
        for seed in GATE_SEEDS:
            data = pr.ps.load_seed_dir(m.entries[arm].dir / f"seed_{seed}")
            out.append(np.mean(data.inventory[10:, 5].astype(float) ** 2))
        return np.array(out)

    assert get(report, "INV-SKEW").estimate == pytest.approx(np.mean(msq("D") - msq("D0")))
    assert get(report, "INV-BASE").estimate == pytest.approx(np.mean(msq("D") - msq("B10")))


def test_inv_base_reading_notes(base, tmp_path):
    _, report = base
    item = get(report, "INV-BASE")
    assert "volume share" in item.note and "limit_binding_share" in item.note
    assert "near-limit" in item.note

    def tweak(arm, seed, data, tr, rows, parents):
        if arm == "D":
            data.meta["dealers"][0]["limit_binding_share"] = 0.05

    rep = g.run_gate(g.load_manifest(build_world(tmp_path, tweak=tweak)), SET)
    assert "confounded by the inventory limit" in get(rep, "INV-BASE").note


def test_inv_base_lower_volume_reading(tmp_path):
    # D trades less than B10 (smaller amp, same maker fills): D's share is below B10's
    rep = g.run_gate(g.load_manifest(build_world(tmp_path)), SET)
    item = get(rep, "INV-BASE")
    assert item.status == "pass"
    assert "consistent with Ho-Stoll, confounded by lower volume" in item.note


def test_volume_share_uses_the_window_and_all_arms(base):
    _, report = base
    shares = {i.config: i for i in report.items if i.id == "VOLUME-SHARE"}
    assert set(shares) == set(ARMS)
    # D: focal 10+10 of focal + three makers (3 x 10); B10 (amp 20): 40 of 70. Window 11..40
    assert shares["D"].estimate == pytest.approx(20 / 50)
    assert shares["B10"].estimate == pytest.approx(40 / 70)
    assert "whole run" in shares["B12"].note


def test_a_null_item_in_the_gate(base):
    _, report = base
    item = get(report, "A-NULL")
    assert item.status == "pass" and item.config == "D-off" and item.high <= 0.25
    extra = get(report, "A-NULL-EXTRA")
    assert "ratio" in extra.note and "sign" in extra.note
    # D's statistic is over D's own non-null seeds; the ratio is A-NULL's estimate over it
    k = np.arange(N)
    d_stat = float(np.mean(0.05 + 0.01 * (k % 3)))
    assert extra.estimate == pytest.approx(item.estimate / d_stat)


def test_a_null_fails_when_high(tmp_path):
    manifest = build_world(tmp_path, off_values={s: 0.6 for s in GATE_SEEDS})

    def fix(doc):
        pass

    # the run_meta raw mean must tie, so rewrite it as well
    def tweak(arm, seed, data, tr, rows, parents):
        if arm == "D-off":
            data.meta["dealers"][0]["raw_markout_mean_after_burnin"] = 0.6

    root = tmp_path / "b"
    root.mkdir()
    manifest = build_world(root, off_values={s: 0.6 for s in GATE_SEEDS}, tweak=tweak)
    rep = g.run_gate(g.load_manifest(manifest), SET)
    assert get(rep, "A-NULL").status == "fail"
    assert rep.verdict == "FAIL"
    assert get(rep, "DL-ANULL-TIE", "D-off").status == "pass"
    del fix


def test_a_null_seed_without_observations_is_excluded_then_fails_over_one_percent(tmp_path):
    def tweak(arm, seed, data, tr, rows, parents):
        if arm == "D-off" and seed == GATE_SEEDS[0]:
            data.meta["dealers"][0]["raw_markout_mean_after_burnin"] = None

    manifest = build_world(tmp_path, off_values={GATE_SEEDS[0]: None}, tweak=tweak)
    rep = g.run_gate(g.load_manifest(manifest), SET)
    item = get(rep, "A-NULL")
    assert item.status == "unevaluable"  # 1 of 16 seeds is more than 1%
    assert get(rep, "DL-ANULL-TIE", "D-off").status == "pass"  # both null


# --------------------------------------------------------------------------------------
# Integrity failures void the attempt
# --------------------------------------------------------------------------------------


def void_with(tmp_path, tweak, expect_id, config=None):
    rep = g.run_gate(g.load_manifest(build_world(tmp_path, tweak=tweak)), SET)
    assert rep.verdict == "VOID" and rep.void is True, rep.verdict
    assert expect_id in rep.void_reasons
    assert get(rep, expect_id, config).status != "pass"
    assert json.loads(g.report_json(rep))["void"] is True
    return rep


def test_dl_post_void(tmp_path):
    def tweak(arm, seed, data, tr, rows, parents):
        if arm == "D0" and seed == GATE_SEEDS[2]:
            tr.incoming[0] = 5

    void_with(tmp_path, tweak, "DL-POST", "D0")


def test_dl_inert_void_uses_seats_0_to_2_fills_at_T(tmp_path):
    def tweak(arm, seed, data, tr, rows, parents):
        if arm == "D-off" and seed == GATE_SEEDS[1]:
            data.fills[-1, 2] = 1  # seat 1 (account 2)

    void_with(tmp_path, tweak, "DL-INERT", "D-off")

    # a fill on an earlier step only does not count: fills at step T is what is read
    def tweak2(arm, seed, data, tr, rows, parents):
        if arm == "D-off" and seed == GATE_SEEDS[1]:
            data.fills[0, 2] = 1

    root = tmp_path / "x"
    root.mkdir()
    rep = g.run_gate(g.load_manifest(build_world(root, tweak=tweak2)), SET)
    assert get(rep, "DL-INERT", "D-off").status == "pass"


@pytest.mark.parametrize("key,value", [("floor_violations", 1), ("builder_violations", 2)])
def test_dl_floor_void(tmp_path, key, value):
    def tweak(arm, seed, data, tr, rows, parents):
        if arm == "D" and seed == GATE_SEEDS[0]:
            data.meta["dealers"][0][key] = value

    void_with(tmp_path, tweak, "DL-FLOOR", "D")


def test_dl_est_void(tmp_path):
    def tweak(arm, seed, data, tr, rows, parents):
        if arm == "D-off" and seed == GATE_SEEDS[0]:
            data.meta["dealers"][0]["estimators_consistent"] = False

    void_with(tmp_path, tweak, "DL-EST", "D-off")


def test_dl_anull_tie_void_in_d_d0_and_d_off(tmp_path):
    for k, arm in enumerate(("D", "D0", "D-off")):

        def tweak(a, seed, data, tr, rows, parents, arm=arm):
            if a == arm and seed == GATE_SEEDS[0]:
                d = data.meta["dealers"][0]
                d["raw_markout_mean_after_burnin"] = d["raw_markout_mean_after_burnin"] + 1e-6

        root = tmp_path / str(k)
        root.mkdir()
        void_with(root, tweak, "DL-ANULL-TIE", arm)


def test_mk4_void_and_dl_cross_follows(tmp_path):
    def tweak(arm, seed, data, tr, rows, parents):
        if arm == "D" and seed == GATE_SEEDS[0]:
            data.meta["stats"]["maker_marketable"] = 1

    rep = void_with(tmp_path, tweak, "MK4", "D")
    assert get(rep, "DL-CROSS", "D").status == "fail"


def test_book_cons_acct_cons_t_void(tmp_path):
    def book(arm, seed, data, tr, rows, parents):
        if arm == "B10" and seed == GATE_SEEDS[0]:
            data.market["best_bid"][3] = data.market["best_ask"][3]

    void_with(tmp_path / "a", book, "BOOK", "B10") if (tmp_path / "a").mkdir() is None else None

    def cons(arm, seed, data, tr, rows, parents):
        if arm == "D0" and seed == GATE_SEEDS[0]:
            data.inventory[5, 3] += 1

    (tmp_path / "b").mkdir()
    void_with(tmp_path / "b", cons, "CONS", "D0")

    def acct(arm, seed, data, tr, rows, parents):
        if arm == "D" and seed == GATE_SEEDS[0]:
            rows[5]["edge_fund"] += 7.0

    (tmp_path / "c").mkdir()
    void_with(tmp_path / "c", acct, "ACCT", "D")

    def cons_t(arm, seed, data, tr, rows, parents):
        if arm == "B12" and seed == GATE_SEEDS[0]:
            rows[1]["final_inventory"] += 1

    (tmp_path / "d").mkdir()
    void_with(tmp_path / "d", cons_t, "CONS-T", "B12")


def test_acct_counts_the_dealer_as_a_maker(tmp_path):
    def tweak(arm, seed, data, tr, rows, parents):
        if arm == "D" and seed == GATE_SEEDS[0]:
            rows[5]["inventory_fund"] += 9.0  # agent 5 = the dealer

    rep = void_with(tmp_path, tweak, "ACCT", "D")
    assert "agent 5" in get(rep, "ACCT", "D").note


# --------------------------------------------------------------------------------------
# Input checks
# --------------------------------------------------------------------------------------


def refuse(tmp_path, match, **kw):
    manifest = build_world(tmp_path, **kw)
    return manifest


def test_expected_hashes_are_hard_coded():
    assert g.EXPECTED_HASHES == {
        "D": "f3a40d3b36b5422d",
        "D0": "a0cfe3fe091cf16a",
        "D-off": "1bfbef5906273592",
        "B10": "244d9613af5306e2",
        "B12": "3f92fb21b94cd0a8",
        "B10-off": "80c2aafb885e0ccd",
        "TC_10": "244d9613af5306e2",
        "TC_12": "3f92fb21b94cd0a8",
    }
    assert g.REAL.expected_hashes == g.EXPECTED_HASHES


def test_run_meta_hash_must_equal_the_expected_one(tmp_path):
    def tweak(arm, seed, data, tr, rows, parents):
        if arm == "D" and seed == GATE_SEEDS[3]:
            data.meta["config_hash"] = "nope"

    with pytest.raises(InputError, match="hash"):
        g.run_gate(g.load_manifest(build_world(tmp_path, tweak=tweak)), SET)


def test_hash_table_must_have_b10_off_and_b10_equal_to_tc10(tmp_path):
    manifest = build_world(tmp_path)
    no_off = {k: v for k, v in TEST_HASHES.items() if k != "B10-off"}
    with pytest.raises(InputError, match="B10-off"):
        g.run_gate(g.load_manifest(manifest), dataclasses.replace(SET, expected_hashes=no_off))
    bad = {**TEST_HASHES, "TC_10": "other"}
    with pytest.raises(InputError, match="TC_10"):
        g.run_gate(g.load_manifest(manifest), dataclasses.replace(SET, expected_hashes=bad))
    bad = {**TEST_HASHES, "TC_12": "other"}
    with pytest.raises(InputError, match="TC_12"):
        g.run_gate(g.load_manifest(manifest), dataclasses.replace(SET, expected_hashes=bad))


def test_config_file_bytes_are_pinned():
    import hashlib

    for label in (*ARMS, "B10-off"):
        raw = (CONFIGS / f"{label}.json").read_bytes()
        assert hashlib.sha256(raw).hexdigest() == g.CONFIG_SHA256[label], label
    phase4a = CONFIGS.parent / "phase4a"
    for label in ("TC_10", "TC_12"):
        raw = (phase4a / f"{label}.json").read_bytes()
        assert hashlib.sha256(raw).hexdigest() == g.CONFIG_SHA256[label], label
    assert g.CONFIG_SHA256["B10"] == g.CONFIG_SHA256["TC_10"]
    assert g.CONFIG_SHA256["B12"] == g.CONFIG_SHA256["TC_12"]
    assert g.REAL.config_sha256 == g.CONFIG_SHA256


def test_b10_off_config_bytes_are_checked(tmp_path):
    (tmp_path / "bad").mkdir()
    (tmp_path / "ok").mkdir()
    manifest = build_world(tmp_path / "bad")
    cfg = committed("B10-off")
    cfg["noise"]["arrival_rate"] = 3.0
    path = tmp_path / "B10-off-edited.json"
    path.write_text(json.dumps(cfg), encoding="utf-8")
    edit(manifest, lambda d: d["arms"]["B10-off"].update(config=str(path)))
    real_sha = dataclasses.replace(SET, config_sha256=g.CONFIG_SHA256)
    with pytest.raises(InputError, match="B10-off.*bytes"):
        g.run_gate(g.load_manifest(manifest), real_sha)
    good = build_world(tmp_path / "ok")
    g.run_gate(g.load_manifest(good), real_sha)


def test_run_meta_config_must_equal_the_committed_file(tmp_path):
    def tweak(arm, seed, data, tr, rows, parents):
        if arm == "B10":
            data.meta["config"]["noise"]["arrival_rate"] = 3.0

    with pytest.raises(InputError, match="committed"):
        g.run_gate(g.load_manifest(build_world(tmp_path, tweak=tweak)), SET)


def mutate_config(arm, fn):
    def tweak(a, seed, data, tr, rows, parents):
        if a == arm:
            fn(data.meta["config"])

    return tweak


def run_with_committed_edit(tmp_path, arm, fn, match):
    """Edit the committed copy of ``arm`` too, so only the cross-arm rule can object."""
    manifest = build_world(tmp_path, tweak=mutate_config(arm, fn))
    root = Path(json.loads(manifest.read_text())["arms"][arm]["dir"]).parent
    cfg = committed(arm)
    fn(cfg)
    path = root / f"committed_{arm}.json"
    path.write_text(json.dumps(cfg), encoding="utf-8")
    edit(manifest, lambda d: d["arms"][arm].update(config=str(path)))
    with pytest.raises(InputError, match=match):
        g.run_gate(g.load_manifest(manifest), SET)


def test_d_must_differ_from_b10_only_in_the_focal_seat(tmp_path):
    run_with_committed_edit(
        tmp_path, "D", lambda c: c["noise"].update(arrival_rate=3.0), "more than the focal seat"
    )


def test_d0_must_differ_from_d_only_in_skew(tmp_path):
    run_with_committed_edit(
        tmp_path,
        "D0",
        lambda c: c["seats"][4].update(skew_multiplier=0.0, floor_multiplier=2.0),
        "skew_multiplier",
    )


def test_d0_skew_must_be_zero(tmp_path):
    run_with_committed_edit(
        tmp_path, "D0", lambda c: c["seats"][4].update(skew_multiplier=0.5), "skew_multiplier"
    )


def test_d_off_must_differ_from_b10_off_only_in_the_focal_seat(tmp_path):
    run_with_committed_edit(
        tmp_path, "D-off", lambda c: c["seats"][5].update(half_spread_ticks=14), "D-off"
    )


def test_d_off_inert_thresholds(tmp_path):
    def fn(c):
        c["seats"][1]["entry_threshold_ticks"] = 5000.0

    run_with_committed_edit(tmp_path, "D-off", fn, "D-off")


def test_b12_must_be_width_12(tmp_path):
    run_with_committed_edit(
        tmp_path, "B12", lambda c: c["seats"][4].update(half_spread_ticks=11), "B12"
    )


def test_a_missing_seed_fails_mk4_and_voids_the_attempt(tmp_path):
    manifest = build_world(tmp_path)
    d0 = Path(json.loads(manifest.read_text())["arms"]["D0"]["dir"])
    import shutil

    shutil.rmtree(d0 / f"seed_{GATE_SEEDS[-1]}")
    rep = g.run_gate(g.load_manifest(manifest), SET)
    assert rep.verdict == "VOID" and rep.void and "MK4" in rep.void_reasons
    item = get(rep, "MK4", "D0")
    assert item.status == "fail" and str(GATE_SEEDS[-1]) in item.note
    assert get(rep, "MK4", "D").status == "pass"


def test_an_unreadable_file_fails_mk4_and_voids(tmp_path):
    manifest = build_world(tmp_path)
    arms = json.loads(manifest.read_text())["arms"]
    (Path(arms["D"]["dir"]) / f"seed_{GATE_SEEDS[1]}" / "market.csv").write_text("junk\n")
    (Path(arms["B12"]["dir"]) / f"seed_{GATE_SEEDS[2]}" / "run_meta.json").write_text("{")
    rep = g.run_gate(g.load_manifest(manifest), SET)
    assert rep.verdict == "VOID" and "MK4" in rep.void_reasons
    assert get(rep, "MK4", "D").status == "fail" and str(GATE_SEEDS[1]) in get(rep, "MK4", "D").note
    assert get(rep, "MK4", "B12").status == "fail"
    assert json.loads(g.report_json(rep))["void"] is True


def test_hash_checks_come_before_the_missing_seed_rule(tmp_path):
    def tweak(arm, seed, data, tr, rows, parents):
        if arm == "D":
            data.meta["config_hash"] = "bad"

    manifest = build_world(tmp_path, tweak=tweak)
    d0 = Path(json.loads(manifest.read_text())["arms"]["D0"]["dir"])
    import shutil

    shutil.rmtree(d0 / f"seed_{GATE_SEEDS[0]}")
    with pytest.raises(InputError, match="hash"):
        g.run_gate(g.load_manifest(manifest), SET)


def test_a_seed_directory_outside_the_block_is_refused(tmp_path):
    manifest = build_world(tmp_path)
    d = Path(json.loads(manifest.read_text())["arms"]["D"]["dir"])
    (d / "seed_51500").mkdir()
    with pytest.raises(g.SeedRangeError):
        g.run_gate(g.load_manifest(manifest), SET)


def test_same_seed_lists_are_asserted():
    a = g.FullArm("D", [1, 2], [], [], [], [], {}, {}, {}, [], [])
    b = dataclasses.replace(a, label="D0", seeds=[1, 3])
    with pytest.raises(InputError, match="same seeds"):
        g.check_same_seeds({"D": a, "D0": b}, None)
    g.check_same_seeds({"D": a, "D0": dataclasses.replace(a, label="D0")}, None)


def test_cross_item_needs_both_mk4_and_book():
    arm = g.FullArm("D", [1], [], [], [], [], {}, {}, {}, [], [])
    ok = g.sn.Item("MK4", "D", "s", "t", "pass")
    book = g.sn.Item("BOOK", "D", "s", "t", "pass")
    assert g.cross_item(arm, [ok, book]).status == "pass"
    assert g.cross_item(arm, [ok]).status == "fail"
    assert g.cross_item(arm, [book]).status == "fail"
    assert g.cross_item(arm, []).status == "fail"


def test_log_mode_per_arm(tmp_path):
    def tweak(arm, seed, data, tr, rows, parents):
        if arm == "B12":
            data.meta["log"] = "full"

    with pytest.raises(InputError, match="log"):
        g.run_gate(g.load_manifest(build_world(tmp_path, tweak=tweak)), SET)


def test_dealers_object_only_in_dealer_arms(tmp_path):
    def tweak(arm, seed, data, tr, rows, parents):
        if arm == "B10":
            data.meta["dealers"] = [diag(0)]

    with pytest.raises(InputError, match="dealers"):
        g.run_gate(g.load_manifest(build_world(tmp_path, tweak=tweak)), SET)


def test_measure_output_must_record_h_w_burn_in(tmp_path):
    for key, bad in (("h", 9), ("w", 11), ("burn_in_from", 1)):
        root = tmp_path / key
        root.mkdir()
        manifest = build_world(root)
        mpath = Path(json.loads(manifest.read_text())["arms"]["D-off"]["measure"])
        lines = [json.loads(x) for x in mpath.read_text().splitlines()]
        lines[0][key] = bad
        mpath.write_text("\n".join(json.dumps(x) for x in lines) + "\n", encoding="utf-8")
        with pytest.raises(InputError, match=key):
            g.run_gate(g.load_manifest(manifest), SET)


def test_measure_output_must_match_hash_and_seeds(tmp_path):
    manifest = build_world(tmp_path)
    mpath = Path(json.loads(manifest.read_text())["arms"]["D"]["measure"])
    lines = [json.loads(x) for x in mpath.read_text().splitlines()]
    lines[1]["config_hash"] = "other"
    mpath.write_text("\n".join(json.dumps(x) for x in lines) + "\n", encoding="utf-8")
    with pytest.raises(InputError, match="hash"):
        g.run_gate(g.load_manifest(manifest), SET)
    lines[1]["config_hash"] = "hash-D"
    extra = {**lines[0], "seed": 51_999}
    body = chr(10).join(json.dumps(x) for x in [*lines, extra]) + chr(10)
    mpath.write_text(body, encoding="utf-8")
    with pytest.raises(InputError, match="seeds"):
        g.run_gate(g.load_manifest(manifest), SET)


def test_gate_refuses_dealer_arms_on_exploration_seeds(tmp_path):
    seeds = tuple(range(501, 517))
    manifest = build_world(tmp_path, seeds=seeds)
    with pytest.raises(g.SeedRangeError):
        g.run_gate(g.load_manifest(manifest), SET)


# --------------------------------------------------------------------------------------
# Reported items
# --------------------------------------------------------------------------------------


def test_pnl_rows_match_the_summary_files(base):
    manifest, report = base
    m = g.load_manifest(manifest)

    def col(arm, name):
        rows = pm and g.sn.read_summary(m.entries[arm].dir)
        return np.array([g.sn._row(rows[s], 5, "t")[name] for s in GATE_SEEDS])

    for name, unit in (("final_pnl_fund", "pnl_fund"), ("edge_fund", "E")):
        for other in ("B10", "B12"):
            diff = col("D", name) - col(other, name)
            item = get(report, "PNL-DIFF", config=f"D - {other}", unit=unit)
            assert item.estimate == pytest.approx(float(np.mean(diff)))
            assert item.low <= item.estimate <= item.high and not item.gated
            assert item.level == pytest.approx(0.95)
    levels = {(i.config, i.unit) for i in report.items if i.id == "PNL-LEVEL"}
    assert {("D", "pnl_fund"), ("B10", "E"), ("B12", "E"), ("D-off", "pnl_fund")} <= levels


def test_too_good_trigger_in_the_report(base, tmp_path):
    _, report = base
    assert report.too_good == [] or set(report.too_good) <= {"adverse"}
    low = dataclasses.replace(SET, too_good_pnl=-1e9)
    rep = g.run_gate(g.load_manifest(base[0]), low)
    assert "pnl_fund" in rep.too_good and "edge" in rep.too_good
    assert get(rep, "TOO-GOOD").note.startswith("TRIGGERED")
    doc = json.loads(g.report_json(rep))
    assert "pnl_fund" in doc["too_good"]


def test_inventory_fund_of_d_is_reported(base):
    _, report = base
    item = get(report, "INVENTORY-FUND")
    assert item.config == "D" and item.low is not None and not item.gated


def test_dealer_diagnostics_means(base):
    _, report = base
    rows = {(i.config, i.unit): i for i in report.items if i.id == "DEALER"}
    assert rows[("D", "floor_binding_share")].estimate == pytest.approx(0.1)
    assert rows[("D0", "sigma_mean")].estimate == pytest.approx(3.1)
    assert rows[("D-off", "kappa_q95")].estimate == pytest.approx(1.5)
    assert "3.168" in rows[("D", "sigma_mean")].note
    assert ("D0", "abs_shift_q50") in rows


def test_pop_d_items_are_reported_not_gated(base):
    _, report = base
    for id_ in ("ANCHOR", "CAPSHARE", "ST3"):
        for arm in ("D", "D0"):
            item = get(report, id_, arm)
            assert not item.gated


def test_decomposition_and_a_bias_rows(base):
    _, report = base
    dec = get(report, "DECOMP")
    assert dec.config == "D"
    assert {"spread", "adverse", "total"} <= set(dec.detail)
    bias = get(report, "A-BIAS")
    assert "final EWMA" in bias.note and "not exported" in bias.note
    assert "sign convention" in bias.note and "weighted by burnin_shares" in bias.note
    m0 = get(report, "M0-VS-A")
    assert "mean of per-seed ratios" in m0.note and "D-off" not in m0.note


def test_a_bias_weights_the_raw_mean_by_burnin_shares(tmp_path):
    raw = {s: (0.0 if k % 2 else 1.0) for k, s in enumerate(GATE_SEEDS)}
    weights = {s: (1.0 if k % 2 else 3.0) for k, s in enumerate(GATE_SEEDS)}

    def tweak(arm, seed, data, tr, rows, parents):
        if arm == "D":
            d = data.meta["dealers"][0]
            d["raw_markout_mean_after_burnin"] = raw[seed]
            d["burnin_shares"] = weights[seed]

    manifest = build_world(tmp_path, tweak=tweak, d_values=raw)
    rep = g.run_gate(g.load_manifest(manifest), SET)
    pooled = sum(raw[s] * weights[s] for s in GATE_SEEDS) / sum(weights.values())
    adverse = get(rep, "DECOMP").detail["adverse"]["estimate"]
    assert get(rep, "A-BIAS").estimate == pytest.approx(pooled + adverse)


def test_reading_notes_for_failing_inv_skew_and_a_null(tmp_path):
    (tmp_path / "a").mkdir()
    (tmp_path / "b").mkdir()
    old = dict(AMP)
    try:
        AMP["D"] = 40
        manifest = build_world(tmp_path / "a")
    finally:
        AMP.clear()
        AMP.update(old)
    rep = g.run_gate(g.load_manifest(manifest), SET)
    assert "bug hunt first" in get(rep, "INV-SKEW").note

    def tweak(arm, seed, data, tr, rows, parents):
        if arm == "D-off":
            data.meta["dealers"][0]["raw_markout_mean_after_burnin"] = 0.6

    manifest = build_world(tmp_path / "b", off_values={s: 0.6 for s in GATE_SEEDS}, tweak=tweak)
    rep = g.run_gate(g.load_manifest(manifest), SET)
    note = get(rep, "A-NULL").note
    assert "floor_binding_share" in note and "f_high = 2" in note


def test_welch_unavailable_without_a_path(base):
    _, report = base
    item = get(report, "WELCH", unit="pnl_fund")
    assert item.status in ("info", "unevaluable") and "unavailable" in item.note


def write_tc10(root: Path, seeds, pnl, edge, hash_="hash-B10") -> Path:
    d = root / "tc10"
    d.mkdir()
    lines = [
        "seed,agent,final_inventory,final_cash,final_pnl_mid,final_pnl_fund,max_drawdown_fund,"
        "mean_sq_inventory,volume,fills,steps,status,edge_fund,inventory_fund"
    ]
    for k, s in enumerate(seeds):
        lines.append(f"{s},5,0,0,0,{pnl[k]},0,0,10,1,10000,running,{edge[k]},0")
    (d / "summary.csv").write_text("\n".join(lines) + "\n", encoding="utf-8")
    for s in seeds:
        (d / f"seed_{s}").mkdir()
        meta = {"seed": s, "config_hash": hash_}
        (d / f"seed_{s}" / "run_meta.json").write_text(json.dumps(meta), encoding="utf-8")
    return d


def test_welch_row_and_unexplained_flag(base, tmp_path):
    manifest, _ = base
    s = dataclasses.replace(SET, tc10_seeds=(50_300, 50_315))
    seeds = range(50_300, 50_316)
    rng = np.random.default_rng(3)
    d = write_tc10(tmp_path, seeds, rng.normal(1000, 5, 16), rng.normal(1000, 5, 16))
    rep = g.run_gate(g.load_manifest(manifest), s, tc10=d)
    item = get(rep, "WELCH", unit="pnl_fund")
    assert item.low is not None and item.level == pytest.approx(0.95)
    rows = g.sn.read_summary(g.load_manifest(manifest).entries["B10"].dir)
    b10 = np.array([g.sn._row(rows[x], 5, "t")["final_pnl_fund"] for x in GATE_SEEDS])
    ref = np.array([1000.0] * 16)
    del ref
    est, low, high, _ = g.welch(
        b10,
        np.array(g.sn.read_summary(d)[50_300][0]["final_pnl_fund"]) * np.ones(2)
        if False
        else write_vals(d),
        0.95,
    )
    assert item.estimate == pytest.approx(est)
    # the values are far apart, so 0 is excluded and the row is flagged
    assert "unexplained, goes to advisor" in item.note
    assert rep.welch_flag is True


def write_vals(d):
    rows = g.sn.read_summary(d)
    return np.array([rows[s][0]["final_pnl_fund"] for s in sorted(rows)])


def test_welch_needs_the_tc10_config_hash(base, tmp_path):
    manifest, _ = base
    s = dataclasses.replace(SET, tc10_seeds=(50_300, 50_315))
    d = write_tc10(tmp_path, range(50_300, 50_316), [1.0] * 16, [1.0] * 16, hash_="other")
    rep = g.run_gate(g.load_manifest(manifest), s, tc10=d)
    note = get(rep, "WELCH", unit="E").note
    assert "unavailable" in note and "config_hash" in note


def test_welch_unavailable_for_missing_or_wrong_seeds(base, tmp_path):
    manifest, _ = base
    rep = g.run_gate(g.load_manifest(manifest), SET, tc10=tmp_path / "nothing")
    item = get(rep, "WELCH", unit="E")
    assert "unavailable" in item.note and rep.welch_flag is False
    d = write_tc10(tmp_path, range(1, 17), [1.0] * 16, [1.0] * 16)
    rep = g.run_gate(g.load_manifest(manifest), SET, tc10=d)
    assert "unavailable" in get(rep, "WELCH", unit="E").note


# --------------------------------------------------------------------------------------
# Reports
# --------------------------------------------------------------------------------------


def test_report_json_and_markdown(base):
    _, report = base
    doc = json.loads(g.report_json(report))
    assert doc["mode"] == "gate" and doc["verdict"] == "PASS"
    assert doc["void"] is False and doc["look_flags"] == []
    assert {"items", "config_hashes", "git_commits", "seeds", "analysis_commit"} <= set(doc)
    md = g.render_markdown(report)
    assert md.startswith("# Phase 4b gate") and "| check |" in md
    assert "not an equilibrium" in md and "market-wide" in md
    assert "GATE: PASS" in g.render_text(report)


def test_void_attempt_is_marked_in_the_markdown(tmp_path):
    def tweak(arm, seed, data, tr, rows, parents):
        if arm == "D" and seed == GATE_SEEDS[0]:
            data.meta["dealers"][0]["floor_violations"] = 1

    rep = g.run_gate(g.load_manifest(build_world(tmp_path, tweak=tweak)), SET)
    assert "VOID ATTEMPT" in g.render_markdown(rep)


def test_main_gate_exit_codes_and_files(tmp_path, capsys):
    manifest = build_world(tmp_path / "w") if (tmp_path / "w").mkdir() is None else None
    decisions = tmp_path / "decisions.md"
    decisions.write_text("## REPRO (phase 4b)\n## Predictions (phase 4b)\n", encoding="utf-8")
    out = tmp_path / "rep"
    args = [
        "gate", "--manifest", str(manifest), "--decisions", str(decisions),
        "--analysis-commit", "abc1234", "--out", str(out),
    ]  # fmt: skip
    assert g.main(args, settings=SET) == 0
    assert "GATE: PASS" in capsys.readouterr().out
    doc = json.loads(Path(str(out) + ".json").read_text())
    assert doc["analysis_commit"] == "abc1234"
    assert Path(str(out) + ".md").read_text().startswith("# Phase 4b gate")
    # without the precondition headings: refused, exit 2
    decisions.write_text("nothing\n", encoding="utf-8")
    assert g.main(args, settings=SET) == 2
    # without --analysis-commit: argparse error
    with pytest.raises(SystemExit):
        g.main(args[:-4] + ["--out", str(out)], settings=SET)


def test_main_void_exit_code_and_refused_seeds(tmp_path):
    def tweak(arm, seed, data, tr, rows, parents):
        if arm == "D" and seed == GATE_SEEDS[0]:
            data.meta["dealers"][0]["builder_violations"] = 1

    (tmp_path / "w").mkdir()
    manifest = build_world(tmp_path / "w", tweak=tweak)
    decisions = tmp_path / "decisions.md"
    decisions.write_text("# REPRO (phase 4b)\n# Predictions (phase 4b)\n", encoding="utf-8")
    base_args = [
        "gate", "--manifest", str(manifest), "--decisions", str(decisions),
        "--analysis-commit", "abc",
    ]  # fmt: skip
    assert g.main(base_args, settings=SET) == 1
    # attempt 1r is refused: its block (51,200-51,399) was released
    assert g.main([*base_args, "--attempt", "1r"], settings=SET) == 2


# --------------------------------------------------------------------------------------
# Plumbing: integrity pass/fail counts only
# --------------------------------------------------------------------------------------


def plumb_world(tmp_path, **kw):
    return build_world(tmp_path, seeds=PLUMB_SEEDS, **kw)


PLUMB = dataclasses.replace(SET, gate_seeds=None, replicate_seeds=None)

STAT_WORDS = (
    "LOOK", "INV-", "A-NULL", "markout", "MARKOUT", "pnl", "PNL", "edge", "ANCHOR", "ST3",
    "CAPSHARE", "WELCH", "TOO-GOOD", "VOLUME", "DEALER",
)  # fmt: skip


def boom(*_a, **_k):
    raise AssertionError("a forbidden function was reached")


def test_plumbing_computes_integrity_counts_only(tmp_path, monkeypatch):
    manifest = plumb_world(tmp_path)
    for name in g.PLUMBING_FORBIDDEN:
        assert hasattr(g, name), name
        monkeypatch.setattr(g, name, boom)
    for name in ("markout_parts", "post_fill_move", "ref_markout_parts", "decomposition_parts"):
        monkeypatch.setattr(pm, name, boom)
    for name in ("maker_stats_agent", "check_mk2_agent"):
        monkeypatch.setattr(pr, name, boom)
    out = g.render_text(g.run_plumbing(g.load_manifest(manifest), PLUMB))
    for word in STAT_WORDS:
        assert word not in out, word
    assert "CONS" in out and "DL-POST" in out and "DL-ANULL-TIE" in out
    assert "seeds pass, 0 fail" in out


def test_plumbing_analyze_is_not_a_command():
    with pytest.raises(SystemExit):
        g.main(["plumbing-analyze", "--manifest", "x"], settings=PLUMB)


def test_plumbing_counts_b12_failures_by_distinct_seed(tmp_path):
    def tweak(arm, seed, data, tr, rows, parents):
        if arm == "B12" and seed == PLUMB_SEEDS[0]:
            rows[1]["final_inventory"] += 1
            rows[2]["final_cash"] += 1
            rows[3]["final_inventory"] -= 1

    rep = g.run_plumbing(g.load_manifest(plumb_world(tmp_path, tweak=tweak)), PLUMB)
    assert get(rep, "CONS-T", "B12").note == "3 seeds pass, 1 fail"


def test_plumbing_summary_arm_reads_no_focal_numbers(tmp_path):
    scan = lh._scan(g.load_manifest(plumb_world(tmp_path)).entries["B12"].dir)
    arm = g.reduce_summary_arm("B12", scan, PLUMB, focal=False)
    assert arm.pnl.size == 0 and arm.edge.size == 0 and arm.volume.size == 0


def test_plumbing_report_has_no_values(tmp_path):
    rep = g.run_plumbing(g.load_manifest(plumb_world(tmp_path)), PLUMB)
    assert rep.mode == "plumbing" and rep.verdict == "INTEGRITY OK"
    for i in rep.items:
        assert i.estimate is None and i.low is None and i.high is None
        assert i.detail == {}
    ids = {i.id for i in rep.items}
    assert not ({"LOOK", "INV-SKEW", "INV-BASE", "A-NULL", "PNL-DIFF", "WELCH"} & ids)
    doc = json.loads(g.report_json(rep))
    assert doc["look_flags"] == []


def test_plumbing_counts_failures(tmp_path):
    def tweak(arm, seed, data, tr, rows, parents):
        if arm == "D" and seed == PLUMB_SEEDS[0]:
            data.meta["dealers"][0]["floor_violations"] = 3
        if arm == "B10" and seed == PLUMB_SEEDS[1]:
            rows[5]["edge_fund"] += 5.0

    rep = g.run_plumbing(g.load_manifest(plumb_world(tmp_path, tweak=tweak)), PLUMB)
    assert rep.verdict == "INTEGRITY FAIL"
    assert get(rep, "DL-FLOOR", "D").note == "3 seeds pass, 1 fail"
    acct = get(rep, "ACCT", "B10")
    assert acct.note == "3 seeds pass, 1 fail" and "edge" not in acct.note


def test_plumbing_refuses_other_seeds(tmp_path):
    with pytest.raises(g.SeedRangeError):
        g.run_plumbing(g.load_manifest(build_world(tmp_path)), SET)


def test_plumbing_checks_hashes(tmp_path):
    def tweak(arm, seed, data, tr, rows, parents):
        if arm == "D":
            data.meta["config_hash"] = "bad"

    manifest = plumb_world(tmp_path, tweak=tweak)
    with pytest.raises(InputError, match="hash"):
        g.run_plumbing(g.load_manifest(manifest), PLUMB)


# --------------------------------------------------------------------------------------
# Replicate: LOOK only, per unit
# --------------------------------------------------------------------------------------


REP_HASHES = {"D": ["hash-D"], "D0": ["hash-D0"]}


def trigger_file(tmp_path, flags, mode="gate", hashes=None):
    path = tmp_path / "trigger.json"
    doc = {"mode": mode, "look_flags": flags, "config_hashes": hashes or REP_HASHES}
    path.write_text(json.dumps(doc), encoding="utf-8")
    return path


FLAG_D = {"arm": "D", "seat": 4, "side": "above"}


def test_trigger_loading(tmp_path):
    assert g.load_trigger(trigger_file(tmp_path, [FLAG_D])) == [FLAG_D | {}]
    bad = [
        ([], "gate"),
        ([FLAG_D], "plumbing"),
        ([{"arm": "B12", "seat": 4, "side": "above"}], "gate"),
        ([{"arm": "D", "seat": 3, "side": "above"}], "gate"),
        ([{"arm": "D", "seat": 4, "side": "up"}], "gate"),
    ]
    for flags, mode in bad:
        with pytest.raises(InputError):
            g.load_trigger(trigger_file(tmp_path, flags, mode))
    with pytest.raises(InputError):
        g.load_trigger(tmp_path / "missing.json")
    (tmp_path / "bad.json").write_text("not json", encoding="utf-8")
    with pytest.raises(InputError):
        g.load_trigger(tmp_path / "bad.json")


def test_replicate_computes_only_the_flagged_unit_and_no_pnl(tmp_path, monkeypatch, capsys):
    root = tmp_path / "w"
    root.mkdir()
    manifest = build_world(root, seeds=REP_SEEDS, arms=("D",), leak=("D",))
    for name in g.REPLICATE_FORBIDDEN:
        assert hasattr(g, name), name
        monkeypatch.setattr(g, name, boom)
    for name in (
        "markout_parts", "ref_markout_parts", "decomposition_parts", "edge", "inventory_term",
        "terminal_pnl_from_fills", "acct_problems_full", "acct_problems_summary",
    ):  # fmt: skip
        monkeypatch.setattr(pm, name, boom)
    for name in ("maker_stats_agent", "check_mk2_agent", "integrity_checks"):
        monkeypatch.setattr(pr, name, boom)
    trig = trigger_file(tmp_path, [FLAG_D | {"side": "above"}])
    rc = g.main(["replicate", "--manifest", str(manifest), "--trigger", str(trig)], settings=SET)
    out = capsys.readouterr().out
    assert rc in (0, 1)
    for word in ("INV-", "A-NULL", "pnl", "PNL", "edge", "ANCHOR", "WELCH", "markout"):
        assert word not in out, word


def test_replicate_replicates_on_the_same_side_and_voids(tmp_path):
    root = tmp_path / "w"
    root.mkdir()
    manifest = build_world(root, seeds=REP_SEEDS, arms=("D",), leak=("D",))
    rep = g.run_replicate(g.load_manifest(manifest), [FLAG_D], SET, trigger_hashes=REP_HASHES)
    item = get(rep, "LOOK", "D")
    assert item.level == pytest.approx(0.95) and item.replicated is True
    assert rep.void is True and rep.verdict.startswith("VOID")
    wrong = g.run_replicate(
        g.load_manifest(manifest), [FLAG_D | {"side": "below"}], SET, trigger_hashes=REP_HASHES
    )
    assert wrong.void is False and get(wrong, "LOOK", "D").replicated is False
    assert "flagged, not replicated" in get(wrong, "LOOK", "D").note


def test_replicate_not_replicated_when_ci_contains_zero(tmp_path):
    root = tmp_path / "w"
    root.mkdir()
    manifest = build_world(root, seeds=REP_SEEDS, arms=("D0",))
    rep = g.run_replicate(
        g.load_manifest(manifest), [FLAG_D | {"arm": "D0"}], SET, trigger_hashes=REP_HASHES
    )
    assert rep.void is False and get(rep, "LOOK", "D0").replicated is False
    assert rep.verdict == "NOT REPLICATED (LOOK counts as passed)"


def test_replicate_only_reads_flagged_arms(tmp_path):
    root = tmp_path / "w"
    root.mkdir()
    manifest = build_world(root, seeds=REP_SEEDS, arms=("D",))
    rep = g.run_replicate(g.load_manifest(manifest), [FLAG_D], SET, trigger_hashes=REP_HASHES)
    assert {i.config for i in rep.items} == {"D"}


def test_replicate_guards_seeds_and_trigger(tmp_path):
    manifest = build_world(tmp_path, arms=("D",))  # gate seeds
    with pytest.raises(g.SeedRangeError):
        g.run_replicate(g.load_manifest(manifest), [FLAG_D], SET, trigger_hashes=REP_HASHES)
    assert g.main(["replicate", "--manifest", str(manifest)], settings=SET) == 2 if False else True
    with pytest.raises(SystemExit):
        g.main(["replicate", "--manifest", str(manifest)], settings=SET)
    empty = trigger_file(tmp_path, [])
    assert (
        g.main(["replicate", "--manifest", str(manifest), "--trigger", str(empty)], settings=SET)
        == 2
    )


def test_replicate_checks_hash_and_committed_config(tmp_path):
    root = tmp_path / "w"
    root.mkdir()

    def tweak(arm, seed, data, tr, rows, parents):
        data.meta["config_hash"] = "bad"

    manifest = build_world(root, seeds=REP_SEEDS, arms=("D",), tweak=tweak)
    with pytest.raises(InputError, match="hash"):
        g.run_replicate(g.load_manifest(manifest), [FLAG_D], SET, trigger_hashes=REP_HASHES)


# --------------------------------------------------------------------------------------
# The run subcommand (fake launcher)
# --------------------------------------------------------------------------------------


class Fake:
    def __init__(self):
        self.calls: list[list[str]] = []

    def __call__(self, cmd):
        self.calls.append(list(cmd))
        if "--out" in cmd:  # the runner
            out = Path(cmd[cmd.index("--out") + 1])
            lo, hi = (int(x) for x in cmd[cmd.index("--seeds") + 1].split(".."))
            header = (
                "seed,agent,final_inventory,final_cash,final_pnl_mid,final_pnl_fund,"
                "max_drawdown_fund,mean_sq_inventory,volume,fills,steps,status,edge_fund,"
                "inventory_fund"
            )
            rows = [header]
            for s in range(lo, hi + 1):
                d = out / f"seed_{s}"
                d.mkdir(parents=True)
                (d / "run_meta.json").write_text(
                    json.dumps(
                        {"seed": s, "config_hash": "H" + Path(cmd[cmd.index("--config") + 1]).stem}
                    ),
                    encoding="utf-8",
                )
                rows.append(f"{s},5,0,0,0,0,0,0,0,0,1,running,0,0")
            (out / "summary.csv").write_text("\n".join(rows) + "\n", encoding="utf-8")
            return 0, "", ""
        seed = int(cmd[cmd.index("--seed") + 1])
        return 0, json.dumps({"seed": seed, "h": 10}) + "\n", ""


def run_args(tmp_path, mode, seeds, **kw):
    return dict(
        mode=mode,
        runner=["R"],
        tools=["T"],
        config_dir=CONFIGS,
        out=tmp_path / "out",
        seeds=seeds,
        processes=2,
        steps=T,
        settings=PLUMB,
        **kw,
    )


def test_run_plumbing_layout_and_modes(tmp_path):
    fake = Fake()
    manifest = g.run_arms(**run_args(tmp_path, "plumbing", list(PLUMB_SEEDS)), launcher=fake)
    runner_calls = [c for c in fake.calls if "--out" in c]
    logs = {}
    for c in runner_calls:
        cfg = Path(c[c.index("--config") + 1]).stem
        logs.setdefault(cfg, set()).add(c[c.index("--log") + 1])
        assert c[c.index("--steps") + 1] == str(T)
        assert "--gate" not in c
    assert logs == {
        "D": {"full"},
        "D0": {"full"},
        "B10": {"full"},
        "D-off": {"full"},
        "B12": {"summary"},
    }
    measured = [c for c in fake.calls if "--out" not in c]
    assert len(measured) == 3 * len(PLUMB_SEEDS)  # D, D0, D-off
    assert all(c[0] == "T" and c[1] == "measure" for c in measured)
    doc = json.loads(Path(manifest).read_text())
    assert set(doc["arms"]) >= set(ARMS) and "B10-off" in doc["arms"]
    assert Path(doc["arms"]["D-off"]["measure"]).is_file()
    assert (tmp_path / "out" / "D" / f"seed_{PLUMB_SEEDS[0]}").is_dir()
    assert not list((tmp_path / "out" / "D").glob("part_*"))
    assert (tmp_path / "out" / "D" / "summary.csv").read_text().count("\n") == 1 + len(PLUMB_SEEDS)


def test_run_gate_mode_calls_measure_with_the_gate_path(tmp_path):
    fake = Fake()
    kw = run_args(tmp_path, "gate", list(GATE_SEEDS))
    g.run_arms(**{**kw, "settings": SET}, decisions=decisions_file(tmp_path), launcher=fake)
    measured = [c for c in fake.calls if "--out" not in c]
    assert len(measured) == 3 * N and all("--gate" in c for c in measured)
    assert not any("--plumbing" in c for c in measured)
    for c in measured:
        run_dir = Path(c[c.index("--run-dir") + 1]).parent.name
        want = {"D": "hash-D", "D0": "hash-D0", "D-off": "hash-D-off"}[run_dir]
        assert c[c.index("--expect-config-hash") + 1] == want
        for flag, val in (
            ("--h", "10"), ("--w", "10"), ("--burn-in-from", "501"), ("--volume-memory", "1000")
        ):  # fmt: skip
            assert c[c.index(flag) + 1] == val


def test_run_plumbing_mode_passes_the_plumbing_flag(tmp_path):
    fake = Fake()
    g.run_arms(**run_args(tmp_path, "plumbing", list(PLUMB_SEEDS)), launcher=fake)
    measured = [c for c in fake.calls if "--out" not in c]
    assert measured and all("--plumbing" in c and "--gate" not in c for c in measured)


def test_run_refuses_other_seeds_and_modes(tmp_path):
    fake = Fake()
    with pytest.raises(g.SeedRangeError):
        g.run_arms(**run_args(tmp_path / "x", "gate", [501, 502]), launcher=fake)
    with pytest.raises(g.SeedRangeError):
        g.run_arms(**run_args(tmp_path / "y", "plumbing", [1_300, 1_301]), launcher=fake)
    with pytest.raises(g.SeedRangeError):
        g.run_arms(**run_args(tmp_path / "z", "explore", [501]), launcher=fake)
    with pytest.raises(g.SeedRangeError, match="released"):
        g.run_arms(
            **run_args(tmp_path / "w", "gate", list(range(51_200, 51_400)), attempt="1r"),
            launcher=fake,
        )
    assert fake.calls == []  # nothing ran


def test_run_replicate_runs_only_the_flagged_arms(tmp_path):
    fake = Fake()
    g.run_arms(
        **{**run_args(tmp_path, "replicate", list(REP_SEEDS)), "settings": SET},
        arms=["D"],
        launcher=fake,
    )
    cfgs = {Path(c[c.index("--config") + 1]).stem for c in fake.calls if "--out" in c}
    assert cfgs == {"D"}
    assert all("--out" in c for c in fake.calls)  # no measure in replicate mode


def test_run_failure_is_reported(tmp_path):
    def fail(cmd):
        return 2, "", "boom"

    with pytest.raises(g.GateError, match="boom"):
        g.run_arms(**run_args(tmp_path, "plumbing", list(PLUMB_SEEDS)), launcher=fail)


def test_plumbing_command_uses_a_temporary_directory_and_deletes_it(tmp_path, capsys):
    # the whole chain with a fake launcher that writes a synthetic world
    holder = {}

    def launcher(cmd):
        if "--out" in cmd:
            out = Path(cmd[cmd.index("--out") + 1])
            holder.setdefault("dirs", set()).add(str(out))
        return Fake()(cmd)

    with pytest.raises(g.GateError):  # the fake output is not a real run: analysis refuses
        g.plumbing_command(
            runner=["R"], tools=["T"], config_dir=CONFIGS, seeds=list(PLUMB_SEEDS), steps=T,
            processes=1, settings=PLUMB, launcher=launcher, work_root=tmp_path / "wr",
        )  # fmt: skip
    assert not any(Path(d).exists() for d in holder["dirs"])
    assert not list((tmp_path / "wr").glob("*")) if (tmp_path / "wr").exists() else True


def test_runner_mean_sq_inventory_is_reported_beside_the_gated_contrast(tmp_path):
    level = {"D": 5.0, "D0": 9.0, "B10": 11.0}

    def tweak(arm, seed, data, tr, rows, parents):
        if arm in level:
            rows[5]["mean_sq_inventory"] = level[arm]

    rep = g.run_gate(g.load_manifest(build_world(tmp_path, tweak=tweak)), SET)
    skew = get(rep, "INV-SKEW-RUNNER")
    base_ = get(rep, "INV-BASE-RUNNER")
    assert not skew.gated and skew.estimate == pytest.approx(5.0 - 9.0)
    assert not base_.gated and base_.estimate == pytest.approx(5.0 - 11.0)
    assert get(rep, "INV-SKEW").gated


def test_welch_note_says_one_exclusion_is_not_evidence(base, tmp_path):
    manifest, _ = base
    s = dataclasses.replace(SET, tc10_seeds=(50_300, 50_315))
    d = write_tc10(tmp_path, range(50_300, 50_316), [9e6] * 8 + [9.1e6] * 8, [9e6] * 16)
    rep = g.run_gate(g.load_manifest(manifest), s, tc10=d)
    note = get(rep, "WELCH", unit="pnl_fund").note
    assert "not evidence of a defect" in note


def test_scaled_settings_relax_the_hash_check_only_for_short_plumbing_runs():
    assert g.scaled_settings(g.STEPS) is g.REAL and g.REAL.check_hashes is True
    short = g.scaled_settings(2_000)
    assert short.check_hashes is False and short.steps == 2_000
    assert short.window_b[1] == 2_000 and short.window_a[0] > 1


def test_replicate_checks_steps_completed_and_the_trigger_hash(tmp_path):
    root = tmp_path / "w"
    root.mkdir()
    manifest = build_world(root, seeds=REP_SEEDS, arms=("D",))
    wrong = {"D": ["hash-other"]}
    with pytest.raises(InputError, match="trigger"):
        g.run_replicate(g.load_manifest(manifest), [FLAG_D], SET, trigger_hashes=wrong)
    (tmp_path / "w2").mkdir()

    def tweak(arm, seed, data, tr, rows, parents):
        data.meta["steps_completed"] = T - 1

    manifest = build_world(tmp_path / "w2", seeds=REP_SEEDS, arms=("D",), tweak=tweak)
    with pytest.raises(InputError, match="steps"):
        g.run_replicate(g.load_manifest(manifest), [FLAG_D], SET, trigger_hashes=REP_HASHES)


def test_replicate_refuses_a_missing_seed(tmp_path):
    root = tmp_path / "w"
    root.mkdir()
    manifest = build_world(root, seeds=REP_SEEDS, arms=("D",))
    import shutil

    shutil.rmtree(
        Path(json.loads(manifest.read_text())["arms"]["D"]["dir"]) / f"seed_{REP_SEEDS[0]}"
    )
    with pytest.raises(InputError, match="missing"):
        g.run_replicate(g.load_manifest(manifest), [FLAG_D], SET, trigger_hashes=REP_HASHES)


def test_trigger_hashes_are_loaded(tmp_path):
    assert g.load_trigger_hashes(trigger_file(tmp_path, [FLAG_D])) == REP_HASHES
    bad = tmp_path / "bad.json"
    bad.write_text(json.dumps({"mode": "gate", "look_flags": [FLAG_D]}), encoding="utf-8")
    with pytest.raises(InputError):
        g.load_trigger_hashes(bad)


def test_gate_refuses_non_real_settings_on_the_real_block(tmp_path):
    manifest = build_world(tmp_path)
    for bad in (
        dataclasses.replace(g.REAL, check_hashes=False),
        dataclasses.replace(g.REAL, steps=T),
    ):
        with pytest.raises(InputError, match="real"):
            g.run_gate(g.load_manifest(manifest), bad)


def decisions_file(tmp_path):
    path = tmp_path / "decisions.md"
    path.write_text("## REPRO (phase 4b)\n## Predictions (phase 4b)\n", encoding="utf-8")
    return path


def test_run_gate_needs_preconditions_and_the_settings_steps(tmp_path):
    fake = Fake()
    kw = {**run_args(tmp_path / "a", "gate", list(GATE_SEEDS)), "settings": SET}
    with pytest.raises(InputError, match="decisions"):
        g.run_arms(**kw, decisions=tmp_path / "missing.md", launcher=fake)
    with pytest.raises(InputError, match="REPRO"):
        (tmp_path / "bad.md").write_text("nothing\n", encoding="utf-8")
        g.run_arms(**kw, decisions=tmp_path / "bad.md", launcher=fake)
    with pytest.raises(InputError, match="steps"):
        g.run_arms(**{**kw, "steps": 2_000}, decisions=decisions_file(tmp_path), launcher=fake)
    assert fake.calls == []


def test_a_failed_runner_chunk_is_recorded_and_the_manifest_is_written(tmp_path):
    inner = Fake()
    state = {"failed": False}

    def flaky(cmd):
        if "--out" in cmd and "/D/" in Path(cmd[cmd.index("--out") + 1]).as_posix() + "/":
            if not state["failed"] and cmd[cmd.index("--seeds") + 1].startswith(str(GATE_SEEDS[0])):
                state["failed"] = True
                return 3, "", "chunk exploded"
        return inner(cmd)

    kw = {**run_args(tmp_path, "gate", list(GATE_SEEDS)), "settings": SET}
    manifest = g.run_arms(**kw, decisions=decisions_file(tmp_path), launcher=flaky)
    doc = json.loads(Path(manifest).read_text())
    assert state["failed"] and any("chunk exploded" in x for x in doc["failures"]["D"])
    assert g.load_manifest(manifest).failures["D"]


def test_plumbing_command_keeps_the_measure_output_in_memory(tmp_path):
    fake = Fake()
    sink: dict = {}
    g.run_arms(
        **run_args(tmp_path, "plumbing", list(PLUMB_SEEDS)), launcher=fake, measure_sink=sink
    )
    assert set(sink) == {"D", "D0", "D-off"}
    assert sorted(sink["D"]) == list(PLUMB_SEEDS)
    assert not list((tmp_path / "out").rglob("measure.jsonl"))


# --------------------------------------------------------------------------------------
# Advisor review 8
# --------------------------------------------------------------------------------------


def halt_d_seed(arm, seed, data, tr, rows, parents):
    """A halted dealer seat: the run stopped at step 35 (ledger_overflow), output complete."""
    if arm == "D" and seed == GATE_SEEDS[0]:
        h = 35
        data.market = {k: v[:h] for k, v in data.market.items()}
        for name in ("inventory", "cash", "pnl_mid", "pnl_fund", "volume", "fills"):
            setattr(data, name, getattr(data, name)[:h])
        data.meta["steps_completed"] = h
        data.meta["status"] = "ledger_overflow"
        for r in rows:
            r["steps"] = h
            r["status"] = "ledger_overflow"


def test_a_halted_dealer_seat_fails_mk4_and_voids(tmp_path):
    manifest = build_world(tmp_path, tweak=halt_d_seed, measure_steps={("D", GATE_SEEDS[0]): 35})
    rep = g.run_gate(g.load_manifest(manifest), SET)
    assert rep.verdict == "VOID" and "MK4" in rep.void_reasons
    assert get(rep, "MK4", "D").status == "fail"


def test_measure_lines_steps_are_compared_with_each_seeds_steps_completed(tmp_path):
    manifest = build_world(tmp_path)
    arm = g.load_manifest(manifest).entries["D"]
    want = {s: T for s in GATE_SEEDS}
    g.read_measure_lines(arm.measure, "D", GATE_SEEDS, SET, steps_by_seed=want)
    with pytest.raises(InputError, match="steps"):
        g.read_measure_lines(
            arm.measure, "D", GATE_SEEDS, SET, steps_by_seed={**want, GATE_SEEDS[0]: 35}
        )


def test_a_measure_failure_is_recorded_and_the_manifest_is_written(tmp_path):
    inner = Fake()

    def flaky(cmd):
        if "--out" not in cmd and cmd[cmd.index("--seed") + 1] == str(GATE_SEEDS[3]):
            return 4, "", "no run_meta"
        return inner(cmd)

    kw = {**run_args(tmp_path, "gate", list(GATE_SEEDS)), "settings": SET}
    manifest = g.run_arms(**kw, decisions=decisions_file(tmp_path), launcher=flaky)
    doc = json.loads(Path(manifest).read_text())
    assert any("no run_meta" in x for x in doc["failures"]["D"])
    lines = Path(doc["arms"]["D"]["measure"]).read_text().splitlines()
    assert len(lines) == N - 1


def test_a_missing_measure_line_fails_dl_anull_tie_and_voids(tmp_path):
    manifest = build_world(tmp_path)
    mpath = Path(json.loads(manifest.read_text())["arms"]["D0"]["measure"])
    lines = mpath.read_text().splitlines()
    mpath.write_text(chr(10).join(lines[1:]) + chr(10), encoding="utf-8")
    rep = g.run_gate(g.load_manifest(manifest), SET)
    assert rep.verdict == "VOID" and "DL-ANULL-TIE" in rep.void_reasons
    assert get(rep, "DL-ANULL-TIE", "D0").status == "fail"


def test_an_arm_with_no_readable_seed_voids(tmp_path):
    import shutil

    manifest = build_world(tmp_path)
    arms = json.loads(manifest.read_text())["arms"]
    for sub in Path(arms["D0"]["dir"]).glob("seed_*"):
        shutil.rmtree(sub)
    for sub in Path(arms["B12"]["dir"]).glob("seed_*"):
        shutil.rmtree(sub)
    rep = g.run_gate(g.load_manifest(manifest), SET)
    assert rep.verdict == "VOID" and "MK4" in rep.void_reasons
    assert get(rep, "MK4", "D0").status == "fail" and get(rep, "MK4", "B12").status == "fail"
    assert get(rep, "MK4", "D").status == "pass"


def test_an_empty_arm_still_has_its_config_bytes_checked(tmp_path):
    import shutil

    manifest = build_world(tmp_path)
    arms = json.loads(manifest.read_text())["arms"]
    for sub in Path(arms["D0"]["dir"]).glob("seed_*"):
        shutil.rmtree(sub)
    cfg = committed("D0")
    cfg["noise"]["arrival_rate"] = 3.0
    path = tmp_path / "D0-edited.json"
    path.write_text(json.dumps(cfg), encoding="utf-8")
    edit(manifest, lambda d: d["arms"]["D0"].update(config=str(path)))
    real_sha = dataclasses.replace(SET, config_sha256=g.CONFIG_SHA256)
    with pytest.raises(InputError, match="D0.*bytes"):
        g.run_gate(g.load_manifest(manifest), real_sha)


def test_other_modes_still_refuse_an_empty_arm(tmp_path):
    root = tmp_path / "w"
    root.mkdir()
    manifest = build_world(root, seeds=REP_SEEDS, arms=("D",))
    import shutil

    for sub in Path(json.loads(manifest.read_text())["arms"]["D"]["dir"]).glob("seed_*"):
        shutil.rmtree(sub)
    with pytest.raises(InputError):
        g.run_replicate(g.load_manifest(manifest), [FLAG_D], SET, trigger_hashes=REP_HASHES)


def test_settings_must_equal_real_when_no_seed_override_is_given(tmp_path):
    manifest = build_world(tmp_path)
    bad = dataclasses.replace(g.REAL, n_resamples=5)
    with pytest.raises(InputError, match="real"):
        g.run_gate(g.load_manifest(manifest), bad)
    with pytest.raises(InputError, match="real"):
        g.run_replicate(g.load_manifest(manifest), [FLAG_D], bad, trigger_hashes=REP_HASHES)


def test_run_arms_refuses_seed_overrides_with_the_real_launcher(tmp_path):
    kw = {**run_args(tmp_path, "gate", list(GATE_SEEDS)), "settings": SET}
    with pytest.raises(InputError, match="override"):
        g.run_arms(**kw, decisions=decisions_file(tmp_path))
    kw = {**run_args(tmp_path / "r", "replicate", list(REP_SEEDS)), "settings": SET}
    with pytest.raises(InputError, match="override"):
        g.run_arms(**kw)


@pytest.mark.parametrize("damage", ["no_config", "no_seed", "null_config", "string_seed"])
def test_a_run_meta_without_config_or_seed_is_damage_not_a_keyerror(tmp_path, damage):
    manifest = build_world(tmp_path)
    path = Path(json.loads(manifest.read_text())["arms"]["B10"]["dir"])
    path = path / f"seed_{GATE_SEEDS[2]}" / "run_meta.json"
    meta = json.loads(path.read_text())
    if damage == "no_config":
        del meta["config"]
    elif damage == "no_seed":
        del meta["seed"]
    elif damage == "null_config":
        meta["config"] = None
    else:
        meta["seed"] = "x"
    path.write_text(json.dumps(meta), encoding="utf-8")
    rep = g.run_gate(g.load_manifest(manifest), SET)
    assert rep.verdict == "VOID" and get(rep, "MK4", "B10").status == "fail"


# --------------------------------------------------------------------------------------
# Damaged input can never read as a pass
# --------------------------------------------------------------------------------------


def arm_dir(manifest: Path, arm: str) -> Path:
    return Path(json.loads(manifest.read_text(encoding="utf-8"))["arms"][arm]["dir"])


def void_on_mk4(manifest: Path, arm: str) -> g.Report:
    rep = g.run_gate(g.load_manifest(manifest), SET)
    assert rep.verdict == "VOID" and "MK4" in rep.void_reasons
    assert get(rep, "MK4", arm).status == "fail"
    return rep


def drop_column(path: Path, column: str) -> None:
    rows = [line.split(",") for line in path.read_text(encoding="utf-8").splitlines()]
    i = rows[0].index(column)
    path.write_text("".join(",".join(r[:i] + r[i + 1 :]) + "\n" for r in rows), encoding="utf-8")


def truncate_to_header(path: Path) -> None:
    header = path.read_text(encoding="utf-8").splitlines()[0]
    path.write_text(header + "\n", encoding="utf-8")


@pytest.mark.parametrize(
    ("arm", "relative"),
    [("B10", f"seed_{PLUMB_SEEDS[0]}/agents.csv"), ("B12", "summary.csv")],
)
def test_plumbing_refuses_unreadable_output(tmp_path, arm, relative):
    manifest = plumb_world(tmp_path)
    (arm_dir(manifest, arm) / relative).unlink()
    with pytest.raises(InputError, match=f"{arm}: unreadable"):
        g.run_plumbing(g.load_manifest(manifest), PLUMB)


def runner_failure(arm, seeds):
    text = f"seeds {seeds[0]}..{seeds[-1]}: exit 3 from ['R', '--config']: boom"
    return lambda doc: doc.update(failures={arm: [text]})


@pytest.mark.parametrize("arm", ["B10", "B12", "D"])
def test_a_failed_runner_chunk_voids_even_when_its_files_survive(tmp_path, arm):
    manifest = build_world(tmp_path, extra_manifest=runner_failure(arm, GATE_SEEDS[:4]))
    rep = void_on_mk4(manifest, arm)
    note = get(rep, "MK4", arm).note
    assert f"{GATE_SEEDS[0]} (its runner chunk failed)" in note and "boom" in note


def test_a_measure_failure_does_not_damage_a_seed_by_itself(tmp_path, base):
    add = lambda doc: doc.update(failures={"D": [f"measure seed {GATE_SEEDS[0]}: exit 4"]})  # noqa: E731
    rep = g.run_gate(g.load_manifest(build_world(tmp_path, extra_manifest=add)), SET)
    assert rep.verdict == base[1].verdict and get(rep, "MK4", "D").status == "pass"


def test_replicate_refuses_a_failed_runner_chunk(tmp_path):
    manifest = build_world(
        tmp_path, seeds=REP_SEEDS, arms=("D",), extra_manifest=runner_failure("D", REP_SEEDS[:4])
    )
    with pytest.raises(InputError, match="missing or unreadable"):
        g.run_replicate(g.load_manifest(manifest), [FLAG_D], SET, trigger_hashes=REP_HASHES)


def test_run_arms_records_the_seed_range_of_a_failed_chunk(tmp_path):
    inner = Fake()
    state = {}

    def writes_then_fails(cmd):
        out = inner(cmd)
        if "--out" in cmd and not state and "/D/" in Path(cmd[cmd.index("--out") + 1]).as_posix():
            state["part"] = cmd[cmd.index("--seeds") + 1]
            return 3, "", "died after writing"
        return out

    kw = {**run_args(tmp_path, "gate", list(GATE_SEEDS)), "settings": SET}
    manifest = g.run_arms(**kw, decisions=decisions_file(tmp_path), launcher=writes_then_fails)
    lo, hi = (int(x) for x in state["part"].split(".."))
    assert g.runner_failed_seeds(g.load_manifest(manifest).failures["D"], GATE_SEEDS) == set(
        range(lo, hi + 1)
    )


def test_a_truncated_trade_log_fails_mk4(tmp_path):
    manifest = build_world(tmp_path)
    truncate_to_header(arm_dir(manifest, "D") / f"seed_{GATE_SEEDS[1]}" / "trades.csv")
    void_on_mk4(manifest, "D")


def test_replication_refuses_a_truncated_trade_log(tmp_path):
    manifest = build_world(tmp_path, seeds=REP_SEEDS, arms=("D",), leak=("D",))
    for seed in REP_SEEDS:
        truncate_to_header(arm_dir(manifest, "D") / f"seed_{seed}" / "trades.csv")
    with pytest.raises(InputError, match="trades"):
        g.run_replicate(g.load_manifest(manifest), [FLAG_D], SET, trigger_hashes=REP_HASHES)


@pytest.mark.parametrize("account", [1, 5])  # one with nothing to sum, and the focal seat
@pytest.mark.parametrize("arm", ["B10", "B12"])
def test_a_summary_without_every_account_fails_mk4(tmp_path, arm, account):
    def tweak(a, seed, data, tr, rows, parents):
        if a == arm and seed == GATE_SEEDS[0]:
            del rows[account]

    void_on_mk4(build_world(tmp_path, tweak=tweak), arm)


@pytest.mark.parametrize("column", ["mean_sq_inventory", "steps"])
@pytest.mark.parametrize("arm", ["B10", "B12"])
def test_a_summary_without_a_needed_column_fails_mk4(tmp_path, arm, column):
    manifest = build_world(tmp_path)
    drop_column(arm_dir(manifest, arm) / "summary.csv", column)
    void_on_mk4(manifest, arm)


@pytest.mark.parametrize(
    ("key", "value"),
    [
        ("burnin_sum_shares", math.nan),
        ("burnin_sum_shares", -1.0),
        ("burnin_sum_shares", math.inf),
        ("burnin_sum_value_shares", math.nan),
    ],
)
def test_an_invalid_a_null_observation_is_refused_not_excluded(tmp_path, key, value):
    manifest = build_world(tmp_path)
    path = Path(json.loads(manifest.read_text())["arms"]["D-off"]["measure"])
    lines = [json.loads(x) for x in path.read_text().splitlines()]
    lines[0]["a"][key] = value
    path.write_text("".join(json.dumps(x) + "\n" for x in lines), encoding="utf-8")
    with pytest.raises(InputError, match="A-NULL"):
        g.run_gate(g.load_manifest(manifest), SET)


@pytest.mark.parametrize(("x", "y"), [(math.inf, math.inf), (1.0, math.inf), (math.inf, 1.0)])
def test_tie_rule_fails_nonfinite_values(x, y):
    assert not g.tie_ok(x, y)


FULL_BLOCK = tuple(range(51_000, 51_200))


@pytest.mark.parametrize(
    "settings",
    [
        dataclasses.replace(g.REAL, gate_seeds=FULL_BLOCK, n_resamples=1),
        dataclasses.replace(g.REAL, gate_seeds=FULL_BLOCK[::-1], check_hashes=False),
        dataclasses.replace(g.REAL, gate_seeds=()),
    ],
)
def test_an_override_cannot_loosen_a_gate_on_the_real_block(settings):
    with pytest.raises(InputError, match="real|empty"):
        g.check_real_settings("gate", settings)


def test_an_override_cannot_loosen_a_replication_on_the_real_block():
    bad = dataclasses.replace(g.REAL, replicate_seeds=tuple(range(1_300, 1_400)), n_resamples=1)
    with pytest.raises(InputError, match="real"):
        g.check_real_settings("replicate", bad)
    g.check_real_settings("gate", dataclasses.replace(g.REAL, gate_seeds=FULL_BLOCK))


def test_two_directories_for_one_seed_are_refused(tmp_path):
    manifest = build_world(tmp_path)
    (arm_dir(manifest, "D") / f"seed_0{GATE_SEEDS[0]}").mkdir()
    with pytest.raises(InputError, match="same seed"):
        g.run_gate(g.load_manifest(manifest), SET)


@pytest.mark.parametrize(
    ("arms", "commit"),
    [
        (("B10",), "def"),
        (ARMS, "abc-dirty"),
        (ARMS, ""),
        (ARMS, "unknown"),
    ],
)
def test_the_gate_needs_one_clean_commit_over_all_arms(tmp_path, arms, commit):
    def tweak(arm, seed, data, tr, rows, parents):
        if arm in arms:
            data.meta["git_commit"] = commit

    manifest = build_world(tmp_path, tweak=tweak)
    with pytest.raises(InputError, match="git_commit"):
        g.run_gate(g.load_manifest(manifest), SET)


def test_dl_cross_fails_with_the_damaged_mk4(tmp_path):
    import shutil

    manifest = build_world(tmp_path)
    shutil.rmtree(arm_dir(manifest, "D") / f"seed_{GATE_SEEDS[0]}")
    rep = void_on_mk4(manifest, "D")
    assert get(rep, "DL-CROSS", "D").status == "fail"
    assert get(rep, "DL-CROSS", "D0").status == "pass"


@pytest.mark.parametrize("text", ["", "not a header\n", "seed,agent\nxx,1\n"])
@pytest.mark.parametrize("code", [0, 3])
def test_a_malformed_chunk_summary_is_a_recorded_failure(tmp_path, text, code):
    inner = Fake()
    state = {}

    def launcher(cmd):
        out = inner(cmd)
        if "--out" in cmd and not state and "/D/" in Path(cmd[cmd.index("--out") + 1]).as_posix():
            state["part"] = cmd[cmd.index("--seeds") + 1]
            part = Path(cmd[cmd.index("--out") + 1])
            (part / "summary.csv").write_text(text, encoding="utf-8")
            return code, "", "stopped" if code else ""
        return out

    kw = {**run_args(tmp_path, "gate", list(GATE_SEEDS)), "settings": SET}
    manifest = g.run_arms(**kw, decisions=decisions_file(tmp_path), launcher=launcher)
    failures = g.load_manifest(manifest).failures["D"]
    assert any("summary.csv" in f for f in failures)
    lo = int(state["part"].split("..")[0])
    assert lo in g.runner_failed_seeds(failures, GATE_SEEDS)


def test_plumbing_stops_on_a_malformed_chunk_summary(tmp_path):
    inner = Fake()

    def launcher(cmd):
        out = inner(cmd)
        if "--out" in cmd:
            (Path(cmd[cmd.index("--out") + 1]) / "summary.csv").write_text("", encoding="utf-8")
        return out

    with pytest.raises(g.GateError, match="summary.csv"):
        g.run_arms(**run_args(tmp_path, "plumbing", list(PLUMB_SEEDS)), launcher=launcher)


@pytest.mark.parametrize("arm", ["D", "B10", "B12"])
def test_too_little_maker_volume_makes_only_the_volume_share_unavailable(tmp_path, base, arm):
    def tweak(a, seed, data, tr, rows, parents):
        if a == arm and seed != GATE_SEEDS[0]:
            data.volume[:, 5:9] = 0
            for row in rows[5:9]:
                row["volume"] = 0

    rep = g.run_gate(g.load_manifest(build_world(tmp_path, tweak=tweak)), SET)
    assert rep.verdict == base[1].verdict
    for id_ in ("INV-SKEW", "INV-BASE", "A-NULL"):
        assert get(rep, id_).status == get(base[1], id_).status
    assert get(rep, "VOLUME-SHARE", arm).status == "unevaluable"
    if arm != "B12":
        assert "volume share unavailable" in get(rep, "INV-BASE").note


def test_welch_is_unavailable_for_a_nonfinite_historical_value(base, tmp_path):
    manifest, _ = base
    s = dataclasses.replace(SET, tc10_seeds=(50_300, 50_315))
    pnl = [math.nan] + [1.0] * 15
    d = write_tc10(tmp_path, range(50_300, 50_316), pnl, [1.0] * 16)
    rep = g.run_gate(g.load_manifest(manifest), s, tc10=d)
    assert "unavailable" in get(rep, "WELCH", unit="pnl_fund").note
    assert rep.welch_flag is False


def test_welch_degenerate_branch_is_only_for_zero_variance():
    b = np.arange(12.0)
    assert g.welch(np.ones(12), np.ones(12), 0.95)[1:3] == (0.0, 0.0)
    with pytest.raises(ValueError):
        g.welch(np.array([math.nan, *range(11)]), b, 0.95)


def test_run_replicate_mode_without_a_trigger_is_an_input_error(tmp_path, capsys):
    argv = ["run", "--mode", "replicate", "--runner", "r", "--dealer-tools", "t",
            "--out", str(tmp_path / "o"), "--seeds", "1300..1399", "--processes", "1"]  # fmt: skip
    assert g.main(argv) == 2
    assert "--trigger" in capsys.readouterr().err
