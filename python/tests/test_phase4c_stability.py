"""Tests for equilibrium_analysis.phase4c_stability with a fake runner.

The launcher is replaced by a function that fabricates what the runner writes (plain mode with
--log full, and the plumbing learn mode), so no simulation runs and seed numbers only name files.
Payoff files are written as junk: the module must never parse them.
"""

from __future__ import annotations

import dataclasses
import json
import math
import subprocess
from pathlib import Path

import pytest

from equilibrium_analysis import phase2_sanity as ps
from equilibrium_analysis import phase4c_configs as cfg4c
from equilibrium_analysis import phase4c_load as ld
from equilibrium_analysis import phase4c_stability as st

STEPS = 5
SEEDS = (1_620, 1_621)
COMMIT = "0123456789abcdef0123456789abcdef01234567"
POPS = ("FF", "N4", "N2", "N1")
SEATS = {"FF": [4], "N4": [4, 5, 6, 7], "N2": [4, 5], "N1": [4]}
CSVS = ("market.csv", "agents.csv", "trades.csv", "parents.csv")
REAL_LIKE = st.Settings(seeds=SEEDS, episodes=3, steps=STEPS, chunk=2, committed=False)


def config_dir(root: Path, steps: int = STEPS) -> Path:
    out = root / "configs"
    out.mkdir(parents=True)
    for name, cfg in cfg4c.configs().items():
        cfg["run"]["steps"] = steps
        (out / f"{name}.json").write_text(json.dumps(cfg), encoding="utf-8")
    return out


def runner_file(root: Path, build: str = "gcc-release") -> Path:
    path = root / "build" / build / "runner"
    path.parent.mkdir(parents=True)
    path.write_bytes(b"not a real binary")
    return path


class Fake:
    """The launcher. ``seed_tweak(pop, k, seed, files)`` edits one run's run_meta and market
    rows before they are written; ``learn_tweak(pop, doc)`` edits plumbing.json."""

    def __init__(self, *, seed_tweak=None, learn_tweak=None, codes=None):
        self.calls: list[list[str]] = []
        self.learn_files: dict[str, dict] = {}
        self.seed_tweak = seed_tweak
        self.learn_tweak = learn_tweak
        self.codes = codes or {}  # "learn" or "plain" -> exit code of every such call

    def __call__(self, cmd: list[str]) -> tuple[int, str, str]:
        self.calls.append(cmd)
        flags = {cmd[i]: cmd[i + 1] for i in range(1, len(cmd) - 1) if cmd[i].startswith("--")}
        config = json.loads(Path(flags["--config"]).read_text(encoding="utf-8"))
        out = Path(flags["--out"])
        if flags.get("--mode") == "learn":
            assert "--plumbing" in cmd
            self._learn(flags, config, out)
            return self.codes.get("learn", 0), "", ""
        self._plain(flags, config, out)
        return self.codes.get("plain", 0), "", "stderr text"

    def _plain(self, flags, config, out: Path) -> None:
        assert flags["--log"] == "full"
        steps = int(flags["--steps"])
        pop, k = Path(flags["--config"]).stem.split("_k")
        first, last = (int(x) for x in flags["--seeds"].split(".."))
        out.mkdir(parents=True)
        (out / "summary.csv").write_text("junk payoffs\n", encoding="utf-8")
        for seed in range(first, last + 1):
            directory = out / f"seed_{seed}"
            directory.mkdir()
            dealers = [
                {
                    "seat_index": i,
                    "agent_id": i + 1,
                    "builder_violations": 0,
                    "estimators_consistent": True,
                    "kappa_q95": 0.5,
                    "raw_markout_mean_after_burnin": 1.5,
                }
                for i, seat in enumerate(config["seats"])
                if seat["type"] == "competitive_dealer"
            ]
            meta = {
                "seed": seed,
                "steps_requested": steps,
                "steps_completed": steps,
                "status": "running",
                "config": config,
                "config_hash": "x",
                "git_commit": COMMIT,
                "seats": [],
                "stats": {k_: 0 for k_ in ps.STAT_KEYS},
                "dealers": dealers,
            }
            row = {name: "0" for name in ps.MARKET_HEADER}
            row |= {"fundamental": "10000.5", "reference_price": "10002.5", "regime": "quiet"}
            files = {"meta": meta, "market": [dict(row, step=str(t + 1)) for t in range(steps)]}
            if self.seed_tweak:
                self.seed_tweak(pop, int(k), seed, files)
            if files["meta"] is not None:
                (directory / "run_meta.json").write_text(json.dumps(files["meta"]), "utf-8")
            lines = [",".join(ps.MARKET_HEADER)]
            lines += [",".join(r[n] for n in ps.MARKET_HEADER) for r in files["market"]]
            (directory / "market.csv").write_text("\n".join(lines) + "\n", encoding="utf-8")
            for name in CSVS[1:]:
                (directory / name).write_text("junk payoffs\n", encoding="utf-8")

    def _learn(self, flags, config, out: Path) -> None:
        pop = Path(flags["--config"]).stem
        learn = json.loads(Path(flags["--learn"]).read_text(encoding="utf-8"))
        self.learn_files[pop] = learn
        episodes = int(flags["--episodes"])
        out.mkdir(parents=True)
        doc = {
            "learning_seats": learn["learning_seats"],
            "episodes_requested": episodes,
            "git_commit": COMMIT,
            "complete": True,
            "episodes_run": episodes,
            "voided_episodes": 0,
            "reproduce_failures": 0,
            "diverged_runs": 0,
            "integrity": {"maker_marketable": 0, "rejected_orders": 0, "rejected_cancels": 0},
            "conserved": True,
            "seeds": [learn["first_episode_seed"] + e for e in range(episodes)],
            "profiles": [],
        }
        if self.learn_tweak:
            doc = self.learn_tweak(pop, doc)
        if doc is not None:
            text = doc if isinstance(doc, str) else json.dumps(doc)
            (out / "plumbing.json").write_text(text, encoding="utf-8")


def run(tmp_path: Path, fake: Fake, *, settings=REAL_LIKE, extra=(), runner=None, configs=None):
    runner = runner or runner_file(tmp_path)
    configs = configs or config_dir(tmp_path)
    out = tmp_path / "out"
    argv = ["--runner", str(runner), "--configs", str(configs), "--out", str(out)]
    code = st.main([*argv, "--jobs", "3", *extra], settings=settings, launcher=fake)
    return code, out


def report(out: Path) -> dict:
    return json.loads((out / "stability.json").read_text(encoding="utf-8"))


def limits_failed(doc: dict) -> set[str]:
    return {name for name, row in doc["limits"].items() if row["failures"]}


# --------------------------------------------------------------------------------------
# What the thresholds file fixes
# --------------------------------------------------------------------------------------


def test_the_real_settings_are_the_thresholds_files():
    real = st.REAL
    assert real.seeds == (1_620, 1_699) and real.steps == 10_000 and not real.small
    assert real.strategies == tuple(range(12)) and real.populations == POPS
    assert real.episodes == 50
    assert st.LEARN_FIRST_SEED == 1_950 and st.LEARNING_SEED == 1_001
    assert (st.ETA, st.ESTIMATOR, st.SCALE) == (0.0, "pnl_fund", 1e6)
    assert (st.KAPPA_FACTOR, st.REPORT_GAP, st.MARKOUT_FLAG) == (1.10, 250.0, 20.0)


@pytest.mark.parametrize(
    "k, want",
    [
        (0, ("improve", 1.0, 0.0)),
        (1, ("improve", 1.0, 1.0)),
        (2, ("improve", 4.0, 0.0)),
        (4, ("join", 1.0, 0.0)),
        (11, ("behind", 4.0, 1.0)),
    ],
)
def test_every_dealer_seat_plays_strategy_k_by_the_index_rule(k, want):
    base = cfg4c.configs()["N4"]
    got = st.strategy_config(base, k)
    for before, after in zip(base["seats"], got["seats"], strict=True):
        if after["type"] != "competitive_dealer":
            assert after == before
            continue
        keys = ("placement", "skew_multiplier", "floor_multiplier")
        assert tuple(after[x] for x in keys) == want
        assert {x: y for x, y in after.items() if x not in keys} == {
            x: y for x, y in before.items() if x not in keys
        }


# --------------------------------------------------------------------------------------
# A clean run
# --------------------------------------------------------------------------------------


def test_a_clean_run_passes(tmp_path, capsys):
    fake = Fake()
    code, out = run(tmp_path, fake)
    assert code == 0, capsys.readouterr()
    doc = report(out)
    assert doc["verdict"] == "PASS" and doc["test"] == "THE TEST"
    assert doc["git_commit"] == COMMIT
    assert doc["part1"]["runs_expected"] == doc["part1"]["runs_read"] == 4 * 12 * 2
    assert set(doc["limits"]) == {"ST-VIOL", "ST-EST", "ST-GAP", "ST-KAPPA", "ST-LEARN", "ST-RUN"}
    assert not limits_failed(doc)
    assert "Verdict: PASS" in (out / "stability.md").read_text(encoding="utf-8")
    plain = [c for c in fake.calls if "--mode" not in c]
    assert len(plain) == 4 * 12
    assert all(c[c.index("--seeds") + 1] == "1620..1621" for c in plain)
    learn = [c for c in fake.calls if "--mode" in c]
    assert [c[c.index("--episodes") + 1] for c in learn] == ["3"] * 4
    assert all(c[c.index("--threads") + 1] == "3" for c in learn)
    for pop in POPS:
        assert fake.learn_files[pop] == {
            "learning_seats": SEATS[pop],
            "learning_seed": 1_001,
            "first_episode_seed": 1_950,
            "estimator": "pnl_fund",
            "eta": 0.0,
            "scale": 1e6,
        }


def test_the_csvs_of_a_read_seed_are_deleted_and_nothing_else(tmp_path):
    bystander = tmp_path / "seed_1620" / "market.csv"
    bystander.parent.mkdir()
    bystander.write_text("mine", encoding="utf-8")
    code, out = run(tmp_path, Fake())
    assert code == 0
    for name in CSVS:
        assert not list(out.rglob(name)), name
    assert len(list((out / "part1").rglob("run_meta.json"))) == 4 * 12 * 2
    assert bystander.read_text(encoding="utf-8") == "mine"


def test_the_csvs_of_a_seed_that_fails_a_limit_are_kept(tmp_path):
    fake = Fake(seed_tweak=one_run(gap(1_000.5), "N4", 6, 1_621))
    code, out = run(tmp_path, fake)
    assert code == 1
    part = out / "part1" / "N4" / "k06" / "part_0"
    assert (part / "seed_1621" / "market.csv").is_file()
    assert not (part / "seed_1620" / "market.csv").exists()


def test_a_config_that_is_not_the_generated_one_is_refused(tmp_path, capsys):
    configs = config_dir(tmp_path / "other")
    doc = json.loads((configs / "N1.json").read_text(encoding="utf-8"))
    doc["seats"][4]["sigma_half_life_steps"] = 100.0
    (configs / "N1.json").write_text(json.dumps(doc), encoding="utf-8")
    fake = Fake()
    assert_refused(tmp_path, fake, capsys, "phase4c_configs", configs=configs)
    assert fake.calls == []


def test_configs_must_be_committed_and_unmodified(tmp_path):
    def git(*args):
        subprocess.run(["git", "-C", str(tmp_path), *args], check=True, capture_output=True)

    git("init", "-q")
    path = tmp_path / "N1.json"
    path.write_text("{}", encoding="utf-8")
    assert ld.uncommitted(tmp_path, "N1.json") == "is not committed"
    git("add", "N1.json")
    git("-c", "user.name=t", "-c", "user.email=t@example.com", "commit", "-q", "-m", "x")
    assert ld.uncommitted(tmp_path, "N1.json") is None
    path.write_text("{ }", encoding="utf-8")
    assert ld.uncommitted(tmp_path, "N1.json") == "has uncommitted changes"


def test_the_real_test_refuses_uncommitted_configs(tmp_path, capsys):
    settings = dataclasses.replace(REAL_LIKE, committed=True)
    fake = Fake()
    assert_refused(tmp_path, fake, capsys, "committed", settings=settings)
    assert fake.calls == []


def test_the_csvs_of_an_unreadable_seed_are_kept(tmp_path):
    def junk(pop, k, seed, files):
        if (pop, k, seed) == ("N2", 3, 1_621):
            files["meta"] = None

    code, out = run(tmp_path, Fake(seed_tweak=junk))
    assert code == 1
    assert len(list(out.rglob("market.csv"))) == 1


# --------------------------------------------------------------------------------------
# The limits
# --------------------------------------------------------------------------------------


def one_run(edit, pop_="N4", k_=6, seed_=1_621):
    """Apply ``edit(files)`` to one run; strategy 6 is join, s = 4, f = 0."""

    def fn(pop, k, seed, files):
        if (pop, k, seed) == (pop_, k_, seed_):
            edit(files)

    return fn


def dealer(key, value):
    return lambda files: files["meta"]["dealers"][-1].__setitem__(key, value)


def meta(key, value):
    return lambda files: files["meta"].__setitem__(key, value)


def gap(ticks):
    return lambda files: files["market"][2].__setitem__("reference_price", str(10_000.5 + ticks))


RUN_FAILURES = {
    "builder violation": (dealer("builder_violations", 1), "ST-VIOL"),
    "estimator": (dealer("estimators_consistent", False), "ST-EST"),
    "gap": (gap(1_000.5), "ST-GAP"),
    "gap below V": (gap(-1_001.0), "ST-GAP"),
    "gap not finite": (gap(math.nan), "ST-GAP"),
    "kappa s4": (dealer("kappa_q95", 4.41), "ST-KAPPA"),
    "kappa not finite": (dealer("kappa_q95", None), "ST-KAPPA"),
    "halted": (meta("status", "ledger_overflow"), "ST-RUN"),
    "short run": (meta("steps_completed", STEPS - 1), "ST-RUN"),
    "short market": (lambda f: f["market"].pop(), "ST-RUN"),
    "empty market": (lambda f: f["market"].clear(), "ST-RUN"),
    "unreadable market": (
        lambda f: f["market"][0].__setitem__("fundamental", "junk"),
        "ST-RUN",
    ),
    "no run_meta": (lambda f: f.__setitem__("meta", None), "ST-RUN"),
    "no dealers": (lambda f: f["meta"].pop("dealers"), "ST-RUN"),
    "a dealer missing": (lambda f: f["meta"]["dealers"].pop(), "ST-RUN"),
    "no kappa": (lambda f: f["meta"]["dealers"][0].pop("kappa_q95"), "ST-RUN"),
    "no markout key": (
        lambda f: f["meta"]["dealers"][0].pop("raw_markout_mean_after_burnin"),
        "ST-RUN",
    ),
    "violations not a count": (dealer("builder_violations", None), "ST-RUN"),
    "wrong seed": (meta("seed", 1_600), "ST-RUN"),
}  # fmt: skip


@pytest.mark.parametrize("name", list(RUN_FAILURES))
def test_one_bad_run_fails_the_test(tmp_path, name):
    edit, limit = RUN_FAILURES[name]
    code, out = run(tmp_path, Fake(seed_tweak=one_run(edit)))
    assert code == 1, name
    doc = report(out)
    assert doc["verdict"] == "FAIL"
    assert limits_failed(doc) == {limit}, doc["failures"]
    assert any("N4 k06" in x["where"] for x in doc["failures"])


def test_the_limits_are_inclusive(tmp_path):
    def edges(pop, k, seed, files):
        s = 4 if (k // 2) % 2 else 1
        for d in files["meta"]["dealers"]:
            d["kappa_q95"] = 1.10 * s
        gap(1_000.0)(files)

    code, out = run(tmp_path, Fake(seed_tweak=edges))
    assert code == 0, report(out)["failures"]


def test_kappa_at_s1_is_limited_to_1_1(tmp_path):
    code, out = run(tmp_path, Fake(seed_tweak=one_run(dealer("kappa_q95", 1.11), k_=5)))
    assert code == 1 and limits_failed(report(out)) == {"ST-KAPPA"}


def test_a_runner_that_exits_non_zero_fails_the_test(tmp_path):
    code, out = run(tmp_path, Fake(codes={"plain": 3}))
    assert code == 1
    doc = report(out)
    assert limits_failed(doc) == {"ST-RUN"} and "exit 3" in doc["failures"][0]["message"]


def test_a_runner_that_cannot_be_started_fails_and_does_not_crash(tmp_path):
    def broken(_cmd):
        raise OSError("cannot start")

    code, out = run(tmp_path, broken)
    assert code == 1
    assert limits_failed(report(out)) == {"ST-RUN", "ST-LEARN"}


def put(key, value):
    def fn(pop, doc):
        if pop == "N2":
            doc[key] = value
        return doc

    return fn


def drop(key):
    def fn(pop, doc):
        if pop == "N2":
            del doc[key]
        return doc

    return fn


def replaced(value):
    def fn(pop, doc):
        return value if pop == "N2" else doc

    return fn


LEARN_FAILURES = {
    "diverged": put("diverged_runs", 1),
    "no diverged_runs": drop("diverged_runs"),
    "diverged_runs not a count": put("diverged_runs", False),
    "incomplete": put("complete", False),
    "49 of 50": put("episodes_run", 2),
    "fewer requested": put("episodes_requested", 2),
    "voided": put("voided_episodes", 1),
    "reproduce": put("reproduce_failures", 1),
    "integrity": put("integrity", {"maker_marketable": 0, "rejected_orders": 1,
                                   "rejected_cancels": 0}),
    "integrity incomplete": put("integrity", {"maker_marketable": 0}),
    "not conserved": put("conserved", False),
    "other seeds": put("seeds", [1_960, 1_961, 1_962]),
    "other seats": put("learning_seats", [4]),
    "no file": replaced(None),
    "not JSON": replaced("{"),
    "not an object": replaced("[]"),
}  # fmt: skip


@pytest.mark.parametrize("name", list(LEARN_FAILURES))
def test_a_bad_learning_run_fails_the_test(tmp_path, name):
    code, out = run(tmp_path, Fake(learn_tweak=LEARN_FAILURES[name]))
    assert code == 1, name
    doc = report(out)
    assert limits_failed(doc) == {"ST-LEARN"}
    assert all("N2" in x["where"] for x in doc["failures"])
    assert doc["part2"]["N2"]["status"] == "FAIL" and doc["part2"]["N4"]["status"] == "ok"


def test_a_learning_exit_code_fails_the_test(tmp_path):
    code, out = run(tmp_path, Fake(codes={"learn": 4}))
    assert code == 1
    assert "exit 4" in report(out)["failures"][0]["message"]


# --------------------------------------------------------------------------------------
# The reported items
# --------------------------------------------------------------------------------------


def test_the_reported_items_and_the_markout_flag(tmp_path, capsys):
    def tweak(pop, k, seed, files):
        if (pop, k, seed) == ("N4", 6, 1_621):  # s = 4
            gap(300.0)(files)
            files["meta"]["dealers"][1]["kappa_q95"] = 4.0
        if (pop, seed) == ("N2", 1_620) and k == 7:  # f = 1
            files["meta"]["dealers"][0]["raw_markout_mean_after_burnin"] = 20.5
            files["meta"]["dealers"][1]["raw_markout_mean_after_burnin"] = 20.0
        if (pop, seed) == ("N1", 1_620) and k == 6:  # f = 0: never flagged
            files["meta"]["dealers"][0]["raw_markout_mean_after_burnin"] = 99.0
        if (pop, seed) == ("FF", 1_620) and k == 7:
            files["meta"]["dealers"][0]["raw_markout_mean_after_burnin"] = None

    code, out = run(tmp_path, Fake(seed_tweak=tweak))
    assert code == 0  # the flag does not fail the test
    doc = report(out)
    cells = {(x["population"], x["s"]): x for x in doc["reported"]["by_population_s"]}
    assert len(cells) == 8
    assert cells["N4", 4]["largest_gap"] == 300.0
    assert cells["N4", 4]["runs_gap_above_250"] == 1
    assert cells["N4", 4]["largest_kappa_q95_over_s"] == 1.0
    assert cells["N4", 4]["runs"] == 6 * 2
    assert cells["N4", 1]["largest_gap"] == 2.0 and cells["N4", 1]["runs_gap_above_250"] == 0
    assert doc["reported"]["markout_flags"] == [
        {"population": "N2", "k": 7, "seed": 1_620, "seat": 4, "value": 20.5}
    ]
    largest = {(x["population"], x["seat"]): x["largest"] for x in doc["reported"]["markout_f1"]}
    assert largest["N2", 4] == 20.5 and largest["N1", 4] == 1.5 and len(largest) == 8
    text = capsys.readouterr().out
    assert "advisor" in text and "advisor" in (out / "stability.md").read_text(encoding="utf-8")


def test_a_gap_that_is_not_finite_is_reported(tmp_path):
    code, out = run(tmp_path, Fake(seed_tweak=one_run(gap(math.inf))))
    assert code == 1
    doc = report(out)
    cells = {(x["population"], x["s"]): x for x in doc["reported"]["by_population_s"]}
    assert cells["N4", 4]["largest_gap"] == "inf"


# --------------------------------------------------------------------------------------
# Refusals
# --------------------------------------------------------------------------------------


def assert_refused(tmp_path, fake, capsys, word, **kw):
    code, out = run(tmp_path, fake, **kw)
    assert code == 2
    assert not (out / "stability.json").exists()
    err = capsys.readouterr().err
    assert err.startswith("refused: ") and word in err, err


def test_a_dirty_build_is_refused(tmp_path, capsys):
    def dirty(pop, k, seed, files):
        files["meta"]["git_commit"] = COMMIT + "-dirty"

    assert_refused(tmp_path, Fake(seed_tweak=dirty), capsys, "dirty")


def test_a_second_commit_is_refused(tmp_path, capsys):
    other = one_run(meta("git_commit", "f" * 40))
    assert_refused(tmp_path, Fake(seed_tweak=other), capsys, "different git_commit")


def test_another_commit_in_the_learning_runs_is_refused(tmp_path, capsys):
    fake = Fake(learn_tweak=put("git_commit", "f" * 40))
    assert_refused(tmp_path, fake, capsys, "different git_commit")


def test_a_runner_that_changes_during_the_test_is_refused(tmp_path, capsys):
    runner = runner_file(tmp_path)

    def rebuild(pop, doc):
        runner.write_bytes(b"another build")
        return doc

    assert_refused(tmp_path, Fake(learn_tweak=rebuild), capsys, "changed", runner=runner)


def test_a_build_that_is_not_gcc_release_is_refused(tmp_path, capsys):
    fake = Fake()
    assert_refused(tmp_path, fake, capsys, "gcc-release", runner=runner_file(tmp_path, "msvc"))
    assert not fake.calls


def test_an_existing_output_directory_is_refused(tmp_path, capsys):
    (tmp_path / "out").mkdir()
    fake = Fake()
    assert_refused(tmp_path, fake, capsys, "exists")
    assert not fake.calls and not list((tmp_path / "out").iterdir())


@pytest.mark.parametrize("state", ["no runner", "no config", "wrong steps", "wrong seats"])
def test_bad_inputs_are_refused_before_anything_runs(tmp_path, capsys, state):
    runner = runner_file(tmp_path)
    configs = config_dir(tmp_path, steps=STEPS + 1 if state == "wrong steps" else STEPS)
    if state == "no runner":
        runner.unlink()
    elif state == "no config":
        (configs / "N2.json").unlink()
    elif state == "wrong seats":
        (configs / "N2.json").write_bytes((configs / "N1.json").read_bytes())
    fake = Fake()
    assert_refused(tmp_path, fake, capsys, "", runner=runner, configs=configs)
    assert not fake.calls and not (tmp_path / "out").exists()


# --------------------------------------------------------------------------------------
# The small run
# --------------------------------------------------------------------------------------


SMALL = ["--small-seeds", "1600..1601", "--small-populations", "FF", "N2",
         "--small-strategies", "0", "5", "--small-steps", str(STEPS)]  # fmt: skip


def small_run(tmp_path, fake, extra=SMALL):
    runner = runner_file(tmp_path, "any")
    return run(tmp_path, fake, settings=st.REAL, extra=extra, runner=runner)


def test_a_small_run_is_marked_and_never_passes(tmp_path, capsys):
    fake = Fake()
    code, out = small_run(tmp_path, fake)
    assert code == 1
    doc = report(out)
    assert doc["test"] == "NOT THE TEST" and doc["verdict"] == "NOT THE TEST"
    assert not limits_failed(doc) and doc["part1"]["runs_read"] == 2 * 2 * 2
    assert doc["part2"] == {}  # part 2 only on request
    assert all("--mode" not in c for c in fake.calls)
    markdown = (out / "stability.md").read_text(encoding="utf-8")
    assert "NOT THE TEST" in markdown
    cap = capsys.readouterr()
    for text in (markdown, (out / "stability.json").read_text(encoding="utf-8"), cap.out, cap.err):
        assert "PASS" not in text


def test_a_small_run_with_learning_and_a_failure_is_still_not_the_test(tmp_path):
    fake = Fake(learn_tweak=put("complete", False))
    code, out = small_run(tmp_path, fake, extra=[*SMALL, "--small-episodes", "2"])
    assert code == 1
    doc = report(out)
    assert doc["verdict"] == "NOT THE TEST" and limits_failed(doc) == {"ST-LEARN"}
    assert set(doc["part2"]) == {"FF", "N2"}


@pytest.mark.parametrize("seeds", ["1620..1621", "1619..1620", "1950..1951", "1..2"])
def test_a_small_run_uses_only_seeds_1600_to_1619(tmp_path, capsys, seeds):
    fake = Fake()
    code, out = small_run(tmp_path, fake, extra=["--small-seeds", seeds])
    assert code == 2 and not fake.calls and not out.exists()
    assert "1600" in capsys.readouterr().err


# --------------------------------------------------------------------------------------
# The light regime (ADR-012 Decision 2, step 4): 4c's limits on selective FF and N4
# --------------------------------------------------------------------------------------


LIGHT_SEEDS = (2_700, 2_701)
LIGHT_LIKE = dataclasses.replace(
    st.LIGHT, seeds=LIGHT_SEEDS, episodes=3, steps=STEPS, chunk=2, committed=False
)


def light_dir(root: Path, steps: int = STEPS) -> Path:
    out = root / "selective"
    out.mkdir(parents=True)
    for name, cfg in cfg4c.selective_configs().items():
        cfg["run"]["steps"] = steps
        (out / f"selective_{name}.json").write_text(json.dumps(cfg), encoding="utf-8")
    return out


def light_run(tmp_path, fake, *, settings=LIGHT_LIKE, extra=(), runner=None, configs=None):
    return run(
        tmp_path,
        fake,
        settings=settings,
        extra=["--regime", "light", *extra],
        runner=runner,
        configs=configs or light_dir(tmp_path),
    )


def test_the_light_settings_are_4cs_limits_on_the_light_block():
    light = st.LIGHT
    assert light.seeds == (2_700, 2_799) and light.populations == ("FF", "N4")
    assert light.regime == "light" and st.REAL.regime == "heavy"
    same = dataclasses.replace(
        light, seeds=st.REAL.seeds, populations=st.REAL.populations, regime="heavy"
    )
    assert same == st.REAL


def test_a_clean_light_run_passes(tmp_path, capsys):
    fake = Fake()
    fake_names = {"selective_FF": "FF", "selective_N4": "N4"}
    code, out = light_run(tmp_path, fake)
    assert code == 0, capsys.readouterr()
    doc = report(out)
    assert doc["verdict"] == "PASS" and doc["regime"] == "light"
    assert doc["part1"]["runs_expected"] == doc["part1"]["runs_read"] == 2 * 12 * 2
    assert set(doc["part2"]) == {"FF", "N4"}
    assert "light regime" in (out / "stability.md").read_text(encoding="utf-8").splitlines()[0]
    plain = [c for c in fake.calls if "--mode" not in c]
    assert len(plain) == 2 * 12
    assert all(c[c.index("--seeds") + 1] == "2700..2701" for c in plain)
    learn = [c for c in fake.calls if "--mode" in c]
    assert [Path(c[c.index("--config") + 1]).stem for c in learn] == list(fake_names)
    assert {fake_names[k]: v["first_episode_seed"] for k, v in fake.learn_files.items()} == {
        "FF": 1_950,
        "N4": 1_950,
    }


def test_the_light_test_refuses_heavy_configs(tmp_path, capsys):
    heavy = config_dir(tmp_path)
    for pop in ("FF", "N4"):
        (heavy / f"selective_{pop}.json").write_bytes((heavy / f"{pop}.json").read_bytes())
    fake = Fake()
    code, out = light_run(tmp_path, fake, configs=heavy)
    assert code == 2 and not fake.calls and not out.exists()
    assert "is not the FF config" in capsys.readouterr().err


@pytest.mark.parametrize("seeds", [(2_600, 2_601), (2_799, 2_800), (1_620, 1_621)])
def test_the_light_test_uses_its_block_only(tmp_path, capsys, seeds):
    fake = Fake()
    settings = dataclasses.replace(LIGHT_LIKE, seeds=seeds)
    code, out = light_run(tmp_path, fake, settings=settings)
    assert code == 2 and not fake.calls and not out.exists()
    assert "outside the allowed ranges" in capsys.readouterr().err


def test_a_light_small_run_uses_plumbing_seeds_and_light_populations(tmp_path, capsys):
    extra = ["--small-seeds", "1600..1601", "--small-strategies", "0", "--small-steps", str(STEPS)]
    fake = Fake()
    runner = runner_file(tmp_path, "any")
    code, out = light_run(tmp_path, fake, settings=st.LIGHT, extra=extra, runner=runner)
    assert code == 1 and report(out)["verdict"] == "NOT THE TEST"
    assert len(fake.calls) == 2  # FF and N4, one strategy


def test_a_light_small_run_refuses_another_population(tmp_path, capsys):
    fake = Fake()
    code, out = light_run(tmp_path, fake, extra=["--small-populations", "N2"])
    assert code == 2 and not fake.calls and not out.exists()
    assert "FF and N4" in capsys.readouterr().err


def test_the_regime_chooses_the_settings_and_configs(tmp_path, capsys):
    """Without settings (the command line), --regime light is the light test: it refuses the
    fake runner's path first, before reading anything."""
    runner = runner_file(tmp_path, "any")
    argv = ["--runner", str(runner), "--out", str(tmp_path / "out"), "--regime", "light"]
    assert st.main(argv, launcher=Fake()) == 2
    assert "gcc-release" in capsys.readouterr().err
    args = st._parser().parse_args(argv)
    assert args.configs is None
    assert st.default_configs("light").name == "phase6"
    assert st.default_configs("heavy").name == "phase4c"
