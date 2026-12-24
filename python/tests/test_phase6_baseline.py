"""Tests for equilibrium_analysis.phase6_baseline (ADR-012 Decision 2, step 7) on synthetic
evaluate-mode output."""

from __future__ import annotations

import copy
import dataclasses
import json
from pathlib import Path

import numpy as np
import pytest

from equilibrium_analysis import phase4a_metrics as pm
from equilibrium_analysis import phase4a_tune as pt
from equilibrium_analysis import phase6_baseline as pb
from equilibrium_analysis import seeds as seedrange
from equilibrium_analysis.phase2_sanity import InputError

REPO = Path(__file__).resolve().parents[2]
CONFIGS = {
    "light": REPO / "configs" / "phase6" / "selective_N4.json",
    "heavy": REPO / "configs" / "phase4c" / "N4.json",
}
BLOCKS = {"light": (2900, 3099), "heavy": (3100, 3299)}
GRID = (1, 2, 3, 4, 5, 6, 8, 10, 12, 16, 17, 18, 19, 20, 24, 32, 48, 64)
SEEDS = (2900, 2901, 2902, 2903)
SET = pb.Settings(seeds=SEEDS, n_resamples=200)
HASH = "0123456789abcdef"
SUMMARY_HEADER = (
    "seed,agent,final_inventory,final_cash,final_pnl_mid,final_pnl_fund,max_drawdown_fund,"
    "mean_sq_inventory,volume,fills,steps,status,edge_fund,inventory_fund"
)


def test_grid_and_blocks_are_the_adrs() -> None:
    assert pb.WIDTHS == GRID
    assert {r: (cfg, block) for r, (cfg, block) in pb.REGIMES.items()} == {
        r: (CONFIGS[r], BLOCKS[r]) for r in ("light", "heavy")
    }


def edge_of(width: int, seed: int) -> float:
    """Largest at 20, then 24; per-seed noise."""
    return 100.0 - abs(width - 20.4) + (seed % 3) * width / 100.0


def strategy(seed: int, seat: int) -> dict:
    return {
        "placement": "improve" if (seed + seat) % 2 else "join",
        "skew_multiplier": float((seed + seat) % 3),
        "floor_multiplier": float(seat % 2),
    }


def write_runs(
    root: Path,
    *,
    edge=edge_of,
    seeds=SEEDS,
    regime: str = "light",
    widths=GRID,
    root_meta=None,
    seed_meta=None,
    rows=None,
    plumbing: bool = False,
) -> Path:
    """``out/w_<w>`` as ``--mode evaluate --swap 4:<w> --log summary`` writes it."""
    base = json.loads(CONFIGS[regime].read_text(encoding="utf-8"))
    for w in widths:
        cell = root / f"w_{w}"
        cell.mkdir(parents=True)
        lines = [SUMMARY_HEADER]
        for seed in seeds:
            cfg = copy.deepcopy(base)
            cfg["run"]["seed"] = seed
            cfg["seats"][4] = {
                "type": "fixed_spread_maker",
                "half_spread_ticks": w,
                "quote_qty": 10,
            }
            for seat in (5, 6, 7):
                cfg["seats"][seat].update(strategy(seed, seat))
            meta = {
                "seed": seed,
                "steps_requested": 10_000,
                "steps_completed": 10_000,
                "status": "running",
                "config": cfg,
                "git_commit": "abc",
                "seats": [{"agent": i + 1, "type": s["type"]} for i, s in enumerate(cfg["seats"])],
                "stats": {"rejected_orders": 0, "rejected_cancels": 0, "maker_marketable": 0},
                "dealers": [
                    {
                        "agent_id": agent,
                        "floor_violations": 0,
                        "builder_violations": 0,
                        "estimators_consistent": True,
                        "raw_markout_mean_after_burnin": 1.5,
                    }
                    for agent in (6, 7, 8)
                ],
            }
            if seed_meta is not None:
                seed_meta(w, meta)
            (cell / f"seed_{seed}").mkdir()
            (cell / f"seed_{seed}" / "run_meta.json").write_text(json.dumps(meta), "utf-8")
            edges = {agent: 0.0 for agent in range(9)}
            edges.update({5: edge(w, seed), 6: 7.0, 7: -3.0, 8: 2.0})
            if rows is not None:
                rows(w, seed, edges)
            edges[0] = -sum(edges[a] for a in range(1, 9))
            for agent, e in edges.items():
                lines.append(f"{seed},{agent},0,{e},{e},{e},0,0,0,0,10000,running,{e},0")
        (cell / "summary.csv").write_text("\n".join(lines) + "\n", "utf-8")
        meta = {
            "mode": "evaluate",
            "plumbing": plumbing,
            "git_commit": "abc",
            "config_hash": "c0",
            "learn_hash": "l0",
            "input_hash": "m0",
            "learning_seats": [4, 5, 6, 7],
            "seeds": {"first": seeds[0], "last": seeds[-1]},
            "log": "summary",
            "diverged_runs": 0,
            "swap": {"seat": 4, "half_spread_ticks": w, "quote_qty": 10},
        }
        if root_meta is not None:
            root_meta(w, meta)
        (cell / "run_meta.json").write_text(json.dumps(meta), "utf-8")
    return root


def test_the_baseline_is_the_largest_mean_e_of_seat_4(tmp_path) -> None:
    report = pb.analyze(write_runs(tmp_path), "light", settings=SET)
    assert report["baseline"] == 20 and report["runner_up"] == 19
    assert report["edge_winner"] is False and report["close_to_not_quoting"] is False
    values = np.array([edge_of(20, s) for s in SEEDS])
    want = pm.mean_ci(values, n_resamples=200)
    assert report["edge"][20] == {
        "estimate": want.estimate,
        "low": want.low,
        "high": want.high,
        "level": want.level,
    }
    diff = pm.mean_diff_ci(
        values,
        np.array([edge_of(19, s) for s in SEEDS]),
        level=pm.BOOTSTRAP_LEVEL,
        n_resamples=200,
    )
    assert report["baseline_minus_runner_up"]["estimate"] == diff.estimate
    assert report["baseline_minus_runner_up"]["low"] == diff.low
    assert list(report["edge"]) == list(GRID)
    assert report["seeds"] == [2900, 2903, 4]
    assert [report[k] for k in ("config_hash", "learn_hash", "mixes_hash", "git_commit")] == [
        "c0",
        "l0",
        "m0",
        "abc",
    ]


def test_ties_go_to_the_smaller_width(tmp_path) -> None:
    root = write_runs(tmp_path, edge=lambda w, s: 5.0 if w in (8, 16) else 1.0)
    report = pb.analyze(root, "light", settings=SET)
    assert (report["baseline"], report["runner_up"]) == (8, 16)


@pytest.mark.parametrize(
    "best, edge_winner, close", [(1, True, False), (48, False, True), (64, True, True)]
)
def test_an_edge_winner_is_accepted_and_flagged(tmp_path, best, edge_winner, close) -> None:
    root = write_runs(tmp_path, edge=lambda w, s: 9.0 if w == best else 1.0)
    report = pb.analyze(root, "light", settings=SET)
    assert report["baseline"] == best
    assert report["edge_winner"] is edge_winner and report["close_to_not_quoting"] is close
    md = pb.report_markdown(report)
    assert ("close to not quoting" in md) is close
    assert ("edge of the grid" in md) is edge_winner


def test_the_heavy_regime_has_its_own_config_and_block(tmp_path) -> None:
    seeds = (3100, 3101)
    root = write_runs(tmp_path, regime="heavy", seeds=seeds)
    report = pb.analyze(root, "heavy", settings=dataclasses.replace(SET, seeds=seeds))
    assert report["regime"] == "heavy" and report["baseline"] == 20
    with pytest.raises(InputError, match="seeds"):
        pb.analyze(root, "light", settings=SET)


@pytest.mark.parametrize("seeds, regime", [((3100, 3101), "light"), ((2900, 2901), "heavy")])
def test_the_real_blocks_are_checked_per_regime(tmp_path, seeds, regime) -> None:
    root = write_runs(tmp_path, regime=regime, seeds=seeds)
    with pytest.raises(InputError, match="seeds"):
        pb.analyze(root, regime)


@pytest.mark.parametrize("regime, message", [("heavy", "config"), ("light", "config")])
def test_runs_of_the_other_regimes_config_are_refused(tmp_path, regime, message) -> None:
    other = {"heavy": "light", "light": "heavy"}[regime]
    with pytest.raises(InputError, match=message):
        pb.analyze(write_runs(tmp_path, regime=other), regime, settings=SET)


@pytest.mark.parametrize("widths", [GRID[:-1], (*GRID, 7), ()])
def test_missing_or_extra_widths_are_refused(tmp_path, widths) -> None:
    root = write_runs(tmp_path / "r", widths=widths) if widths else tmp_path
    with pytest.raises(InputError, match="width"):
        pb.analyze(root, "light", settings=SET)


def only(width: int, change):
    def apply(w, meta):
        if w == width:
            change(meta)

    return apply


@pytest.mark.parametrize(
    "change, message",
    [
        (lambda m: m.update(config_hash="c1"), "config_hash"),
        (lambda m: m.update(learn_hash="l1"), "learn_hash"),
        (lambda m: m.update(input_hash="m1"), "input_hash"),
        (lambda m: m.update(git_commit="def"), "commit"),
        (lambda m: m.pop("swap"), "swap"),
        (lambda m: m["swap"].update(half_spread_ticks=2), "swap"),
        (lambda m: m["swap"].update(seat=5), "swap"),
        (lambda m: m["swap"].update(quote_qty=20), "swap"),
        (lambda m: m.update(diverged_runs=1), "diverged"),
        (lambda m: m.update(mode="learn"), "mode"),
        (lambda m: m.update(plumbing=True), "plumbing"),
        (lambda m: m.update(seeds={"first": 2900, "last": 2902}), "seeds"),
        (lambda m: m.update(learning_seats=[4]), "learning_seats"),
    ],
)
def test_one_width_with_another_root_run_meta_is_refused(tmp_path, change, message) -> None:
    root = write_runs(tmp_path, root_meta=only(5, change))
    with pytest.raises(InputError, match=message):
        pb.analyze(root, "light", settings=SET)


@pytest.mark.parametrize("commit", ["abc-dirty", "unknown"])
def test_a_dirty_or_unknown_build_is_refused(tmp_path, commit) -> None:
    def build(w, meta):
        meta["git_commit"] = commit

    root = write_runs(tmp_path, root_meta=build, seed_meta=build)
    with pytest.raises(InputError, match="commit"):
        pb.analyze(root, "light", settings=SET)


def only_seed(width: int, change):
    def apply(w, meta):
        if w == width and meta["seed"] == SEEDS[1]:
            change(meta)

    return apply


@pytest.mark.parametrize(
    "change, message",
    [
        (lambda m: m.update(status="ledger_overflow"), "2901"),
        (lambda m: m.update(steps_completed=9_000), "2901"),
        (lambda m: m.update(steps_requested=9_000, steps_completed=9_000), "2901"),
        (lambda m: m["stats"].update(maker_marketable=1), "2901"),
        (lambda m: m["stats"].update(rejected_orders=1), "2901"),
        (lambda m: m["stats"].update(rejected_cancels=1), "2901"),
        (lambda m: m["dealers"][0].update(floor_violations=1), "floor_violations"),
        (lambda m: m["dealers"][1].update(builder_violations=1), "builder_violations"),
        (lambda m: m["dealers"][2].update(estimators_consistent=False), "estimators"),
        (lambda m: m["dealers"].pop(), "dealers"),
        (lambda m: m.pop("dealers"), "dealers"),
        (lambda m: m.update(git_commit="def"), "commit"),
        (lambda m: m["config"]["seats"][6].update(gamma=0.5), "config"),
        (lambda m: m["config"]["seats"][4].update(half_spread_ticks=3), "config"),
        (lambda m: m["config"]["noise"].update(arrival_rate=3.0), "config"),
    ],
)
def test_one_seed_that_is_not_clean_is_refused(tmp_path, change, message) -> None:
    root = write_runs(tmp_path, seed_meta=only_seed(5, change))
    with pytest.raises((InputError, pt.RefusedError), match=message):
        pb.analyze(root, "light", settings=SET)


@pytest.mark.parametrize("seat", [5, 6, 7])
def test_the_other_learners_must_draw_the_same_strategy_at_every_width(tmp_path, seat) -> None:
    def redraw(meta):
        drawn = meta["config"]["seats"][seat]
        drawn["skew_multiplier"] += 1.0

    root = write_runs(tmp_path, seed_meta=only_seed(32, redraw))
    with pytest.raises(InputError, match="paired"):
        pb.analyze(root, "light", settings=SET)


def test_a_broken_account_is_refused_without_printing_a_number(tmp_path) -> None:
    root = write_runs(tmp_path)
    path = root / "w_5" / "summary.csv"
    lines = path.read_text("utf-8").splitlines()
    at = next(i for i, x in enumerate(lines) if x.startswith("2901,7,"))
    lines[at] = lines[at].rsplit(",", 2)[0] + ",987654.25,0"
    path.write_text("\n".join(lines) + "\n", "utf-8")
    with pytest.raises(InputError, match="seed 2901") as refused:
        pb.analyze(root, "light", settings=SET)
    assert "987654" not in str(refused.value)


@pytest.mark.parametrize("change", ["missing", "extra", "duplicate"])
def test_missing_extra_or_duplicate_seeds_are_refused(tmp_path, change) -> None:
    root = write_runs(tmp_path)
    path = root / "w_8" / "summary.csv"
    lines = path.read_text("utf-8").splitlines()
    mine = [x for x in lines if x.startswith("2903,")]
    if change == "missing":
        lines = [x for x in lines if x not in mine]
        (root / "w_8" / "seed_2903" / "run_meta.json").unlink()
        (root / "w_8" / "seed_2903").rmdir()
    elif change == "extra":
        lines += ["2904" + x[4:] for x in mine]
        (root / "w_8" / "seed_2904").mkdir()
        meta = json.loads((root / "w_8" / "seed_2903" / "run_meta.json").read_text("utf-8"))
        meta["seed"] = 2904
        (root / "w_8" / "seed_2904" / "run_meta.json").write_text(json.dumps(meta), "utf-8")
    else:
        lines += mine
    path.write_text("\n".join(lines) + "\n", "utf-8")
    with pytest.raises((InputError, pt.RefusedError)):
        pb.analyze(root, "light", settings=SET)


def test_the_report_holds_no_number_of_the_other_dealers(tmp_path) -> None:
    def other_edges(w, seed, edges):
        edges.update({6: 1000.0 + w, 7: -seed, 8: 55.0})

    def other_markouts(w, meta):
        for dealer in meta["dealers"]:
            dealer["raw_markout_mean_after_burnin"] = 123456.789

    plain = pb.analyze(write_runs(tmp_path / "a"), "light", settings=SET)
    other = pb.analyze(
        write_runs(tmp_path / "b", rows=other_edges, seed_meta=other_markouts),
        "light",
        settings=SET,
    )
    assert pt.report_json(other) == pt.report_json(plain)
    assert pb.report_markdown(other) == pb.report_markdown(plain)


def test_plumbing_analysis_takes_1600_to_1699_only(tmp_path) -> None:
    low = write_runs(tmp_path / "a", seeds=(1600, 1601), plumbing=True)
    report = pb.analyze(low, "light", plumbing=True)
    assert report["plumbing"] is True and report["seeds"] == [1600, 1601, 2]
    assert "PLUMBING RUN" in pb.report_markdown(report)
    with pytest.raises(seedrange.SeedRangeError):
        pb.analyze(write_runs(tmp_path / "b", plumbing=True), "light", plumbing=True)


def test_analyze_cli_writes_md_and_json(tmp_path, capsys) -> None:
    root = write_runs(tmp_path / "r")
    args = ["analyze", "--dir", str(root), "--regime", "light", "--out", str(tmp_path / "rep")]
    assert pb.main(args, settings=SET) == 0
    assert "baseline = 20" in capsys.readouterr().out
    assert "baseline = 20" in (tmp_path / "rep.md").read_text("utf-8")
    assert json.loads((tmp_path / "rep.json").read_text("utf-8"))["baseline"] == 20
    assert pb.main(["analyze", "--dir", str(root), "--regime", "heavy"], settings=SET) == 2
    assert "error:" in capsys.readouterr().err


# --------------------------------------------------------------------------------------
# run
# --------------------------------------------------------------------------------------


class FakeRunner:
    def __init__(self, commit: str = "abc123", fail_at: str | None = None) -> None:
        self.commit, self.fail_at, self.commands = commit, fail_at, []

    def __call__(self, cmd):
        self.commands.append(cmd)
        if "--seed" in cmd:  # the commit probe
            out = Path(cmd[cmd.index("--out") + 1]) / f"seed_{cmd[cmd.index('--seed') + 1]}"
            out.mkdir(parents=True)
            (out / "run_meta.json").write_text(json.dumps({"git_commit": self.commit}), "utf-8")
            return 0, "", ""
        code = 3 if self.fail_at in cmd else 0
        return code, "", "boom"

    @property
    def runs(self):
        return [c for c in self.commands if "--seeds" in c]


def run(tmp_path, *extra, regime="light", fake=None, drop=None):
    fake = fake or FakeRunner()
    exe, mixes = tmp_path / "runner.exe", tmp_path / "final.json"
    exe.write_text("", "utf-8")
    mixes.write_text("{}", "utf-8")
    args = [
        "run", "--runner", str(exe), "--regime", regime, "--out", str(tmp_path / "out"),
        "--mixes", str(mixes), "--expect-config-hash", "c0", "--expect-learn-hash", HASH,
    ]  # fmt: skip
    if drop is not None:
        del args[args.index(drop) : args.index(drop) + 2]
    return pb.main([*args, *extra], launcher=fake), fake


@pytest.mark.parametrize("regime", ["light", "heavy"])
def test_run_swaps_every_width_on_the_regimes_block(tmp_path, regime) -> None:
    code, fake = run(tmp_path, "--threads", "3", regime=regime)
    assert code == 0 and len(fake.runs) == 18
    lo, hi = BLOCKS[regime]
    for w, cmd in zip(GRID, fake.runs, strict=True):
        assert cmd[1:] == [
            "--config", str(CONFIGS[regime]),
            "--mode", "evaluate",
            "--mixes", str((tmp_path / "final.json").resolve()),
            "--swap", f"4:{w}",
            "--seeds", f"{lo}..{hi}",
            "--log", "summary",
            "--threads", "3",
            "--expect-config-hash", "c0",
            "--expect-learn-hash", HASH,
            "--out", str(tmp_path.resolve() / "out" / f"w_{w}"),
        ]  # fmt: skip
    record = json.loads((tmp_path / "out" / "run.json").read_text("utf-8"))
    assert record["seeds"] == [lo, hi] and record["git_commit"] == "abc123"


def test_run_plumbing_runs_on_1600_to_1699(tmp_path) -> None:
    code, fake = run(tmp_path, "--plumbing", "--seeds", "1600..1603")
    assert code == 0 and len(fake.runs) == 18
    assert all(c[-1] == "--plumbing" for c in fake.runs)


@pytest.mark.parametrize(
    "extra",
    [
        ["--seeds", "3100..3299"],
        ["--seeds", "2900..2999"],
        ["--seeds", "1600..1603"],
        ["--plumbing"],
        ["--plumbing", "--seeds", "2900..3099"],
        ["--plumbing", "--seeds", "1900..1903"],
        ["--plumbing", "--seeds", "1600..1600"],
    ],
)
def test_run_refuses_other_seeds(tmp_path, extra) -> None:
    code, fake = run(tmp_path, *extra)
    assert code == 2 and fake.commands == [] and not (tmp_path / "out").exists()


@pytest.mark.parametrize("flag", ["--mixes", "--expect-config-hash", "--expect-learn-hash"])
def test_run_needs_the_mixes_file_and_both_hashes(tmp_path, flag) -> None:
    with pytest.raises(SystemExit):
        run(tmp_path, drop=flag)


def test_run_refuses_an_existing_output_directory(tmp_path) -> None:
    (tmp_path / "out").mkdir()
    code, fake = run(tmp_path)
    assert code == 2 and fake.commands == []


@pytest.mark.parametrize("commit", ["abc123-dirty", "unknown"])
def test_run_refuses_a_dirty_or_unknown_build(tmp_path, commit) -> None:
    code, fake = run(tmp_path, fake=FakeRunner(commit))
    assert code == 2 and fake.runs == [] and not (tmp_path / "out").exists()


def test_run_stops_at_the_first_failed_width(tmp_path, capsys) -> None:
    code, fake = run(tmp_path, fake=FakeRunner(fail_at="4:3"))
    assert code == 2 and len(fake.runs) == 3
    assert "width 3: exit 3" in capsys.readouterr().err
