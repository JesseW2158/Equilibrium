"""Tests for equilibrium_analysis.phase2_long_horizon (ST1-LH).

Synthetic data only. The tiny ``Settings`` below exist only for these tests; the command line
uses ``REAL``. Every expected number is worked out in a comment.
"""

import math

import numpy as np
import pytest
from test_phase2_sanity import make_seed, write_batch

from equilibrium_analysis import phase2_long_horizon as lh
from equilibrium_analysis import phase2_sanity as ps
from equilibrium_analysis.phase2_long_horizon import INCONCLUSIVE, MATERIAL, NO_DRIFT
from equilibrium_analysis.phase2_sanity import InputError, SeedData

# T = 40: burn-in steps 1-4, four windows of 9 steps covering 5-40.
SMALL = lh.Settings(
    steps=40,
    burn_in=4,
    n_windows=4,
    window_len=9,
    window_a=(5, 13),
    window_b=(32, 40),
    min_seeds=3,
    n_resamples=200,
)
# T = 44: burn-in 4, eight windows of 5 steps covering 5-44.
EIGHT = lh.Settings(
    steps=44,
    burn_in=4,
    n_windows=8,
    window_len=5,
    window_a=(5, 9),
    window_b=(40, 44),
    min_seeds=3,
    n_resamples=200,
)
IDS = (1, 2, 3)


def seed_from_windows(
    seed: int,
    spreads,
    s: lh.Settings = SMALL,
    *,
    depths=None,
    maker: bool = False,
    burn_spread: float = 1000.0,
    one_sided_steps=(),
    **kw,
) -> SeedData:
    """Spread constant within each window; burn-in steps get ``burn_spread``."""
    spread = np.full(s.steps, burn_spread)
    depth = np.full(s.steps, 10.0)
    for k, (a, b) in enumerate(lh.window_bounds(s)):
        spread[a - 1 : b] = spreads[k]
        if depths is not None:
            depth[a - 1 : b] = depths[k]
    ask = 100.0 + spread
    for step in one_sided_steps:
        ask[step - 1] = math.nan
    return make_seed(
        seed,
        s.steps,
        maker=maker,
        bid=np.full(s.steps, 100.0),
        ask=ask,
        bid_depth=depth / 2,
        ask_depth=depth / 2,
        config_hash=kw.pop("config_hash", "hashM" if maker else "hashN"),
        k=float(seed),
        **kw,
    )


def flat(seed, s=SMALL, **kw):
    return seed_from_windows(seed, [4.0] * s.n_windows, s, **kw)


def batches(n_fn, m_fn, ids=IDS):
    return [n_fn(i, False) for i in ids], [m_fn(i, True) for i in ids]


# --------------------------------------------------------------------------------------
# Windows and constants
# --------------------------------------------------------------------------------------


def test_real_settings_are_the_spec_values():
    r = lh.REAL
    assert (r.steps, r.burn_in, r.n_windows, r.window_len) == (50_000, 2_000, 16, 3_000)
    assert r.rate_steps == 10_000 and r.band == 0.01
    assert r.window_a == (1_001, 4_000) and r.window_b == (7_001, 10_000)
    assert r.n_resamples == 10_000 and r.min_seeds == 100
    assert lh.BOOTSTRAP_SEED == 20261113 and lh.BOOTSTRAP_LEVEL == 0.95
    assert lh.SEED_RANGE == (1, 999)


def test_real_windows_are_16_covering_2001_to_50000():
    w = lh.window_bounds(lh.REAL)
    assert len(w) == 16
    assert w[0] == (2_001, 5_000) and w[-1] == (47_001, 50_000)
    assert all(b - a + 1 == 3_000 for a, b in w)
    assert all(w[k][1] + 1 == w[k + 1][0] for k in range(15))


def test_burn_in_never_enters_a_window():
    # burn-in spread is 1000; every window is 4. If a burn-in step leaked, means would exceed 4.
    sd = flat(1)
    means = lh.window_spread_means(sd, SMALL)
    assert means.shape == (4,) and np.all(means == 4.0)


# --------------------------------------------------------------------------------------
# Slope statistics
# --------------------------------------------------------------------------------------


def test_ols_slope_exact():
    y = np.array([1.0, 3.0, 5.0, 7.0])
    assert lh.ols_slope(y) == pytest.approx(2.0)
    assert lh.ols_slope(np.array([2.0, 2.0, 2.0])) == pytest.approx(0.0)


def test_rate_conversion():
    # b per window, window_len = 9 steps: r = b * 10,000 / 9
    assert lh.rate(0.009, SMALL) == pytest.approx(0.009 * 10_000 / 9)
    assert lh.rate(0.001, lh.REAL) == pytest.approx(0.001 * 10_000 / 3_000)


def test_lh1_recovers_known_log_linear_slope():
    b0 = 0.02
    deltas = [-0.004, 0.0, 0.004, -0.002, 0.002]
    n_seeds = [
        seed_from_windows(i + 1, 4.0 * np.exp((b0 + d) * np.arange(4)), SMALL)
        for i, d in enumerate(deltas)
    ]
    summaries = [lh.summarize(sd, "N", SMALL) for sd in n_seeds]
    expected = np.mean([lh.rate(b0 + d, SMALL) for d in deltas])
    cell = lh.lh_cell("LH1", "N", summaries, SMALL, st3_failed=False)
    assert cell.estimate == pytest.approx(expected, rel=1e-9)
    assert cell.low <= expected <= cell.high
    assert cell.n_unevaluable == 0
    # a per-seed slope is recovered exactly too
    assert summaries[0].spread_rate == pytest.approx(lh.rate(b0 - 0.004, SMALL))


def test_lh1_zero_slope_ci_covers_zero():
    rng = np.random.default_rng(7)
    seeds = [
        seed_from_windows(i, 4.0 * np.exp(rng.normal(0.0, 0.05, 4)), SMALL) for i in range(1, 41)
    ]
    summaries = [lh.summarize(sd, "N", SMALL) for sd in seeds]
    cell = lh.lh_cell("LH1", "N", summaries, SMALL, st3_failed=False)
    assert cell.low < 0.0 < cell.high


def test_lh2_depth_slope():
    depths = 20.0 * np.exp(0.03 * np.arange(4))
    seeds = [seed_from_windows(i, [4.0] * 4, SMALL, depths=depths) for i in IDS]
    summaries = [lh.summarize(sd, "N", SMALL) for sd in seeds]
    cell = lh.lh_cell("LH2", "N", summaries, SMALL, st3_failed=False)
    assert cell.estimate == pytest.approx(lh.rate(0.03, SMALL))
    lh1 = lh.lh_cell("LH1", "N", summaries, SMALL, st3_failed=False)
    assert lh1.estimate == pytest.approx(0.0, abs=1e-12)


def test_planted_transient_shows_in_first_half_only():
    rng = np.random.default_rng(3)
    base = np.array([8.0, 7.0, 6.0, 5.0, 4.0, 4.0, 4.0, 4.0])
    seeds = [
        seed_from_windows(i, base * np.exp(rng.normal(0.0, 0.01, 8)), EIGHT) for i in range(1, 21)
    ]
    summaries = [lh.summarize(sd, "N", EIGHT) for sd in seeds]
    first, second = lh.lh3_cells("N", summaries, EIGHT)
    assert first.high < 0.0  # clearly negative first-half slope
    assert second.low < 0.0 < second.high  # second half is flat
    assert abs(second.estimate) < abs(first.estimate) / 10


def test_lh4_reproduces_check_st1():
    rng = np.random.default_rng(11)
    seeds = [
        seed_from_windows(i, 4.0 * np.exp(rng.normal(0.01, 0.1, 4)), SMALL) for i in range(1, 9)
    ]
    # make the LH4 windows (steps 5-13 and 32-40) cover distinct steps with distinct levels
    psettings = ps.Settings(
        steps=40,
        window_a=SMALL.window_a,
        window_b=SMALL.window_b,
        window_full=(5, 40),
        min_seeds=3,
        n_resamples=SMALL.n_resamples,
    )
    expected = ps.check_st1(seeds, "N", psettings)
    summaries = [lh.summarize(sd, "N", SMALL) for sd in seeds]
    got = lh.lh4_stat("N", summaries, SMALL)
    assert got.estimate == pytest.approx(expected.estimate, rel=1e-12)
    assert got.low == pytest.approx(expected.low, rel=1e-12)
    assert got.high == pytest.approx(expected.high, rel=1e-12)


def test_lh5_pooled_window_means():
    s1 = seed_from_windows(1, [2.0, 4.0, 6.0, 8.0], SMALL, depths=[10, 20, 30, 40])
    s2 = seed_from_windows(2, [4.0, 6.0, 8.0, 10.0], SMALL, depths=[20, 30, 40, 50])
    summaries = [lh.summarize(sd, "N", SMALL) for sd in (s1, s2)]
    spread, depth = lh.lh5_means(summaries)
    assert spread.tolist() == [3.0, 5.0, 7.0, 9.0]
    assert depth.tolist() == [15.0, 25.0, 35.0, 45.0]


# --------------------------------------------------------------------------------------
# Reading
# --------------------------------------------------------------------------------------


def iv(est, low, high):
    return lh.Interval(est, low, high, 0.95)


def test_classify_cell_three_outcomes():
    c = lh.classify_cell
    assert c(iv(0.0, -0.005, 0.005), 0.01, unevaluable=0, st3_failed=False) == NO_DRIFT
    assert c(iv(0.0, -0.01, 0.01), 0.01, unevaluable=0, st3_failed=False) == NO_DRIFT  # edges ok
    assert c(iv(0.02, 0.011, 0.03), 0.01, unevaluable=0, st3_failed=False) == MATERIAL
    assert c(iv(-0.02, -0.03, -0.011), 0.01, unevaluable=0, st3_failed=False) == MATERIAL
    assert c(iv(0.01, 0.005, 0.02), 0.01, unevaluable=0, st3_failed=False) == INCONCLUSIVE
    assert c(iv(0.0, -0.02, 0.02), 0.01, unevaluable=0, st3_failed=False) == INCONCLUSIVE
    # a CI that touches the band edge from outside is still inside only if low > band
    assert c(iv(0.02, 0.01, 0.03), 0.01, unevaluable=0, st3_failed=False) == INCONCLUSIVE


def test_classify_cell_unevaluable_and_st3_cap():
    c = lh.classify_cell
    assert c(None, 0.01, unevaluable=2, st3_failed=False) == INCONCLUSIVE
    assert c(iv(0.0, -0.005, 0.005), 0.01, unevaluable=1, st3_failed=False) == INCONCLUSIVE
    assert c(iv(0.0, -0.005, 0.005), 0.01, unevaluable=0, st3_failed=True) == INCONCLUSIVE
    # an ST3 failure never softens a material finding
    assert c(iv(0.02, 0.011, 0.03), 0.01, unevaluable=0, st3_failed=True) == MATERIAL
    assert c(iv(-0.02, -0.03, -0.011), 0.01, unevaluable=0, st3_failed=True) == MATERIAL


def test_overall_reading_is_the_worst_cell():
    o = lh.overall_reading
    assert o([NO_DRIFT] * 4) == NO_DRIFT
    assert o([NO_DRIFT, NO_DRIFT, INCONCLUSIVE, NO_DRIFT]) == INCONCLUSIVE
    assert o([NO_DRIFT, INCONCLUSIVE, MATERIAL, NO_DRIFT]) == MATERIAL
    assert o([INCONCLUSIVE] * 4) == INCONCLUSIVE


def run(n, m, s=SMALL):
    return lh.run_lh(n, m, s)


def clean_pair(s=SMALL):
    return [flat(i, s) for i in IDS], [flat(i, s, maker=True) for i in IDS]


def drifting(i, s=SMALL, maker=False):
    return seed_from_windows(i, 4.0 * np.exp(0.2 * np.arange(s.n_windows)), s, maker=maker)


def cell(report, id_, config):
    found = [c for c in report.cells if c.id == id_ and c.config == config]
    assert len(found) == 1
    return found[0]


def test_pipeline_no_drift_reading():
    n, m = clean_pair()
    report = run(n, m)
    assert report.valid and report.reading == NO_DRIFT
    assert {c.classification for c in report.cells} == {NO_DRIFT}
    assert len(report.cells) == 4


def test_pipeline_material_drift_in_one_cell_gives_material():
    n = [drifting(i) for i in IDS]
    m = [flat(i, SMALL, maker=True) for i in IDS]
    report = run(n, m)
    assert cell(report, "LH1", "N").classification == MATERIAL
    assert cell(report, "LH1", "M").classification == NO_DRIFT
    assert report.reading == MATERIAL


def test_pipeline_unevaluable_seed_makes_lh1_inconclusive_never_dropped():
    # seed 2 has no two-sided step in window 2 (steps 23-31)
    bad = flat(2, one_sided_steps=range(23, 32))
    n = [flat(1), bad, flat(3)]
    m = [flat(i, maker=True) for i in IDS]
    report = run(n, m)
    assert cell(report, "LH1", "N").classification == INCONCLUSIVE
    assert cell(report, "LH1", "N").n_unevaluable == 1
    assert cell(report, "LH1", "M").classification == NO_DRIFT
    assert report.reading == INCONCLUSIVE
    # without the ST3 cap the unevaluable seed alone still gives inconclusive and is counted
    summaries = [lh.summarize(sd, "N", SMALL) for sd in n]
    c = lh.lh_cell("LH1", "N", summaries, SMALL, st3_failed=False)
    assert c.classification == INCONCLUSIVE
    assert c.n_unevaluable == 1 and c.n_seeds == 3 and c.estimate is None
    assert "unevaluable" in c.note and "1 of 3" in c.note
    # depth does not depend on both sides being present
    d = lh.lh_cell("LH2", "N", summaries, SMALL, st3_failed=False)
    assert d.classification == NO_DRIFT and d.n_unevaluable == 0


def test_pipeline_st3_failure_caps_that_config_only():
    # 3 one-sided steps in each seed of N: share 33/36 < 0.95
    sparse = [flat(i, one_sided_steps=(6, 7, 8)) for i in IDS]
    m = [flat(i, maker=True) for i in IDS]
    report = run(sparse, m)
    st3 = {r.config: r for r in report.integrity if r.id == "ST3-LH"}
    assert st3["N"].passed is False and st3["M"].passed is True
    assert cell(report, "LH1", "N").classification == INCONCLUSIVE
    assert cell(report, "LH2", "N").classification == INCONCLUSIVE
    assert cell(report, "LH1", "M").classification == NO_DRIFT
    assert report.valid  # an ST3 failure never discards the run
    assert report.reading == INCONCLUSIVE


def test_st3_window_is_burn_in_to_end():
    # one-sided steps inside the burn-in must not count
    seeds = [flat(i, one_sided_steps=(1, 2, 3, 4)) for i in IDS]
    st3 = lh.check_st3_lh([lh.summarize(sd, "N", SMALL) for sd in seeds], "N")
    assert st3.passed is True and st3.estimate == 1.0


def test_cons_failure_invalidates_the_run():
    n, m = clean_pair()
    m[1].cash[10, 0] += 1  # cash no longer sums to 0 at step 11
    report = run(n, m)
    assert not report.valid and report.reading is None
    cons = [r for r in report.integrity if r.id == "CONS" and r.config == "M"][0]
    assert cons.passed is False


def test_mk4_failure_invalidates_the_run():
    n = [flat(i, rejected_orders=1) for i in IDS]
    m = [flat(i, maker=True) for i in IDS]
    report = run(n, m)
    assert not report.valid and report.reading is None
    md = lh.render_markdown(report)
    assert "INVALID" in md and "no reading" in md.lower()


# --------------------------------------------------------------------------------------
# Input validation
# --------------------------------------------------------------------------------------


def test_input_errors():
    n, m = clean_pair()
    with pytest.raises(InputError, match="1-999"):
        run([flat(i + 50_000) for i in range(3)], [flat(i + 50_000, maker=True) for i in range(3)])
    with pytest.raises(InputError, match="same seed set"):
        run(n, [flat(i, maker=True) for i in (1, 2, 4)])
    with pytest.raises(InputError, match="dirty"):
        run([flat(i, commit="abc-dirty") for i in IDS], m)
    with pytest.raises(InputError, match="config_hash"):
        run([flat(1), flat(2), flat(3, config_hash="other")], m)
    with pytest.raises(InputError, match="at least"):
        run(n[:2], m[:2])
    with pytest.raises(InputError, match="steps_requested"):
        run(n, m, lh.Settings(**{**SMALL.__dict__, "steps": 41}))


# --------------------------------------------------------------------------------------
# Separation from the maker analysis
# --------------------------------------------------------------------------------------

MAKER_FUNCTIONS = (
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


def _boom_all(monkeypatch):
    def boom(*_a, **_k):
        raise AssertionError("the LH entry point reached a maker function")

    for name in MAKER_FUNCTIONS:
        monkeypatch.setattr(ps, name, boom)


def test_lh_never_calls_a_maker_function(monkeypatch, tmp_path, capsys):
    _boom_all(monkeypatch)
    n, m = clean_pair()
    report = run(n, m)
    assert report.reading == NO_DRIFT
    n_dir = write_batch(tmp_path / "n", n)
    m_dir = write_batch(tmp_path / "m", m)
    assert lh.main(["--noise", str(n_dir), "--maker", str(m_dir)], settings=SMALL) == 0
    capsys.readouterr()


def test_maker_columns_do_not_reach_the_result():
    n = [flat(i) for i in IDS]
    a = run(n, [flat(i, maker=True, fills=np.ones(40)) for i in IDS])
    b = run(
        n, [flat(i, maker=True, fills=np.arange(40) * 7, volume=np.arange(40) * 3) for i in IDS]
    )
    assert lh.render_markdown(a) == lh.render_markdown(b)
    text = lh.render_markdown(a).lower()
    for word in ("pnl", "fills", "inventory"):
        assert word not in text


# --------------------------------------------------------------------------------------
# Report and CLI
# --------------------------------------------------------------------------------------


def test_markdown_report_contents():
    n, m = clean_pair()
    md = lh.render_markdown(run(n, m))
    assert md.startswith("# Phase 2 long-horizon spread drift (ST1-LH)")
    assert "no material drift" in md
    for token in ("hashN", "hashM", "abc123", "LH1", "LH2", "LH3", "LH4", "LH5", "ST3-LH", "CONS"):
        assert token in md
    assert "\r" not in md


def test_small_detectable_drift_is_noted_with_projection():
    # slope tiny but with zero spread: CI is a point, excludes 0, inside the band
    small_b = 0.0005  # per window; r = 0.0005 * 10000 / 9 = 0.556 > band, so scale the band
    s = lh.Settings(**{**SMALL.__dict__, "band": 1.0})
    n = [seed_from_windows(i, 4.0 * np.exp(small_b * np.arange(4)), s) for i in IDS]
    m = [flat(i, s, maker=True) for i in IDS]
    report = lh.run_lh(n, m, s)
    assert cell(report, "LH1", "N").classification == NO_DRIFT
    md = lh.render_markdown(report)
    assert "detectable but small" in md and "100,000" in md


def test_cli_exit_codes_and_out_file(tmp_path, capsys):
    n, m = clean_pair()
    n_dir = write_batch(tmp_path / "n", n)
    m_dir = write_batch(tmp_path / "m", m)
    out = tmp_path / "report.md"
    code = lh.main(
        ["--noise", str(n_dir), "--maker", str(m_dir), "--out", str(out)], settings=SMALL
    )
    assert code == 0
    stdout = capsys.readouterr().out
    assert "no material drift" in stdout and "hashN" in stdout
    assert out.read_text(encoding="utf-8").startswith("# Phase 2 long-horizon")

    # exit 0 whatever the reading
    d_dir = write_batch(tmp_path / "d", [drifting(i) for i in IDS])
    assert lh.main(["--noise", str(d_dir), "--maker", str(m_dir)], settings=SMALL) == 0
    assert "material drift" in capsys.readouterr().out


def test_cli_seeds_outside_exploration_range_exit_2(tmp_path, capsys):
    n_dir = write_batch(tmp_path / "n", [flat(50_000 + i) for i in range(3)])
    m_dir = write_batch(tmp_path / "m", [flat(50_000 + i, maker=True) for i in range(3)])
    assert lh.main(["--noise", str(n_dir), "--maker", str(m_dir)], settings=SMALL) == 2
    assert "1-999" in capsys.readouterr().err


def test_cli_dirty_commit_exit_2(tmp_path, capsys):
    n_dir = write_batch(tmp_path / "n", [flat(i, commit="abc-dirty") for i in IDS])
    m_dir = write_batch(tmp_path / "m", [flat(i, maker=True) for i in IDS])
    assert lh.main(["--noise", str(n_dir), "--maker", str(m_dir)], settings=SMALL) == 2
    assert "dirty" in capsys.readouterr().err


def test_cli_real_settings_demand_50000_steps(tmp_path, capsys):
    n, m = clean_pair()
    n_dir = write_batch(tmp_path / "n", n)
    m_dir = write_batch(tmp_path / "m", m)
    assert lh.main(["--noise", str(n_dir), "--maker", str(m_dir)]) == 2
    assert "50000" in capsys.readouterr().err


def test_cli_missing_directory_exit_2(tmp_path, capsys):
    assert lh.main(["--noise", str(tmp_path / "nope"), "--maker", str(tmp_path / "nope2")]) == 2
    assert "error:" in capsys.readouterr().err
