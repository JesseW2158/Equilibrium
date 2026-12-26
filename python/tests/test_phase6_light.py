"""Tests for equilibrium_analysis.phase6_light (ADR-012 Decision 1, the informed-light market)."""

from __future__ import annotations

import dataclasses
import json
import math
import subprocess
from pathlib import Path

import numpy as np
import pytest
from test_phase3_sanity import build_seed, write_item
from test_phase4a_configs import find_runner

from equilibrium_analysis import phase2_sanity as ps
from equilibrium_analysis import phase3_sanity as p3
from equilibrium_analysis import phase4a_metrics as pm
from equilibrium_analysis import phase4a_roles as pr
from equilibrium_analysis import phase6_light as pl
from equilibrium_analysis.phase2_sanity import InputError

REPO = Path(__file__).resolve().parents[2]
T_PATH = REPO / "configs" / "phase4a" / "T.json"
T = 20
SEEDS = (2000, 2001, 2002, 2003)
SET = pl.Settings(
    steps=T,
    window_a=(3, 8),
    window_b=(13, 18),
    window_full=(3, 20),
    n_resamples=200,
    seeds=SEEDS,
)
ARMS = ("T", "L1", "L2", "L3", "L4")
MAKER = 5  # first maker account; accounts 1-3 are informed, 4 institutional


# --------------------------------------------------------------------------------------
# Configs
# --------------------------------------------------------------------------------------


EXPECTED_LEVERS = {
    "L1": ("entry_threshold_ticks", 3.0, 6.0),
    "L2": ("entry_threshold_ticks", 3.0, 9.0),
    "L3": ("max_participation", 0.5, 0.25),
    "L4": ("order_qty", 10, 5),
    "L5": ("entry_threshold_ticks", 3.0, 12.0),
}


@pytest.mark.parametrize("arm", ["L1", "L2", "L3", "L4", "L5"])
def test_candidate_differs_from_t_in_one_field_of_the_three_informed_seats(arm) -> None:
    base = json.loads(T_PATH.read_text(encoding="utf-8"))
    cfg = pl.light_config(arm)
    key, old, new = EXPECTED_LEVERS[arm]
    assert list(cfg) == list(base)
    for block in ("run", "market", "noise"):
        assert cfg[block] == base[block]
    assert len(cfg["seats"]) == len(base["seats"])
    changed = []
    for i, (a, b) in enumerate(zip(cfg["seats"], base["seats"], strict=True)):
        assert list(a) == list(b)
        for k in a:
            if a[k] != b[k]:
                changed.append((i, k, b[k], a[k]))
    assert changed == [(i, key, old, new) for i in (0, 1, 2)]
    assert [s["type"] for s in base["seats"][:3]] == ["informed_trader"] * 3
    assert all(type(s[key]) is type(new) for s in cfg["seats"][:3])


@pytest.mark.parametrize("arm", ["L1", "L2", "L3", "L4", "L5"])
def test_committed_config_equals_the_generated_one(arm) -> None:
    path = REPO / "configs" / "phase6" / f"light_{arm}.json"
    assert path.read_bytes() == pl.pc.canonical_text(pl.light_config(arm)).encode("utf-8")


def test_configs_subcommand_writes_the_five_files(tmp_path) -> None:
    assert pl.main(["configs", "--out", str(tmp_path)]) == 0
    assert sorted(p.name for p in tmp_path.iterdir()) == [
        f"light_L{i}.json" for i in (1, 2, 3, 4, 5)
    ]
    for i in (1, 2, 3, 4, 5):
        got = (tmp_path / f"light_L{i}.json").read_bytes()
        assert got == (REPO / "configs" / "phase6" / f"light_L{i}.json").read_bytes()


def test_candidates_validate_through_the_runner_when_built(tmp_path) -> None:
    runner = find_runner()
    if runner is None:
        pytest.skip("no built runner")
    for arm in ARMS[1:]:
        path = REPO / "configs" / "phase6" / f"light_{arm}.json"
        done = subprocess.run(
            [str(runner), "--config", str(path)], capture_output=True, text=True, check=False
        )
        assert done.returncode == 0, done.stderr
        assert json.loads(done.stdout) == json.loads(path.read_text(encoding="utf-8"))


# --------------------------------------------------------------------------------------
# Bounds and selection
# --------------------------------------------------------------------------------------


def test_shares_ratio_of_exactly_0_6_passes_and_just_above_fails() -> None:
    ref = np.full(4, 100.0)
    at = pl.shares_check("L1", np.full(4, 60.0), ref, SET)
    assert (at.estimate, at.high, at.passed) == (0.6, 0.6, True)
    above = pl.shares_check("L1", np.full(4, 60.001), ref, SET)
    assert above.passed is False


def test_shares_ratio_is_of_means_recomputed_in_each_paired_resample() -> None:
    cand = np.array([1.0, 50.0, 2.0, 40.0])
    ref = np.array([10.0, 100.0, 40.0, 50.0])
    got = pl.shares_check("L1", cand, ref, SET)
    want = ps._bootstrap_ratio(cand, ref, SET.p3().ps())
    assert (got.estimate, got.low, got.high) == (want.estimate, want.low, want.high)
    assert got.estimate == pytest.approx(93.0 / 200.0)


def test_shares_ratio_with_a_silent_reference_is_unevaluable_and_failed() -> None:
    got = pl.shares_check("L1", np.full(4, 1.0), np.zeros(4), SET)
    assert got.passed is False and got.high is None and "not evaluable" in got.note


def test_level_log_ratio_of_exactly_ln_2_passes_and_just_above_fails() -> None:
    ref = np.full(4, 1.0)
    at = pl.level_check("L1", np.full(4, 2.0), ref, SET)
    assert (at.estimate, at.high, at.passed) == (math.log(2.0), math.log(2.0), True)
    assert pl.level_check("L1", np.full(4, 2.001), ref, SET).passed is False


def test_level_log_ratio_is_the_paired_mean_not_a_ratio_of_means() -> None:
    got = pl.level_check("L1", np.array([2.0, 100.0]), np.array([1.0, 200.0]), SET)
    assert got.estimate == pytest.approx((math.log(2.0) + math.log(0.5)) / 2)


def test_level_with_a_zero_error_is_unevaluable_and_failed() -> None:
    got = pl.level_check("L1", np.zeros(4), np.ones(4), SET)
    assert got.passed is False and got.high is None


def test_first_passing_candidate_in_order_is_selected() -> None:
    ok = {"L1": False, "L2": True, "L3": False, "L4": True}
    assert pl.select(ok, []) == ("L2", "selected: L2")
    assert pl.select({**ok, "L1": True}, [])[0] == "L1"
    assert pl.select({"L4": True, "L3": False, "L2": False, "L1": False}, [])[0] == "L4"


def test_none_qualifies_goes_to_the_user() -> None:
    chosen, text = pl.select(dict.fromkeys(ARMS[1:], False), [])
    assert chosen is None and text == "none qualifies: goes to the user"


def test_integrity_failure_blocks_the_selection() -> None:
    chosen, text = pl.select(dict.fromkeys(ARMS[1:], True), ["T: CONS"])
    assert chosen is None and "no selection" in text and "T: CONS" in text


def test_a_trade_between_two_informed_seats_is_counted_once() -> None:
    trades = p3.Trades.from_rows(
        [
            (1, 100, 7, "buy", MAKER, 1),  # outside the window
            (3, 100, 4, "buy", MAKER, 1),
            (4, 100, 5, "buy", 2, 3),  # informed against informed
            (5, 100, 6, "sell", MAKER, 0),  # no informed side
        ]
    )
    once, total, by_seat = pl.informed_shares(trades, [1, 2, 3], (3, 20))
    assert (once, total) == (9, 15)
    assert by_seat == {1: 4, 2: 5, 3: 5}


# --------------------------------------------------------------------------------------
# Synthetic batches
# --------------------------------------------------------------------------------------


def make_item(
    arm: str,
    seed: int,
    *,
    qty: int,
    err: float = 2.0,
    err_late: float | None = None,
    commit: str = "abc",
    tweak=None,
):
    """One seed of one arm: the arm's real config, V flat at 10,000, each informed seat buying
    ``qty`` from the first maker in the window, and a reference ``err`` ticks from V."""
    cfg = pl.arm_configs()[arm]
    cfg["run"] = {"seed": seed, "steps": T}
    v = np.full(T, 10_000.0)
    ref = v + err
    if err_late is not None:
        ref[12:] = v[12:] + err_late
    trades = [(21 - 4 * a, 10_000, qty, "buy", MAKER, a) for a in (1, 2, 3)]
    trades.append((9, 10_002, 30, "buy", MAKER, 0))  # noise volume, the same in every arm
    data, tr, parents = build_seed(
        seed,
        cfg["seats"],
        trades,
        T=T,
        V=v,
        ref=ref,
        bid=v - 2.0,
        ask=v + 2.0,
        opening=10_000.0,
        config_hash=f"hash-{arm}",
        commit=commit,
    )
    data.meta["config"] = cfg
    if tweak is not None:
        tweak(data, tr)
    return data, tr, parents


# L1 is not lighter, L2 passes, L3 is lighter but too far from V, L4 passes.
QTY = {"T": 20, "L1": 18, "L2": 10, "L3": 10, "L4": 8, "L5": 10}
ERR = {"T": 2.0, "L1": 2.0, "L2": 2.0, "L3": 9.0, "L4": 2.0, "L5": 2.0}


def write_batch(root: Path, *, seeds=SEEDS, qty=None, per_arm=None, tweak=None, arms=ARMS) -> Path:
    qty = {**QTY, **(qty or {})}
    for arm in arms:
        (root / arm).mkdir(parents=True)
        for seed in seeds:
            kw = {"qty": qty[arm] + seed % 2, "err": ERR[arm], **(per_arm or {}).get(arm, {})}
            if tweak is not None:
                kw["tweak"] = lambda d, t, arm=arm: tweak(arm, d, t)
            write_item(root / arm, make_item(arm, seed, **kw))
    return root


@pytest.fixture(scope="module")
def batch(tmp_path_factory) -> Path:
    return write_batch(tmp_path_factory.mktemp("light") / "run")


def cond(report, arm, number):
    return report.arms[arm].conditions[number]


def test_the_table_has_every_condition_for_every_arm_and_first_pass_wins(batch) -> None:
    report = pl.analyze(batch, settings=SET)
    assert report.selected == "L2"
    assert report.integrity_failures == []
    for arm in ARMS:
        assert [c.id for c in report.arms[arm].integrity] == [
            "CONS",
            "MK4",
            "CAP",
            "INF-PX",
            "PAR",
        ]
    for arm in ARMS[1:]:
        assert {n: [c.id for c in v] for n, v in report.arms[arm].conditions.items()} == {
            1: ["SHARES"],
            2: ["ANCHOR", "CAPSHARE"],
            3: ["LEVEL"],
            4: ["ST1", "ST2", "ST3"],
        }
    assert cond(report, "L1", 1)[0].passed is False
    assert [report.arms[a].qualifies for a in ARMS[1:]] == [False, True, False, True]
    assert cond(report, "L3", 3)[0].passed is False
    # T is the reference row, not a candidate
    assert report.arms["T"].qualifies is None
    assert set(report.arms["T"].conditions) == {2, 4}


def test_reported_rows(batch) -> None:
    report = pl.analyze(batch, settings=SET)
    t, l2 = report.arms["T"].reported, report.arms["L2"].reported
    # qty per seat: T 20, 21, 20, 21; three seats
    assert t["informed_shares_per_seed"] == pytest.approx(61.5)
    assert t["informed_share_of_volume"] == pytest.approx(61.5 / 91.5)
    assert t["shares_by_seat"] == {1: 20.5, 2: 20.5, 3: 20.5}
    assert t["achieved_ratio"] == 1.0
    assert l2["achieved_ratio"] == pytest.approx(31.5 / 61.5)
    assert t["mean_abs_ref_v_quiet"] == 2.0
    assert t["mean_abs_ref_v_stressed"] is None


def test_quiet_and_stressed_errors_are_split_by_regime(tmp_path) -> None:
    def stressed(arm, data, trades):
        data.market["regime"] = data.market["regime"].astype("U8")
        data.market["regime"][14:] = "stressed"
        data.market["reference_price"] = data.market["fundamental"] + 2.0
        data.market["reference_price"][14:] += 3.0

    report = pl.analyze(write_batch(tmp_path / "r", tweak=stressed), settings=SET)
    reported = report.arms["T"].reported
    assert reported["mean_abs_ref_v_quiet"] == 2.0
    assert reported["mean_abs_ref_v_stressed"] == 5.0


def test_none_qualifying_batch_goes_to_the_user(tmp_path) -> None:
    root = write_batch(tmp_path / "r", qty={"L2": 19, "L4": 19})
    report = pl.analyze(root, settings=SET)
    assert report.selected is None
    assert report.selection == "none qualifies: goes to the user"
    assert [report.arms[a].qualifies for a in ARMS[1:]] == [False] * 4


def test_anchor_and_capshare_fail_condition_2(tmp_path) -> None:
    def at_cap(arm, data, trades):
        if arm == "L4":  # informed seat 1 at its cap on half of steps 3-20
            data.inventory[2:11, 1] = 10_000  # steps 3-11, 9 of the 18
            others = [a for a in range(data.n_accounts) if a != MAKER]
            data.inventory[2:11, MAKER] = -data.inventory[2:11][:, others].sum(axis=1)

    root = write_batch(tmp_path / "r", per_arm={"L2": {"err": 2.0, "err_late": 2.5}}, tweak=at_cap)
    report = pl.analyze(root, settings=SET)
    anchor, cap = cond(report, "L2", 2)
    assert anchor.passed is False and cap.passed is True
    anchor, cap = cond(report, "L4", 2)
    assert anchor.passed is True and cap.estimate == 0.5 and cap.passed is False
    assert report.selected is None


@pytest.mark.parametrize("arm", ["T", "L4"])
def test_integrity_failure_in_any_arm_means_no_selection(tmp_path, arm) -> None:
    def break_cons(a, data, trades):
        if a == arm and data.seed == SEEDS[0]:
            data.cash[4, MAKER] += 1

    report = pl.analyze(write_batch(tmp_path / "r", tweak=break_cons), settings=SET)
    assert report.integrity_failures == [f"{arm}: CONS"]
    assert report.selected is None and "no selection" in report.selection
    assert report.arms["L2"].qualifies is True  # still evaluated and shown


def test_a_halted_run_is_an_integrity_failure_with_unevaluable_conditions(tmp_path) -> None:
    root = write_batch(tmp_path / "r")
    seed_dir = root / "L2" / f"seed_{SEEDS[0]}"
    meta = json.loads((seed_dir / "run_meta.json").read_text(encoding="utf-8"))
    meta["steps_completed"], meta["status"] = T - 1, "ledger_overflow"
    (seed_dir / "run_meta.json").write_text(json.dumps(meta), encoding="utf-8")
    for name, rows in (("market.csv", 1), ("agents.csv", 9)):
        lines = (seed_dir / name).read_text(encoding="utf-8").splitlines()
        (seed_dir / name).write_text("\n".join(lines[:-rows]) + "\n", encoding="utf-8")
    report = pl.analyze(root, settings=SET)
    assert "L2: MK4" in report.integrity_failures
    assert report.selected is None
    assert all(c.passed is False for v in report.arms["L2"].conditions.values() for c in v)
    assert cond(report, "L4", 1)[0].passed is True


@pytest.mark.parametrize(
    ("edit", "match"),
    [
        (lambda m: m["config"]["seats"][1].update(entry_threshold_ticks=7.0), "run_meta config"),
        (lambda m: m["config"]["seats"][5].update(half_spread_ticks=8), "run_meta config"),
        (lambda m: m.update(git_commit="def"), "git_commit"),
        (lambda m: m.update(git_commit="abc-dirty"), "dirty"),
        (lambda m: m.update(log="summary"), "log"),
    ],
)
def test_bad_run_meta_is_refused(tmp_path, edit, match) -> None:
    root = write_batch(tmp_path / "r")
    for seed in SEEDS:
        path = root / "L1" / f"seed_{seed}" / "run_meta.json"
        meta = json.loads(path.read_text(encoding="utf-8"))
        edit(meta)
        path.write_text(json.dumps(meta), encoding="utf-8")
    with pytest.raises(InputError, match=match):
        pl.analyze(root, settings=SET)


def test_arms_must_have_the_same_seeds_and_the_block(tmp_path) -> None:
    root = write_batch(tmp_path / "r")
    with pytest.raises(InputError, match="seeds"):
        pl.analyze(root)  # real settings want 2,000-2,199
    write_item(root / "L3", make_item("L3", 2004, qty=10))
    with pytest.raises(InputError, match="seeds"):
        pl.analyze(root, settings=SET)


def test_plumbing_analysis_takes_only_1900_to_1949(tmp_path) -> None:
    low = write_batch(tmp_path / "p", seeds=(1900, 1901))
    assert pl.analyze(low, plumbing=True, settings=SET).seeds == [1900, 1901]
    with pytest.raises(InputError):
        pl.analyze(low, settings=SET)
    with pytest.raises(InputError):
        pl.analyze(write_batch(tmp_path / "b"), plumbing=True, settings=SET)


def test_round_2_judges_only_l5_against_t_by_the_same_rule(tmp_path, capsys) -> None:
    settings = dataclasses.replace(SET, round=2)
    good = write_batch(tmp_path / "good", arms=("T", "L5"))
    report = pl.analyze(good, settings=settings)
    assert list(report.arms) == ["T", "L5"] and report.selected == "L5" and report.round == 2
    heavy = write_batch(tmp_path / "heavy", arms=("T", "L5"), qty={"L5": 19})
    report = pl.analyze(heavy, settings=settings)
    assert report.selected is None and report.selection == "none qualifies: goes to the user"
    assert cond(report, "L5", 1)[0].passed is False
    # the command line picks the round; round 1 needs L1 to L4, which are not there
    assert pl.main(["analyze", "--dir", str(good), "--round", "2"], settings=SET) == 0
    assert "round 2" in capsys.readouterr().out
    assert pl.main(["analyze", "--dir", str(good)], settings=SET) == 2


def test_analyze_subcommand_writes_markdown_and_json(batch, tmp_path, capsys) -> None:
    out = tmp_path / "report"
    assert pl.main(["analyze", "--dir", str(batch), "--out", str(out)], settings=SET) == 0
    text = (tmp_path / "report.md").read_text(encoding="utf-8")
    assert "round 1: selected: L2" in text and "selected: L2" in capsys.readouterr().out
    for arm in ARMS:
        assert f"| {arm} |" in text
    doc = json.loads((tmp_path / "report.json").read_text(encoding="utf-8"))
    assert doc["selected"] == "L2"
    assert list(doc["arms"]) == list(ARMS)
    assert set(doc["arms"]["L1"]["conditions"]) == {"1", "2", "3", "4"}


# --------------------------------------------------------------------------------------
# No maker number
# --------------------------------------------------------------------------------------


def test_analyze_cannot_compute_a_maker_number(batch, monkeypatch) -> None:
    def boom(*_a, **_k):
        raise AssertionError("the light selection reached a maker function")

    for module, names in (
        (p3, ("maker_stats", "check_mk2_config", "report_maker_rows", "report_corr", "_maker")),
        (pr, ("maker_stats_agent", "maker_stats_by_agent", "decompose_agent", "check_mk2_agent")),
        (ps, ("decompose", "maker_agent", "check_mk1", "check_mk1b", "check_mk2", "check_mk3")),
        (ps, ("report_maker",)),
        (pm, ("markout_parts", "post_fill_move", "ref_markout_parts", "decomposition_parts")),
        (pm, ("agent_fills", "edge")),
    ):
        for name in names:
            monkeypatch.setattr(module, name, boom)
    text = pl.report_json(pl.analyze(batch, settings=SET))
    for word in ("pnl", "edge_fund", "markout"):
        assert word not in text.lower(), word


def test_the_report_does_not_depend_on_any_maker_column(batch, tmp_path) -> None:
    def scramble(arm, data, trades):
        rng = np.random.default_rng(data.seed)
        for array in (data.pnl_mid, data.pnl_fund, data.volume, data.fills):
            array[:, MAKER:] = rng.integers(1, 1000, size=array[:, MAKER:].shape)

    other = write_batch(tmp_path / "r", tweak=scramble)
    assert pl.report_json(pl.analyze(other, settings=SET)) == pl.report_json(
        pl.analyze(batch, settings=SET)
    )


# --------------------------------------------------------------------------------------
# run
# --------------------------------------------------------------------------------------


class FakeRunner:
    """Records the commands; writes the run_meta.json the commit probe reads."""

    def __init__(self, commit: str = "abc123", code: int = 0) -> None:
        self.commit, self.code, self.commands = commit, code, []

    def __call__(self, cmd):
        self.commands.append(cmd)
        out = Path(cmd[cmd.index("--out") + 1])
        probe = "--seed" in cmd
        seed = cmd[cmd.index("--seed") + 1] if probe else cmd[cmd.index("--seeds") + 1][:4]
        (out / f"seed_{seed}").mkdir(parents=True)
        (out / f"seed_{seed}" / "run_meta.json").write_text(
            json.dumps({"git_commit": self.commit}), encoding="utf-8"
        )
        return (0 if probe else self.code), "", "boom"

    @property
    def runs(self):
        return [c for c in self.commands if "--seeds" in c]


@pytest.fixture
def exe(tmp_path) -> Path:
    path = tmp_path / "runner.exe"
    path.write_text("", encoding="utf-8")
    return path


def run(exe, out, *extra, fake=None):
    fake = fake or FakeRunner()
    args = ["run", "--runner", str(exe), "--out", str(out), *extra]
    return pl.main(args, launcher=fake), fake


def test_run_runs_every_arm_on_2000_to_2199_with_absolute_paths(exe, tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    code, fake = run(Path("runner.exe"), Path("out"))
    assert code == 0
    probe = fake.commands[0]
    assert probe[probe.index("--seed") + 1] == "1900" and probe[probe.index("--steps") + 1] == "100"
    assert len(fake.runs) == 5
    seen = []
    for cmd in fake.runs:
        assert Path(cmd[0]) == exe
        config, out = Path(cmd[cmd.index("--config") + 1]), Path(cmd[cmd.index("--out") + 1])
        assert config.is_absolute() and out.is_absolute() and out.parent == tmp_path / "out"
        assert cmd[cmd.index("--seeds") + 1] == "2000..2199"
        assert cmd[cmd.index("--steps") + 1] == "10000"
        assert cmd[cmd.index("--log") + 1] == "full"
        seen.append((out.name, config.name))
    assert sorted(seen) == [
        ("L1", "light_L1.json"),
        ("L2", "light_L2.json"),
        ("L3", "light_L3.json"),
        ("L4", "light_L4.json"),
        ("T", "T.json"),
    ]
    record = json.loads((tmp_path / "out" / "run.json").read_text(encoding="utf-8"))
    assert record["git_commit"] == "abc123"
    assert record["seeds"] == [2000, 2199]


def test_run_round_2_runs_t_and_l5_on_3500_to_3699(exe, tmp_path) -> None:
    code, fake = run(exe, tmp_path / "out", "--round", "2")
    assert code == 0
    assert {c[c.index("--seeds") + 1] for c in fake.runs} == {"3500..3699"}
    names = sorted(Path(c[c.index("--config") + 1]).name for c in fake.runs)
    assert names == ["T.json", "light_L5.json"]
    record = json.loads((tmp_path / "out" / "run.json").read_text(encoding="utf-8"))
    assert record["round"] == 2 and record["seeds"] == [3500, 3699]


@pytest.mark.parametrize(
    "extra",
    [
        ["--seeds", "3500..3699"],
        ["--round", "2", "--seeds", "2000..2199"],
        ["--round", "2", "--seeds", "3500..3599"],
        ["--seeds", "1900..1903"],
        ["--seeds", "2000..2099"],
        ["--seeds", "2200..2399"],
        ["--seeds", "1000000..1000199"],
        ["--plumbing"],
        ["--plumbing", "--seeds", "2000..2199"],
        ["--plumbing", "--seeds", "1949..1950"],
        ["--plumbing", "--seeds", "1900..1900"],
    ],
)
def test_run_refuses_other_seeds(exe, tmp_path, extra) -> None:
    code, fake = run(exe, tmp_path / "out", *extra)
    assert code == 2 and fake.commands == [] and not (tmp_path / "out").exists()


def test_run_plumbing_accepts_1900_to_1949(exe, tmp_path) -> None:
    code, fake = run(exe, tmp_path / "out", "--plumbing", "--seeds", "1900..1903")
    assert code == 0
    assert {c[c.index("--seeds") + 1] for c in fake.runs} == {"1900..1903"}


def test_run_refuses_an_existing_output_directory(exe, tmp_path) -> None:
    (tmp_path / "out").mkdir()
    code, fake = run(exe, tmp_path / "out")
    assert code == 2 and fake.commands == []


@pytest.mark.parametrize("commit", ["abc123-dirty", "unknown", ""])
def test_run_refuses_a_dirty_or_unknown_build(exe, tmp_path, commit) -> None:
    code, fake = run(exe, tmp_path / "out", fake=FakeRunner(commit))
    assert code == 2 and fake.runs == [] and not (tmp_path / "out").exists()


def test_run_reports_a_failed_arm_after_running_them_all(exe, tmp_path, capsys) -> None:
    code, fake = run(exe, tmp_path / "out", fake=FakeRunner(code=3))
    assert code == 2 and len(fake.runs) == 5
    assert "exit 3" in capsys.readouterr().err


def test_run_refuses_a_committed_config_that_is_not_the_generated_one(exe, tmp_path) -> None:
    light = tmp_path / "light"
    pl.write_light_configs(light)
    (light / "light_L2.json").write_text("{}", encoding="utf-8")
    fake = FakeRunner()
    with pytest.raises(InputError, match="light_L2"):
        pl.run_arms(exe, tmp_path / "out", pl.LIGHT_SEEDS, light_dir=light, launcher=fake)
    assert fake.commands == []


# --------------------------------------------------------------------------------------
# The re-check of a refitted fixed field (ADR-012 Decision 2, step 1b)
# --------------------------------------------------------------------------------------

L5_PATH = REPO / "configs" / "phase6" / "light_L5.json"
RECHECK_SEEDS = list(range(3_300, 3_500))


def refitted(widths=(6, 8, 8, 8)) -> dict:
    cfg = json.loads(L5_PATH.read_text(encoding="utf-8"))
    for seat, width in zip(cfg["seats"][4:], widths, strict=True):
        seat["half_spread_ticks"] = width
    return cfg


def config_file(tmp_path: Path, cfg: dict, name: str = "refit.json") -> Path:
    path = tmp_path / name
    path.write_text(json.dumps(cfg), encoding="utf-8")  # not the canonical text: content counts
    return path


def recheck_batch(tmp_path: Path, cfg: dict, *, qty: int = 10, seeds=SEEDS, tweak=None) -> Path:
    root = tmp_path / "batch"
    for arm, q, content in (("T", 20, pl.base_config()), ("recheck", qty, cfg)):
        (root / arm).mkdir(parents=True)
        for seed in seeds:
            data, trades, parents = make_item("L5", seed, qty=q + seed % 2, tweak=tweak)
            data.meta["config"] = {**content, "run": {"seed": seed, "steps": T}}
            data.meta["config_hash"] = f"hash-{arm}"
            write_item(root / arm, (data, trades, parents))
    return root


def recheck_settings(tmp_path: Path, cfg: dict | None = None) -> pl.Settings:
    return dataclasses.replace(SET, config=config_file(tmp_path, cfg or refitted()))


def test_recheck_passes_or_goes_to_the_user(tmp_path) -> None:
    settings = recheck_settings(tmp_path)
    good = pl.analyze(recheck_batch(tmp_path / "good", refitted()), settings=settings)
    assert good.selection == "passes" and good.selected == "recheck"
    assert list(good.arms) == ["T", "recheck"]
    assert sorted(good.arms["recheck"].conditions) == [1, 2, 3, 4]
    md = pl.report_markdown(good)
    assert "**re-check: passes**" in md and "round" not in md
    assert json.loads(pl.report_json(good))["round"] == "recheck"

    bad = pl.analyze(recheck_batch(tmp_path / "bad", refitted(), qty=19), settings=settings)
    assert bad.selection == "fails: goes to the user" and bad.selected is None
    assert "**re-check: fails: goes to the user**" in pl.report_markdown(bad)


def test_recheck_with_an_integrity_failure_does_not_pass(tmp_path) -> None:
    def break_cons(data, trades):
        if data.seed == SEEDS[0]:
            data.cash[4, MAKER] += 1

    root = recheck_batch(tmp_path, refitted(), tweak=break_cons)
    report = pl.analyze(root, settings=recheck_settings(tmp_path))
    assert report.selected is None
    assert report.selection.startswith("fails: goes to the user (integrity failure: ")


def test_recheck_analysis_refuses_runs_of_another_config(tmp_path) -> None:
    root = recheck_batch(tmp_path, refitted((6, 8, 8, 10)))
    with pytest.raises(InputError, match="config"):
        pl.analyze(root, settings=recheck_settings(tmp_path))


def test_recheck_run_runs_t_and_the_config_on_3300_to_3499(exe, tmp_path) -> None:
    path = config_file(tmp_path, refitted((3, 16, 16, 48)))
    code, fake = run(exe, tmp_path / "out", "--config", str(path))
    assert code == 0
    assert {c[c.index("--seeds") + 1] for c in fake.runs} == {"3300..3499"}
    got = sorted(
        (Path(c[c.index("--out") + 1]).name, Path(c[c.index("--config") + 1])) for c in fake.runs
    )
    assert got == [("T", T_PATH), ("recheck", path.resolve())]
    record = json.loads((tmp_path / "out" / "run.json").read_text(encoding="utf-8"))
    assert record["round"] == "recheck" and record["seeds"] == [3300, 3499]


@pytest.mark.parametrize(
    "extra",
    [["--seeds", "2000..2199"], ["--seeds", "3500..3699"], ["--seeds", "3300..3399"]],
)
def test_recheck_run_refuses_other_seeds(exe, tmp_path, extra) -> None:
    path = config_file(tmp_path, refitted())
    code, fake = run(exe, tmp_path / "out", "--config", str(path), *extra)
    assert code == 2 and fake.commands == []


def test_recheck_plumbing_and_the_rounds_keep_their_own_seeds(exe, tmp_path) -> None:
    path = config_file(tmp_path, refitted())
    code, fake = run(
        exe, tmp_path / "out", "--config", str(path), "--plumbing", "--seeds", "1900..1903"
    )
    assert code == 0 and len(fake.runs) == 2
    for extra in (["--seeds", "3300..3499"], ["--round", "2", "--seeds", "3300..3499"]):
        code, fake = run(exe, tmp_path / "other", *extra)
        assert code == 2 and fake.commands == []
    with pytest.raises(SystemExit):
        run(exe, tmp_path / "both", "--config", str(path), "--round", "2")


def changed(change) -> dict:
    cfg = refitted()
    change(cfg)
    return cfg


@pytest.mark.parametrize(
    "cfg",
    [
        json.loads(T_PATH.read_text(encoding="utf-8")),  # the heavy market
        changed(lambda c: c["seats"][1].update(entry_threshold_ticks=9.0)),
        changed(lambda c: c["seats"][3].update(parent_qty=400)),
        changed(lambda c: c["noise"].update(arrival_rate=3.0)),
        changed(lambda c: c["run"].update(steps=5000)),
        changed(lambda c: c["seats"].pop()),
        changed(lambda c: c["seats"].append(dict(c["seats"][-1]))),
        changed(lambda c: c["seats"][4].update(quote_qty=20)),
        changed(lambda c: c["seats"][4].update(type="competitive_dealer")),
        changed(lambda c: c["seats"][4].pop("half_spread_ticks")),
        changed(lambda c: c["seats"][4].update(half_spread_ticks=0)),
        changed(lambda c: c["seats"].insert(0, c["seats"].pop())),  # a maker before the traders
    ],
)
def test_recheck_refuses_a_config_that_is_not_the_light_market(exe, tmp_path, cfg) -> None:
    code, fake = run(exe, tmp_path / "out", "--config", str(config_file(tmp_path, cfg)))
    assert code == 2 and fake.commands == [] and not (tmp_path / "out").exists()


def test_recheck_refuses_a_missing_config_file(exe, tmp_path) -> None:
    code, fake = run(exe, tmp_path / "out", "--config", str(tmp_path / "none.json"))
    assert code == 2 and fake.commands == []


def test_recheck_analyze_cli(tmp_path, capsys) -> None:
    path = config_file(tmp_path, refitted())
    root = recheck_batch(tmp_path, refitted())
    args = ["analyze", "--dir", str(root), "--config", str(path), "--out", str(tmp_path / "rep")]
    assert pl.main(args, settings=SET) == 0
    assert "**re-check: passes**" in capsys.readouterr().out
    assert json.loads((tmp_path / "rep.json").read_text(encoding="utf-8"))["round"] == "recheck"


# --------------------------------------------------------------------------------------
# The re-check of the two dealer populations (ADR-012 Decision 2, step 8)
# --------------------------------------------------------------------------------------

POP_CONFIGS = {
    pop: (
        REPO / "configs" / "phase4c" / f"{pop}.json",
        REPO / "configs" / "phase6" / f"selective_{pop}.json",
    )
    for pop in ("FF", "N4")
}
DRAWN = {"placement": "improve", "skew_multiplier": 4.0, "floor_multiplier": 0.0}
HASH = "0123456789abcdef"


def evaluate_root(arm: str, **changes) -> dict:
    meta = {
        "mode": "evaluate",
        "plumbing": False,
        "git_commit": "abc",
        "config_hash": f"config-{arm}",
        "learn_hash": f"learn-{arm}",
        "input_hash": f"mixes-{arm}",
        "seeds": {"first": SEEDS[0], "last": SEEDS[-1]},
        "log": "full",
        "diverged_runs": 0,
        **changes,
    }
    return {k: v for k, v in meta.items() if v is not None}


def population_batch(
    root: Path, pop: str = "N4", *, qty: int = 10, root_meta=None, seed_meta=None, tweak=None
) -> Path:
    """Evaluate-mode output for the two arms: each seed's config is the population's with other
    drawn strategies on the dealer seats, so its config_hash differs from seed to seed."""
    for arm, q, path in zip(("T", "recheck"), (20, qty), POP_CONFIGS[pop], strict=True):
        (root / arm).mkdir(parents=True)
        for seed in SEEDS:
            data, trades, parents = make_item("L5", seed, qty=q + seed % 2, tweak=tweak)
            cfg = json.loads(path.read_text(encoding="utf-8"))
            for seat in cfg["seats"]:
                if seat["type"] == "competitive_dealer" and seed % 2:
                    seat.update(DRAWN)
            cfg["run"] = {"seed": seed, "steps": T}
            data.meta["config"] = cfg
            data.meta["seats"] = [
                {"agent": i + 1, "type": s["type"]} for i, s in enumerate(cfg["seats"])
            ]
            data.meta["config_hash"] = f"hash-{arm}-{seed}"
            if seed_meta is not None:
                seed_meta(arm, data.meta)
            write_item(root / arm, (data, trades, parents))
        meta = evaluate_root(arm, **(root_meta or {}).get(arm, {}))
        (root / arm / "run_meta.json").write_text(json.dumps(meta), encoding="utf-8")
    return root


def pop_settings(pop: str = "N4") -> pl.Settings:
    return dataclasses.replace(SET, population=pop)


@pytest.mark.parametrize("pop", ["FF", "N4"])
def test_population_recheck_passes_or_goes_to_the_user(tmp_path, pop) -> None:
    good = pl.analyze(population_batch(tmp_path / "good", pop), settings=pop_settings(pop))
    assert good.selection == "passes" and good.selected == "recheck"
    assert good.integrity_failures == []
    assert [c.id for c in good.arms["recheck"].integrity] == [
        "CONS",
        "MK4",
        "CAP",
        "INF-PX",
        "PAR",
    ]
    assert sorted(good.arms["recheck"].conditions) == [1, 2, 3, 4]
    assert set(good.arms["T"].conditions) == {2, 4}
    assert [good.arms[a].config_hash for a in ("T", "recheck")] == ["config-T", "config-recheck"]
    md = pl.report_markdown(good)
    assert "**re-check: passes**" in md
    assert f"step 8, {pop}" in md and f"configs/phase4c/{pop}.json" in md
    assert f"configs/phase6/selective_{pop}.json" in md and "mixes-recheck" in md
    doc = json.loads(pl.report_json(good))
    assert doc["round"] == "recheck" and doc["population"] == pop
    assert doc["arms"]["recheck"]["mixes_hash"] == "mixes-recheck"
    assert doc["arms"]["recheck"]["learn_hash"] == "learn-recheck"

    bad = pl.analyze(population_batch(tmp_path / "bad", pop, qty=19), settings=pop_settings(pop))
    assert bad.selection == "fails: goes to the user" and bad.selected is None


def test_the_step_1b_report_names_no_population(tmp_path) -> None:
    report = pl.analyze(recheck_batch(tmp_path, refitted()), settings=recheck_settings(tmp_path))
    assert "step 8" not in pl.report_markdown(report)
    assert "population" not in json.loads(pl.report_json(report))


def test_population_recheck_with_an_integrity_failure_does_not_pass(tmp_path) -> None:
    def break_cons(data, trades):
        if data.seed == SEEDS[0]:
            data.cash[4, MAKER] += 1

    report = pl.analyze(population_batch(tmp_path, tweak=break_cons), settings=pop_settings())
    assert report.selected is None and "integrity failure" in report.selection


@pytest.mark.parametrize(
    "change, message",
    [
        ({"mode": "learn"}, "mode"),
        ({"mode": None}, "mode"),
        ({"plumbing": True}, "plumbing"),
        ({"swap": {"seat": 4, "half_spread_ticks": 2, "quote_qty": 10}}, "swap"),
        ({"seeds": {"first": 2000, "last": 2004}}, "seeds"),
        ({"log": "summary"}, "log"),
        ({"diverged_runs": 1}, "diverged"),
        ({"diverged_runs": None}, "diverged"),
        ({"git_commit": "def"}, "git_commit"),
        ({"config_hash": None}, "config_hash"),
        ({"learn_hash": None}, "learn_hash"),
        ({"input_hash": None}, "input_hash"),
    ],
)
def test_population_recheck_refuses_another_kind_of_run(tmp_path, change, message) -> None:
    root = population_batch(tmp_path, root_meta={"recheck": change})
    with pytest.raises(InputError, match=message):
        pl.analyze(root, settings=pop_settings())


def test_population_recheck_refuses_an_arm_without_its_root_run_meta(tmp_path) -> None:
    root = population_batch(tmp_path)
    (root / "T" / "run_meta.json").unlink()
    with pytest.raises(InputError, match="run_meta.json"):
        pl.analyze(root, settings=pop_settings())


@pytest.mark.parametrize(
    "change",
    [
        lambda cfg: cfg["seats"][4].update(gamma=0.5),
        lambda cfg: cfg["seats"][4].pop("placement"),
        lambda cfg: cfg["seats"][0].update(entry_threshold_ticks=9.0),
        lambda cfg: cfg["noise"].update(arrival_rate=3.0),
    ],
)
def test_population_recheck_refuses_more_than_drawn_strategies(tmp_path, change) -> None:
    def alter(arm, meta):
        if arm == "recheck" and meta["seed"] == SEEDS[1]:
            change(meta["config"])

    with pytest.raises(InputError, match="config"):
        pl.analyze(population_batch(tmp_path, seed_meta=alter), settings=pop_settings())


def test_population_recheck_refuses_the_other_populations_runs(tmp_path) -> None:
    with pytest.raises(InputError, match="config"):
        pl.analyze(population_batch(tmp_path, "FF"), settings=pop_settings("N4"))


def test_population_recheck_reads_no_maker_or_dealer_number(tmp_path, monkeypatch) -> None:
    def scramble(data, trades):
        rng = np.random.default_rng(data.seed)
        for array in (data.pnl_mid, data.pnl_fund, data.volume, data.fills):
            array[:, MAKER:] = rng.integers(1, 1000, size=array[:, MAKER:].shape)

    def dealers(arm, meta):
        meta["dealers"] = [{"raw_markout_mean_after_burnin": 123456.789}]

    plain = pl.analyze(population_batch(tmp_path / "a"), settings=pop_settings())

    def boom(*_a, **_k):
        raise AssertionError("the re-check reached a maker function")

    for module, names in (
        (p3, ("maker_stats", "check_mk2_config", "report_maker_rows", "report_corr", "_maker")),
        (pr, ("maker_stats_agent", "maker_stats_by_agent", "decompose_agent", "check_mk2_agent")),
        (pm, ("markout_parts", "post_fill_move", "ref_markout_parts", "decomposition_parts")),
        (pm, ("agent_fills", "edge")),
    ):
        for name in names:
            monkeypatch.setattr(module, name, boom)
    other = population_batch(tmp_path / "b", tweak=scramble, seed_meta=dealers)
    text = pl.report_json(pl.analyze(other, settings=pop_settings()))
    assert text == pl.report_json(plain)
    for word in ("pnl", "edge_fund", "markout", "123456"):
        assert word not in text.lower(), word


def mixes_args(tmp_path: Path, *, hashes: bool = True) -> list[str]:
    args = []
    for name in ("reference", "light"):
        path = tmp_path / f"{name}.mixes.json"
        path.write_text("{}", encoding="utf-8")
        args += [f"--{name}-mixes", str(path)]
        if hashes:
            args += [f"--{name}-learn-hash", HASH]
    return args


@pytest.mark.parametrize("pop", ["FF", "N4"])
def test_population_run_evaluates_both_arms_on_3300_to_3499(exe, tmp_path, pop) -> None:
    code, fake = run(
        exe, tmp_path / "out", "--population", pop, "--threads", "3", *mixes_args(tmp_path)
    )
    assert code == 0 and len(fake.runs) == 2
    by_arm = {Path(c[c.index("--out") + 1]).name: c for c in fake.runs}
    for arm, config, name in zip(
        ("T", "recheck"), POP_CONFIGS[pop], ("reference", "light"), strict=True
    ):
        assert by_arm[arm][1:] == [
            "--config", str(config),
            "--mode", "evaluate",
            "--mixes", str((tmp_path / f"{name}.mixes.json").resolve()),
            "--seeds", "3300..3499",
            "--log", "full",
            "--threads", "3",
            "--out", str(tmp_path.resolve() / "out" / arm),
            "--expect-learn-hash", HASH,
        ]  # fmt: skip
    record = json.loads((tmp_path / "out" / "run.json").read_text(encoding="utf-8"))
    assert record["round"] == "recheck" and record["population"] == pop
    assert record["seeds"] == [3300, 3499]


def test_population_plumbing_runs_on_1600_to_1699(exe, tmp_path) -> None:
    args = ["--population", "N4", "--plumbing", *mixes_args(tmp_path, hashes=False)]
    code, fake = run(exe, tmp_path / "out", "--seeds", "1600..1603", *args)
    assert code == 0 and len(fake.runs) == 2
    assert all(c[-1] == "--plumbing" and "--expect-learn-hash" not in c for c in fake.runs)


@pytest.mark.parametrize(
    "extra",
    [
        ["--seeds", "3300..3399"],
        ["--seeds", "2900..3099"],
        ["--seeds", "1600..1603"],
        ["--plumbing", "--seeds", "1900..1903"],
        ["--plumbing", "--seeds", "3300..3499"],
        ["--plumbing"],
    ],
)
def test_population_run_refuses_other_seeds(exe, tmp_path, extra) -> None:
    code, fake = run(exe, tmp_path / "out", "--population", "N4", *mixes_args(tmp_path), *extra)
    assert code == 2 and fake.commands == [] and not (tmp_path / "out").exists()


@pytest.mark.parametrize("drop", ["--reference-mixes", "--light-mixes", "--light-learn-hash"])
def test_population_run_needs_both_mixes_and_their_learn_hashes(exe, tmp_path, drop) -> None:
    args = mixes_args(tmp_path)
    at = args.index(drop)
    del args[at : at + 2]
    code, fake = run(exe, tmp_path / "out", "--population", "N4", *args)
    assert code == 2 and fake.commands == [] and not (tmp_path / "out").exists()


def test_mixes_are_only_for_a_population(exe, tmp_path) -> None:
    code, fake = run(exe, tmp_path / "out", *mixes_args(tmp_path))
    assert code == 2 and fake.commands == []


def test_population_analyze_cli(tmp_path, capsys) -> None:
    root = population_batch(tmp_path / "batch")
    args = ["analyze", "--dir", str(root), "--population", "N4", "--out", str(tmp_path / "rep")]
    assert pl.main(args, settings=SET) == 0
    assert "step 8, N4" in capsys.readouterr().out
    assert json.loads((tmp_path / "rep.json").read_text(encoding="utf-8"))["population"] == "N4"


# --------------------------------------------------------------------------------------
# The one repeat of step 8, for N4 (ADR-012 Decision 2, 2026-12-25)
# --------------------------------------------------------------------------------------


def test_the_repeat_runs_n4_on_4100_to_5099(exe, tmp_path) -> None:
    code, fake = run(exe, tmp_path / "out", "--population", "N4", "--repeat", *mixes_args(tmp_path))
    assert code == 0 and len(fake.runs) == 2
    assert {c[c.index("--seeds") + 1] for c in fake.runs} == {"4100..5099"}
    record = json.loads((tmp_path / "out" / "run.json").read_text(encoding="utf-8"))
    assert record["seeds"] == [4100, 5099] and record["repeat"] is True


def test_the_first_check_does_not_mention_a_repeat(exe, tmp_path) -> None:
    code, _ = run(exe, tmp_path / "out", "--population", "N4", *mixes_args(tmp_path))
    record = json.loads((tmp_path / "out" / "run.json").read_text(encoding="utf-8"))
    assert code == 0 and "repeat" not in record


@pytest.mark.parametrize(
    "extra",
    [
        ["--population", "FF", "--repeat"],
        ["--repeat"],
        ["--population", "N4", "--repeat", "--seeds", "3300..3499"],
        ["--population", "N4", "--repeat", "--seeds", "4100..4999"],
        ["--population", "N4", "--seeds", "4100..5099"],
    ],
)
def test_the_repeat_is_for_n4_and_all_its_seeds_only(exe, tmp_path, extra) -> None:
    mixes = mixes_args(tmp_path) if "--population" in extra else []
    code, fake = run(exe, tmp_path / "out", *extra, *mixes)
    assert code == 2 and fake.commands == [] and not (tmp_path / "out").exists()


def test_the_repeats_verdict_names_its_consequence(tmp_path, capsys) -> None:
    for name, qty, verdict in (("good", 10, "passes"), ("bad", 19, "fails: cell D is dropped")):
        root = population_batch(tmp_path / name, qty=qty)
        out = tmp_path / f"{name}_rep"
        args = ["analyze", "--dir", str(root), "--population", "N4", "--repeat", "--out", str(out)]
        assert pl.main(args, settings=SET) == 0
        assert "the one repeat" in capsys.readouterr().out
        doc = json.loads(Path(f"{out}.json").read_text(encoding="utf-8"))
        assert doc["selection"] == verdict and doc["repeat"] is True
