"""Tests for equilibrium_analysis.phase6_grid (.10x/sanity/phase-6-grid-plan.md)."""

from __future__ import annotations

import json
import subprocess
from pathlib import Path

import numpy as np
import pytest
from test_phase3_sanity import build_seed, write_item
from test_phase4a_configs import find_runner

from equilibrium_analysis import phase4a_configs as pc
from equilibrium_analysis import phase6_grid as pg

REPO = Path(__file__).resolve().parents[2]
FF_PATH = REPO / "configs" / "phase4c" / "FF.json"
GRID_DIR = REPO / "configs" / "phase6" / "grid"
FF_HASH = "7ca7438b112d60dd"
MULTIPLIERS = (0.5, 1.0, 2.0)
ENTRIES = (3, 6, 9, 12)
ARMS = [f"{k}_m{m:g}_e{e}" for k in ("adaptive", "fixed") for m in MULTIPLIERS for e in ENTRIES]

T = 20
SEEDS = (3900, 3901, 3902, 3903)
SET = pg.Settings(
    steps=T,
    window_a=(3, 8),
    window_b=(13, 18),
    window_full=(3, 20),
    n_resamples=200,
    seeds=SEEDS,
)


# --------------------------------------------------------------------------------------
# Configs
# --------------------------------------------------------------------------------------


def _ff() -> dict:
    return json.loads(FF_PATH.read_text(encoding="utf-8"))


def test_there_are_24_arms() -> None:
    assert sorted(pg.ARMS) == sorted(ARMS)


def test_cell_1_3_adaptive_is_the_frequent_market_config_unchanged() -> None:
    assert pg.grid_configs()["adaptive_m1_e3"] == _ff()
    assert (GRID_DIR / "adaptive_m1_e3.json").read_bytes() == FF_PATH.read_bytes()
    mixes = REPO / "configs" / "phase4c" / "mixes" / "FF.json"
    assert json.loads(mixes.read_text(encoding="utf-8"))["config_hash"] == FF_HASH
    assert pg.FF_HASH == FF_HASH


def test_cell_1_3_adaptive_has_the_pinned_hash_in_a_built_runner(tmp_path) -> None:
    runner = find_runner()
    if runner is None:
        pytest.skip("no built runner")
    path = GRID_DIR / "adaptive_m1_e3.json"
    cmd = [str(runner), "--config", str(path), "--out", str(tmp_path / "o"), "--log", "summary"]
    done = subprocess.run(cmd, capture_output=True, text=True, check=False)
    assert done.returncode == 0, done.stderr
    meta = next((tmp_path / "o").glob("seed_*/run_meta.json"))
    assert json.loads(meta.read_text(encoding="utf-8"))["config_hash"] == FF_HASH


@pytest.mark.parametrize("arm", ARMS)
def test_a_config_differs_from_ff_only_in_the_sigmas_thresholds_and_seat_4(arm) -> None:
    kind, m, e = arm.split("_")
    mult, entry = float(m[1:]), float(e[1:])
    want = _ff()
    want["market"]["sigma_quiet"] *= mult
    want["market"]["sigma_stressed"] *= mult
    for seat in want["seats"][:3]:
        assert seat["type"] == "informed_trader"
        seat["entry_threshold_ticks"] = entry
    if kind == "fixed":
        want["seats"][4] = {"type": "fixed_spread_maker", "half_spread_ticks": 14, "quote_qty": 10}
    assert pg.grid_configs()[arm] == want
    assert [s["half_spread_ticks"] for s in want["seats"][5:]] == [16, 16, 16]


@pytest.mark.parametrize("arm", ARMS)
def test_committed_config_equals_the_generated_one(arm) -> None:
    got = (GRID_DIR / f"{arm}.json").read_bytes()
    assert got == pc.canonical_text(pg.grid_configs()[arm]).encode("utf-8")


def test_configs_subcommand_writes_the_24_files(tmp_path) -> None:
    assert pg.main(["configs", "--out", str(tmp_path)]) == 0
    assert sorted(p.name for p in tmp_path.iterdir()) == sorted(f"{a}.json" for a in ARMS)
    assert sorted(p.name for p in GRID_DIR.iterdir()) == sorted(f"{a}.json" for a in ARMS)


# --------------------------------------------------------------------------------------
# Seeds
# --------------------------------------------------------------------------------------


def test_the_real_seeds_are_3900_to_4099_only() -> None:
    pg.check_seeds(range(3900, 4100), plumbing=False)
    test_seeds = range(10**6, 10**6 + 200)
    for seeds in (range(3900, 4099), range(3900, 4101), range(1900, 1950), test_seeds):
        with pytest.raises(ValueError, match="3900-4099"):
            pg.check_seeds(seeds, plumbing=False)


def test_plumbing_uses_1900_to_1949_only() -> None:
    pg.check_seeds(range(1900, 1906), plumbing=True)
    for seeds in (range(3900, 3906), range(1949, 1951), [1900], [10**6, 10**6 + 1]):
        with pytest.raises(ValueError):
            pg.check_seeds(seeds, plumbing=True)


# --------------------------------------------------------------------------------------
# A synthetic runner
# --------------------------------------------------------------------------------------


class FakeRunner:
    """Writes what the runner writes for one plain full-log batch. ``knobs[arm]`` changes one
    arm; a ``(arm, seed)`` key changes one seed of it."""

    def __init__(self, knobs: dict | None = None, commit: str = "abc") -> None:
        self.knobs = knobs or {}
        self.commit = commit
        self.arms: list[str] = []

    def __call__(self, cmd: list[str]) -> tuple[int, str, str]:
        opts = dict(zip(cmd[1::2], cmd[2::2], strict=True))
        out = Path(opts["--out"])
        if "--seeds" not in opts:  # the commit probe
            d = out / f"seed_{opts['--seed']}"
            d.mkdir(parents=True)
            (d / "run_meta.json").write_text(json.dumps({"git_commit": self.commit}), "utf-8")
            return 0, "", ""
        arm = out.name
        self.arms.append(arm)
        cfg = json.loads(Path(opts["--config"]).read_text(encoding="utf-8"))
        lo, _, hi = opts["--seeds"].partition("..")
        rows = [
            "seed,agent,final_inventory,final_cash,final_pnl_mid,final_pnl_fund,"
            "max_drawdown_fund,mean_sq_inventory,volume,fills,steps,status,edge_fund,"
            "inventory_fund"
        ]
        code = 0
        for seed in range(int(lo), int(hi) + 1):
            k = {**self.knobs.get(arm, {}), **self.knobs.get((arm, seed), {})}
            self._seed(out, arm, cfg, seed, int(opts["--steps"]), k)
            code = 3 if k.get("halted") else code
            fixed = arm.startswith("fixed")
            e = k.get("E", 100.0 if fixed else 300.0) + 10.0 * (seed % 4)
            for agent in range(len(cfg["seats"]) + 1):
                rows.append(
                    f"{seed},{agent},0,0,0,{2 * e},0,{k.get('msi', 7.0)},0,0,{T},running,{e},{e}"
                )
        (out / "summary.csv").write_text("\n".join(rows) + "\n", encoding="utf-8")
        return code, "", ""

    def _seed(self, out: Path, arm: str, cfg: dict, seed: int, steps: int, k: dict) -> None:
        v = np.full(steps, 10_000.0)
        ref = v + k.get("err", 2.0)
        if "err_late" in k:
            ref[12:] = v[12:] + k["err_late"]
        if "gap" in k:
            ref[1] = v[1] + k["gap"]  # step 2, outside every window
        bid, ask = v - 2.0, v + k.get("half", 2.0)
        if "one_sided" in k:
            bid[2 : 2 + k["one_sided"]] = np.nan
        trades = [(21 - 4 * a, 10_000, k.get("qty", 20), "buy", 6, a) for a in (1, 2, 3)]
        data, tr, parents = build_seed(
            seed,
            cfg["seats"],
            trades,
            T=steps,
            V=v,
            ref=ref,
            bid=bid,
            ask=ask,
            opening=10_000.0,
            config_hash=f"hash-{arm}",
            commit=self.commit,
        )
        data.meta["config"] = {**cfg, "run": {"seed": seed, "steps": steps}}
        if cfg["seats"][4]["type"] == "competitive_dealer":
            data.meta["dealers"] = [
                {
                    "agent_id": 5,
                    "builder_violations": k.get("builder", 0),
                    "estimators_consistent": k.get("consistent", True),
                }
            ]
        if k.get("cons"):
            data.cash[4, 6] += 1
        if k.get("halted"):
            data.meta["status"] = "ledger_overflow"
        write_item(out, (data, tr, parents))


def do_run(tmp: Path, knobs: dict | None = None, **kw) -> tuple[Path, int, FakeRunner]:
    exe = tmp / "runner.exe"
    exe.write_bytes(b"")
    fake = FakeRunner(knobs, **kw)
    out = tmp / "run"
    args = ["run", "--runner", str(exe), "--out", str(out), "--processes", "1"]
    code = pg.main([*args, "--seeds", "3900..3903"], settings=SET, launcher=fake)
    return out, code, fake


def do_analyze(out: Path, prefix: Path | None = None) -> int:
    args = ["analyze", "--dir", str(out)]
    if prefix is not None:
        args += ["--out", str(prefix)]
    return pg.main(args, settings=SET)


def report_of(prefix: Path) -> tuple[str, dict]:
    md = Path(f"{prefix}.md").read_text(encoding="utf-8")
    return md, json.loads(Path(f"{prefix}.json").read_text(encoding="utf-8"))


# One synthetic grid: each knob is one thing the report has to show.
KNOBS = {
    "fixed_m0.5_e3": {"E": 500.0},  # adaptive earns less
    "adaptive_m2_e3": {"E": 100.0},  # no difference
    "adaptive_m1_e6": {"qty": 5, "msi": 9.0, "half": 4.0, "err": 6.0},
    "fixed_m1_e9": {"err_late": 4.0},  # not anchored
    "adaptive_m1_e12": {"one_sided": 3},  # often one-sided
    ("adaptive_m2_e12", 3900): {"gap": 1500.0, "E": 10_000.0},
    ("fixed_m2_e12", 3901): {"gap": 1000.0},  # at the bound: not diverged
    ("adaptive_m2_e9", 3901): {"builder": 1},
    ("adaptive_m2_e6", 3902): {"consistent": False},
}


@pytest.fixture(scope="module")
def grid(tmp_path_factory) -> tuple[Path, str, dict]:
    tmp = tmp_path_factory.mktemp("grid")
    out, code, fake = do_run(tmp, KNOBS)
    assert code == 0
    assert sorted(fake.arms) == sorted(ARMS)
    assert do_analyze(out, tmp / "report") == 0
    return (out, *report_of(tmp / "report"))


def test_run_keeps_the_reduction_and_deletes_the_raw_per_seed_files(grid) -> None:
    out, _, _ = grid
    assert sorted(p.name for p in (out / "reduced").iterdir()) == sorted(f"{a}.json" for a in ARMS)
    for arm in ARMS:
        for seed in SEEDS:
            names = sorted(p.name for p in (out / arm / f"seed_{seed}").iterdir())
            assert names == ["run_meta.json"]
        assert (out / arm / "summary.csv").is_file()
    reduced = json.loads((out / "reduced" / "adaptive_m2_e12.json").read_text(encoding="utf-8"))
    one = reduced["seeds"]["3900"]
    assert one["diverged"] is True and one["cons_bad"] == [] and one["mk4_problems"] == []


def test_per_cell_difference_and_word(grid) -> None:
    _, _, doc = grid
    cells = doc["cells"]
    assert len(cells) == 12
    ref = cells["m1_e3"]["all"]
    assert ref["difference"]["E"]["estimate"] == 200.0
    assert ref["difference"]["pnl_fund"]["estimate"] == 400.0
    assert ref["arms"]["adaptive"]["E"]["estimate"] == 315.0
    assert ref["arms"]["fixed"]["E"]["estimate"] == 115.0
    assert ref["arms"]["fixed"]["E"]["low"] < 115.0 < ref["arms"]["fixed"]["E"]["high"]
    assert [cells[c]["all"]["word"] for c in ("m1_e3", "m0.5_e3", "m2_e3")] == [
        "more",
        "less",
        "no difference shown",
    ]


def test_per_arm_statistics(grid) -> None:
    _, _, doc = grid
    arms = doc["cells"]["m1_e6"]["all"]["arms"]
    a, f = arms["adaptive"], arms["fixed"]
    assert (a["mean_sq_inventory"], f["mean_sq_inventory"]) == (9.0, 7.0)
    assert (a["informed_shares_per_seed"], f["informed_shares_per_seed"]) == (15.0, 60.0)
    assert (a["informed_ratio_to_m1_e3"], f["informed_ratio_to_m1_e3"]) == (0.25, 1.0)
    assert (a["spread"], f["spread"]) == (6.0, 4.0)
    assert (a["mean_abs_ref_v"], f["mean_abs_ref_v"]) == (6.0, 2.0)
    assert a["anchor"]["passed"] and a["capshare"]["passed"] and a["st3"]["passed"]


def test_labels(grid) -> None:
    _, md, doc = grid
    cells = doc["cells"]
    assert cells["m1_e9"]["labels"] == ["not anchored"]
    assert cells["m1_e9"]["all"]["arms"]["fixed"]["anchor"]["passed"] is False
    assert cells["m1_e9"]["all"]["arms"]["adaptive"]["anchor"]["passed"] is True
    assert cells["m1_e12"]["labels"] == ["often one-sided"]
    assert cells["m1_e12"]["all"]["arms"]["adaptive"]["st3"]["estimate"] == pytest.approx(15 / 18)
    assert cells["m1_e3"]["labels"] == []
    assert "not anchored" in md and "often one-sided" in md


def test_diverged_runs_are_counted_and_the_cell_is_shown_with_and_without(grid) -> None:
    _, _, doc = grid
    cell = doc["cells"]["m2_e12"]
    assert cell["diverged"] == {"adaptive": 1, "fixed": 0, "seeds": [3900]}
    assert cell["all"]["n"] == 4 and cell["without_diverged"]["n"] == 3
    assert cell["all"]["arms"]["adaptive"]["E"]["estimate"] == (10_000 + 310 + 320 + 330) / 4
    assert cell["without_diverged"]["arms"]["adaptive"]["E"]["estimate"] == 320.0
    assert cell["without_diverged"]["arms"]["fixed"]["E"]["estimate"] == 120.0
    assert cell["without_diverged"]["difference"]["E"]["estimate"] == 200.0
    assert doc["cells"]["m2_e9"]["diverged"]["seeds"] == [3901]
    assert doc["cells"]["m2_e6"]["diverged"]["seeds"] == [3902]
    assert doc["cells"]["m1_e3"]["without_diverged"] is None


def test_report_carries_the_plans_wording(grid) -> None:
    _, md, doc = grid
    for text in (
        "out of regime",
        "No claim about which maker is best in a cell.",
        "Neither side is refitted, but the two are not equally rigid.",
        "the grid does not separate the two",
        "most-played strategy",
        "not the full mix",
        "not used in any sentence about the grid as a whole",
        "The cells share seeds, so their errors are correlated.",
        "about 0.6 would exclude 0 by chance",
        "not a second test of the headline",
        "No test of a trend is planned.",
        "The two axes are not independent.",
    ):
        assert text in md, text
    assert "PLUMBING" not in md and doc["plumbing"] is False
    assert doc["seeds"] == [3900, 3903, 4]


# --------------------------------------------------------------------------------------
# Integrity, refusals and defects
# --------------------------------------------------------------------------------------


@pytest.mark.parametrize(("knob", "item"), [("cons", "CONS"), ("halted", "MK4")])
def test_an_integrity_failure_stops_the_grid_and_reports_only_the_items(
    tmp_path, capsys, knob, item
) -> None:
    first = pg.ARMS[0]
    out, code, fake = do_run(tmp_path, {(first, 3900): {knob: True}})
    assert code == 1
    assert fake.arms == [first]  # no further arm was started
    text = capsys.readouterr().out
    assert f"{first}: {item}" in text and "300" not in text
    assert (out / first / "seed_3900" / "market.csv").is_file()  # kept, to be explained
    assert do_analyze(out, tmp_path / "report") == 1
    text = capsys.readouterr().out
    assert f"{first}: {item}" in text and "difference" not in text
    assert not (tmp_path / "report.md").exists()


def test_run_refuses_bad_seeds_an_existing_out_and_a_dirty_build(tmp_path) -> None:
    exe = tmp_path / "runner.exe"
    exe.write_bytes(b"")
    base = ["run", "--runner", str(exe), "--processes", "1", "--out"]
    fake = FakeRunner()
    for extra in (["--seeds", "1900..1905"], ["--plumbing"], ["--plumbing", "--seeds", "1..5"]):
        assert pg.main([*base, str(tmp_path / "x"), *extra], settings=SET, launcher=fake) == 2
    assert not (tmp_path / "x").exists()
    (tmp_path / "there").mkdir()
    assert pg.main([*base, str(tmp_path / "there")], settings=SET, launcher=fake) == 2
    dirty = FakeRunner(commit="abc-dirty")
    assert pg.main([*base, str(tmp_path / "y")], settings=SET, launcher=dirty) == 2
    assert fake.arms == dirty.arms == []


def test_arms_run_in_worker_processes(tmp_path) -> None:
    exe = tmp_path / "runner.exe"
    exe.write_bytes(b"")
    out = tmp_path / "run"
    args = ["run", "--runner", str(exe), "--out", str(out), "--processes", "2"]
    assert pg.main([*args, "--seeds", "3900..3903"], settings=SET, launcher=FakeRunner()) == 0
    assert len(list((out / "reduced").iterdir())) == 24
    assert do_analyze(out) == 0


def test_plumbing_run_is_marked_as_not_a_result(tmp_path) -> None:
    exe = tmp_path / "runner.exe"
    exe.write_bytes(b"")
    out = tmp_path / "run"
    args = ["run", "--runner", str(exe), "--out", str(out), "--processes", "1"]
    args += ["--plumbing", "--seeds", "1900..1901"]
    assert pg.main(args, settings=SET, launcher=FakeRunner()) == 0
    assert do_analyze(out) == 2  # a plumbing run is read with --plumbing only
    prefix = tmp_path / "report"
    args = ["analyze", "--dir", str(out), "--plumbing", "--out", str(prefix)]
    assert pg.main(args, settings=SET) == 0
    md, doc = report_of(prefix)
    assert "PLUMBING RUN: not a result." in md and doc["plumbing"] is True


@pytest.mark.parametrize(
    "edit",
    [
        lambda d: d["config"]["market"].update(sigma_quiet=0.123),
        lambda d: d.update(git_commit="other"),
        lambda d: d["seeds"].pop("3903"),
    ],
)
def test_analyze_refuses_a_reduction_that_does_not_fit(grid, tmp_path, edit) -> None:
    import shutil

    out = tmp_path / "run"
    shutil.copytree(grid[0] / "reduced", out / "reduced")
    shutil.copy(grid[0] / "run.json", out / "run.json")
    assert do_analyze(out) == 0
    path = out / "reduced" / "fixed_m2_e6.json"
    doc = json.loads(path.read_text(encoding="utf-8"))
    edit(doc)
    path.write_text(json.dumps(doc), encoding="utf-8")
    assert do_analyze(out) == 2


def test_analyze_refuses_a_missing_arm(grid, tmp_path) -> None:
    import shutil

    out = tmp_path / "run"
    shutil.copytree(grid[0] / "reduced", out / "reduced")
    shutil.copy(grid[0] / "run.json", out / "run.json")
    (out / "reduced" / "fixed_m2_e6.json").unlink()
    assert do_analyze(out) == 2


def test_a_defect_in_the_analysis_exits_4(grid, monkeypatch, capsys) -> None:
    def broken(*args, **kwargs):
        raise TypeError("secret 123")

    monkeypatch.setattr(pg, "report_markdown", broken)
    assert do_analyze(grid[0]) == 4
    assert capsys.readouterr().err == "internal error: TypeError\n"
