"""Tests for equilibrium_analysis.phase6_check (ADR-012 Decision 2: 4c's checks 3 and 3b on the
selective N = 4 run, reported and not gated).

The runner is a fake that copies fabricated evaluate and deviations outputs, built with 4c's test
helpers, into the directories the tool asks for. No simulation runs here: seed numbers only name
fabricated files.
"""

from __future__ import annotations

import dataclasses
import json
import shutil
from pathlib import Path

import pytest
from test_phase4c_eval import (
    CONFIG_HASH,
    LEARN_HASH,
    T,
    episode_profiles,
    leak_tweaks,
    make_repo,
    write_deviations,
    write_evaluate,
    write_learning,
)

from equilibrium_analysis import phase4a_metrics as pm
from equilibrium_analysis import phase4c_eval as c4e
from equilibrium_analysis import phase4c_load as ld
from equilibrium_analysis import phase6_check as pk
from equilibrium_analysis import phase6_light as pl
from equilibrium_analysis import seeds as seedrange

BLOCK = (3_700, 3_711)  # at least 11 seeds: the t quantile needs df >= 10
PLUMBING = (1_600, 1_611)
COMMIT = "0123456789abcdef0123456789abcdef01234567"  # as in the fabricated runs
EPISODES = 10
CONFIG = pl.REPO / "configs" / "phase6" / "selective_N4.json"


class FakeRunner:
    """Answers the commit probe and copies the fabricated run of the asked mode into --out."""

    def __init__(self, world: Path, commit: str = COMMIT, fail: str | None = None) -> None:
        self.world, self.commit, self.fail, self.commands = world, commit, fail, []

    def __call__(self, cmd):
        self.commands.append(cmd)
        out = Path(cmd[cmd.index("--out") + 1])
        if "--seed" in cmd:  # the commit probe
            seed_dir = out / f"seed_{cmd[cmd.index('--seed') + 1]}"
            seed_dir.mkdir(parents=True)
            (seed_dir / "run_meta.json").write_text(
                json.dumps({"git_commit": self.commit}), encoding="utf-8"
            )
            return 0, "", ""
        name = cmd[cmd.index("--source") + 1] if "--source" in cmd else "evaluate"
        if name == self.fail:
            return 3, "", "boom"
        shutil.copytree(self.world / f"n4_{name}", out)
        return 0, "", ""

    @property
    def runs(self):
        return [c for c in self.commands if "--seeds" in c]


@dataclasses.dataclass
class World:
    root: Path
    repo: Path
    plumbing: bool
    runner: FakeRunner

    @property
    def learn(self) -> Path:
        return self.root / "world" / "n4_learn"

    @property
    def settings(self) -> ld.Settings:
        return ld.Settings(
            steps=T, window=(11, T), blocks={pk.ATTEMPT: BLOCK}, n_resamples=200, repo=self.repo
        )

    def main(self, *argv: str) -> int:
        return pk.main(list(argv), settings=self.settings, episodes=EPISODES, launcher=self.runner)

    def run_argv(self, out: Path | None = None) -> list[str]:
        exe = self.root / "runner.exe"
        exe.write_text("", encoding="utf-8")
        args = [
            "run", "--runner", str(exe), "--learn-dir", str(self.learn),
            "--out", str(out or self.root / "run"),
            "--expect-config-hash", CONFIG_HASH["n4"], "--expect-learn-hash", LEARN_HASH["n4"],
        ]  # fmt: skip
        if self.plumbing:
            args += ["--plumbing", "--seeds", f"{PLUMBING[0]}..{PLUMBING[1]}"]
        return args

    def analyze_argv(self, out: Path, *extra: str) -> list[str]:
        args = [
            "analyze", "--dir", str(self.root / "run"), "--learn-dir", str(self.learn),
            "--out", str(out), *extra,
        ]  # fmt: skip
        return [*args, "--plumbing"] if self.plumbing else args

    def analyze(self, out: Path, *extra: str) -> int:
        return self.main(*self.analyze_argv(out, *extra))


def build(root: Path, *, plumbing: bool = False, tweaks=None, run: bool = True) -> World:
    tweaks = tweaks or {}
    repo = make_repo(root)
    first, last = PLUMBING if plumbing else BLOCK
    seeds = tuple(range(first, last + 1))
    thresholds = repo / ".10x" / "sanity" / "phase-4c-thresholds.md"
    th = None if plumbing else ld.fnv1a64(thresholds.read_bytes())
    w = root / "world"
    learn = write_learning(w, "n4", plumbing, tweaks)
    final_hash = ld.fnv1a64((learn / "final.json").read_bytes())
    episodes_hash = ld.fnv1a64((learn / "episodes.jsonl").read_bytes())
    rows = write_evaluate(w, "n4", seeds, final_hash, th, plumbing, tweaks)
    write_deviations(w, "n4", "frozen", seeds, final_hash, th, plumbing, tweaks, rows)
    write_deviations(w, "n4", "joint", seeds, episodes_hash, th, plumbing, tweaks)
    world = World(root, repo, plumbing, FakeRunner(w))
    if run:
        assert world.main(*world.run_argv()) == 0
    return world


def load(out: Path, name: str) -> dict:
    return json.loads((out / f"{name}.json").read_text(encoding="utf-8"))


def one(doc: dict, id_: str, config: str = "n4") -> dict:
    found = [i for i in doc["items"] if i["id"] == id_ and i["config"] == config]
    assert len(found) == 1, (id_, config, [(i["id"], i["config"]) for i in doc["items"]])
    return found[0]


@pytest.fixture(scope="module")
def good(tmp_path_factory):
    root = tmp_path_factory.mktemp("good")
    world = build(root)
    out = root / "out"
    code = world.analyze(out)
    return world, out, code


# --------------------------------------------------------------------------------------
# The real constants
# --------------------------------------------------------------------------------------


def test_the_real_block_population_and_episodes_are_the_adrs():
    assert pk.REAL.blocks == {pk.ATTEMPT: (3_700, 3_899)}
    assert pk.REAL == ld.Settings(blocks=pk.REAL.blocks)  # 4c's delta, levels and steps
    assert pk.EPISODES == 40_000
    assert pk.CONFIG == CONFIG
    for mode in ("evaluate", "deviations"):
        seedrange.check_mode_range(mode, 3_700, 200)


# --------------------------------------------------------------------------------------
# run
# --------------------------------------------------------------------------------------


@pytest.mark.parametrize("plumbing", [False, True])
def test_run_makes_the_three_runs_of_4cs_attempt(tmp_path, plumbing):
    world = build(tmp_path, plumbing=plumbing)
    first, last = PLUMBING if plumbing else BLOCK
    out = (tmp_path / "run").resolve()
    mixes = str((world.learn / "final.json").resolve())
    episodes = str((world.learn / "episodes.jsonl").resolve())

    def command(name, *mode):
        return [
            "--config", str(CONFIG), *mode,
            "--seeds", f"{first}..{last}",
            "--threads", "6",
            "--expect-config-hash", CONFIG_HASH["n4"],
            "--expect-learn-hash", LEARN_HASH["n4"],
            "--out", str(out / name),
            *(["--plumbing"] if plumbing else []),
        ]  # fmt: skip

    assert [c[1:] for c in world.runner.runs] == [
        command("evaluate", "--mode", "evaluate", "--mixes", mixes, "--log", "full"),
        command("frozen", "--mode", "deviations", "--source", "frozen", "--mixes", mixes),
        command("joint", "--mode", "deviations", "--source", "joint",
                "--episodes-file", episodes),
    ]  # fmt: skip
    record = load(out, "run")
    assert record["seeds"] == [first, last] and record["plumbing"] is plumbing
    assert record["git_commit"] == COMMIT
    assert record["config_hash"] == CONFIG_HASH["n4"]
    assert record["learn_hash"] == LEARN_HASH["n4"]


@pytest.mark.parametrize(
    ("plumbing", "extra"),
    [
        (False, ["--seeds", "3700..3711"]),  # the real block is not an option
        (False, ["--threads", "0"]),
        (True, ["--seeds", "3700..3711"]),
        (True, ["--seeds", "1900..1911"]),
        (True, ["--seeds", "1600..1609"]),  # fewer than 11 seeds give no bound
        (True, ["--seeds", "junk"]),
    ],
)
def test_run_refuses_bad_input(tmp_path, plumbing, extra):
    world = build(tmp_path, plumbing=plumbing, run=False)
    assert world.main(*world.run_argv(), *extra) == 2
    assert world.runner.commands == [] and not (tmp_path / "run").exists()


def test_run_plumbing_needs_seeds_and_every_run_needs_its_files(tmp_path):
    world = build(tmp_path, plumbing=True, run=False)
    argv = world.run_argv()
    at = argv.index("--seeds")
    del argv[at : at + 2]
    assert world.main(*argv) == 2
    (world.learn / "episodes.jsonl").unlink()
    assert world.main(*world.run_argv()) == 2
    assert world.runner.commands == []


def test_run_refuses_an_existing_output_and_a_dirty_build(tmp_path):
    world = build(tmp_path, run=False)
    (tmp_path / "there").mkdir()
    assert world.main(*world.run_argv(tmp_path / "there")) == 2
    assert world.runner.commands == []
    world.runner.commit = COMMIT + "-dirty"
    assert world.main(*world.run_argv()) == 2
    assert world.runner.runs == [] and not (tmp_path / "run").exists()


def test_run_refuses_another_build_than_the_learning_runs_before_any_seed(tmp_path, capsys):
    world = build(tmp_path, run=False)
    world.runner.commit = "f" * 40
    assert world.main(*world.run_argv()) == 2
    assert "not the learning run's build" in capsys.readouterr().err
    assert world.runner.runs == [] and not (tmp_path / "run").exists()


def test_run_stops_at_the_first_failed_run(tmp_path):
    world = build(tmp_path, run=False)
    world.runner.fail = "frozen"
    assert world.main(*world.run_argv()) == 2
    assert len(world.runner.runs) == 2


# --------------------------------------------------------------------------------------
# analyze
# --------------------------------------------------------------------------------------


def test_a_read_run_reports_checks_3_and_3b_and_gates_nothing(good):
    _, out, code = good
    assert code == 0
    report, integrity = load(out, "report"), load(out, "integrity")
    assert not report["void"] and report["held_for_advisor"] == []
    ids = [(i["id"], i["config"]) for i in integrity["items"]]
    for found in (
        ("LEARNING", "n4"), ("DEVIATIONS", "n4 frozen"), ("DEVIATIONS", "n4 joint"),
        ("TIE", "n4 evaluate"), ("OUTPUT", "n4 evaluate"), ("MK4", "n4 evaluate"),
        ("DIVERGED", "n4 evaluate"), ("LOOK", "n4"),
    ):  # fmt: skip
        assert found in ids
    assert all(i["status"] == "pass" for i in integrity["items"])
    # 4c's LOOK level: alpha = 0.05 / 4 two-sided
    assert one(integrity, "LOOK")["level"] == pytest.approx(pm.bonferroni_level(4))
    assert not [i for i in report["items"] if i["id"] in ("FF-BR", "CCE-4", "TOO-GOOD")]
    for id_ in ("CHECK3", "CHECK3B"):
        item = one(report, id_)
        assert not item["gated"] and item["status"] == "info"
        assert item["detail"]["reading"] == "supports" and len(item["detail"]["pairs"]) == 48
        assert item["detail"]["discriminating"] is False
    assert report["delta"] == 5_000.0


def test_the_report_says_at_the_top_what_it_is_not(good):
    _, out, _ = good
    text = (out / "report.md").read_text(encoding="utf-8")
    top = text[: text.index("| ")]
    for phrase in (
        "reported, not gated",
        "conditional on one learning run",
        "No claim of a Nash equilibrium is made",
    ):
        assert phrase in top
    assert "PLUMBING" not in text
    for id_, source in (("CHECK3", "frozen"), ("CHECK3B", "joint")):
        line = next(x for x in top.splitlines() if x.startswith(f"- {id_} ({source}):"))
        assert c4e.NOT_DISCRIMINATING in line and "largest bound" in line
        assert "not in a gated family" in line
        assert "without the concentrated-play rule: supports" in line
        # ADR-012: each seat's bound, D and the ratio of the bound to its mean payoff
        for seat in one(load(out, "report"), id_)["detail"]["seats"]:
            assert (
                f"seat {seat['seat']} (bound {seat['epsilon_upper']:.6g}, D {seat['D']:.6g}, "
                f"mean payoff {seat['mean_payoff']:.6g}, bound/mean payoff {seat['ratio']:.6g})"
            ) in line
    assert "delta = 5,000 is kept for comparability only" in top


def test_the_concentrated_play_bound_is_from_this_runs_s_and_shown_beside(tmp_path):
    def one_episode(pop, source, seed, line):
        if source == "joint":
            line["source_episode"], line["profile"] = 0, episode_profiles("n4")[0]

    world = build(tmp_path, tweaks={"dev_line": one_episode})
    out = tmp_path / "out"
    assert world.analyze(out) == 0
    detail = one(load(out, "report"), "CHECK3B")["detail"]
    assert detail["concentrated"] and detail["reading"] != detail["reading_without_the_rule"]
    assert all(x["payoff_bound"] == 1_000.0 for x in detail["concentrated"])  # S of the run
    line = next(
        x for x in (out / "report.md").read_text(encoding="utf-8").splitlines()
        if x.startswith("- CHECK3B (joint):")
    )  # fmt: skip
    assert f"without the concentrated-play rule: {detail['reading_without_the_rule']}" in line


def against(pop, source, seed, line):
    for learner in line["learners"]:
        learner["edge"][11] += 1_000_000.0


def test_a_bad_reading_does_not_change_the_exit_code(tmp_path):
    world = build(tmp_path, tweaks={"dev_line": against})
    out = tmp_path / "out"
    assert world.analyze(out) == 0
    assert one(load(out, "report"), "CHECK3")["detail"]["reading"] == "against"
    assert "- CHECK3 (frozen): against;" in (out / "report.md").read_text(encoding="utf-8")


def test_a_void_run_exits_1_with_every_reading_marked(tmp_path):
    def halted(pop, source, seed, line):
        if source == "joint" and seed == BLOCK[0]:
            line["conserved"] = False

    world = build(tmp_path, tweaks={"dev_line": halted})
    out = tmp_path / "out"
    assert world.analyze(out) == 1
    report = load(out, "report")
    assert report["void"]
    for id_ in ("CHECK3", "CHECK3B"):
        assert one(report, id_)["note"].startswith("VOID attempt")
    assert c4e.CLAIM_VOID in (out / "report.md").read_text(encoding="utf-8")


def look_flag() -> dict:
    """4c's leak on the n1 dealer (agent 5), which is n4's first learner too."""
    leak = leak_tweaks()["eval_seed"]
    return {"eval_seed": lambda pop, *a: leak("n1" if pop == "n4" else pop, *a)}


def test_a_look_flag_holds_until_released(tmp_path, capsys, monkeypatch):
    world = build(tmp_path, tweaks=look_flag())
    held, out = tmp_path / "held", tmp_path / "out"
    with monkeypatch.context() as patch:
        patch.setattr(c4e, "gains_item", lambda *a, **k: pytest.fail("read in a held run"))
        assert world.analyze(held) == 3
    assert sorted(p.name for p in held.iterdir()) == ["integrity.json", "integrity.md"]
    assert load(held, "integrity")["held_for_advisor"] == ["LOOK n4"]
    text = capsys.readouterr().out
    assert "HELD" in text and "CHECK" not in text

    assert world.analyze(out, "--release", "review 1", "--held-run", str(held)) == 0
    report = load(out, "report")
    assert report["release"] == "review 1" and report["held_for_advisor"] == ["LOOK n4"]
    assert f"{c4e.LOOK_RELEASED} (released: review 1)" in (out / "report.md").read_text(
        encoding="utf-8"
    )


@pytest.mark.parametrize(
    "extra",
    [
        ["--release", "review 1"],
        ["--held-run", "nowhere"],
        ["--release", " ", "--held-run", "nowhere"],
        ["--release", "review 1", "--held-run", "nowhere"],
    ],
)
def test_a_release_needs_a_reason_and_a_held_run(good, tmp_path, extra):
    world, _, _ = good
    assert world.analyze(tmp_path / "out", *extra) == 2


def test_analyze_refuses_bad_input(good, tmp_path):
    world, out, _ = good
    assert world.analyze(out) == 2  # the output exists
    argv = world.analyze_argv(tmp_path / "a")
    assert world.main(*argv, "--plumbing") == 2  # not a plumbing run
    wrong = pk.main(argv, settings=world.settings, episodes=EPISODES + 1)
    assert wrong == 2
    code = world.repo / "python" / "analysis.py"
    code.write_text("x = 2\n", encoding="utf-8")
    try:
        assert world.main(*argv) == 2  # uncommitted analysis code
    finally:
        code.write_text("x = 1\n", encoding="utf-8", newline="\n")
    assert not (tmp_path / "a").exists()


def test_a_defect_exits_4(good, tmp_path, monkeypatch):
    world, _, _ = good

    def boom(*_a, **_k):
        raise RuntimeError("a payoff: 123")

    with monkeypatch.context() as patch:
        patch.setattr(c4e, "gains_item", boom)
        assert world.analyze(tmp_path / "a") == 4
    monkeypatch.setattr(ld, "load_attempt", boom)
    assert world.analyze(tmp_path / "b") == 4


def test_plumbing_runs_end_to_end_and_is_marked(tmp_path):
    world = build(tmp_path, plumbing=True)
    out = tmp_path / "out"
    assert world.analyze(out) == 0
    for name in ("integrity", "report"):
        assert "PLUMBING RUN: not a result" in (out / f"{name}.md").read_text(encoding="utf-8")
        assert load(out, name)["plumbing"] is True
    report = load(out, "report")
    one(report, "CHECK3")
    one(report, "CHECK3B")
    assert not [i for i in report["items"] if i["id"] == "LEARNING"]
