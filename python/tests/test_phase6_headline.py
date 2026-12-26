"""Tests for equilibrium_analysis.phase6_headline (``.10x/sanity/phase-6-headline-plan.md``).

A fake runner writes what ``--mode evaluate`` writes, in small synthetic markets, and the plan file,
arms file and seed manifest live in a temporary git repository. No simulation runs here: the seed
numbers only name fabricated files.
"""

from __future__ import annotations

import csv
import dataclasses
import hashlib
import json
import math
import tracemalloc
from pathlib import Path

import numpy as np
import pytest
from test_phase3_sanity import MAKER, build_seed, informed, write_item
from test_phase4a_sanity import summary_rows, write_summary
from test_phase4c_eval import dealer as bare_dealer
from test_phase4c_eval import git

from equilibrium_analysis import metrics
from equilibrium_analysis import phase4a_metrics as pm
from equilibrium_analysis import phase4c_load as ld
from equilibrium_analysis import phase6_headline as h
from equilibrium_analysis.phase2_sanity import InputError

T = 40
COMMIT = "0123456789abcdef0123456789abcdef01234567"
BLOCK = (1_000_000, 1_000_003)
PLUMBING = (1_600, 1_603)
CELLS = ("A", "B", "C", "D")
RIVAL = {"A": 14, "B": 19, "C": 12, "D": 7}
ARMS = [
    ("A", None), ("A", 14), ("A", 10),
    ("B", None), ("B", 19), ("B", 16),
    ("C", None), ("C", 12),
    ("D", None), ("D", 7),
]  # fmt: skip
PLAN_TEXT = b"# Phase 6 headline test: plan (test)\n"


def dealer() -> dict:
    return {**bare_dealer(), "placement": "join", "skew_multiplier": 0.0, "floor_multiplier": 0.0}


def seats(cell: str) -> list[dict]:
    """Seat 4 is a dealer everywhere; cells C and D have dealers on seats 5-7 as well."""
    others = [dealer() for _ in range(3)] if cell in "CD" else [MAKER, MAKER, MAKER]
    return [informed(0), informed(5), informed(20), MAKER, dealer(), *others]


def config(cell: str) -> dict:
    return {
        "run": {"seed": 1, "steps": T},
        "market": {"opening_price_ticks": 10_000.0, "cell": cell},
        "noise": {"arrival_rate": 2.0},
        "seats": seats(cell),
    }


def drawn(seed: int, seat: int) -> dict:
    return {
        "placement": "improve" if (seed + seat) % 2 else "join",
        "skew_multiplier": float((seed + seat) % 3),
        "floor_multiplier": float(seat % 2),
    }


@dataclasses.dataclass
class Fill:
    """Account 5's one trade of a seed (it rests, noise is the aggressor) and its market."""

    qty: int
    discount: int = 10  # bought at V - discount: E = qty * discount
    ref_above_v: int = 1  # reference_price - V: the adverse part is -qty * ref_above_v
    v_step: int = 0  # V rises by this at step 30: inventory_fund = qty * v_step
    v_bump: int = 0  # V is this much higher on steps 20 to 25 only: LOOK = qty * v_bump
    status: str = "running"
    msq: float = 4.0
    drawdown: float = 30.0


def fill(cell: str, swap: int | None, seed: int) -> Fill:
    """Adaptive: E = pnl_fund = 100 + 10 (seed % 5). Rival: 40 + 5 (seed % 3)."""
    if swap is None:
        return Fill(10 + seed % 5, 10, msq=4.0 + seed % 2)
    return Fill(8 + seed % 3, 5, msq=9.0 + seed % 2, drawdown=50.0)


class FakeRunner:
    """``world(cell, swap, seed, log) -> Fill``; ``tweak(cell, swap, log, seed, meta)`` and
    ``root_tweak(cell, swap, log, meta)`` change what is written."""

    def __init__(
        self, repo: Path, world=fill, *, tweak=None, root_tweak=None, code=None, commit=COMMIT
    ):
        self.repo, self.world, self.tweak, self.root_tweak = repo, world, tweak, root_tweak
        self.code, self.commit = code, commit
        self.commands: list[list[str]] = []

    def __call__(self, cmd):
        flags = dict(zip(cmd[1:], cmd[2:], strict=False))
        out = Path(flags["--out"])
        if "--mode" not in cmd:  # the commit probe
            seed_dir = out / f"seed_{flags['--seed']}"
            seed_dir.mkdir(parents=True)
            (seed_dir / "run_meta.json").write_text(
                json.dumps({"git_commit": self.commit}), "utf-8"
            )
            return 0, "", ""
        self.commands.append(list(cmd))
        cell = Path(flags["--config"]).stem.upper()
        swap = int(flags["--swap"].split(":")[1]) if "--swap" in flags else None
        log = flags["--log"]
        first, last = (int(x) for x in flags["--seeds"].split(".."))
        base = json.loads(Path(flags["--config"]).read_text(encoding="utf-8"))
        learning = [i for i, s in enumerate(base["seats"]) if s["type"] == "competitive_dealer"]
        out.mkdir(parents=True)
        rows, diverged = [], []
        for seed in range(first, last + 1):
            f = self.world(cell, swap, seed, log) if _takes_log(self.world) else self.world(
                cell, swap, seed
            )  # fmt: skip
            cfg = json.loads(json.dumps(base))
            cfg["run"]["seed"] = seed
            for seat in learning:
                cfg["seats"][seat].update(drawn(seed, seat))
            if swap is not None:
                cfg["seats"][4] = {
                    "type": "fixed_spread_maker",
                    "half_spread_ticks": swap,
                    "quote_qty": 10,
                }
            V = np.where(np.arange(1, T + 1) >= 30, 10_000.0 + f.v_step, 10_000.0)
            V[19:25] += f.v_bump
            trades = [(12, 10_000 - f.discount, f.qty, "sell", 5, 0)]
            data, tr, _ = build_seed(
                seed, cfg["seats"], trades, T=T, V=V, ref=V + f.ref_above_v, bid=V - 2.0,
                ask=V + 2.0, opening=10_000.0, commit=self.commit,
            )  # fmt: skip
            data.meta["config"] = cfg
            data.meta["log"] = log
            data.meta["status"] = f.status
            dealers = [i for i in learning if not (swap is not None and i == 4)]
            if dealers:
                data.meta["dealers"] = [
                    {
                        "agent_id": i + 1,
                        "floor_violations": 0,
                        "builder_violations": 0,
                        "estimators_consistent": True,
                        "raw_markout_mean_after_burnin": 1.0,
                        "burnin_shares": 100.0,
                        "fallback_share": 0.01,
                    }
                    for i in dealers
                ]
            if self.tweak is not None:
                self.tweak(cell, swap, log, seed, data.meta)
            mine = summary_rows(data, tr)
            mine[5]["mean_sq_inventory"] = f.msq
            mine[5]["max_drawdown_fund"] = f.drawdown
            rows += mine
            if abs(f.ref_above_v) > 1_000 or any(
                d["builder_violations"] or d["estimators_consistent"] is not True
                for d in data.meta.get("dealers", [])
            ):
                diverged.append(seed)
            if log == "full":
                seed_dir = write_item(out, (data, tr, []))
                with (seed_dir / "quotes.csv").open("w", encoding="utf-8", newline="") as handle:
                    writer = csv.writer(handle, lineterminator="\n")
                    writer.writerow(["step", "agent", "bid", "ask", "inventory_before_act"])
                    writer.writerows(
                        [t, i + 1, 9_998, 10_002, 0] for t in range(1, T + 1) for i in dealers
                    )
            else:
                (out / f"seed_{seed}").mkdir()
                (out / f"seed_{seed}" / "run_meta.json").write_text(json.dumps(data.meta), "utf-8")
        write_summary(out, rows)
        mixes = Path(flags["--mixes"]).read_bytes()
        meta = {
            "mode": "evaluate",
            "plumbing": "--plumbing" in cmd,
            "git_commit": self.commit,
            "config_hash": flags["--expect-config-hash"],
            "learn_hash": flags["--expect-learn-hash"],
            "input_hash": ld.fnv1a64(mixes),
            "learning_seats": learning,
            "seeds": {"first": first, "last": last},
            "log": log,
            "diverged_runs": len(diverged),
        }
        if diverged and first >= 1_000_000:
            meta["diverged_seeds"] = diverged
        if swap is not None:
            meta["swap"] = {"seat": 4, "half_spread_ticks": swap, "quote_qty": 10}
        if self.root_tweak is not None:
            self.root_tweak(cell, swap, log, meta)
        (out / "run_meta.json").write_text(json.dumps(meta), "utf-8")
        if self.code is not None:
            return self.code(cell, swap, log), "", "boom"
        return (4 if diverged else 0), "seed lines", ""


def _takes_log(world) -> bool:
    return world.__code__.co_argcount == 4


def manifest_doc(test_interval: tuple[int, int] | None) -> dict:
    doc = {
        "reserved": [[50_000, 50_999]],
        "test_from": 1_000_000,
        "modes": {
            "learn": [],
            "plumbing": [[1_600, 1_699], [1_950, 1_999]],
            "pilot": [],
            "shadow": [],
            "evaluate": [[2_900, 3_499]],
            "deviations": [],
        },
    }
    if test_interval is not None:
        doc["test_interval"] = list(test_interval)
    return doc


def arm_entry(repo: Path, cell: str, swap: int | None) -> dict:
    mixes = repo / "mixes" / f"{cell}.json"
    return {
        "cell": cell,
        "regime": "frequent" if cell in "AC" else "selective",
        "config": f"configs/{cell.lower()}.json",
        "mixes": f"mixes/{cell}.json",
        "config_hash": f"cfg-{cell}",
        "learn_hash": f"lrn-{cell}",
        "mixes_hash": ld.fnv1a64(mixes.read_bytes()),
        "swap": swap,
    }


@dataclasses.dataclass
class World:
    repo: Path
    runner: Path
    settings: h.Settings

    @property
    def arms(self) -> Path:
        return self.repo / "configs" / "arms.json"

    def commit(self) -> None:
        git(self.repo, "add", "-A")
        git(self.repo, "commit", "-q", "--allow-empty", "-m", "x")


def make_world(root: Path, *, test_interval=BLOCK, commit: bool = True) -> World:
    repo = root / "repo"
    (repo / ".10x" / "sanity").mkdir(parents=True)
    (repo / ".10x" / "sanity" / "phase-6-headline-plan.md").write_bytes(PLAN_TEXT)
    (repo / "configs").mkdir()
    (repo / "mixes").mkdir()
    (repo / "python").mkdir()
    (repo / "python" / "analysis.py").write_text("x = 1\n", "utf-8")
    for cell in CELLS:
        (repo / "configs" / f"{cell.lower()}.json").write_text(json.dumps(config(cell)), "utf-8")
        (repo / "mixes" / f"{cell}.json").write_text(f"mixes of {cell}", "utf-8")
    (repo / "configs" / "seeds.json").write_text(json.dumps(manifest_doc(test_interval)), "utf-8")
    entries = [arm_entry(repo, cell, swap) for cell, swap in ARMS]
    (repo / "configs" / "arms.json").write_text(json.dumps({"arms": entries}), "utf-8")
    runner = root / "runner.exe"
    runner.write_bytes(b"")
    settings = h.Settings(
        repo=repo,
        configs={c: repo / "configs" / f"{c.lower()}.json" for c in CELLS},
        steps=T,
        window=(11, T),
        n_resamples=200,
        full_seeds=3,
        min_seeds=2,
        seed_step=1,
        power_seeds=(3_300, 3_305),
    )
    world = World(repo, runner, settings)
    git(repo, "init", "-q")
    if commit:
        world.commit()
    return world


def run(world: World, out: Path, fake: FakeRunner | None = None, *, extra=()) -> int:
    fake = fake or FakeRunner(world.repo)
    argv = [
        "run", "--runner", str(world.runner), "--arms", str(world.arms), "--out", str(out), *extra,
    ]  # fmt: skip
    return h.main(argv, settings=world.settings, launcher=fake)


def analyze(world: World, run_dir: Path, out: Path, *, extra=()) -> int:
    argv = ["analyze", "--dir", str(run_dir), "--out", str(out), *extra]
    return h.main(argv, settings=world.settings)


def done(tmp_path: Path, **kw) -> tuple[World, Path]:
    world = make_world(tmp_path)
    assert run(world, tmp_path / "run", FakeRunner(world.repo, **kw)) == 0
    return world, tmp_path / "run"


def doc_of(out: Path, name: str) -> dict:
    return json.loads((out / f"{name}.json").read_text(encoding="utf-8"))


# --------------------------------------------------------------------------------------
# The plan's numbers and the arms file
# --------------------------------------------------------------------------------------


def test_the_plans_cells_and_constants() -> None:
    assert {k: (c.regime, c.field, c.rival, c.descriptive) for k, c in h.CELLS.items()} == {
        "A": ("frequent", "fixed", 14, (10,)),
        "B": ("selective", "fixed", 19, (16,)),
        "C": ("frequent", "learned", None, ()),
        "D": ("selective", "learned", None, ()),
    }
    repo = Path(__file__).resolve().parents[2]
    assert h.cell_configs() == {
        "A": repo / "configs" / "phase4c" / "FF.json",
        "B": repo / "configs" / "phase6" / "selective_FF.json",
        "C": repo / "configs" / "phase4c" / "N4.json",
        "D": repo / "configs" / "phase6" / "selective_N4.json",
    }
    real = h.REAL
    assert (real.steps, real.full_seeds, real.min_seeds, real.seed_step) == (10_000, 200, 200, 100)
    assert real.power_seeds == (3_300, 3_499) and real.n_resamples == 10_000
    assert h.MAX_SEEDS == 50_000 and h.TOO_GOOD_E == 75_549.0
    assert pm.BOOTSTRAP_SEED == 20261113


@pytest.mark.parametrize(
    "sds, n",
    [
        ((10.0, 10.0, 10.0, 10.0), 200),
        ((182_500.0, 1.0, 1.0, 1.0), 35_200),
        ((1.0, 1.0, 1e9, 1.0), 50_000),
    ],
)
def test_the_number_of_seeds_rule(sds, n) -> None:
    assert h.n_power(182_500.0) == pytest.approx((1.96 * 182_500.0 / 2_000) ** 2 * 1.1)
    assert h.number_of_seeds([h.n_power(sd) for sd in sds]) == n


def entries_of(world: World) -> list[dict]:
    return json.loads(world.arms.read_text(encoding="utf-8"))["arms"]


def test_the_ten_arms_are_read(tmp_path) -> None:
    world = make_world(tmp_path)
    arms = h.load_arms(entries_of(world), world.settings)
    assert [(a.cell, a.swap) for a in arms.values()] == ARMS
    assert [a.role for a in arms.values()].count("descriptive") == 2
    assert list(arms)[:3] == ["A_adaptive", "A_w14", "A_w10"]


@pytest.mark.parametrize(
    "change",
    [
        lambda e: e.pop(2),  # the descriptive rival at 10
        lambda e: e.pop(0),  # an adaptive arm
        lambda e: e.append(dict(e[1])),
        lambda e: e[1].update(swap=13),  # cell A's rival is 14
        lambda e: e[7].update(swap=22),  # not on the grid
        lambda e: e[1].update(regime="selective"),
        lambda e: e[1].update(config="configs/b.json"),
        lambda e: e[1].update(mixes_hash="0" * 16),  # the arms of a cell differ
        lambda e: e[1].update(extra=1),
        lambda e: e[1].pop("learn_hash"),
        lambda e: e[0].update(swap="none"),
    ],
)
def test_a_wrong_arms_file_is_refused(tmp_path, change) -> None:
    world = make_world(tmp_path)
    entries = entries_of(world)
    change(entries)
    with pytest.raises(InputError):
        h.load_arms(entries, world.settings)


# --------------------------------------------------------------------------------------
# run
# --------------------------------------------------------------------------------------


def test_run_does_every_arm_full_on_the_first_seeds_and_summary_on_all(tmp_path) -> None:
    world = make_world(tmp_path)
    fake = FakeRunner(world.repo)
    assert run(world, tmp_path / "run", fake) == 0
    assert len(fake.commands) == 20
    seen = set()
    for cmd in fake.commands:
        flags = dict(zip(cmd[1:], cmd[2:], strict=False))
        assert flags["--mode"] == "evaluate" and "--plumbing" not in cmd
        seeds = {"full": "1000000..1000002", "summary": "1000000..1000003"}[flags["--log"]]
        assert flags["--seeds"] == seeds
        assert flags["--expect-config-hash"].startswith("cfg-")
        assert flags["--expect-learn-hash"].startswith("lrn-")
        assert flags["--threads"] == "6"
        seen.add((Path(flags["--config"]).stem, flags.get("--swap"), flags["--log"]))
    assert seen == {
        (c.lower(), None if s is None else f"4:{s}", log)
        for c, s in ARMS
        for log in ("full", "summary")
    }
    record = doc_of(tmp_path / "run", "run")
    assert record["plan_sha256"] == hashlib.sha256(PLAN_TEXT).hexdigest()
    assert record["seeds"] == list(BLOCK) and record["git_commit"] == COMMIT
    assert record["plumbing"] is False and len(record["arms"]) == 10


@pytest.mark.parametrize(
    "path", [".10x/sanity/phase-6-headline-plan.md", "configs/arms.json", "configs/seeds.json"]
)
@pytest.mark.parametrize("state", ["modified", "uncommitted"])
def test_run_needs_committed_and_unmodified_files(tmp_path, capsys, path, state) -> None:
    world = make_world(tmp_path)
    file = world.repo / path
    if state == "modified":
        file.write_bytes(file.read_bytes() + b"\n")
        why = "has uncommitted changes"
    else:
        git(world.repo, "rm", "-q", "--cached", path)
        git(world.repo, "commit", "-q", "-m", "drop")
        why = "is not committed"
    assert run(world, tmp_path / "run") == 2
    assert f"{path} {why}" in capsys.readouterr().err
    assert not (tmp_path / "run").exists()


@pytest.mark.parametrize(
    "interval, message",
    [
        (None, "test_interval"),
        ((1_000_100, 1_000_103), "1000000"),
        ((1_000_000, 1_000_000), "seeds"),
    ],
)
def test_run_refuses_a_manifest_without_the_plans_test_block(
    tmp_path, capsys, interval, message
) -> None:
    world = make_world(tmp_path, test_interval=interval)
    assert run(world, tmp_path / "run") == 2
    assert message in capsys.readouterr().err


def test_the_void_block_is_a_test_block(tmp_path) -> None:
    world = make_world(tmp_path, test_interval=(1_100_000, 1_100_003))
    assert h.manifest_test_block(world.settings) == (1_100_000, 1_100_003)


def test_the_real_block_is_a_multiple_of_100_between_200_and_50000(tmp_path) -> None:
    for n, ok in ((200, True), (35_200, True), (50_000, True), (100, False), (250, False),
                  (50_100, False)):  # fmt: skip
        world = make_world(tmp_path / str(n), test_interval=(1_000_000, 999_999 + n))
        settings = h.Settings(repo=world.repo)
        if ok:
            assert h.manifest_test_block(settings) == (1_000_000, 999_999 + n)
        else:
            with pytest.raises(InputError):
                h.manifest_test_block(settings)


def test_run_takes_no_seeds_outside_plumbing(tmp_path) -> None:
    world = make_world(tmp_path)
    assert run(world, tmp_path / "run", extra=("--seeds", "1000000..1000003")) == 2


@pytest.mark.parametrize("seeds", ["1950..1953", "1000000..1000003", "2900..2903", "1600..1600"])
def test_plumbing_takes_1600_to_1699_only(tmp_path, seeds) -> None:
    world = make_world(tmp_path)
    assert run(world, tmp_path / "run", extra=("--plumbing", "--seeds", seeds)) == 2
    assert not (tmp_path / "run").exists()


def test_a_failed_runner_stops_the_run(tmp_path, capsys) -> None:
    world = make_world(tmp_path)
    fake = FakeRunner(world.repo, code=lambda cell, swap, log: 2)
    assert run(world, tmp_path / "run", fake) == 2
    assert "exit 2" in capsys.readouterr().err
    assert len(fake.commands) == 1


def test_a_changed_mixes_file_is_refused(tmp_path) -> None:
    world = make_world(tmp_path)
    (world.repo / "mixes" / "C.json").write_text("other", "utf-8")
    assert run(world, tmp_path / "run") == 2


# --------------------------------------------------------------------------------------
# analyze: the reading
# --------------------------------------------------------------------------------------


def seeds_of() -> range:
    return range(BLOCK[0], BLOCK[1] + 1)


def pnl(cell: str, swap: int | None, seeds=None) -> np.ndarray:
    fills = [fill(cell, swap, s) for s in (seeds or seeds_of())]
    return np.array([float(f.qty * f.discount) for f in fills])


def interval(boot: pm.Boot) -> dict:
    return {"estimate": boot.estimate, "low": boot.low, "high": boot.high, "level": boot.level}


def test_the_reading_of_a_clean_run(tmp_path, capsys) -> None:
    world, run_dir = done(tmp_path)
    assert analyze(world, run_dir, tmp_path / "out") == 0
    report = doc_of(tmp_path / "out", "report")
    assert list(report["cells"]) == list(CELLS)
    a, r = pnl("A", None), pnl("A", 14)
    cell = report["cells"]["A"]
    assert cell["rival_width"] == 14 and cell["n"] == 4
    assert cell["pnl_fund"]["diff_95"] == interval(pm.mean_diff_ci(a, r, n_resamples=200))
    assert cell["pnl_fund"]["diff_98_75"] == interval(
        pm.mean_diff_ci(a, r, level=0.9875, n_resamples=200)
    )
    metric = cell["metrics"]
    assert metric["E"]["adaptive"] == interval(pm.mean_ci(a, n_resamples=200))
    assert metric["E"]["difference"] == interval(pm.mean_diff_ci(a, r, n_resamples=200))
    assert metric["pnl_fund"]["rival"] == interval(pm.mean_ci(r, n_resamples=200))

    def one_sharpe(x):  # a resample of one seed only has no Sharpe: dropped
        return math.nan if np.std(x) == 0 else metrics.sharpe_across_seeds(x)

    sharpe = pm.cluster_bootstrap(
        [a, r], lambda x, y: one_sharpe(x) - one_sharpe(y), n_resamples=200
    )
    assert metric["sharpe"]["difference"]["estimate"] == sharpe.estimate
    assert metric["max_drawdown"]["difference"]["estimate"] == -20.0
    assert metric["mean_sq_inventory"]["difference"]["estimate"] == -5.0
    # account 5's share of the makers' volume: it alone trades
    assert metric["volume_share"]["adaptive"]["estimate"] == 1.0
    low, high = cell["pnl_fund"]["diff_98_75"]["low"], cell["pnl_fund"]["diff_98_75"]["high"]
    assert cell["sentence"] == (
        "In cell A (fixed field, frequent regime), the frozen adaptive maker earned more than the "
        f"best fixed width on the grid, by {np.mean(a - r):.6g} [{low:.6g}, {high:.6g}]; "
        f"mean per run: adaptive {np.mean(a):.6g}, fixed {np.mean(r):.6g}"
    )
    assert cell["diverged"]["adaptive"] == cell["diverged"]["rival"] == 0
    assert cell["diverged"]["without"] == cell["pnl_fund"]
    assert report["holds_in_both_markets"] == {"fixed": "more", "learned": "more"}
    assert list(report["descriptive"]) == ["A_w10", "B_w16"]
    assert report["release"] is None and report["held_for_advisor"] == []
    assert report["plumbing"] is False and report["seeds"] == [1_000_000, 1_000_003, 4]
    markdown = (tmp_path / "out" / "report.md").read_text(encoding="utf-8")
    for name in CELLS:
        assert report["cells"][name]["sentence"] in markdown
    for statement in h.STATEMENTS:
        assert statement in markdown
    assert "PLUMBING" not in markdown
    assert "diverged runs kept" not in markdown
    assert "## Also reported\n\nThese rows are descriptive, not findings.\n" in markdown
    integrity = doc_of(tmp_path / "out", "integrity")
    tree = ld._git(world.repo, "rev-parse", "HEAD:python").stdout.strip()
    assert report["python_tree"] == integrity["python_tree"] == tree
    assert len(tree) == 40
    assert integrity["void"] is False
    assert {i["status"] for i in integrity["items"]} == {"pass"}
    ids = {i["id"] for i in integrity["items"]}
    assert {"OUTPUT", "MK4", "CONS-T", "ACCT", "DL-FLOOR", "DL-EST", "CONS", "BOOK", "CAP",
            "INF-PX", "DL-POST", "FULL-EQ", "DIVERGED-AGREE", "PAIR"} <= ids  # fmt: skip


@pytest.mark.parametrize(
    "a, r, word",
    [
        (100, 40, "earned more than the best fixed width on the grid, by 60 [60, 60]"),
        (40, 100, "earned less than the best fixed width on the grid, by 60 [60, 60]"),
    ],
)
def test_the_sentence_of_each_sign(tmp_path, a, r, word) -> None:
    world, run_dir = done(
        tmp_path, world=lambda cell, swap, seed: Fill(a // 10 if swap is None else r // 10)
    )
    assert analyze(world, run_dir, tmp_path / "out") == 0
    report = doc_of(tmp_path / "out", "report")
    assert word in report["cells"]["C"]["sentence"]
    sign = word.split()[1]
    assert report["holds_in_both_markets"] == {"fixed": sign, "learned": sign}
    markdown = (tmp_path / "out" / "report.md").read_text(encoding="utf-8")
    line = f"learned field: the adaptive maker earned {sign} than the fixed width in both markets."
    assert line in markdown


def test_a_rival_close_to_not_quoting_is_named_in_the_sentence() -> None:
    diff = {"estimate": -9.0, "low": -10.0, "high": -8.0}
    assert h.sentence("C", 64, diff, (-5.0, 4.0)) == (
        "In cell C (learned field, frequent regime), the frozen adaptive maker earned less than "
        "the best fixed width on the grid (64, close to not quoting), by 9 [8, 10]; mean per run: "
        "adaptive -5, fixed 4"
    )
    none = {"estimate": 0.0, "low": -1.0, "high": 1.0}
    assert "no difference shown against the best fixed width (64, close to not quoting)" in (
        h.sentence("C", 64, none, (1.0, 1.0))
    )
    assert "quoting" not in h.sentence("A", 14, diff, (1.0, 10.0))


@pytest.mark.parametrize("low", [-1.0, 0.5])
def test_every_sentence_of_cell_d_says_its_market_failed_once(low) -> None:
    text = h.sentence("D", 7, {"estimate": 1.0, "low": low, "high": 2.0}, (1.0, 0.0), (1, 0))
    assert text.endswith(
        "; this market failed its spread check on 200 seeds and passed one approved repeat on "
        "1,000 fresh seeds"
    )
    assert "failed" not in h.sentence("B", 19, {"estimate": 1.0, "low": low, "high": 2.0}, (1, 0))


def test_no_difference_and_a_field_that_does_not_hold(tmp_path) -> None:
    def world_of(cell, swap, seed):
        if cell == "B":  # opposite signs in the two markets of the fixed field
            return Fill(5 if swap is None else 9)
        if cell == "C":  # the sign changes over seeds
            return Fill((12 if seed % 2 else 4) if swap is None else 8)
        return Fill(10 if swap is None else 5)

    world, run_dir = done(tmp_path, world=world_of)
    assert analyze(world, run_dir, tmp_path / "out") == 0
    report = doc_of(tmp_path / "out", "report")
    assert report["cells"]["C"]["sentence"] == (
        "In cell C (learned field, frequent regime): no difference shown; "
        "mean per run: adaptive 80, fixed 80"
    )
    assert report["holds_in_both_markets"] == {"fixed": None, "learned": None}
    markdown = (tmp_path / "out" / "report.md").read_text(encoding="utf-8")
    assert "learned field: nothing holds in both markets." in markdown


def test_diverged_seeds_stay_in_the_headline_and_are_shown_without(tmp_path) -> None:
    bad = BLOCK[0] + 1

    def world_of(cell, swap, seed):
        f = fill(cell, swap, seed)
        if cell == "A" and swap is None and seed == bad:
            f.ref_above_v = 2_000
        return f

    world, run_dir = done(tmp_path, world=world_of)
    assert analyze(world, run_dir, tmp_path / "out") == 0
    cell = doc_of(tmp_path / "out", "report")["cells"]["A"]
    assert (cell["diverged"]["adaptive"], cell["diverged"]["rival"]) == (1, 0)
    assert cell["n"] == 4
    kept = [s for s in seeds_of() if s != bad]
    assert cell["diverged"]["without"]["diff_95"] == interval(
        pm.mean_diff_ci(pnl("A", None, kept), pnl("A", 14, kept), n_resamples=200)
    )
    markdown = (tmp_path / "out" / "report.md").read_text(encoding="utf-8")
    assert "diverged runs: adaptive 1, fixed 0" in markdown
    kept_note = " (diverged runs kept: adaptive 1, fixed 0)"
    assert cell["sentence"].startswith("In cell A (fixed field, frequent regime), the frozen")
    assert "]; mean per run: adaptive " in cell["sentence"]
    assert cell["sentence"].endswith(kept_note)
    assert cell["sentence"] in markdown


def test_a_cell_with_no_difference_still_says_its_diverged_runs(tmp_path) -> None:
    def world_of(cell, swap, seed):
        f = Fill(10)  # both arms alike
        if cell == "C" and swap == 12 and seed == BLOCK[0]:
            f.ref_above_v = 2_000
        return f

    world, run_dir = done(tmp_path, world=world_of)
    assert analyze(world, run_dir, tmp_path / "out") == 0
    assert doc_of(tmp_path / "out", "report")["cells"]["C"]["sentence"] == (
        "In cell C (learned field, frequent regime): no difference shown; "
        "mean per run: adaptive 100, fixed 100 (diverged runs kept: adaptive 0, fixed 1)"
    )


def one_unnamed(cell, swap, log, meta):
    if cell == "B" and swap == 19 and log == "summary":
        meta["diverged_runs"] = 1  # no seed named and none of the full seeds shows it


def one_extra_name(cell, swap, log, meta):
    if cell == "A" and swap is None and log == "full":
        meta["diverged_seeds"] = [BLOCK[0]]  # named, but not counted


@pytest.mark.parametrize("root_tweak", [one_unnamed, one_extra_name])
def test_diverged_seeds_that_do_not_match_their_count_are_refused(
    tmp_path, capsys, root_tweak
) -> None:
    world, run_dir = done(tmp_path, root_tweak=root_tweak)
    assert analyze(world, run_dir, tmp_path / "out") == 2
    assert "diverged_seeds" in capsys.readouterr().err
    assert not (tmp_path / "out").exists()


def test_diverged_seeds_that_are_not_named_are_said_so_in_plumbing(tmp_path) -> None:
    world = make_world(tmp_path, test_interval=None, commit=False)
    fake = FakeRunner(world.repo, root_tweak=one_unnamed)
    seeds = f"{PLUMBING[0]}..{PLUMBING[1]}"
    assert run(world, tmp_path / "run", fake, extra=("--plumbing", "--seeds", seeds)) == 0
    assert analyze(world, tmp_path / "run", tmp_path / "out", extra=("--plumbing",)) == 0
    diverged = doc_of(tmp_path / "out", "report")["cells"]["B"]["diverged"]
    assert diverged["rival"] == 1 and diverged["without"] is None


# --------------------------------------------------------------------------------------
# analyze: builder violations are held, not void
# --------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    "cell, swap, seed",
    [
        ("A", None, BLOCK[1]),  # beyond the full-log seeds: the summary run alone shows it
        ("C", 12, BLOCK[0]),  # a rival with dealer seats, in both runs
    ],
)
def test_a_builder_violation_holds_the_reading_and_keeps_the_seed(
    tmp_path, capsys, cell, swap, seed
) -> None:
    name = f"{cell}_adaptive" if swap is None else f"{cell}_w{swap}"

    def tweak(c, s, log, at, meta):
        if (c, s, at) == (cell, swap, seed) and "dealers" in meta:
            meta["dealers"][0]["builder_violations"] = 2

    world, run_dir = done(tmp_path, tweak=tweak)
    capsys.readouterr()
    assert analyze(world, run_dir, tmp_path / "held") == 3
    fired = [f"builder violation {name}"]
    assert f"HELD for the advisor before any reading: {fired[0]}\n" in capsys.readouterr().out
    integrity = doc_of(tmp_path / "held", "integrity")
    assert integrity["void"] is False and integrity["held_for_advisor"] == fired
    assert {i["status"] for i in integrity["items"]} == {"pass"}

    release = ("--release", "no defect", "--held-run", str(tmp_path / "held"))
    assert analyze(world, run_dir, tmp_path / "out", extra=release) == 0
    report = doc_of(tmp_path / "out", "report")
    assert report["held_for_advisor"] == fired
    got = report["cells"][cell]
    assert got["n"] == 4 and got["diverged"]["adaptive" if swap is None else "rival"] == 1
    a, r = pnl(cell, None), pnl(cell, RIVAL[cell])
    assert got["pnl_fund"]["diff_95"] == interval(pm.mean_diff_ci(a, r, n_resamples=200))
    kept = np.array([s != seed for s in seeds_of()])
    assert got["diverged"]["without"]["diff_95"] == interval(
        pm.mean_diff_ci(a[kept], r[kept], n_resamples=200)
    )


# --------------------------------------------------------------------------------------
# analyze: void, and input checks
# --------------------------------------------------------------------------------------


def halted(cell, swap, seed):
    f = fill(cell, swap, seed)
    if cell == "C" and swap == 12 and seed == BLOCK[1]:
        f.status = "ledger_overflow"
    return f


def full_differs(cell, swap, seed, log):
    f = fill(cell, swap, seed)
    if cell == "D" and swap is None and log == "full" and seed == BLOCK[0]:
        f.msq += 1.0
    return f


def rejected(cell, swap, log, seed, meta):
    if cell == "B" and swap == 16 and log == "summary" and seed == BLOCK[1]:
        meta["stats"]["rejected_orders"] = 1


def floor_broken(cell, swap, log, seed, meta):
    if cell == "C" and swap is None and log == "summary" and seed == BLOCK[1]:
        meta["dealers"][1]["floor_violations"] = 1


def floor_broken_full(cell, swap, log, seed, meta):
    if cell == "C" and swap is None and log == "full" and seed == BLOCK[0]:
        meta["dealers"][1]["floor_violations"] = 1


def inconsistent(cell, swap, log, seed, meta):
    if cell == "D" and swap is None and seed == BLOCK[1]:
        meta["dealers"][0]["estimators_consistent"] = False


def unpaired(cell, swap, log, seed, meta):
    if cell == "D" and swap == 7 and seed == BLOCK[0]:
        meta["config"]["seats"][6]["skew_multiplier"] += 1.0


@pytest.mark.parametrize(
    "kw, item",
    [
        ({"world": halted}, "MK4"),
        ({"world": full_differs}, "FULL-EQ"),
        ({"tweak": rejected}, "MK4"),
        ({"tweak": floor_broken}, "DL-FLOOR"),
        ({"tweak": floor_broken_full}, "DL-FLOOR"),
        ({"tweak": inconsistent}, "DL-EST"),
        ({"tweak": unpaired}, "PAIR"),
    ],
)
def test_a_failed_item_voids_and_nothing_is_read(tmp_path, capsys, kw, item) -> None:
    world, run_dir = done(tmp_path, **kw)
    assert analyze(world, run_dir, tmp_path / "out") == 1
    integrity = doc_of(tmp_path / "out", "integrity")
    assert integrity["void"] is True
    assert item in {i["id"] for i in integrity["items"] if i["status"] != "pass"}
    assert not (tmp_path / "out" / "report.json").exists()
    assert "VOID" in capsys.readouterr().out


@pytest.mark.parametrize("what", ["run_meta", "rows"])
def test_a_missing_seed_voids(tmp_path, what) -> None:
    world, run_dir = done(tmp_path)
    arm = run_dir / "B_adaptive" / "summary"
    if what == "run_meta":
        (arm / f"seed_{BLOCK[1]}" / "run_meta.json").unlink()
    else:
        lines = (arm / "summary.csv").read_text(encoding="utf-8").splitlines()
        kept = [x for x in lines if not x.startswith(f"{BLOCK[1]},")]
        (arm / "summary.csv").write_text("\n".join(kept) + "\n", "utf-8")
    assert analyze(world, run_dir, tmp_path / "out") == 1
    items = doc_of(tmp_path / "out", "integrity")["items"]
    bad = [(i["id"], i["config"]) for i in items if i["status"] != "pass"]
    assert ("OUTPUT", "B_adaptive summary") in bad


@pytest.mark.parametrize(
    "change",
    [
        lambda m: m.update(config_hash="other"),
        lambda m: m.update(input_hash="other"),
        lambda m: m.update(plumbing=True),
        lambda m: m.update(git_commit="f" * 40),
        lambda m: m.pop("swap"),
    ],
)
def test_a_wrong_input_is_refused_and_not_void(tmp_path, change) -> None:
    def root(cell, swap, log, meta):
        if cell == "A" and swap == 14 and log == "summary":
            change(meta)

    world, run_dir = done(tmp_path, root_tweak=root)
    assert analyze(world, run_dir, tmp_path / "out") == 2


def test_an_unfinished_arm_is_refused(tmp_path) -> None:
    world, run_dir = done(tmp_path)
    (run_dir / "D_w7" / "summary" / "run_meta.json").unlink()
    assert analyze(world, run_dir, tmp_path / "out") == 2


def test_analyze_reads_only_the_manifests_test_block(tmp_path, capsys) -> None:
    world, run_dir = done(tmp_path)
    (world.repo / "configs" / "seeds.json").write_text(json.dumps(manifest_doc(None)), "utf-8")
    world.commit()
    capsys.readouterr()
    assert analyze(world, run_dir, tmp_path / "out") == 2
    assert "test_interval" in capsys.readouterr().err


@pytest.mark.parametrize(
    "path, file",
    [
        ("python", "python/analysis.py"),
        ("python", "python/untracked.py"),
        ("configs/seeds.json", "configs/seeds.json"),
    ],
)
def test_analyze_needs_the_analysis_paths_as_committed(tmp_path, capsys, path, file) -> None:
    world = make_world(tmp_path)
    with (world.repo / file).open("a", encoding="utf-8") as handle:
        handle.write("\n")
    # refused before any run is loaded: there is none here
    assert analyze(world, tmp_path / "no run", tmp_path / "out") == 2
    assert f"{path} has uncommitted changes" in capsys.readouterr().err
    assert not (tmp_path / "out").exists()


def test_a_release_is_refused_after_python_changes(tmp_path, capsys) -> None:
    world, run_dir = done(tmp_path, world=trigger_b)
    assert analyze(world, run_dir, tmp_path / "held") == 3
    release = ("--release", "x", "--held-run", str(tmp_path / "held"))
    (world.repo / "python" / "analysis.py").write_text("x = 2\n", "utf-8")
    world.commit()
    capsys.readouterr()
    assert analyze(world, run_dir, tmp_path / "no", extra=release) == 2
    assert "not a held run" in capsys.readouterr().err
    assert not (tmp_path / "no" / "report.json").exists()
    # a commit outside python/ (the advisor's decision) does not stand in the way
    (world.repo / "python" / "analysis.py").write_text("x = 1\n", "utf-8")
    (world.repo / "decisions.md").write_text("released\n", "utf-8")
    world.commit()
    assert analyze(world, run_dir, tmp_path / "out", extra=release) == 0


# --------------------------------------------------------------------------------------
# analyze: the too-good triggers
# --------------------------------------------------------------------------------------


def trigger_a(cell, swap, seed):
    f = fill(cell, swap, seed)
    if cell == "B" and swap == 19:
        f.v_step = 50  # its inventory gains on every seed
    return f


def trigger_b(cell, swap, seed):
    f = fill(cell, swap, seed)
    if cell == "C" and swap is None:
        f.discount = 8_000  # E = qty * 8000 > 75,549 over the rival's
    return f


def trigger_c(cell, swap, seed):
    f = fill(cell, swap, seed)
    if cell == "D" and swap is None:
        f.ref_above_v = -1  # the fill gains on V: adverse part +qty
    return f


def look_ahead(cell, swap, seed):
    f = fill(cell, swap, seed)
    if cell == "D" and swap is None:
        f.v_bump = 5  # V is higher 10 steps after every fill, and back at the end
    return f


@pytest.mark.parametrize(
    "world_of, fired",
    [
        (look_ahead, ["LOOK cell D"]),
        (trigger_a, ["(a) B_w19"]),
        (trigger_b, ["(b) cell C"]),
        (trigger_c, ["(c) cell D"]),
    ],
)
def test_a_trigger_holds_the_reading_and_prints_only_its_name(
    tmp_path, capsys, world_of, fired
) -> None:
    world, run_dir = done(tmp_path, world=world_of)
    capsys.readouterr()
    assert analyze(world, run_dir, tmp_path / "held") == 3
    out = capsys.readouterr().out
    assert doc_of(tmp_path / "held", "integrity")["held_for_advisor"] == fired
    assert f"HELD for the advisor before any reading: {fired[0]}" in out
    assert "cell A" not in out and "sentence" not in out
    assert sorted(p.name for p in (tmp_path / "held").iterdir()) == ["integrity.json"]

    release = (
        "--release",
        "advisor, decisions.md 2027-01-01",
        "--held-run",
        str(tmp_path / "held"),
    )
    assert analyze(world, run_dir, tmp_path / "released", extra=release) == 0
    report = doc_of(tmp_path / "released", "report")
    assert report["release"] == "advisor, decisions.md 2027-01-01"
    assert report["held_for_advisor"] == fired
    text = (tmp_path / "released" / "report.md").read_text(encoding="utf-8")
    label = "LOOK flagged, no defect found" in text
    assert label == fired[0].startswith("LOOK")


@pytest.mark.parametrize(
    "adaptive, rival, bands",
    [
        (103_000.0, 27_000.0, {"adaptive": "pass", "rival": "pass"}),
        (99_999.0, 24_000.0, {"adaptive": "fail", "rival": "pass"}),
        (106_501.0, 23_999.0, {"adaptive": "fail", "rival": "fail"}),
        (math.nan, 34_000.0, {"adaptive": "fail", "rival": "pass"}),
    ],
)
def test_the_release_bands_of_trigger_b_in_cell_a(adaptive, rival, bands) -> None:
    assert h.trigger_b_bands(adaptive, rival) == bands


def test_trigger_b_in_cell_a_prints_its_bands_without_a_number(tmp_path, capsys) -> None:
    def world_of(cell, swap, seed):
        f = fill(cell, swap, seed)
        if cell == "A" and swap is None:
            f.discount = 8_000
        return f

    world, run_dir = done(tmp_path, world=world_of)
    capsys.readouterr()
    assert analyze(world, run_dir, tmp_path / "held") == 3
    out = capsys.readouterr().out
    assert "(b) cell A release bands on mean E: adaptive fail, rival fail" in out
    assert doc_of(tmp_path / "held", "integrity")["trigger_b_bands"] == {
        "adaptive": "fail",
        "rival": "fail",
    }


def test_the_bands_are_only_for_trigger_b_in_cell_a(tmp_path, capsys) -> None:
    world, run_dir = done(tmp_path, world=trigger_b)
    assert analyze(world, run_dir, tmp_path / "held") == 3
    assert "bands" not in capsys.readouterr().out
    assert doc_of(tmp_path / "held", "integrity")["trigger_b_bands"] is None


def test_look_is_of_the_adaptive_arms_only(tmp_path) -> None:
    def world_of(cell, swap, seed):
        f = fill(cell, swap, seed)
        f.v_bump = 0 if swap is None else 5
        return f

    world, run_dir = done(tmp_path, world=world_of)
    assert analyze(world, run_dir, tmp_path / "out") == 0


def test_a_trigger_on_a_descriptive_arm_does_not_hold(tmp_path) -> None:
    def world_of(cell, swap, seed):
        f = fill(cell, swap, seed)
        if cell == "A" and swap == 10:
            f.v_step = 50
        return f

    world, run_dir = done(tmp_path, world=world_of)
    assert analyze(world, run_dir, tmp_path / "out") == 0


def test_release_needs_a_reason_and_the_held_run(tmp_path, capsys) -> None:
    world, run_dir = done(tmp_path, world=trigger_b)
    assert analyze(world, run_dir, tmp_path / "held") == 3
    held = str(tmp_path / "held")
    for extra in (
        ("--release", "x"),
        ("--held-run", held),
        ("--release", " ", "--held-run", held),
        ("--release", "x", "--held-run", str(tmp_path / "nowhere")),
    ):
        assert analyze(world, run_dir, tmp_path / "no", extra=extra) == 2, extra
    other = tmp_path / "other"
    other.mkdir()
    doc = doc_of(tmp_path / "held", "integrity")
    doc["seeds"] = [1, 2]
    (other / "integrity.json").write_text(json.dumps(doc), "utf-8")
    assert (
        analyze(
            world, run_dir, tmp_path / "no2", extra=("--release", "x", "--held-run", str(other))
        )
        == 2
    )


# --------------------------------------------------------------------------------------
# Plumbing
# --------------------------------------------------------------------------------------


def test_a_plumbing_rehearsal_is_marked_as_not_a_result(tmp_path, capsys) -> None:
    world = make_world(tmp_path, test_interval=None, commit=False)  # nothing needs committing
    fake = FakeRunner(world.repo)
    seeds = f"{PLUMBING[0]}..{PLUMBING[1]}"
    assert run(world, tmp_path / "run", fake, extra=("--plumbing", "--seeds", seeds)) == 0
    assert all("--plumbing" in cmd for cmd in fake.commands)
    assert analyze(world, tmp_path / "run", tmp_path / "out") == 2  # without --plumbing
    assert analyze(world, tmp_path / "run", tmp_path / "out2", extra=("--plumbing",)) == 0
    assert doc_of(tmp_path / "out2", "report")["plumbing"] is True
    assert "PLUMBING RUN: not a result." in (tmp_path / "out2" / "report.md").read_text("utf-8")


def test_a_dirty_build_is_for_plumbing_only(tmp_path, capsys) -> None:
    world = make_world(tmp_path)
    fake = FakeRunner(world.repo, commit=COMMIT + "-dirty")
    assert run(world, tmp_path / "real", fake) == 2
    assert "dirty" in capsys.readouterr().err
    assert power(world, tmp_path / "p.json", fake) == 2
    seeds = f"{PLUMBING[0]}..{PLUMBING[1]}"
    extra = ("--plumbing", "--seeds", seeds)
    assert run(world, tmp_path / "run", fake, extra=extra) == 0
    assert analyze(world, tmp_path / "run", tmp_path / "out", extra=("--plumbing",)) == 0
    assert power(world, tmp_path / "p.json", fake, extra=extra) == 0


# --------------------------------------------------------------------------------------
# power and combine
# --------------------------------------------------------------------------------------


def power(world: World, out: Path, fake: FakeRunner, cell: str = "A", extra=()) -> int:
    argv = [
        "power", "--runner", str(world.runner), "--arms", str(world.arms), "--cell", cell,
        "--out", str(out), *extra,
    ]  # fmt: skip
    return h.main(argv, settings=world.settings, launcher=fake)


def test_power_writes_the_sd_n_power_and_provenance_only(tmp_path, capsys) -> None:
    world = make_world(tmp_path)
    fake = FakeRunner(world.repo)
    assert power(world, tmp_path / "p" / "A.json", fake) == 0
    out, err = capsys.readouterr()
    text = (tmp_path / "p" / "A.json").read_text(encoding="utf-8")
    assert out == text and err == ""
    doc = json.loads(text)
    assert list(doc) == ["cell", "sd", "n_power", "provenance"]
    assert list(doc["provenance"]) == [
        "plumbing", "seeds", "git_commit", "config_hash", "learn_hash", "mixes_hash", "swap",
        "arms_sha256",
    ]  # fmt: skip
    seeds = range(3_300, 3_306)
    want = np.std(pnl("A", None, seeds) - pnl("A", 14, seeds), ddof=1)
    assert doc["sd"] == pytest.approx(want) and doc["cell"] == "A"
    assert doc["n_power"] == pytest.approx((1.96 * want / 2_000) ** 2 * 1.1)
    assert doc["provenance"]["seeds"] == [3_300, 3_305] and doc["provenance"]["swap"] == 14
    # nothing else is left on disk: the runs hold every payoff
    assert [p.name for p in (tmp_path / "p").iterdir()] == ["A.json"]
    assert len(fake.commands) == 2
    for cmd in fake.commands:
        flags = dict(zip(cmd[1:], cmd[2:], strict=False))
        assert flags["--seeds"] == "3300..3305" and flags["--log"] == "summary"
        assert not Path(flags["--out"]).exists()


def test_power_shows_no_mean_and_no_sign(tmp_path, capsys) -> None:
    """The mirrored world has d' = 1000 - d: the same sd, another mean and sign. Nothing printed
    or written may tell the two apart."""

    def diff_of(cell, swap, seed):
        return Fill(10 + seed % 5 if swap is None else 8 + seed % 3, 10)

    def mirrored(cell, swap, seed):
        if swap is None:
            return Fill(8 + seed % 3, 10)
        return Fill(10 + seed % 5 + 100, 10)

    seen = []
    for i, world_of in enumerate((diff_of, mirrored)):
        world = make_world(tmp_path / str(i))
        assert power(world, tmp_path / f"{i}.json", FakeRunner(world.repo, world_of)) == 0
        seen.append((capsys.readouterr(), (tmp_path / f"{i}.json").read_bytes()))
    assert seen[0] == seen[1]


def test_power_keeps_a_seed_with_a_builder_violation(tmp_path, capsys) -> None:
    world = make_world(tmp_path)

    def tweak(cell, swap, log, seed, meta):
        if swap is None and seed == 3_301:
            meta["dealers"][0]["builder_violations"] = 1

    assert power(world, tmp_path / "p.json", FakeRunner(world.repo, tweak=tweak)) == 0
    seeds = range(3_300, 3_306)
    want = np.std(pnl("A", None, seeds) - pnl("A", 14, seeds), ddof=1)
    assert doc_of(tmp_path, "p")["sd"] == pytest.approx(want)


def test_power_refuses_a_failed_run_without_showing_a_number(tmp_path, capsys) -> None:
    world = make_world(tmp_path)

    def world_of(cell, swap, seed):
        f = fill(cell, swap, seed)
        if swap == 14 and seed == 3_301:
            f.status = "ledger_overflow"
        return f

    assert power(world, tmp_path / "p.json", FakeRunner(world.repo, world_of)) == 2
    out, err = capsys.readouterr()
    assert out == "" and "integrity" in err
    assert not (tmp_path / "p.json").exists()


def test_power_takes_the_plans_seeds_only(tmp_path) -> None:
    world = make_world(tmp_path)
    fake = FakeRunner(world.repo)
    assert power(world, tmp_path / "p.json", fake, extra=("--seeds", "3300..3305")) == 2
    assert power(world, tmp_path / "p.json", fake, extra=("--plumbing",)) == 2
    assert not fake.commands


def write_power(
    path: Path, cell: str, sd: float, commit: str = COMMIT, plumbing=False, arms="a" * 64
) -> str:
    seeds = list(PLUMBING) if plumbing else [3_300, 3_499]
    provenance = {"plumbing": plumbing, "seeds": seeds, "git_commit": commit, "arms_sha256": arms}
    doc = {"cell": cell, "sd": sd, "n_power": h.n_power(sd), "provenance": provenance}
    path.write_text(json.dumps(doc), "utf-8")
    return str(path)


def test_combine_gives_n(tmp_path, capsys) -> None:
    files = [
        write_power(tmp_path / f"{c}.json", c, sd)
        for c, sd in zip(CELLS, (1e3, 5e3, 182_500.0, 2e3), strict=True)
    ]
    assert h.main(["combine", "--power", *files, "--out", str(tmp_path / "n.json")]) == 0
    doc = json.loads(capsys.readouterr().out)
    assert doc == json.loads((tmp_path / "n.json").read_text(encoding="utf-8"))
    assert doc["n"] == 35_200
    assert doc["test_interval"] == [1_000_000, 1_035_199]
    assert doc["sd"] == {"A": 1e3, "B": 5e3, "C": 182_500.0, "D": 2e3}
    assert doc["n_power"]["C"] == h.n_power(182_500.0)


@pytest.mark.parametrize("fault", ["missing", "twice", "commit", "plumbing", "seeds", "arms"])
def test_combine_refuses(tmp_path, fault) -> None:
    files = [write_power(tmp_path / f"{c}.json", c, 1e3) for c in CELLS]
    if fault == "missing":
        files = files[:3]
    elif fault == "twice":
        files[3] = files[0]
    elif fault == "commit":
        write_power(tmp_path / "D.json", "D", 1e3, commit="e" * 40)
    elif fault == "plumbing":
        write_power(tmp_path / "D.json", "D", 1e3, plumbing=True)
    elif fault == "arms":
        write_power(tmp_path / "D.json", "D", 1e3, arms="b" * 64)
    else:
        doc = json.loads(Path(files[3]).read_text(encoding="utf-8"))
        doc["provenance"]["seeds"] = [3_300, 3_399]
        Path(files[3]).write_text(json.dumps(doc), "utf-8")
    assert h.main(["combine", "--power", *files]) == 2


# --------------------------------------------------------------------------------------
# The report's table
# --------------------------------------------------------------------------------------


def test_a_metric_on_fewer_seeds_says_how_many(tmp_path) -> None:
    world, run_dir = done(tmp_path)
    assert analyze(world, run_dir, tmp_path / "out") == 0
    report = doc_of(tmp_path / "out", "report")
    assert "of 4 seeds)" not in h.report_markdown(report)
    report["cells"]["B"]["metrics"]["volume_share"]["seeds"] = 3
    report["descriptive"]["A_w10"]["metrics"]["volume_share"]["seeds"] = 2
    markdown = h.report_markdown(report)
    assert "| B | volume_share (3 of 4 seeds) |" in markdown
    assert "| A, fixed at 10 | volume_share (2 of 4 seeds) |" in markdown


# --------------------------------------------------------------------------------------
# compare: an interrupted run against its rerun
# --------------------------------------------------------------------------------------


def two_runs(tmp_path: Path) -> tuple[Path, Path]:
    world = make_world(tmp_path)
    for name in ("first", "second"):
        assert run(world, tmp_path / name, FakeRunner(world.repo)) == 0
    return tmp_path / "first", tmp_path / "second"


def compare(first: Path, second: Path) -> int:
    return h.main(["compare", "--first", str(first), "--second", str(second)])


# 10 arms, each 3 full-log and 4 summary-log seed directories
ALL = 70


def test_compare_counts_the_seed_directories_that_repeat(tmp_path, capsys) -> None:
    first, second = two_runs(tmp_path)
    capsys.readouterr()
    assert compare(first, second) == 0
    assert capsys.readouterr().out == (
        f"seed directories complete in the first run: {ALL}; identical in the second: {ALL}; "
        "different: 0; missing: 0\n"
    )


def test_compare_skips_what_the_first_run_did_not_finish(tmp_path, capsys) -> None:
    first, second = two_runs(tmp_path)
    (first / "A_adaptive" / "full" / f"seed_{BLOCK[0]}" / "run_meta.json").unlink()
    (first / "A_w14" / "summary" / f"seed_{BLOCK[0]}" / "run_meta.json").write_text("{", "utf-8")
    capsys.readouterr()
    assert compare(first, second) == 0
    assert f"first run: {ALL - 2}; identical in the second: {ALL - 2};" in capsys.readouterr().out


def test_compare_finds_a_difference_and_a_missing_seed(tmp_path, capsys) -> None:
    first, second = two_runs(tmp_path)
    trades = second / "B_adaptive" / "full" / f"seed_{BLOCK[0]}" / "trades.csv"
    trades.write_bytes(trades.read_bytes() + b"\n")
    seed = second / "C_adaptive" / "summary" / f"seed_{BLOCK[1]}"
    (seed / "run_meta.json").unlink()
    seed.rmdir()
    (second / "D_w7" / "full" / f"seed_{BLOCK[0]}" / "parents.csv").unlink()
    capsys.readouterr()
    assert compare(first, second) == 1
    assert capsys.readouterr().out == (
        f"seed directories complete in the first run: {ALL}; identical in the second: {ALL - 3}; "
        "different: 2; missing: 1\n"
    )


@pytest.mark.parametrize("key, value", [("seeds", [1_000_000, 1_000_009]), ("arms", [])])
def test_compare_refuses_runs_of_other_arms_or_seeds(tmp_path, capsys, key, value) -> None:
    first, second = two_runs(tmp_path)
    record = doc_of(second, "run")
    record[key] = value
    (second / "run.json").write_text(json.dumps(record), "utf-8")
    assert compare(first, second) == 2
    assert "same arms and seeds" in capsys.readouterr().err


def test_compare_refuses_a_first_run_with_no_finished_seed(tmp_path) -> None:
    first, second = two_runs(tmp_path)
    for meta in first.glob("*/*/seed_*/run_meta.json"):
        meta.unlink()
    assert compare(first, second) == 2


# --------------------------------------------------------------------------------------
# Size
# --------------------------------------------------------------------------------------


def test_the_bootstrap_at_50000_seeds_holds_no_resample_matrix() -> None:
    n = 50_000
    a = np.random.default_rng(1).normal(size=n)
    b = np.random.default_rng(2).normal(size=n)
    tracemalloc.start()
    result = h.headline(a, b, n_resamples=50)
    _, peak = tracemalloc.get_traced_memory()
    tracemalloc.stop()
    assert math.isfinite(result["diff_98_75"]["low"])
    assert peak < 30e6  # one resample at a time; 10,000 x 50,000 indices would be 4 GB


def test_the_committed_arms_file_is_the_plans_and_its_mixes_have_their_hashes() -> None:
    entries = json.loads(
        (h.pl.REPO / "configs" / "phase6" / "headline_arms.json").read_text(encoding="utf-8")
    )["arms"]
    arms = h.load_arms(entries)
    assert list(arms) == [
        "A_adaptive", "A_w14", "A_w10",
        "B_adaptive", "B_w19", "B_w16",
        "C_adaptive", "C_w64",
        "D_adaptive", "D_w64",
    ]  # fmt: skip
    for arm in arms.values():
        assert ld.fnv1a64(arm.mixes.read_bytes()) == arm.mixes_hash
        learned = json.loads(arm.mixes.read_text(encoding="utf-8"))
        assert learned["config_hash"] == arm.config_hash
        assert learned["learn_hash"] == arm.learn_hash
        assert learned["complete"] is True and learned["episodes_run"] == 40_000
