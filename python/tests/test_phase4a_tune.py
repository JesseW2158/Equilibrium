"""Tests for equilibrium_analysis.phase4a_tune on synthetic summary data and a fake runner."""

from __future__ import annotations

import json
import shutil
import sys
from pathlib import Path

import numpy as np
import pytest

from equilibrium_analysis import phase4a_configs as pc
from equilibrium_analysis import phase4a_tune as pt

NB = 200  # bootstrap resamples in tests


def cell(edge, pnl=None, problems=None) -> pt.CellResult:
    edge = np.asarray(edge, dtype=float)
    return pt.CellResult(
        seeds=np.arange(701, 701 + edge.size),
        edge=edge,
        pnl_fund=edge if pnl is None else np.asarray(pnl, dtype=float),
        problems=list(problems or []),
    )


def matrix(
    values: dict[tuple[int, int], float], n: int = 4
) -> dict[tuple[int, int], pt.CellResult]:
    return {k: cell([v] * n) for k, v in values.items()}


# rows w', columns w; grid (1, 2, 3)
BASIC = {
    (1, 1): 0.0, (2, 1): -1.0, (3, 1): -2.0,
    (1, 2): 3.0, (2, 2): 1.0, (3, 2): 0.0,
    (1, 3): 5.0, (2, 3): 4.0, (3, 3): 2.0,
}  # fmt: skip


# --------------------------------------------------------------------------------------
# Seed guard
# --------------------------------------------------------------------------------------


@pytest.mark.parametrize("use", ["matrix", "n1"])
def test_seed_guard_tuning_accepts_701_900_only(use: str) -> None:
    pt.check_seed_range(use, 701, 900)
    pt.check_seed_range(use, 701, 800)  # the fallback sample
    for lo, hi in [(700, 800), (701, 901), (501, 600), (901, 999), (1, 10)]:
        with pytest.raises(pt.SeedRangeError):
            pt.check_seed_range(use, lo, hi)


@pytest.mark.parametrize("use", ["timing", "plumbing"])
def test_seed_guard_plumbing_accepts_901_999_only(use: str) -> None:
    pt.check_seed_range(use, 901, 999)
    pt.check_seed_range(use, 901, 903)
    for lo, hi in [(900, 910), (901, 1000), (701, 900)]:
        with pytest.raises(pt.SeedRangeError):
            pt.check_seed_range(use, lo, hi)


@pytest.mark.parametrize("use", ["matrix", "n1", "timing", "plumbing"])
def test_seed_guard_always_refuses_reserved_and_test_seeds(use: str) -> None:
    for lo, hi in [(50_000, 50_099), (50_300, 50_499), (50_999, 50_999), (1_000_000, 1_000_010)]:
        with pytest.raises(pt.SeedRangeError):
            pt.check_seed_range(use, lo, hi)
    with pytest.raises(pt.SeedRangeError):
        pt.check_seed_range(use, 900, 50_100)  # overlaps the reserved block
    with pytest.raises(pt.SeedRangeError):
        pt.check_seed_range("exploration", 701, 900)  # unknown use
    with pytest.raises(pt.SeedRangeError):
        pt.check_seed_range("matrix", 800, 701)


# --------------------------------------------------------------------------------------
# Matrix analysis
# --------------------------------------------------------------------------------------


def test_g_wstar_best_response_and_collusive() -> None:
    rep = pt.analyze_matrix(matrix(BASIC), (1, 2, 3), n_resamples=NB)
    assert rep["g"] == {1: 0.0, 2: 2.0, 3: 3.0}
    assert rep["w_star"] == 1
    assert rep["best_response"] == {1: [1], 2: [1], 3: [1]}
    assert rep["collusive"] == 3  # diagonal 0, 1, 2
    assert rep["ebar"][(2, 1)] == -1.0
    assert rep["edge_rule"] == "none"


def test_g_is_nonnegative_with_zero_diagonal_difference() -> None:
    rep = pt.analyze_matrix(matrix(BASIC), (1, 2, 3), n_resamples=NB)
    assert all(v >= 0.0 for v in rep["g"].values())
    for w in (1, 2, 3):
        assert rep["deviation"][(w, w)] is None  # the diagonal deviation is 0 by construction
    # a column where the diagonal is the strict maximum has g = 0 exactly
    assert rep["g"][1] == 0.0


def test_argmin_ties_go_to_smaller_w() -> None:
    values = dict(BASIC)
    values.update({(1, 2): 1.0, (2, 2): 1.0, (3, 2): 0.0})  # g(2) = 0 as well
    rep = pt.analyze_matrix(matrix(values), (1, 2, 3), n_resamples=NB)
    assert rep["g"][1] == 0.0 and rep["g"][2] == 0.0
    assert rep["w_star"] == 1
    # tie only among larger widths
    values = {
        (1, 1): 0.0, (2, 1): 3.0, (3, 1): 1.0,  # g(1) = 3
        (1, 2): 0.0, (2, 2): 1.0, (3, 2): 1.0,  # g(2) = 0
        (1, 3): 0.0, (2, 3): 0.0, (3, 3): 5.0,  # g(3) = 0
    }  # fmt: skip
    rep = pt.analyze_matrix(matrix(values), (1, 2, 3), n_resamples=NB)
    assert rep["w_star"] == 2
    # exact ties of the best response are all listed
    assert rep["best_response"][2] == [2, 3]


def test_not_rejected_set_uses_bonferroni_over_deviations() -> None:
    rep = pt.analyze_matrix(matrix(BASIC), (1, 2, 3), n_resamples=NB)
    # w = 2: deviation to 1 gains 2 in every seed (CI above 0): rejected; w = 3: 5 - 2 = 3: rejected
    assert rep["not_rejected"] == [1]
    assert rep["n_deviations"] == 2
    assert rep["deviation"][(1, 2)]["level"] == pytest.approx(1 - 0.05 / 2)
    est, low, high = (rep["deviation"][(1, 2)][k] for k in ("estimate", "low", "high"))
    assert (est, low, high) == (2.0, 2.0, 2.0)


def test_noisy_deviation_not_rejected_when_ci_straddles_zero() -> None:
    cells = matrix(BASIC)
    # deviation (1, 2) beats (2, 2) on average by 2 but with paired differences straddling 0
    cells[(1, 2)] = cell([3.0, -6.0, 9.0, -3.0, 10.0, -4.0])
    for k in cells:
        if k != (1, 2):
            cells[k] = cell([BASIC[k]] * 6)
    rep = pt.analyze_matrix(cells, (1, 2, 3), n_resamples=NB)
    assert rep["deviation"][(1, 2)]["low"] < 0.0
    assert 2 in rep["not_rejected"]
    assert rep["g"][2] == pytest.approx(rep["ebar"][(1, 2)] - rep["ebar"][(2, 2)])


def test_ebar_star_and_pnl_star_with_cis() -> None:
    cells = matrix(BASIC)
    cells[(1, 1)] = cell([1.0, 3.0, 2.0, 2.0], pnl=[-4.0, -2.0, -3.0, -3.0])
    rep = pt.analyze_matrix(cells, (1, 2, 3), n_resamples=NB)
    assert rep["ebar_star"]["estimate"] == 2.0
    assert rep["ebar_star"]["low"] <= 2.0 <= rep["ebar_star"]["high"]
    assert rep["pnl_star"]["estimate"] == -3.0
    assert rep["pnl_star"]["low"] <= -3.0 <= rep["pnl_star"]["high"]


def test_paired_difference_is_per_seed() -> None:
    cells = matrix(BASIC)
    cells[(2, 3)] = cell([4.0, 6.0, 5.0, 3.0])
    cells[(3, 3)] = cell([1.0, 3.0, 2.0, 0.0])
    rep = pt.analyze_matrix(cells, (1, 2, 3), n_resamples=NB)
    assert rep["deviation"][(2, 3)]["estimate"] == 3.0
    assert rep["deviation"][(2, 3)]["low"] == 3.0 and rep["deviation"][(2, 3)]["high"] == 3.0


def test_missing_cell_and_mismatched_seeds_refused() -> None:
    cells = matrix(BASIC)
    del cells[(3, 2)]
    with pytest.raises(pt.RefusedError, match="missing"):
        pt.analyze_matrix(cells, (1, 2, 3), n_resamples=NB)
    cells = matrix(BASIC)
    cells[(2, 2)] = pt.CellResult(np.arange(702, 706), np.ones(4), np.ones(4), [])
    with pytest.raises(pt.RefusedError, match="seeds"):
        pt.analyze_matrix(cells, (1, 2, 3), n_resamples=NB)


def test_refuses_g_when_any_cell_failed_mk4_or_acct() -> None:
    cells = matrix(BASIC)
    cells[(2, 3)] = cell([1.0] * 4, problems=["seed 701: rejected_orders = 1"])
    with pytest.raises(pt.RefusedError, match="rejected_orders"):
        pt.analyze_matrix(cells, (1, 2, 3), n_resamples=NB)


# --------------------------------------------------------------------------------------
# Edge rule and stop
# --------------------------------------------------------------------------------------


def test_edge_rule_function() -> None:
    assert pt.edge_rule(20, [16], "base") == "extend"
    assert pt.edge_rule(16, [20], "base") == "extend"
    assert pt.edge_rule(16, [12, 20], "base") == "extend"  # any best response
    assert pt.edge_rule(16, [12], "base") == "none"
    assert pt.edge_rule(48, [48], "extended") == "stop"
    assert pt.edge_rule(32, [48], "extended") == "stop"
    assert pt.edge_rule(32, [24], "extended") == "none"
    assert pt.edge_rule(20, [20], "extended") == "none"  # 20 matters only for the base grid


def test_edge_rule_triggers_in_analysis_and_stop_on_extension() -> None:
    # grid (16, 20): w* = 20 (g = 0), best response to 20 is 20
    values = {(16, 16): 0.0, (20, 16): 2.0, (16, 20): -1.0, (20, 20): 1.0}
    rep = pt.analyze_matrix(matrix(values), (16, 20), n_resamples=NB)
    assert rep["w_star"] == 20 and rep["edge_rule"] == "extend"
    # extended grid ending at 48 with w* = 48
    ext = (32, 48)
    values = {(32, 32): 0.0, (48, 32): 2.0, (32, 48): -1.0, (48, 48): 1.0}
    rep = pt.analyze_matrix(matrix(values), ext, n_resamples=NB, stage="extended")
    assert rep["w_star"] == 48 and rep["edge_rule"] == "stop"


def test_grids() -> None:
    assert pt.GRID == (1, 2, 3, 4, 5, 6, 8, 10, 12, 16, 20)
    assert pt.EXTENDED_GRID == (*pt.GRID, 24, 32, 48)
    assert pt.TUNE_SEEDS == (701, 900) and pt.PLUMBING_SEEDS == (901, 999)


# --------------------------------------------------------------------------------------
# N = 1
# --------------------------------------------------------------------------------------


def test_n1_profile() -> None:
    cells = {
        1: cell([-2.0] * 4, pnl=[-5.0] * 4),
        2: cell([1.0] * 4, pnl=[-1.0] * 4),
        3: cell([0.5] * 4, pnl=[2.0] * 4),
    }
    rep = pt.analyze_n1(cells, (1, 2, 3), n_resamples=NB)
    assert rep["ebar"] == {1: -2.0, 2: 1.0, 3: 0.5}
    assert rep["best_edge_width"] == 2
    assert rep["best_pnl_width"] == 3
    assert rep["pnl"][3]["estimate"] == 2.0
    bad = dict(cells)
    bad[1] = cell([0.0] * 4, problems=["seed 701: status 'halted'"])
    with pytest.raises(pt.RefusedError):
        pt.analyze_n1(bad, (1, 2, 3), n_resamples=NB)


# --------------------------------------------------------------------------------------
# Reading a run directory: MK4 and ACCT
# --------------------------------------------------------------------------------------

SUMMARY_HEADER = (
    "seed,agent,final_inventory,final_cash,final_pnl_mid,final_pnl_fund,max_drawdown_fund,"
    "mean_sq_inventory,volume,fills,steps,status,edge_fund,inventory_fund"
)


def write_run(
    directory: Path,
    seeds: list[int],
    *,
    maker_edge: float = 2.0,
    maker_h: float = 1.0,
    meta_overrides: dict | None = None,
    acct_break: bool = False,
    config: dict | None = None,
) -> None:
    """Five accounts: 0 (exchange), 1-4 traders, 5 the first maker; account 0 offsets the
    maker so every sum is 0. The maker has cash 10, inventory -1 and V_T 3: pnl_fund = 7?  Edge
    and H are chosen so edge + inventory = pnl_fund exactly."""
    directory.mkdir(parents=True, exist_ok=True)
    lines = [SUMMARY_HEADER]
    pnl = maker_edge + maker_h
    for s in seeds:
        sd = directory / f"seed_{s}"
        sd.mkdir()
        meta = {
            "seed": s,
            "steps_requested": 10_000,
            "steps_completed": 10_000,
            "status": "running",
            "seats": [{"agent": i} for i in range(1, 6)],
            "stats": {"rejected_orders": 0, "rejected_cancels": 0, "maker_marketable": 0},
        }
        if config is not None:
            meta["config"] = {**config, "run": {**config.get("run", {}), "seed": s}}
        meta.update(meta_overrides or {})
        (sd / "run_meta.json").write_text(json.dumps(meta), encoding="utf-8")
        for agent in range(6):
            sign = 1.0 if agent == 5 else (-1.0 if agent == 0 else 0.0)
            e, h, p = sign * maker_edge, sign * maker_h, sign * pnl
            if acct_break and agent == 5:
                e += 1.0
            lines.append(f"{s},{agent},0,{p},{p},{p},0,0,0,0,10000,running,{e},{h}")
    (directory / "summary.csv").write_text("\n".join(lines) + "\n", encoding="utf-8")


def test_load_cell_reads_first_maker_edge(tmp_path: Path) -> None:
    write_run(tmp_path / "r", [701, 702, 703], maker_edge=2.5, maker_h=0.5)
    c = pt.load_cell(tmp_path / "r")
    assert c.seeds.tolist() == [701, 702, 703]
    assert c.edge.tolist() == [2.5] * 3
    assert c.pnl_fund.tolist() == [3.0] * 3
    assert c.problems == []


def test_load_cell_mk4_failures(tmp_path: Path) -> None:
    write_run(tmp_path / "a", [701], meta_overrides={"status": "ledger_overflow"})
    assert any("status" in p for p in pt.load_cell(tmp_path / "a").problems)
    write_run(
        tmp_path / "b",
        [701],
        meta_overrides={
            "stats": {"rejected_orders": 0, "rejected_cancels": 2, "maker_marketable": 0}
        },
    )
    assert any("rejected_cancels = 2" in p for p in pt.load_cell(tmp_path / "b").problems)
    write_run(tmp_path / "c", [701], meta_overrides={"steps_completed": 9})
    assert any("steps_completed" in p for p in pt.load_cell(tmp_path / "c").problems)


def test_load_cell_acct_failure(tmp_path: Path) -> None:
    write_run(tmp_path / "r", [701, 702], acct_break=True)
    problems = pt.load_cell(tmp_path / "r").problems
    assert any("edge_fund + inventory_fund" in p for p in problems)
    assert any("sum of edge_fund" in p for p in problems)


def test_load_cell_requires_edge_columns_and_summary(tmp_path: Path) -> None:
    (tmp_path / "x").mkdir()
    with pytest.raises(pt.RefusedError, match="summary.csv"):
        pt.load_cell(tmp_path / "x")
    (tmp_path / "x" / "summary.csv").write_text("seed,agent\n701,5\n", encoding="utf-8")
    with pytest.raises(pt.RefusedError, match="edge_fund"):
        pt.load_cell(tmp_path / "x")


def test_load_cell_refuses_seeds_outside_the_use_range(tmp_path: Path) -> None:
    write_run(tmp_path / "plumb", [901, 902])
    with pytest.raises(pt.SeedRangeError):
        pt.load_cell(tmp_path / "plumb")
    with pytest.raises(pt.SeedRangeError):
        pt.load_cell(tmp_path / "plumb", use="n1")
    assert pt.load_cell(tmp_path / "plumb", use="plumbing").seeds.tolist() == [901, 902]
    write_run(tmp_path / "attempt", [50_300])
    with pytest.raises(pt.SeedRangeError):
        pt.load_cell(tmp_path / "attempt")
    write_run(tmp_path / "wide", [700, 701])
    with pytest.raises(pt.SeedRangeError):
        pt.load_cell(tmp_path / "wide")


def test_load_cell_flags_steps_requested_other_than_10000(tmp_path: Path) -> None:
    write_run(
        tmp_path / "r", [701], meta_overrides={"steps_requested": 500, "steps_completed": 500}
    )
    assert any("steps_requested 500" in p for p in pt.load_cell(tmp_path / "r").problems)


def test_load_cell_checks_config_against_the_generator(tmp_path: Path) -> None:
    want = pc.matrix_cell(2, 1)
    write_run(tmp_path / "ok", [701, 702], config=want)
    ok = pt.load_cell(tmp_path / "ok", expected_config=want)  # seed and steps are stripped
    assert ok.problems == []
    other = pc.matrix_cell(3, 1)
    assert any("config" in p for p in pt.load_cell(tmp_path / "ok", expected_config=other).problems)
    write_run(tmp_path / "none", [701])
    assert any(
        "config" in p for p in pt.load_cell(tmp_path / "none", expected_config=want).problems
    )


def test_analyze_matrix_and_n1_refuse_seeds_outside_701_900() -> None:
    late = {k: pt.CellResult(np.array([901, 902]), np.array([v, v]), np.array([v, v]), [])
            for k, v in BASIC.items()}  # fmt: skip
    with pytest.raises(pt.SeedRangeError):
        pt.analyze_matrix(late, (1, 2, 3), n_resamples=NB)
    assert pt.analyze_matrix(late, (1, 2, 3), n_resamples=NB, use="plumbing")["w_star"] == 1
    n1_late = {w: pt.CellResult(np.array([50_300]), np.array([1.0]), np.array([1.0]), [])
               for w in (1, 2)}  # fmt: skip
    with pytest.raises(pt.SeedRangeError):
        pt.analyze_n1(n1_late, (1, 2), n_resamples=NB)


def test_analyze_dir_refuses_wrong_seeds_steps_and_config(tmp_path: Path) -> None:
    grid = (1, 2)

    def build(root: Path, *, seeds=(701, 702), wrong_config=False, **kw) -> None:
        for a in grid:
            for b in grid:
                cfg = pc.matrix_cell(a, b)
                if wrong_config and (a, b) == (2, 1):
                    cfg = pc.matrix_cell(1, 1)
                write_run(root / pt.matrix_name(a, b), list(seeds), config=cfg, **kw)

    build(tmp_path / "good")
    assert pt.analyze_dir(tmp_path / "good", grid)["w_star"] in grid
    build(tmp_path / "seeds", seeds=(901, 902))
    with pytest.raises(pt.SeedRangeError):
        pt.analyze_dir(tmp_path / "seeds", grid)
    build(tmp_path / "steps", meta_overrides={"steps_requested": 9, "steps_completed": 9})
    with pytest.raises(pt.RefusedError, match="steps_requested"):
        pt.analyze_dir(tmp_path / "steps", grid)
    build(tmp_path / "cfg", wrong_config=True)
    with pytest.raises(pt.RefusedError, match="config"):
        pt.analyze_dir(tmp_path / "cfg", grid)


def test_analyze_n1_dir_checks_config(tmp_path: Path) -> None:
    for w in (1, 2):
        write_run(tmp_path / pt.n1_name(w), [701, 702], config=pc.N1(w))
    assert pt.analyze_n1_dir(tmp_path, (1, 2))["grid"] == [1, 2]
    for w in (1, 2):
        write_run(tmp_path / "bad" / pt.n1_name(w), [701, 702], config=pc.N1(w + 1))
    with pytest.raises(pt.RefusedError, match="config"):
        pt.analyze_n1_dir(tmp_path / "bad", (1, 2))


# --------------------------------------------------------------------------------------
# Planning, running (fake runner) and timing
# --------------------------------------------------------------------------------------

FAKE_RUNNER = """\
import json, sys
from pathlib import Path
args = sys.argv[1:]
cfg = Path(args[args.index("--config") + 1])
out = Path(args[args.index("--out") + 1])
lo, hi = (int(x) for x in args[args.index("--seeds") + 1].split(".."))
assert args[args.index("--log") + 1] == "summary"
widths = [s["half_spread_ticks"] for s in json.loads(cfg.read_text())["seats"]
          if s["type"] == "fixed_spread_maker"]
out.mkdir(parents=True)
rows = ["seed,agent,final_inventory,final_cash,final_pnl_mid,final_pnl_fund,max_drawdown_fund,"
        "mean_sq_inventory,volume,fills,steps,status,edge_fund,inventory_fund"]
for s in range(lo, hi + 1):
    d = out / f"seed_{s}"; d.mkdir()
    (d / "run_meta.json").write_text(json.dumps({"seed": s, "steps_requested": 10,
        "steps_completed": 10, "status": "running", "seats": [{}] * 5,
        "stats": {"rejected_orders": 0, "rejected_cancels": 0, "maker_marketable": 0}}))
    for a in range(6):
        e = float(widths[0]) if a == 5 else (-float(widths[0]) if a == 0 else 0.0)
        rows.append(f"{s},{a},0,{e},{e},{e},0,0,0,0,10,running,{e},0")
(out / "summary.csv").write_text("\\n".join(rows) + "\\n")
"""


@pytest.fixture
def fake_runner(tmp_path: Path) -> list[str]:
    script = tmp_path / "fake_runner.py"
    script.write_text(FAKE_RUNNER, encoding="utf-8")
    return [sys.executable, str(script)]


def test_cell_names() -> None:
    assert pt.matrix_name(4, 8) == "m_4_8" and pt.n1_name(6) == "n1_6"


def test_plan_matrix_writes_configs_via_generator(tmp_path: Path) -> None:
    jobs = pt.plan_matrix(tmp_path, (2, 3), kind="matrix")
    assert sorted(j.name for j in jobs) == ["m_2_2", "m_2_3", "m_3_2", "m_3_3"]
    job = next(j for j in jobs if j.name == "m_3_2")
    assert job.config_path.read_text(encoding="utf-8") == pc.canonical_text(pc.matrix_cell(3, 2))
    assert job.out_dir == tmp_path / "m_3_2"
    n1 = pt.plan_n1(tmp_path, (2, 3))
    assert [j.name for j in n1] == ["n1_2", "n1_3"]
    assert json.loads(n1[1].config_path.read_text())["seats"][4]["half_spread_ticks"] == 3


def test_run_jobs_with_fake_runner_and_analysis_end_to_end(tmp_path: Path, fake_runner) -> None:
    jobs = pt.plan_matrix(tmp_path, (1, 2), kind="matrix")
    pt.run_jobs(fake_runner, jobs, seeds=(901, 903), use="plumbing", processes=2)
    cells = {
        (int(j.name.split("_")[1]), int(j.name.split("_")[2])): pt.load_cell(
            j.out_dir, use="plumbing", steps=None
        )
        for j in jobs
    }
    # the fake runner makes the first maker's edge equal its own width
    assert cells[(2, 1)].edge.tolist() == [2.0] * 3
    assert cells[(1, 1)].seeds.tolist() == [901, 902, 903]
    rep = pt.analyze_matrix(cells, (1, 2), n_resamples=NB, use="plumbing")
    assert rep["deviation"][(2, 1)]["estimate"] == 1.0


def test_run_jobs_refuses_bad_seeds_before_running(tmp_path: Path, fake_runner) -> None:
    jobs = pt.plan_matrix(tmp_path, (1,), kind="matrix")
    with pytest.raises(pt.SeedRangeError):
        pt.run_jobs(fake_runner, jobs, seeds=(701, 705), use="plumbing", processes=1)
    with pytest.raises(pt.SeedRangeError):
        pt.run_jobs(fake_runner, jobs, seeds=(50_300, 50_301), use="matrix", processes=1)
    assert not (tmp_path / "m_1_1").exists()


def test_run_jobs_reports_runner_failure(tmp_path: Path) -> None:
    jobs = pt.plan_matrix(tmp_path, (1,), kind="matrix")
    with pytest.raises(pt.RefusedError, match="exit"):
        pt.run_jobs(
            [sys.executable, "-c", "import sys; sys.exit(3)"],
            jobs,
            seeds=(901, 902),
            use="plumbing",
            processes=1,
        )


def test_workload_and_projection() -> None:
    # 11 x 11 matrix + 14 x 14 + 11 N=1 configs, 200 seeds each
    assert pt.workload_runs(200) == {
        "matrix": 121 * 200,
        "extension": 196 * 200,
        "n1": 11 * 200,
        "total": (121 + 196 + 11) * 200,
    }
    assert pt.workload_runs(100)["total"] == 328 * 100
    # 2 s per seed-run, 8 processes, 65,600 runs: 16,400 s
    proj = pt.project_wall(seconds_per_run=2.0, processes=8, n_seeds=200)
    assert proj["total_seconds"] == pytest.approx(65_600 * 2.0 / 8)
    assert proj["total_hours"] == pytest.approx(65_600 * 2.0 / 8 / 3600)
    assert proj["exceeds_6h"] is False
    assert pt.project_wall(seconds_per_run=20.0, processes=2, n_seeds=200)["exceeds_6h"] is True


def test_timing_mode_runs_on_plumbing_seeds(tmp_path: Path, fake_runner) -> None:
    out = pt.timing(fake_runner, tmp_path, processes=2, seeds=(901, 902), n_cells=2)
    assert out["measured_runs"] == 4
    assert out["seconds_per_run"] > 0
    assert out["projection"]["processes"] == 2
    with pytest.raises(pt.SeedRangeError):
        pt.timing(fake_runner, tmp_path / "t2", processes=2, seeds=(701, 702), n_cells=2)


def test_report_serialises_and_renders(tmp_path: Path) -> None:
    rep = pt.analyze_matrix(matrix(BASIC), (1, 2, 3), n_resamples=NB)
    data = json.loads(pt.report_json(rep))
    assert data["w_star"] == 1 and data["g"]["2"] == 2.0
    assert "2,1" in data["ebar"]
    md = pt.report_markdown(rep)
    assert "w* = 1" in md and "not rejected" in md.lower()


def test_reserved_and_test_seeds_refused_independently_of_use_ranges(monkeypatch) -> None:
    # the reserved-block and test-seed refusals must not depend on the per-use ranges
    monkeypatch.setattr(pt, "_USES", {u: (1, 10**9) for u in pt._USES})
    for use in ("matrix", "n1", "timing", "plumbing"):
        for lo, hi in [
            (50_000, 50_999),
            (50_500, 50_500),
            (40_000, 50_000),
            (1_000_000, 1_000_000),
        ]:
            with pytest.raises(pt.SeedRangeError):
                pt.check_seed_range(use, lo, hi)
        pt.check_seed_range(use, 701, 900)  # the widened ranges accept ordinary seeds


# ---- damaged runs are refused ----------------------------------------------------------


def edit_meta(path: Path, **changes) -> None:
    meta = json.loads(path.read_text(encoding="utf-8"))
    meta.update(changes)
    path.write_text(json.dumps(meta), encoding="utf-8")


@pytest.mark.parametrize("seed", [702, 1_000_000])
def test_load_cell_refuses_a_run_meta_of_another_seed(tmp_path: Path, seed: int) -> None:
    write_run(tmp_path / "r", [701, 702, 703])
    edit_meta(tmp_path / "r" / "seed_701" / "run_meta.json", seed=seed)
    with pytest.raises(pt.RefusedError, match="run_meta.json says seed"):
        pt.load_cell(tmp_path / "r")


def test_load_cell_refuses_a_summary_that_stops_short_of_the_seed_directories(
    tmp_path: Path,
) -> None:
    write_run(tmp_path / "r", [701, 702])
    (tmp_path / "r" / "seed_703").mkdir()  # the run has it, summary.csv does not
    with pytest.raises(pt.RefusedError, match="seed directories"):
        pt.load_cell(tmp_path / "r")


@pytest.mark.parametrize("damage", ["lost", "repeated"])
def test_load_cell_refuses_a_missing_or_repeated_other_account(tmp_path: Path, damage: str) -> None:
    write_run(tmp_path / "r", [701])
    path = tmp_path / "r" / "summary.csv"
    lines = path.read_text(encoding="utf-8").splitlines()
    assert lines[2].startswith("701,1,")  # account 1 is all zeros: every sum stays 0
    lines = [*lines[:2], *lines[3:]] if damage == "lost" else [*lines, lines[2]]
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    with pytest.raises(pt.RefusedError, match="accounts"):
        pt.load_cell(tmp_path / "r")


def test_run_jobs_launches_nothing_after_a_failure(tmp_path: Path, monkeypatch) -> None:
    launched: list[str] = []

    def failing(runner, job, seeds) -> None:
        launched.append(job.name)
        raise pt.RefusedError(f"runner exit 3 on {job.name}")

    monkeypatch.setattr(pt, "_run_one", failing)
    jobs = pt.plan_matrix(tmp_path, (1, 2, 3), kind="matrix")  # 9 jobs
    with pytest.raises(pt.RefusedError, match="exit 3"):
        pt.run_jobs(["r"], jobs, seeds=(901, 902), use="plumbing", processes=1)
    assert launched == ["m_1_1"]


def test_run_jobs_runs_every_job_when_none_fails(tmp_path: Path, monkeypatch) -> None:
    launched: list[str] = []
    monkeypatch.setattr(pt, "_run_one", lambda runner, job, seeds: launched.append(job.name))
    jobs = pt.plan_matrix(tmp_path, (1, 2, 3), kind="matrix")
    pt.run_jobs(["r"], jobs, seeds=(901, 902), use="plumbing", processes=4)
    assert sorted(launched) == sorted(j.name for j in jobs)


# ---- the light regime (ADR-012 Decision 2, step 1) -------------------------------------


def threshold_changes(light: dict, heavy: dict) -> list[tuple[int, str, object, object]]:
    """Every difference between two configs, as (seat, key, heavy value, light value)."""
    assert list(light) == list(heavy)
    assert all(light[k] == heavy[k] for k in heavy if k != "seats")
    assert len(light["seats"]) == len(heavy["seats"])
    out = []
    for i, (a, b) in enumerate(zip(light["seats"], heavy["seats"], strict=True)):
        assert list(a) == list(b)
        out += [(i, k, b[k], a[k]) for k in a if a[k] != b[k]]
    return out


THRESHOLDS_ONLY = [(i, "entry_threshold_ticks", 3.0, 12.0) for i in (0, 1, 2)]


def test_light_plans_differ_from_heavy_in_the_informed_entry_threshold_only(tmp_path: Path) -> None:
    for name, plan in (("matrix", pt.plan_matrix), ("n1", pt.plan_n1)):
        grid = pt.EXTENDED_GRID if name == "matrix" else pt.GRID
        heavy = plan(tmp_path / name / "heavy", grid)
        light = plan(tmp_path / name / "light", grid, regime="light")
        assert [j.name for j in light] == [j.name for j in heavy]
        for a, b in zip(light, heavy, strict=True):
            got = json.loads(a.config_path.read_text(encoding="utf-8"))
            want = json.loads(b.config_path.read_text(encoding="utf-8"))
            assert threshold_changes(got, want) == THRESHOLDS_ONLY, a.name


@pytest.mark.parametrize("use", ["matrix", "n1"])
def test_seed_guard_light_tuning_accepts_2200_2399_only(use: str) -> None:
    pt.check_seed_range(use, 2200, 2399, "light")
    for lo, hi in [(701, 900), (901, 999), (2199, 2399), (2200, 2400), (900, 2200), (701, 2399)]:
        with pytest.raises(pt.SeedRangeError):
            pt.check_seed_range(use, lo, hi, "light")
    for lo, hi in [(2200, 2399), (900, 2200)]:  # the heavy guard refuses the light block
        with pytest.raises(pt.SeedRangeError):
            pt.check_seed_range(use, lo, hi)


@pytest.mark.parametrize("use", ["timing", "plumbing"])
def test_plumbing_block_is_901_999_in_both_regimes(use: str) -> None:
    pt.check_seed_range(use, 901, 999, "light")
    with pytest.raises(pt.SeedRangeError):
        pt.check_seed_range(use, 2200, 2399, "light")


def test_unknown_regime_is_refused() -> None:
    with pytest.raises(ValueError, match="regime"):
        pt.check_seed_range("matrix", 701, 900, "medium")


def test_run_jobs_applies_the_regimes_seed_block(tmp_path: Path, monkeypatch) -> None:
    launched: list[str] = []
    monkeypatch.setattr(pt, "_run_one", lambda runner, job, seeds: launched.append(job.name))
    jobs = pt.plan_matrix(tmp_path, (1,), regime="light")
    with pytest.raises(pt.SeedRangeError):
        pt.run_jobs(["r"], jobs, seeds=(701, 900), use="matrix", processes=1, regime="light")
    with pytest.raises(pt.SeedRangeError):
        pt.run_jobs(["r"], jobs, seeds=(2200, 2399), use="matrix", processes=1)
    assert launched == []
    pt.run_jobs(["r"], jobs, seeds=(2200, 2399), use="matrix", processes=1, regime="light")
    assert launched == ["m_1_1"]


def build_cells(root: Path, seeds: list[int], regime: str, grid=(1, 2)) -> None:
    base = pc.regime_base(regime)
    for a in grid:
        for b in grid:
            write_run(root / pt.matrix_name(a, b), seeds, config=pc.matrix_cell(a, b, base=base))
    for w in grid:
        write_run(root / pt.n1_name(w), seeds, config=pc.N1(w, base=base))


def test_cross_regime_analysis_is_refused(tmp_path: Path) -> None:
    grid = (1, 2)
    build_cells(tmp_path / "light", [2200, 2201], "light")
    build_cells(tmp_path / "heavy", [701, 702], "heavy")
    assert pt.analyze_dir(tmp_path / "light", grid, regime="light")["regime"] == "light"
    assert pt.analyze_n1_dir(tmp_path / "light", grid, regime="light")["regime"] == "light"
    assert "regime" not in pt.analyze_dir(tmp_path / "heavy", grid)
    assert "regime" not in pt.analyze_n1_dir(tmp_path / "heavy", grid)
    for analyse in (pt.analyze_dir, pt.analyze_n1_dir):
        with pytest.raises(pt.SeedRangeError):
            analyse(tmp_path / "light", grid)
        with pytest.raises(pt.SeedRangeError):
            analyse(tmp_path / "heavy", grid, regime="light")


def test_a_cell_of_the_other_regimes_config_is_refused_whatever_its_seeds(tmp_path: Path) -> None:
    grid = (1, 2)
    build_cells(tmp_path / "a", [701, 702], "light")  # light market on the heavy seeds
    build_cells(tmp_path / "b", [2200, 2201], "heavy")
    for analyse in (pt.analyze_dir, pt.analyze_n1_dir):
        with pytest.raises(pt.RefusedError, match="config"):
            analyse(tmp_path / "a", grid)
        with pytest.raises(pt.RefusedError, match="config"):
            analyse(tmp_path / "b", grid, regime="light")


def test_analysis_refuses_a_mix_of_the_two_seed_blocks(tmp_path: Path) -> None:
    build_cells(tmp_path, [900, 2200], "light")
    for regime in ("heavy", "light"):
        with pytest.raises(pt.SeedRangeError):
            pt.analyze_dir(tmp_path, (1, 2), regime=regime)


def test_cli_light_report_names_the_regime(tmp_path: Path) -> None:
    build_cells(tmp_path / "cells", [2200, 2201], "light", grid=pt.GRID)
    for kind in ("matrix", "n1"):
        report = tmp_path / kind
        args = ["analyze", kind, "--dir", str(tmp_path / "cells"), "--report", str(report)]
        assert pt.main(args) == 2  # the heavy guard
        assert pt.main([*args, "--regime", "light"]) == 0
        assert json.loads(Path(f"{report}.json").read_text(encoding="utf-8"))["regime"] == "light"
    assert "light regime" in (tmp_path / "matrix.md").read_text(encoding="utf-8").splitlines()[0]


def test_cli_light_run_uses_its_own_default_directory(tmp_path: Path, monkeypatch) -> None:
    seen: list[tuple[Path, tuple[int, int], str]] = []

    def fake(runner, jobs, *, seeds, use, processes, regime="heavy") -> None:
        seen.append((jobs[0].out_dir.parent, seeds, regime))

    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(pt, "run_jobs", fake)
    args = ["run", "n1", "--runner", "r", "--processes", "1", "--seeds"]
    assert pt.main([*args, "701..900"]) == 0
    assert pt.main([*args, "2200..2399", "--regime", "light"]) == 0
    sim = Path("data") / "sim_results"
    assert seen == [
        (sim / "phase4a_tune" / "n1", (701, 900), "heavy"),
        (sim / "phase4a_tune_light" / "n1", (2200, 2399), "light"),
    ]


# ---- ADR-012 step 1c: the focal baseline's grid gap, and the cost C of step 1b -----------


def focal_cells(root: Path, edges: dict[int, float], *, w_star: int = 20) -> None:
    base = pc.regime_base("light")
    for w, e in edges.items():
        part = "focal" if w in pt.FOCAL_GAP else "extension"
        cfg = pc.matrix_cell(w, w_star, base=base)
        write_run(root / part / pt.matrix_name(w, w_star), [2200, 2201], maker_edge=e, config=cfg)


def test_plan_focal_varies_the_first_maker_against_three_at_w_star(tmp_path: Path) -> None:
    jobs = pt.plan_focal(tmp_path, 20, regime="light")
    assert [j.name for j in jobs] == ["m_17_20", "m_18_20", "m_19_20", "m_64_20"]
    for job, w in zip(jobs, (17, 18, 19, 64), strict=True):
        cfg = json.loads(job.config_path.read_text(encoding="utf-8"))
        assert cfg == pc.matrix_cell(w, 20, base=pc.regime_base("light"))


def test_focal_baseline_is_the_largest_mean_edge_over_both_directories(tmp_path: Path) -> None:
    edges = {w: float(-w) for w in (*pt.EXTENDED_GRID, *pt.FOCAL_GAP)}
    focal_cells(tmp_path, {**edges, 18: 7.0, 48: 7.0})
    out = pt.analyze_focal_dir(tmp_path, 20, regime="light")
    assert out["focal"] == 18  # a tie goes to the smaller width
    assert out["w_star"] == 20 and out["regime"] == "light" and out["n_seeds"] == 2
    assert list(out["edge"]) == sorted(edges)
    assert out["edge"][48]["estimate"] == 7.0 and out["edge"][1]["estimate"] == -1.0


def test_focal_analysis_accepts_an_edge_winner_and_refuses_a_missing_cell(tmp_path: Path) -> None:
    edges = {w: float(w) for w in (*pt.EXTENDED_GRID, *pt.FOCAL_GAP)}
    focal_cells(tmp_path / "all", edges)
    assert pt.analyze_focal_dir(tmp_path / "all", 20, regime="light")["focal"] == 64
    focal_cells(tmp_path / "gap", {w: e for w, e in edges.items() if w != 19})
    with pytest.raises(pt.RefusedError, match="m_19_20"):
        pt.analyze_focal_dir(tmp_path / "gap", 20, regime="light")


def test_focal_cli(tmp_path: Path, capsys) -> None:
    focal_cells(tmp_path, {w: 1.0 for w in (*pt.EXTENDED_GRID, *pt.FOCAL_GAP)})
    args = ["analyze", "focal", "--dir", str(tmp_path), "--report", str(tmp_path / "f")]
    assert pt.main([*args, "--regime", "light"]) == 2  # needs --w-star
    assert pt.main([*args, "--regime", "light", "--w-star", "20"]) == 0
    assert json.loads((tmp_path / "f.json").read_text(encoding="utf-8"))["focal"] == 1
    assert "focal baseline = 1" in (tmp_path / "f.md").read_text(encoding="utf-8")


# ---- Phase 6 headline plan: every baseline on one 24-width grid ----------------------------


def grid24_cells(root: Path, edges: dict[int, float], *, regime: str, w_star: int) -> None:
    base = pc.regime_base(regime)
    seeds = {"light": [2200, 2201], "heavy": [701, 702]}[regime]
    have = {w: part for part, widths in pt.GRID24_HAVE[regime].items() for w in widths}
    for w, e in edges.items():
        path = root / have.get(w, "grid24") / pt.matrix_name(w, w_star)
        cfg = pc.matrix_cell(w, w_star, base=base)
        write_run(path, seeds, maker_edge=e, config=cfg)


def test_grid24_plans_only_the_widths_not_yet_run(tmp_path: Path) -> None:
    assert pt.GRID24 == (*range(1, 21), 24, 32, 48, 64)
    for regime, w_star, missing in (
        ("light", 20, (7, 9, 11, 13, 14, 15)),
        ("heavy", 16, (7, 9, 11, 13, 14, 15, 17, 18, 19, 24, 32, 48, 64)),
    ):
        jobs = pt.plan_grid24(tmp_path / regime, w_star, regime=regime)
        assert [j.name for j in jobs] == [f"m_{w}_{w_star}" for w in missing]
        cfg = json.loads(jobs[0].config_path.read_text(encoding="utf-8"))
        assert cfg == pc.matrix_cell(7, w_star, base=pc.regime_base(regime))


@pytest.mark.parametrize("regime, w_star", [("light", 20), ("heavy", 16)])
def test_grid24_baseline_over_every_directory(tmp_path: Path, regime: str, w_star: int) -> None:
    edges = {w: float(-w) for w in pt.GRID24} | {14: 7.0, 48: 7.0}
    grid24_cells(tmp_path, edges, regime=regime, w_star=w_star)
    args = ["analyze", "grid24", "--dir", str(tmp_path), "--report", str(tmp_path / "g")]
    args += ["--regime", regime]
    assert pt.main(args) == 2  # needs --w-star
    assert pt.main([*args, "--w-star", str(w_star)]) == 0
    out = json.loads((tmp_path / "g.json").read_text(encoding="utf-8"))
    assert out["focal"] == 14 and len(out["edge"]) == 24  # a tie goes to the smaller width
    assert "24-width grid" in (tmp_path / "g.md").read_text(encoding="utf-8")
    shutil.rmtree(tmp_path / "grid24" / pt.matrix_name(15, w_star))
    with pytest.raises(pt.RefusedError, match="m_15_"):
        pt.analyze_grid24_dir(tmp_path, w_star, regime=regime)


def cost_runs(root: Path, arms: dict[str, tuple[dict, dict[int, float]]], seeds=(3300, 3301)):
    """Runs whose informed accounts 1-3 have the given edges; account 0 takes the other side."""
    for arm, (cfg, by_agent) in arms.items():
        write_run(root / arm, list(seeds), maker_edge=0.0, maker_h=0.0, config=cfg)
        lines = [SUMMARY_HEADER]
        for s in seeds:
            for agent in range(6):
                e = -sum(by_agent.values()) if agent == 0 else by_agent.get(agent, 0.0)
                lines.append(f"{s},{agent},0,{e},{e},{e},0,0,0,0,10000,running,{e},0.0")
        (root / arm / "summary.csv").write_text("\n".join(lines) + "\n", encoding="utf-8")


def test_informed_cost_is_the_paired_ratio_of_summed_informed_edge(tmp_path: Path) -> None:
    t = json.loads(pt.T_CONFIG.read_text(encoding="utf-8"))
    light = pc.field([20] * 4, base=pc.regime_base("light"))
    cost_runs(
        tmp_path,
        {
            "T": (t, {1: 300.0, 2: 200.0, 3: -100.0}),
            "recheck": (light, {1: 330.0, 2: 160.0, 3: 10.0}),
        },
    )
    out = pt.informed_cost(tmp_path, light)
    assert out["by_seat"] == {
        "T": {1: 300.0, 2: 200.0, 3: -100.0},
        "recheck": {1: 330.0, 2: 160.0, 3: 10.0},
    }
    assert out["C"] == {"T": 400.0, "recheck": 500.0}
    assert out["ratio"]["estimate"] == pytest.approx(1.25)
    with pytest.raises(pt.RefusedError, match="config"):
        pt.informed_cost(tmp_path, pc.field([16] * 4, base=pc.regime_base("light")))


def test_informed_cost_takes_the_recheck_block_only(tmp_path: Path) -> None:
    t = json.loads(pt.T_CONFIG.read_text(encoding="utf-8"))
    cost_runs(tmp_path, {"T": (t, {1: 1.0}), "recheck": (t, {1: 1.0})}, seeds=(2200, 2201))
    with pytest.raises(pt.SeedRangeError):
        pt.informed_cost(tmp_path, t)


@pytest.mark.parametrize(
    "use, low, high", [("field7", 2_900, 3_299), ("field7_plumbing", 1_600, 1_699)]
)
def test_seed_guard_step_7_uses(use: str, low: int, high: int) -> None:
    for regime in ("heavy", "light"):
        pt.check_seed_range(use, low, high, regime)
        for lo, hi in ((low - 1, high), (low, high + 1)):
            with pytest.raises(pt.SeedRangeError):
                pt.check_seed_range(use, lo, hi, regime)
