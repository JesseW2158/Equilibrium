"""Tests for equilibrium_analysis.charts: the numbers each figure plots, and that a PNG is written.

Every input is fabricated here or by another test module's helpers; nothing is simulated.
"""

from __future__ import annotations

import copy
import json
from pathlib import Path

import numpy as np
import pytest
from test_phase3_sanity import MAKER, build_seed, informed, write_item
from test_phase4a_sanity import summary_rows, write_summary
from test_phase4c_eval import dealer
from test_phase6_headline import analyze, doc_of, done

from equilibrium_analysis import charts, phase4c_checks
from equilibrium_analysis.phase2_sanity import InputError

T = 20
SEEDS = (7, 8, 9)
SEATS = [informed(5), dealer(), MAKER]  # accounts 1, 2, 3; seat 1 (account 2) learns


def write_eval(root: Path, *, seeds=SEEDS, pnl=None) -> Path:
    """An evaluate directory: pnl_fund = 10 x seed index x account + step, inventory = seed
    index + account; the market is two-sided with spread 4, one-sided on the first step."""
    root.mkdir(parents=True)
    meta = {"seeds": {"first": seeds[0], "last": seeds[-1]}, "learning_seats": [1]}
    (root / "run_meta.json").write_text(json.dumps(meta), "utf-8")
    for i, seed in enumerate(seeds):
        bid, ask = np.full(T, 98.0), np.full(T, 102.0 + i)
        bid[0] = np.nan
        data, trades, _ = build_seed(seed, SEATS, T=T, bid=bid, ask=ask)
        step, account = np.arange(1, T + 1)[:, None], np.arange(4)[None, :]
        data.pnl_fund[:] = 10 * i * account + step
        data.inventory[:] = i + account
        if pnl is not None:
            data.pnl_fund[3, 1] = pnl
        write_item(root, (data, trades, []))
    return root


def test_a_column_is_read_per_seed_and_banded(tmp_path) -> None:
    runs = charts.load_column(write_eval(tmp_path / "e"), "pnl_fund")
    assert runs.seeds == list(SEEDS)
    assert runs.values.shape == (3, T, 4)
    assert runs.learning == [1]
    low, median, high = charts.bands(runs.values)
    # account 2 at step 5: 5, 25, 45
    assert (low[4, 2], median[4, 2], high[4, 2]) == (9.0, 25.0, 41.0)


def test_each_account_has_a_role(tmp_path) -> None:
    runs = charts.load_column(write_eval(tmp_path / "e"), "pnl_fund")
    accounts = charts.account_roles(runs.meta, runs.learning)
    assert [(a.agent, a.group, a.kind) for a in accounts] == [
        (0, "other", "other"),
        (1, "informed", "other"),
        (2, "maker", "dealer"),
        (3, "maker", "fixed"),
    ]
    assert accounts[0].title == "noise flow (account 0)"
    assert accounts[1].title == "seat 0: informed trader, lag 5 (account 1)"
    assert accounts[2].title == "seat 1: learning dealer (account 2)"
    assert accounts[3].title == "seat 2: fixed-spread maker, half spread 2 (account 3)"


def test_a_missing_seed_is_an_error(tmp_path) -> None:
    root = write_eval(tmp_path / "e")
    (root / "seed_8" / "agents.csv").unlink()
    with pytest.raises(InputError, match="agents.csv"):
        charts.load_column(root, "pnl_fund")


def test_a_nan_value_is_an_error(tmp_path) -> None:
    with pytest.raises(InputError, match="not finite"):
        charts.load_column(write_eval(tmp_path / "e", pnl=np.nan), "pnl_fund")


def test_the_spread_is_over_two_sided_steps_in_bins(tmp_path) -> None:
    seeds, spread = charts.load_spread(write_eval(tmp_path / "e"))
    assert seeds == list(SEEDS)
    assert np.isnan(spread[:, 0]).all() and spread[2, 1] == 6.0
    spread[0, 1:10] = 10.0
    binned = charts.binned_spread(spread, width=10)
    assert binned.tolist() == [[10.0, 4.0], [5.0, 5.0], [6.0, 6.0]]


def test_a_bin_without_a_two_sided_step_is_an_error() -> None:
    spread = np.array([[np.nan, np.nan, 3.0, 3.0]])
    with pytest.raises(InputError, match="two-sided"):
        charts.binned_spread(spread, width=2)


def test_the_mean_band_of_each_bin() -> None:
    binned = np.array([[1.0, 5.0], [3.0, 5.0], [5.0, 5.0]])
    mean, low, high = charts.mean_bands(binned, n_resamples=500)
    assert mean.tolist() == [3.0, 5.0]
    assert 1.0 <= low[0] < 3.0 < high[0] <= 5.0
    assert (low[1], high[1]) == (5.0, 5.0)


def write_arm(root: Path, finals: dict[int, float], maker=None) -> Path:
    """A batch directory: summary.csv and one seed's run_meta.json. Account 2 is the seat."""
    root.mkdir(parents=True)
    rows = []
    for seed, value in finals.items():
        data, trades, _ = build_seed(seed, [informed(0), maker or dealer()], T=T)
        data.pnl_fund[-1, 2] = value
        rows += summary_rows(data, trades)
        (root / f"seed_{seed}").mkdir()
        (root / f"seed_{seed}" / "run_meta.json").write_text(json.dumps(data.meta), "utf-8")
    write_summary(root, rows)
    return root


def test_an_arm_is_the_seats_final_pnl_by_seed(tmp_path) -> None:
    arm = charts.load_arm(write_arm(tmp_path / "a", {1: 3.0, 2: -5.0}, MAKER), 2)
    assert arm.seeds == [1, 2]
    assert arm.values.tolist() == [3.0, -5.0]
    assert (arm.kind, arm.label) == ("fixed", "fixed-spread maker, half spread 2")
    assert arm.name == "a"


def test_an_arm_in_the_headlines_summary_directory_is_named_after_its_parent(tmp_path) -> None:
    arm = charts.load_arm(write_arm(tmp_path / "A_w14" / "summary", {1: 3.0, 2: -5.0}, MAKER), 2)
    assert arm.name == "A_w14"


def test_the_arms_share_bins_and_seeds(tmp_path) -> None:
    a = charts.load_arm(write_arm(tmp_path / "a", {1: 3.0, 2: -5.0}), 2)
    b = charts.load_arm(write_arm(tmp_path / "b", {1: 90.0, 2: 10.0}, MAKER), 2)
    edges = charts.shared_edges(a, b, bins=5)
    assert (edges[0], edges[-1], len(edges)) == (-5.0, 90.0, 6)
    other = charts.load_arm(write_arm(tmp_path / "c", {2: 1.0, 3: 2.0}), 2)
    with pytest.raises(InputError, match="same seeds"):
        charts.shared_edges(a, other, bins=5)


def test_a_gap_in_an_arms_seeds_is_an_error(tmp_path) -> None:
    with pytest.raises(InputError, match="seeds"):
        charts.load_arm(write_arm(tmp_path / "a", {1: 3.0, 3: -5.0}), 2)


def write_episodes(root: Path, *, drop: int = 0) -> Path:
    """One learner, twelve strategies, three episodes: strategy 1 pays 6 more than the played
    one (0), so the time-averaged regret is 6 throughout."""
    root.mkdir(parents=True, exist_ok=True)
    header = {
        "learning_seats": [4],
        "scale": 100.0,
        "estimator": "pnl_fund",
        "learning_seed": 2,
        "episodes_requested": 3,
    }
    u = [[0.0, 6.0] + [-1.0] * 10]
    lines = [header] + [
        {"episode": e, "seed": 60_000 + e, "profile": [0], "u": u, "voided": False}
        for e in range(3 - drop)
    ]
    (root / "episodes.jsonl").write_text("\n".join(map(json.dumps, lines)) + "\n", "utf-8")
    return root


def test_the_regret_is_4cs_series(tmp_path) -> None:
    run = charts.regret_curves(write_episodes(tmp_path / "FF") / "episodes.jsonl")
    u = np.tile([0.0, 6.0] + [-1.0] * 10, (3, 1))
    want = phase4c_checks.regret_series(u, np.zeros(3, int), np.zeros(3, bool), 100.0).raw
    assert run.regret[4].tolist() == want.tolist() == [6.0, 6.0, 6.0]
    assert run.episode_seeds == (60_000, 60_002)
    assert run.learning_seed == 2


def test_a_short_episodes_file_is_an_error(tmp_path) -> None:
    with pytest.raises(InputError, match="3"):
        charts.regret_curves(write_episodes(tmp_path / "FF", drop=1) / "episodes.jsonl")


@pytest.fixture(scope="module")
def headline_report(tmp_path_factory) -> dict:
    tmp = tmp_path_factory.mktemp("headline")
    world, run_dir = done(tmp)
    assert analyze(world, run_dir, tmp / "out") == 0
    return doc_of(tmp / "out", "report")


def test_the_seat_swap_rows_come_from_the_report(headline_report) -> None:
    rows = charts.seat_swap_rows(headline_report)
    cell = headline_report["cells"]["A"]
    assert [r.cell for r in rows] == ["A", "B", "C", "D"]
    first = rows[0]
    assert first.name == "A: fixed field, frequent regime"
    assert first.width == cell["rival_width"] and first.n == 4
    diff = cell["pnl_fund"]["diff_98_75"]
    assert (first.diff, first.low, first.high) == (diff["estimate"], diff["low"], diff["high"])
    means = cell["metrics"]["pnl_fund"]
    assert first.adaptive == means["adaptive"]["estimate"]
    assert first.fixed == means["rival"]["estimate"]
    # a rival that hardly quotes is called that, as in the report's sentences
    assert first.not_quoting is False
    wide = copy.deepcopy(headline_report)
    wide["cells"]["C"]["rival_close_to_not_quoting"] = True
    assert [r.not_quoting for r in charts.seat_swap_rows(wide)][2] is True


def test_every_statement_of_cell_d_says_that_its_market_failed_a_check_once(
    headline_report,
) -> None:
    note = charts.seat_swap_note(charts.seat_swap_rows(headline_report))
    assert "Cell D: this market failed its spread check on 200 seeds and passed one" in note
    assert "Cell D" not in charts.seat_swap_note(charts.seat_swap_rows(headline_report)[:3])


def test_an_unevaluable_interval_is_an_error(headline_report) -> None:
    broken = copy.deepcopy(headline_report)
    broken["cells"]["B"]["pnl_fund"]["diff_98_75"]["low"] = None
    with pytest.raises(InputError, match="cell B"):
        charts.seat_swap_rows(broken)


def spread_report() -> dict:
    items = [
        {
            "id": "CHECK5-SPREAD",
            "config": f"n{k}",
            "estimate": 10.0 - k,
            "low": 9.0 - k,
            "high": 11.0 - k,
            "level": 0.95,
            "detail": {"n": 200},
        }
        for k in (4, 1, 2)
    ]
    return {"void": False, "seeds": [51_200, 51_399], "items": items}


def test_the_spread_by_number_of_dealers() -> None:
    points = charts.spread_n_points(spread_report())
    assert [(p.dealers, p.estimate, p.low, p.high, p.n) for p in points] == [
        (1, 9.0, 8.0, 10.0, 200),
        (2, 8.0, 7.0, 9.0, 200),
        (4, 6.0, 5.0, 7.0, 200),
    ]


@pytest.mark.parametrize("change", ["missing", "void"])
def test_an_unusable_spread_report_is_an_error(change) -> None:
    doc = spread_report()
    if change == "void":
        doc["void"] = True
    else:
        doc["items"].pop()
    with pytest.raises(InputError):
        charts.spread_n_points(doc)


def png(out: Path, *argv: str) -> None:
    assert charts.main([*argv, "--out", str(out)]) == 0
    assert out.read_bytes().startswith(b"\x89PNG")


@pytest.mark.parametrize("chart", ["equity", "inventory"])
def test_a_png_of_an_evaluate_directory(tmp_path, chart) -> None:
    png(tmp_path / "c.png", chart, "--dir", str(write_eval(tmp_path / "e")))


def test_a_png_of_the_spread_over_time(tmp_path) -> None:
    for pop in charts.POPULATIONS:
        write_eval(tmp_path / f"eval_{pop}")
    png(tmp_path / "c.png", "spread-time", "--root", str(tmp_path))


def test_a_png_of_the_pnl_histograms(tmp_path) -> None:
    a = write_arm(tmp_path / "a", {1: 3.0, 2: -5.0})
    b = write_arm(tmp_path / "b", {1: 9.0, 2: 1.0}, MAKER)
    png(tmp_path / "c.png", "pnl-hist", "--a", str(a), "--b", str(b), "--agent", "2")


def test_a_histogram_of_cell_d_says_that_its_market_failed_a_check_once() -> None:
    def arm(name: str) -> charts.Arm:
        return charts.Arm([1], np.zeros(1), "fixed", "label", name)

    note = charts.pnl_hist_note([arm("D_adaptive"), arm("D_w64")])
    assert "Cell D: this market failed its spread check on 200 seeds and passed one" in note
    assert charts.pnl_hist_note([arm("C_adaptive"), arm("C_w64")]) == ""


def test_a_png_of_the_regret_curves(tmp_path) -> None:
    for pop in charts.POPULATIONS:
        write_episodes(tmp_path / pop)
    png(tmp_path / "c.png", "regret", "--root", str(tmp_path))


def test_a_png_of_the_seat_swap(tmp_path, headline_report) -> None:
    path = tmp_path / "report.json"
    path.write_text(json.dumps(headline_report), "utf-8")
    png(tmp_path / "c.png", "seat-swap", "--report", str(path), "--fabricated")


def test_a_png_of_the_spread_by_dealers(tmp_path) -> None:
    path = tmp_path / "report.json"
    path.write_text(json.dumps(spread_report()), "utf-8")
    png(tmp_path / "c.png", "spread-n", "--report", str(path))


def test_a_missing_input_is_reported_and_no_png_written(tmp_path, capsys) -> None:
    out = tmp_path / "c.png"
    argv = ["spread-n", "--report", str(tmp_path / "none.json"), "--out", str(out)]
    assert charts.main(argv) == 2
    assert "none.json" in capsys.readouterr().err and not out.exists()
