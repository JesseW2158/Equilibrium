"""Tests for equilibrium_analysis.phase4c_load and phase4c_eval on synthetic worlds (T = 40 steps).

Everything the runner would write is fabricated on disk in the formats of ``apps/runner``, so the
modules read real directories. The thresholds file lives in a temporary git repository. No
simulation runs here: seed numbers only name fabricated files.
"""

from __future__ import annotations

import csv
import dataclasses
import json
import shutil
import subprocess
from pathlib import Path

import numpy as np
import pytest
from test_phase3_sanity import MAKER, build_seed, informed, write_item
from test_phase4a_sanity import summary_rows, write_summary

from equilibrium_analysis import phase4c_eval as e
from equilibrium_analysis import phase4c_load as ld

T = 40
SEEDS = tuple(range(51_200, 51_204))
REHEARSAL_SEEDS = tuple(range(1_600, 1_604))
COMMIT = "0123456789abcdef0123456789abcdef01234567"
POPS = ("ff", "n4", "n2", "n1")
SEATS = {"ff": [4], "n4": [4, 5, 6, 7], "n2": [4, 5], "n1": [4]}
CONFIG_HASH = {p: f"cfg-{p}" for p in POPS}
LEARN_HASH = {p: f"lrn-{p}" for p in POPS}
THRESHOLDS_TEXT = "# thresholds (test)\ndelta = 5000\n"
MIX = [float(k + 1) / 78.0 for k in range(12)]


def dealer(quote_qty: int = 10) -> dict:
    return {"type": "competitive_dealer", "quote_qty": quote_qty}


def seats_config(pop: str) -> list[dict]:
    seats = [informed(0), informed(5), informed(20), MAKER]
    if pop == "ff":
        return [*seats, dealer(), MAKER, MAKER]
    return [*seats, *[dealer() for _ in SEATS[pop]]]


def git(repo: Path, *args: str) -> None:
    subprocess.run(
        ["git", "-C", str(repo), "-c", "user.name=t", "-c", "user.email=t@example.invalid",
         "-c", "core.autocrlf=false", "-c", "commit.gpgsign=false", *args],
        check=True, capture_output=True,
    )  # fmt: skip


def make_repo(root: Path, *, commit: bool = True) -> Path:
    repo = root / "repo"
    path = repo / ".10x" / "sanity" / "phase-4c-thresholds.md"
    path.parent.mkdir(parents=True)
    git(repo, "init", "-q")
    path.write_bytes(THRESHOLDS_TEXT.encode())
    (repo / "other.txt").write_text("x", encoding="utf-8")
    git(repo, "add", "other.txt" if not commit else ".")
    git(repo, "commit", "-q", "-m", "c")
    return repo


def settings(repo: Path, **over) -> ld.Settings:
    base = ld.Settings(
        steps=T,
        window=(11, T),
        blocks={"1": (SEEDS[0], SEEDS[-1]), "rerun": (51_400, 51_403)},
        n_resamples=200,
        min_eligible=3,
        repo=repo,
    )
    return dataclasses.replace(base, **over)


# --------------------------------------------------------------------------------------
# The world
# --------------------------------------------------------------------------------------


def payoffs(pop: str, source: str, seed: int, learners: int) -> np.ndarray:
    """[learner, 12]: small noisy payoffs, far inside delta."""
    rng = np.random.default_rng([seed, len(source), learners, len(pop)])
    return np.round(rng.normal(100.0, 20.0, size=(learners, 12)), 3)


def episode_profiles(pop: str) -> list[list[int]]:
    rng = np.random.default_rng(7)
    return [[int(x) for x in rng.integers(0, 12, size=len(SEATS[pop]))] for _ in range(10)]


def provenance(pop: str, synthetic: bool) -> dict:
    out = {
        "learning_seats": SEATS[pop],
        "config_hash": CONFIG_HASH[pop],
        "learn_hash": LEARN_HASH[pop],
        "learning_seed": 3,
        "scale": 1_000.0,
        "estimator": "edge",
        "episodes_requested": 10,
        "git_commit": "synthetic" if synthetic else COMMIT,
    }
    if synthetic:
        out["synthetic"] = True
    return out


def dump(path: Path, doc) -> None:
    path.write_text(json.dumps(doc), encoding="utf-8")


def write_learning(root: Path, pop: str, synthetic: bool, tweaks: dict) -> Path:
    d = root / f"{pop}_learn"
    d.mkdir(parents=True)
    n = len(SEATS[pop])
    profiles = episode_profiles(pop)
    lines = []
    for ep, profile in enumerate(profiles):
        lines.append(
            {
                "episode": ep,
                "seed": 60_000 + ep,
                "profile": profile,
                "u": payoffs(pop, "learn", ep, n).tolist(),
                "u_other": payoffs(pop, "other", ep, n).tolist(),
                "mixes": [[1 / 12] * 12] * n,
                "clips": {"evaluations": 12 * n, "clipped_high": 0, "clipped_low": 0},
                "integrity": {"maker_marketable": 0, "rejected_orders": 0, "rejected_cancels": 0},
                "conserved": True,
                "voided": False,
            }
        )
    final = {
        **provenance(pop, synthetic),
        "complete": True,
        "episodes_run": 10,
        "average_mixes": [MIX] * n,
        "played_frequencies": [[1 / 12] * 12] * n,
        "cumulative_regrets": [[0.0] * 12] * n,
        "clips": {"evaluations": 120 * n, "clipped_high": 0, "clipped_low": 0},
        "voided_episodes": 0,
        "reproduce_failures": 0,
    }
    clip = {
        "scale": 1_000.0,
        "evaluations": 120 * n,
        "clipped_high": 0,
        "clipped_low": 0,
        "clip_rate": 0.0,
        "max_abs_u": 200.0,
        "episodes_requested": 10,
        "episodes_run": 10,
        "voided_episodes": 0,
        "reproduce_failures": 0,
        "diverged_runs": 0,
        "integrity": {"maker_marketable": 0, "rejected_orders": 0, "rejected_cancels": 0},
        "conserved": True,
    }
    meta = {
        "mode": "learn",
        "git_commit": COMMIT,
        "config_hash": CONFIG_HASH[pop],
        "plumbing": False,
        "learn_hash": LEARN_HASH[pop],
    }
    header = provenance(pop, synthetic)
    for name, doc in (("final", final), ("clip", clip), ("learn_meta", meta)):
        if name in tweaks:
            tweaks[name](pop, doc)
    if "episodes" in tweaks:
        tweaks["episodes"](pop, header, lines)
    dump(d / "final.json", final)
    dump(d / "clip.json", clip)
    dump(d / "run_meta.json", meta)
    text = "".join(json.dumps(x) + "\n" for x in [header, *lines])
    (d / "episodes.jsonl").write_text(text, encoding="utf-8", newline="\n")
    return d


def make_eval_seed(pop: str, seed: int, k: int):
    """V steps up once at step 8, so only an early fill has a post-fill move (LOOK). Dealers buy
    near 9,998 and sell near 10,003; quotes fall as inventory rises."""
    V = np.where(np.arange(1, T + 1) >= 8, 10_004.0, 10_000.0)
    agents = [s + 1 for s in SEATS[pop]]
    trades = []
    for i, a in enumerate(agents):
        trades.append((12 + i, int(10_000 - 2 - (k % 2)), 10, "sell", a, 0))
        trades.append((30 + i, 10_003 + (k % 3), 5, "buy", a, 0))
    data, tr, parents = build_seed(
        seed,
        seats_config(pop),
        trades,
        T=T,
        V=V,
        ref=V + 1.0,
        bid=V - 2.0,
        ask=V + 2.0,
        opening=10_000.0,
        config_hash=f"seed-{pop}",
        commit=COMMIT,
    )
    data.meta["dealers"] = [
        {
            "seat_index": s,
            "agent_id": s + 1,
            "floor_violations": 0,
            "builder_violations": 0,
            "estimators_consistent": True,
            "raw_markout_mean_after_burnin": 1.0,
            "burnin_shares": 100.0,
            "fallback_share": 0.01,
        }
        for s in SEATS[pop]
    ]
    quotes = []
    for t in range(1, T + 1):
        for i, a in enumerate(agents):
            flip = -1 if (t + k) % 7 == 0 else 1
            quotes.append([t, a, 9_998 - flip * i, 10_002 - flip * i, i])
    return data, tr, parents, quotes


def write_evaluate(
    root: Path, pop: str, seeds, input_hash: str, thresholds_hash, plumbing: bool, tweaks: dict
) -> Path:
    d = root / f"{pop}_evaluate"
    d.mkdir(parents=True)
    rows = []
    for k, seed in enumerate(seeds):
        data, tr, parents, quotes = make_eval_seed(pop, seed, k)
        if "eval_seed" in tweaks:
            tweaks["eval_seed"](pop, seed, data, tr, parents, quotes)
        rows += summary_rows(data, tr)
        sd = write_item(d, (data, tr, parents))
        with (sd / "quotes.csv").open("w", encoding="utf-8", newline="") as handle:
            writer = csv.writer(handle, lineterminator="\n")
            writer.writerow(["step", "agent", "bid", "ask", "inventory_before_act"])
            writer.writerows([["" if x is None else x for x in q] for q in quotes])
    if "rows" in tweaks:
        tweaks["rows"](pop, rows)
    write_summary(d, rows)
    meta = frozen_meta(pop, "evaluate", seeds, input_hash, thresholds_hash, plumbing)
    meta["log"] = "full"
    meta["diverged_runs"] = 0
    if "eval_meta" in tweaks:
        tweaks["eval_meta"](pop, meta)
    dump(d / "run_meta.json", meta)
    return d


def frozen_meta(pop, mode, seeds, input_hash, thresholds_hash, plumbing) -> dict:
    return {
        "mode": mode,
        "git_commit": COMMIT,
        "config_hash": CONFIG_HASH[pop],
        "plumbing": plumbing,
        "thresholds_hash": thresholds_hash,
        "input_hash": input_hash,
        "learn_hash": LEARN_HASH[pop],
        "learning_seats": SEATS[pop],
        "seeds": {"first": seeds[0], "last": seeds[-1]},
    }


def write_deviations(
    root: Path, pop: str, source: str, seeds, input_hash, thresholds_hash, plumbing, tweaks
) -> Path:
    d = root / f"{pop}_{source}"
    d.mkdir(parents=True)
    n = len(SEATS[pop])
    profiles = episode_profiles(pop)
    lines = []
    for i, seed in enumerate(seeds):
        if source == "joint":
            episode = (3 * i) % len(profiles)
            profile = profiles[episode]
        else:
            episode, profile = None, [(seed + j) % 12 for j in range(n)]
        u = payoffs(pop, source, seed, n)
        line = {
            "seed": seed,
            "profile": profile,
            "source_episode": episode,
            "seats": SEATS[pop],
            "halted": False,
            "played_reproduced": True,
            "conserved": True,
            "diverged_runs": 0,
            "integrity": {"maker_marketable": 0, "rejected_orders": 0, "rejected_cancels": 0},
            "learners": [
                {
                    "seat": SEATS[pop][j],
                    "edge": u[j].tolist(),
                    "pnl_fund": (u[j] + 1.0).tolist(),
                    "edge_eta_b": (u[j] - 5.0).tolist(),
                    "pnl_fund_eta_b": (u[j] - 4.0).tolist(),
                }
                for j in range(n)
            ],
        }
        if "dev_line" in tweaks:
            tweaks["dev_line"](pop, source, seed, line)
        lines.append(line)
    if "dev_lines" in tweaks:
        tweaks["dev_lines"](pop, source, lines)
    (d / "deviations.jsonl").write_text(
        "".join(json.dumps(x) + "\n" for x in lines), encoding="utf-8", newline="\n"
    )
    meta = frozen_meta(pop, "deviations", seeds, input_hash, thresholds_hash, plumbing)
    meta.update(source=source, eta=0.0, eta_b=63.4)
    meta["counts"] = {
        "halted": 0,
        "reproduce_failures": 0,
        "maker_marketable": 0,
        "rejected_orders": 0,
        "rejected_cancels": 0,
        "conservation_failures": 0,
        "diverged_runs": 0,
    }
    if "dev_meta" in tweaks:
        tweaks["dev_meta"](pop, source, meta)
    dump(d / "run_meta.json", meta)
    return d


@dataclasses.dataclass
class World:
    root: Path
    repo: Path
    rehearsal: bool
    seeds: tuple[int, ...]

    def argv(self, out: Path) -> list[str]:
        args = ["attempt", "--out", str(out)]
        for p in POPS:
            args += [f"--expect-{p}-config-hash", CONFIG_HASH[p]]
            args += [f"--expect-{p}-learn-hash", LEARN_HASH[p]]
            args += [f"--{p}-evaluate", str(self.root / f"{p}_evaluate")]
            args += [f"--{p}-frozen", str(self.root / f"{p}_frozen")]
            if p in ("n4", "n2"):
                args += [f"--{p}-joint", str(self.root / f"{p}_joint")]
            learn = self.root / f"{p}_learn"
            if self.rehearsal:
                args += [f"--{p}-mixes", str(learn / "final.json")]
                if p in ("n4", "n2"):
                    args += [f"--{p}-episodes", str(learn / "episodes.jsonl")]
            else:
                args += [f"--{p}-learn", str(learn)]
        if self.rehearsal:
            args.append("--rehearsal")
        return args

    def settings(self, **over) -> ld.Settings:
        return settings(self.repo, **over)


def build(root: Path, *, repo: Path | None = None, rehearsal: bool = False, tweaks=None) -> World:
    tweaks = tweaks or {}
    repo = repo or make_repo(root)
    seeds = REHEARSAL_SEEDS if rehearsal else SEEDS
    thresholds = repo / ".10x" / "sanity" / "phase-4c-thresholds.md"
    th = None if rehearsal else ld.fnv1a64(thresholds.read_bytes())
    w = root / "world"
    for p in POPS:
        learn = write_learning(w, p, rehearsal, tweaks)
        final_hash = ld.fnv1a64((learn / "final.json").read_bytes())
        episodes_hash = ld.fnv1a64((learn / "episodes.jsonl").read_bytes())
        write_evaluate(w, p, seeds, final_hash, th, rehearsal, tweaks)
        write_deviations(w, p, "frozen", seeds, final_hash, th, rehearsal, tweaks)
        if p in ("n4", "n2"):
            write_deviations(w, p, "joint", seeds, episodes_hash, th, rehearsal, tweaks)
    return World(w, repo, rehearsal, seeds)


@pytest.fixture(scope="module")
def good(tmp_path_factory):
    root = tmp_path_factory.mktemp("good")
    world = build(root)
    out = root / "out"
    code = e.main(world.argv(out), settings=world.settings())
    report = json.loads((out / "report.json").read_text(encoding="utf-8"))
    integrity = json.loads((out / "integrity.json").read_text(encoding="utf-8"))
    return world, code, report, integrity


def items(doc, id_, config=None):
    return [i for i in doc["items"] if i["id"] == id_ and (config is None or i["config"] == config)]


def one(doc, id_, config=None) -> dict:
    found = items(doc, id_, config)
    assert len(found) == 1, (id_, config, [(i["id"], i["config"]) for i in doc["items"]])
    return found[0]


def run(world: World, out: Path, **over) -> int:
    return e.main(world.argv(out), settings=world.settings(**over))


def report_of(out: Path) -> dict:
    return json.loads((out / "report.json").read_text(encoding="utf-8"))


# --------------------------------------------------------------------------------------
# Loading helpers
# --------------------------------------------------------------------------------------


def test_fnv1a64_known_vectors():
    assert ld.fnv1a64(b"") == "cbf29ce484222325"
    assert ld.fnv1a64(b"a") == "af63dc4c8601ec8c"
    assert ld.fnv1a64(b"foobar") == "85944171f73967e8"


# --------------------------------------------------------------------------------------
# The good world
# --------------------------------------------------------------------------------------


def test_the_good_world_passes_every_gated_item(good):
    _, code, report, integrity = good
    assert code == 0
    assert report["verdict"] == "PASS" and not report["void"]
    for id_ in ("FF-BR", "CCE-4", "CCE-2", "HS-4"):
        item = one(report, id_)
        assert item["gated"] and item["status"] == "pass", item
    assert "approximate CCE of the 12-strategy game" in report["claim"]
    assert len(report["thresholds_sha256"]) == 64
    assert report["delta"] == 5_000.0
    assert report["delta_note"] == (
        "delta = 5,000 was confirmed by the user on 2026-12-23, before any pilot or learning run"
    )
    assert all(i["status"] == "pass" for i in integrity["items"] if i["gated"])
    assert integrity["held_for_advisor"] == []


def test_the_reported_items_are_there(good):
    _, _, report, _ = good
    for pop in ("ff", "n4", "n2", "n1"):
        for id_ in ("ANCHOR", "CAPSHARE", "ST3", "INVENTORY-FUND", "GRID-MASS"):
            assert not one(report, id_, pop)["gated"]
    # check 3 outside the family, and the two other payoff variants
    assert "not in the family" in one(report, "CHECK3", "n4")["note"]
    for config in ("ff eta_b", "ff unselected"):
        one(report, "CHECK3", config)
    for config in ("n4 eta_b", "n4 unselected", "n2 eta_b", "n2 unselected"):
        one(report, "CHECK3B", config)
    one(report, "CHECK4", "n2")
    for pop in ("n4", "n2"):
        one(report, "RANK-SHARE", pop)
    for pop in ("n1", "n2", "n4"):
        one(report, "CHECK5-SPREAD", pop)
        one(report, "CHECK5-M0", pop)
    for pair in ("n1 to n2", "n2 to n4"):
        assert one(report, "CHECK5-SPREAD-DIFF", pair)["note"].startswith("descriptive")
        one(report, "CHECK5-M0-DIFF", pair)
    check6 = one(report, "CHECK6", "n4")
    assert not check6["gated"] and "coarse" in check6["note"]
    one(report, "CHECK6-SPREAD", "n4")
    assert not [i for i in report["items"] if "B10" in json.dumps(i)]


def test_exploitability_carries_the_per_pair_table_and_the_vacuity_check(good):
    _, _, report, _ = good
    item = one(report, "FF-BR")
    assert len(item["detail"]["pairs"]) == 12
    seat = item["detail"]["seats"][0]
    assert set(seat) >= {"seat", "exploitability", "epsilon_upper", "mean_payoff", "ratio", "D"}
    assert "not discriminating" in item["note"]  # the payoffs differ by far less than delta
    assert len(one(report, "CCE-4")["detail"]["pairs"]) == 48


def test_the_dealers_m0_is_the_per_seed_ratio_of_sums(good):
    world, _, report, _ = good
    values = []
    for k, seed in enumerate(world.seeds):
        data, *_ = make_eval_seed("n4", seed, k)
        v = data.market["fundamental"]
        num = den = 0.0
        for i in range(4):
            num += 10 * (v[11 + i] - int(10_000 - 2 - (k % 2)))
            num += 5 * (10_003 + (k % 3) - v[29 + i])
            den += 15
        values.append(num / den)
    assert one(report, "CHECK6", "n4")["estimate"] == pytest.approx(np.mean(values))


def test_the_too_good_adverse_part_is_over_the_whole_run_as_4b():
    # the dealer buys 10 at step 12 and sells 5 at step 30; V_t - c_t = -1 at both, so the whole
    # run gives s q (V_t - c_t) = -10 + 5 over 15 shares, the window from 13 only +5 over 5
    data, trades, _, _ = make_eval_seed("n1", SEEDS[0], 0)
    quotes = (np.full((T, 1), 9_998.0), np.full((T, 1), 10_002.0), np.zeros((T, 1)))
    dealers = data.meta["dealers"]
    rows = [{"agent": 5, "inventory_fund": 0.0, "edge_fund": 0.0}]
    settings = ld.Settings(steps=T, window=(13, T))
    stats = ld.seed_stats(data, trades, rows, quotes, dealers, [5], settings)
    assert stats.adverse == (-5.0, 15.0)
    assert stats.m0[1] == 5.0


def test_integrity_is_written_before_any_gated_number(tmp_path, monkeypatch):
    world = build(tmp_path)
    out = tmp_path / "out"
    seen = []
    real = e.gated_items

    def checked(*args, **kw):
        seen.append((out / "integrity.json").exists() and not (out / "report.json").exists())
        return real(*args, **kw)

    monkeypatch.setattr(e, "gated_items", checked)
    assert run(world, out) == 0
    assert seen == [True]


# --------------------------------------------------------------------------------------
# Refusals
# --------------------------------------------------------------------------------------


def set_in(name, key, value, pop="ff"):
    def fn(p, doc):
        if p == pop:
            doc[key] = value

    return {name: fn}


def dev_set(key, value, pop="n4", source="joint"):
    def fn(p, s, meta):
        if (p, s) == (pop, source):
            meta[key] = value

    return {"dev_meta": fn}


def dev_profile(pop, source, profile_of):
    def fn(p, s, seed, line):
        if (p, s) == (pop, source) and seed == SEEDS[1]:
            profile_of(line)

    return {"dev_line": fn}


def truncate_episodes(pop, header, lines):
    if pop == "n2":
        lines.pop()


def steps_meta(pop, seed, data, tr, parents, quotes):
    if pop == "n1" and seed == SEEDS[0]:
        data.meta["steps_requested"] = T - 1


def dirty_seed(pop, seed, data, tr, parents, quotes):
    data.meta["git_commit"] = COMMIT + "-dirty"


def second_commit(pop, seed, data, tr, parents, quotes):
    if pop == "n4" and seed == SEEDS[2]:
        data.meta["git_commit"] = "f" * 40


def drop_in(name, key, pop="n2"):
    def fn(p, doc):
        if p == pop:
            del doc[key]

    return {name: fn}


def drop_count(p, s, meta):
    if (p, s) == ("n4", "joint"):
        del meta["counts"]["diverged_runs"]


def drop_line_key(p, s, seed, line):
    if (p, s) == ("ff", "frozen") and seed == SEEDS[1]:
        del line["diverged_runs"]


def text_count(p, s, meta):
    if (p, s) == ("n2", "frozen"):
        meta["counts"]["diverged_runs"] = "0"


BUILD_REFUSALS = {
    "clip without diverged_runs": drop_in("clip", "diverged_runs"),
    "clip diverged_runs not an integer": set_in("clip", "diverged_runs", False),
    "evaluate without diverged_runs": drop_in("eval_meta", "diverged_runs"),
    "evaluate diverged_runs not an integer": set_in("eval_meta", "diverged_runs", 0.0),
    "deviations counts without diverged_runs": {"dev_meta": drop_count},
    "deviations counts diverged_runs not an integer": {"dev_meta": text_count},
    "deviation line without diverged_runs": {"dev_line": drop_line_key},
    "incomplete final": set_in("final", "complete", False),
    "episodes short": {"episodes": truncate_episodes},
    "learning synthetic": set_in("final", "synthetic", True),
    "learning seats": set_in("final", "learning_seats", [4, 5]),
    "learn mode": set_in("learn_meta", "mode", "pilot"),
    "plumbing learning": set_in("learn_meta", "plumbing", True),
    "plumbing evaluate": set_in("eval_meta", "plumbing", True),
    "evaluate seeds": set_in("eval_meta", "seeds", {"first": SEEDS[0], "last": SEEDS[-2]}),
    "evaluate summary log": set_in("eval_meta", "log", "summary"),
    "evaluate learn hash": set_in("eval_meta", "learn_hash", "other"),
    "evaluate config hash": set_in("eval_meta", "config_hash", "other"),
    "evaluate thresholds": set_in("eval_meta", "thresholds_hash", "0" * 16),
    "evaluate input": set_in("eval_meta", "input_hash", "0" * 16),
    "deviations source": dev_set("source", "frozen"),
    "deviations eta_b": dev_set("eta_b", 1.0),
    "deviations thresholds": dev_set("thresholds_hash", None),
    "deviations input": dev_set("input_hash", "0" * 16),
    "deviations seats": dev_set("learning_seats", [4]),
    "steps": {"eval_seed": steps_meta},
    "dirty commit": {"eval_seed": dirty_seed},
    "two commits": {"eval_seed": second_commit},
    "joint profile": dev_profile("n4", "joint", lambda x: x["profile"].reverse()),
    "joint episode": dev_profile("n2", "joint", lambda x: x.update(source_episode=99)),
    "duplicate seed": dev_profile("ff", "frozen", lambda x: x.update(seed=SEEDS[0])),
    "seed outside block": dev_profile("ff", "frozen", lambda x: x.update(seed=51_399)),
}


@pytest.mark.parametrize("name", list(BUILD_REFUSALS))
def test_refusals_of_bad_inputs(tmp_path, capsys, name):
    world = build(tmp_path, tweaks=BUILD_REFUSALS[name])
    out = tmp_path / "out"
    assert run(world, out) == 2, name
    assert not out.exists()
    assert capsys.readouterr().err.startswith("refused: ")


REMOVALS = (
    "ff_learn/final.json",
    "ff_learn/episodes.jsonl",
    "n2_learn/clip.json",
    "n4_learn/run_meta.json",
    "ff_evaluate/run_meta.json",
    "n1_evaluate/summary.csv",
    "n4_joint/run_meta.json",
    "n2_frozen/deviations.jsonl",
)


@pytest.mark.parametrize("name", REMOVALS)
def test_a_missing_input_file_is_refused(tmp_path, name):
    world = build(tmp_path)
    (world.root / name).unlink()
    assert run(world, tmp_path / "out") == 2
    assert not (tmp_path / "out").exists()


def test_the_expected_hashes_must_agree(tmp_path):
    world = build(tmp_path)
    for flag in ("--expect-n2-config-hash", "--expect-ff-learn-hash"):
        argv = world.argv(tmp_path / "out")
        argv[argv.index(flag) + 1] = "wrong"
        assert e.main(argv, settings=world.settings()) == 2
    assert not (tmp_path / "out").exists()


def test_an_existing_output_directory_is_never_touched(tmp_path):
    world = build(tmp_path)
    out = tmp_path / "out"
    out.mkdir()
    assert run(world, out) == 2
    assert list(out.iterdir()) == []


def test_a_seed_directory_outside_the_block_is_refused(tmp_path):
    world = build(tmp_path)
    (world.root / "ff_evaluate" / "seed_7").mkdir()
    assert run(world, tmp_path / "out") == 2


def test_the_void_rerun_block_needs_the_manifest_to_list_it(tmp_path):
    world = build(tmp_path)
    argv = [*world.argv(tmp_path / "out"), "--attempt", "rerun"]
    assert e.main(argv, settings=world.settings()) == 2


@pytest.mark.parametrize("state", ["missing", "modified", "untracked", "staged"])
def test_the_thresholds_file_must_be_committed_and_unmodified(tmp_path, capsys, state):
    repo = make_repo(tmp_path, commit=state not in ("untracked", "staged"))
    path = repo / ".10x" / "sanity" / "phase-4c-thresholds.md"
    world = build(tmp_path, repo=repo)
    if state == "missing":
        path.unlink()
    elif state == "modified":
        path.write_bytes(path.read_bytes() + b"x")
    elif state == "staged":
        git(repo, "add", ".")
    assert run(world, tmp_path / "out") == 2
    assert "thresholds" in capsys.readouterr().err


def test_synthetic_inputs_are_refused_without_rehearsal(tmp_path):
    world = build(tmp_path, rehearsal=True)
    real = dataclasses.replace(world, rehearsal=False)
    assert run(real, tmp_path / "out") == 2
    assert not (tmp_path / "out").exists()


# --------------------------------------------------------------------------------------
# Integrity, void, LOOK and the too-good triggers
# --------------------------------------------------------------------------------------


def rejected(pop_, seed_):
    def fn(pop, seed, data, tr, parents, quotes):
        if (pop, seed) == (pop_, seed_):
            data.meta["stats"]["rejected_orders"] = 1

    return {"eval_seed": fn}


def post(pop, seed, data, tr, parents, quotes):
    if (pop, seed) == ("n2", SEEDS[0]):
        tr.incoming[0], tr.resting[0] = 5, 0


def floor(pop, seed, data, tr, parents, quotes):
    if (pop, seed) == ("n2", SEEDS[0]):
        data.meta["dealers"][1]["floor_violations"] = 2


def estimators(pop, seed, data, tr, parents, quotes):
    if (pop, seed) == ("n4", SEEDS[0]):
        data.meta["dealers"][3]["estimators_consistent"] = False


def halted_line(pop, source, seed, line):
    if (pop, source, seed) == ("n4", "joint", SEEDS[0]):
        line["halted"], line["learners"] = True, None


def not_reproduced(pop, source, seed, line):
    if (pop, source, seed) == ("ff", "frozen", SEEDS[0]):
        line["played_reproduced"] = False


def not_conserved(pop, source, seed, line):
    if (pop, source, seed) == ("n2", "frozen", SEEDS[0]):
        line["conserved"] = False


def drop_line(pop, source, lines):
    if (pop, source) == ("n1", "frozen"):
        lines.pop()


def voided_learning(pop, doc):
    if pop == "n1":
        doc["voided_episodes"] = 1


def quotes_gap(pop, seed, data, tr, parents, quotes):
    if (pop, seed) == ("n4", SEEDS[1]):
        quotes.pop()


def account_row_lost(pop, rows):
    # informed account 1 never trades here: no sum changes, only the account set
    if pop == "n2":
        rows.remove(next(r for r in rows if r["agent"] == 1 and r["seed"] == SEEDS[0]))


def not_finite(pop, rows):
    if pop == "n1":
        rows[0]["edge_fund"] = float("inf")


def trade_log_short(pop, seed, data, tr, parents, quotes):
    if (pop, seed) == ("n2", SEEDS[1]):
        data.meta["stats"]["trades"] += 1


def quote_not_a_price(pop, seed, data, tr, parents, quotes):
    if (pop, seed) == ("n4", SEEDS[1]):
        quotes[0][2] = "inf"


def gap_at(pop_, seed_, gap, recorded=None):
    """|reference - fundamental| of ``gap`` at step 20 of one evaluate seed."""

    def seed_fn(pop, seed, data, tr, parents, quotes):
        if (pop, seed) == (pop_, seed_):
            data.market["reference_price"][19] = data.market["fundamental"][19] - gap

    def meta_fn(pop, meta):
        if pop == pop_ and recorded is not None:
            meta["diverged_runs"] = recorded

    return {"eval_seed": seed_fn, "eval_meta": meta_fn}


def diverged_line(count, counts):
    def line_fn(pop, source, seed, line):
        if (pop, source, seed) == ("n4", "joint", SEEDS[0]):
            line["diverged_runs"] = count

    def meta_fn(pop, source, meta):
        if (pop, source) == ("n4", "joint"):
            meta["counts"]["diverged_runs"] = counts

    return {"dev_line": line_fn, "dev_meta": meta_fn}


INTEGRITY = {
    "learning recorded diverged": (set_in("clip", "diverged_runs", 1, pop="n2"), "LEARNING"),
    "evaluate gap": (gap_at("n4", SEEDS[1], 1_001.0, recorded=1), "DIVERGED"),
    "evaluate gap not recorded": (gap_at("n1", SEEDS[0], 1_001.0), "DIVERGED"),
    "evaluate gap not finite": (gap_at("ff", SEEDS[0], float("nan"), recorded=1), "DIVERGED"),
    "evaluate recorded only": (set_in("eval_meta", "diverged_runs", 1, pop="n2"), "DIVERGED"),
    "deviation diverged": (diverged_line(1, 1), "DEVIATIONS"),
    "deviation line without counts": (diverged_line(2, 0), "DEVIATIONS"),
    "deviation counts without line": (diverged_line(0, 1), "DEVIATIONS"),
    "rejected order": (rejected("n1", SEEDS[1]), "MK4"),
    "lost account row": ({"rows": account_row_lost}, "OUTPUT"),
    "non-finite summary": ({"rows": not_finite}, "OUTPUT"),
    "short trade log": ({"eval_seed": trade_log_short}, "OUTPUT"),
    "quote not a price": ({"eval_seed": quote_not_a_price}, "OUTPUT"),
    "post": ({"eval_seed": post}, "DL-POST"),
    "floor": ({"eval_seed": floor}, "DL-FLOOR"),
    "estimators": ({"eval_seed": estimators}, "DL-EST"),
    "halted deviation": ({"dev_line": halted_line}, "DEVIATIONS"),
    "reproduce": ({"dev_line": not_reproduced}, "DEVIATIONS"),
    "conservation": ({"dev_line": not_conserved}, "DEVIATIONS"),
    "missing line": ({"dev_lines": drop_line}, "DEVIATIONS"),
    "learning": ({"clip": voided_learning}, "LEARNING"),
    "quote gap": ({"eval_seed": quotes_gap}, "OUTPUT"),
}


@pytest.mark.parametrize("name", list(INTEGRITY))
def test_an_integrity_failure_voids_every_population(tmp_path, name):
    tweaks, id_ = INTEGRITY[name]
    world = build(tmp_path, tweaks=tweaks)
    out = tmp_path / "out"
    assert run(world, out) == 1, name
    report = report_of(out)
    assert report["verdict"] == "VOID" and report["void"]
    assert any(i["status"] == "fail" for i in items(report, id_))
    for i in report["items"]:
        if i["gated"] and i["id"] in ("FF-BR", "CCE-4", "CCE-2", "HS-4"):
            assert "VOID" in i["note"]
    assert "approximate CCE" not in report["claim"]


def test_a_gap_of_exactly_1000_ticks_is_not_diverged(tmp_path):
    world = build(tmp_path, tweaks=gap_at("n4", SEEDS[1], 1_000.0))
    out = tmp_path / "out"
    assert run(world, out) == 0
    report = report_of(out)
    assert one(report, "DIVERGED", "n4 evaluate")["status"] == "pass"
    assert one(report, "MAX-GAP", "n4")["estimate"] == 1_000.0
    assert one(report, "MAX-GAP", "ff")["estimate"] == 1.0  # ref = V + 1 in the made world
    assert not one(report, "MAX-GAP", "n2")["gated"]


def test_the_largest_gap_is_reported_when_it_is_not_finite(tmp_path):
    world = build(tmp_path, tweaks=gap_at("ff", SEEDS[0], float("inf"), recorded=1))
    out = tmp_path / "out"
    assert run(world, out) == 1
    report = report_of(out)
    assert report["verdict"] == "VOID"
    item = one(report, "MAX-GAP", "ff")
    assert item["estimate"] is None and "inf" in item["note"]


def test_recorded_and_recomputed_divergence_must_agree(tmp_path):
    """A builder violation is a diverged run: recorded 0 disagrees, recorded 1 agrees."""

    def violation(recorded):
        def seed_fn(pop, seed, data, tr, parents, quotes):
            if (pop, seed) == ("n2", SEEDS[0]):
                data.meta["dealers"][0]["builder_violations"] = 1

        def meta_fn(pop, meta):
            if pop == "n2":
                meta["diverged_runs"] = recorded

        return {"eval_seed": seed_fn, "eval_meta": meta_fn}

    for recorded in (0, 1):
        root = tmp_path / str(recorded)
        root.mkdir()
        world = build(root, tweaks=violation(recorded))
        assert run(world, root / "out") == 1
        report = report_of(root / "out")
        item = one(report, "DIVERGED", "n2 evaluate")
        assert item["status"] == "fail"
        assert ("recomputed 1" in item["note"]) == (recorded == 0)
        assert one(report, "DL-FLOOR", "n2 evaluate")["status"] == "fail"


def test_the_numbers_are_still_reported_when_void(tmp_path):
    world = build(tmp_path, tweaks=rejected("n1", SEEDS[1]))
    out = tmp_path / "out"
    run(world, out)
    assert one(report_of(out), "CHECK6", "n4")["estimate"] is not None


def test_a_missing_seed_directory_voids_and_does_not_crash(tmp_path):
    world = build(tmp_path)
    shutil.rmtree(world.root / "n4_evaluate" / f"seed_{SEEDS[2]}")
    out = tmp_path / "out"
    assert run(world, out) == 1
    report = report_of(out)
    assert report["verdict"] == "VOID"
    assert one(report, "HS-4")["status"] == "unevaluable"
    assert one(report, "CCE-4")["status"] == "pass"  # reported, and void


def test_an_unreadable_seed_voids_and_does_not_crash(tmp_path):
    world = build(tmp_path)
    path = world.root / "ff_evaluate" / f"seed_{SEEDS[0]}" / "market.csv"
    path.write_text("junk\n", encoding="utf-8")
    out = tmp_path / "out"
    assert run(world, out) == 1
    assert report_of(out)["verdict"] == "VOID"


def test_a_failing_statistic_fails_its_item_and_the_rest_is_computed(tmp_path, monkeypatch):
    world = build(tmp_path)

    def boom(*_a, **_k):
        raise ValueError("boom")

    monkeypatch.setattr(e.c, "gamma_side", boom)
    out = tmp_path / "out"
    assert run(world, out) == 1
    report = report_of(out)
    assert one(report, "HS-4")["status"] == "unevaluable"
    assert one(report, "FF-BR")["status"] == "pass"


def test_look_flag_is_held_for_the_advisor(tmp_path):
    def leak(pop, seed, data, tr, parents, quotes):
        if pop == "n1":
            v = data.market["fundamental"]
            step = 5
            sign = 1 if v[step + 9] > v[step - 1] else -1
            tr_new = np.append(tr.step, step)
            object.__setattr__(tr, "step", tr_new)
            object.__setattr__(tr, "price", np.append(tr.price, int(v[step - 1])))
            object.__setattr__(tr, "qty", np.append(tr.qty, 500))
            object.__setattr__(tr, "buy", np.append(tr.buy, sign < 0))
            object.__setattr__(tr, "resting", np.append(tr.resting, 5))
            object.__setattr__(tr, "incoming", np.append(tr.incoming, 0))
            data.inventory[step - 1 :, 5] += sign * 500
            data.inventory[step - 1 :, 0] -= sign * 500
            data.cash[step - 1 :, 5] -= sign * 500 * int(v[step - 1])
            data.cash[step - 1 :, 0] += sign * 500 * int(v[step - 1])
            data.pnl_fund[:] = data.cash + data.inventory * v[:, None]
            data.meta["stats"]["trades"] += 1

    world = build(tmp_path, tweaks={"eval_seed": leak})
    out = tmp_path / "out"
    assert run(world, out) == 1
    integrity = json.loads((out / "integrity.json").read_text(encoding="utf-8"))
    assert one(integrity, "LOOK", "n1")["status"] == "flagged"
    assert one(integrity, "LOOK", "n4")["status"] == "pass"
    assert integrity["held_for_advisor"] == ["LOOK n1"]
    report = report_of(out)
    assert report["held_for_advisor"] == ["LOOK n1"]
    assert "LOOK flagged" in report["claim"]


def test_look_uses_bonferroni_k4(good):
    _, _, _, integrity = good
    assert one(integrity, "LOOK", "ff")["level"] == pytest.approx(1 - 0.05 / 4)


def test_too_good_triggers():
    assert e.too_good(130_000.0, {"ff": -0.5, "n4": -1.0}) == []
    assert e.too_good(130_000.5, {"ff": -0.5}) == ["edge"]
    assert e.too_good(0.0, {"ff": -0.5, "n2": 0.0}) == ["adverse n2"]
    assert e.too_good(None, {"n1": None}) == ["edge unevaluable", "adverse n1 unevaluable"]


def test_a_triggered_run_is_held(tmp_path):
    world = build(tmp_path)
    out = tmp_path / "out"
    assert run(world, out, too_good_edge=1.0) == 1
    assert report_of(out)["held_for_advisor"] == ["TOO-GOOD edge"]


# --------------------------------------------------------------------------------------
# Rehearsal
# --------------------------------------------------------------------------------------


def rehearse(tmp_path, capsys, *, tweaks=None, **over):
    world = build(tmp_path, rehearsal=True, tweaks=tweaks)
    out = tmp_path / "out"
    code = run(world, out, **over)
    cap = capsys.readouterr()
    files = {p.name: p.read_text(encoding="utf-8") for p in out.glob("*")} if out.exists() else {}
    return code, cap.out + cap.err, files


def assert_no_statistic(files) -> dict:
    assert list(files) == ["rehearsal.json"]
    doc = json.loads(files["rehearsal.json"])
    assert set(doc) == {"mode", "attempt", "seeds", "completion", "integrity", "timings"}
    for row in doc["completion"]:
        assert set(row) == {"id", "config", "state"}
        assert row["state"] in ("completed", "unevaluable") or row["state"].startswith("raised ")
    for row in doc["integrity"]:
        assert set(row) == {"id", "config", "status", "note"}
        assert row["status"] in ("pass", "fail")
        assert row["note"].endswith(("fail", "not passed"))
    assert all(isinstance(v, float) for v in doc["timings"].values())
    return doc


def test_rehearsal_runs_end_to_end_and_writes_counts_and_timings_only(tmp_path, capsys):
    code, text, files = rehearse(tmp_path, capsys)
    assert code == 0, text
    doc = assert_no_statistic(files)
    assert all(row["state"] == "completed" for row in doc["completion"])
    done = {row["id"] for row in doc["completion"]}
    assert {"FF-BR", "CCE-4", "CCE-2", "HS-4", "CHECK3", "CHECK5-SPREAD", "CHECK6",
            "ANCHOR", "CAPSHARE", "ST3", "LOOK", "TOO-GOOD", "INVENTORY-FUND",
            "MAX-GAP"} <= done  # fmt: skip
    assert {"n4 evaluate", "ff evaluate"} <= {
        row["config"] for row in doc["integrity"] if row["id"] == "DIVERGED"
    }
    for word in ("supports", "against", "inconclusive", "PASS", "FAIL", "gamma", "epsilon"):
        assert word not in text and word not in files["rehearsal.json"]


def test_rehearsal_leaks_no_value_through_an_error_message(tmp_path, capsys, monkeypatch):
    def boom(*_a, **_k):
        raise ValueError("SENTINEL 4242.4242")

    monkeypatch.setattr(e.c, "gamma_side", boom)
    monkeypatch.setattr(e.c, "read_gains", boom)
    code, text, files = rehearse(tmp_path, capsys)
    assert code == 1
    assert "4242" not in text + files["rehearsal.json"]
    doc = assert_no_statistic(files)
    assert {"id": "HS-4", "config": "n4", "state": "raised ValueError"} in doc["completion"]


def test_rehearsal_shows_an_item_that_could_not_be_computed(tmp_path, capsys, monkeypatch):
    def none(*_a, **_k):
        raise e.Unevaluable("SENTINEL 4242.4242")

    monkeypatch.setattr(e, "rank_share_item", none)
    code, text, files = rehearse(tmp_path, capsys)
    assert code == 1
    assert "4242" not in text + files["rehearsal.json"]
    doc = assert_no_statistic(files)
    assert {"id": "RANK-SHARE", "config": "n4", "state": "unevaluable"} in doc["completion"]


def test_rehearsal_leaks_no_value_from_an_unreadable_file(tmp_path, capsys):
    world = build(tmp_path, rehearsal=True)
    path = world.root / "n4_evaluate" / f"seed_{REHEARSAL_SEEDS[0]}" / "market.csv"
    path.write_text(path.read_text(encoding="utf-8").replace("quiet", "4242.4242"), "utf-8")
    summary = world.root / "ff_evaluate" / "summary.csv"
    summary.write_text(summary.read_text(encoding="utf-8").replace("running", "r"), "utf-8")
    out = tmp_path / "out"
    assert run(world, out) == 1
    cap = capsys.readouterr()
    files = {p.name: p.read_text(encoding="utf-8") for p in out.glob("*")}
    assert "4242" not in cap.out + cap.err + files["rehearsal.json"]
    assert_no_statistic(files)


def test_rehearsal_leaks_no_value_from_a_top_level_failure(tmp_path, capsys, monkeypatch):
    def boom(*_a, **_k):
        raise ld.InputError("SENTINEL 4242.4242")

    monkeypatch.setattr(e.ld, "load_attempt", boom)
    code, text, files = rehearse(tmp_path, capsys)
    assert code == 2 and "4242" not in text and files == {}

    def crash(*_a, **_k):
        raise RuntimeError("SENTINEL 4242.4242")

    monkeypatch.setattr(e.ld, "load_attempt", crash)
    other = tmp_path / "again"
    other.mkdir()
    code, text, files = rehearse(other, capsys)
    assert code == 3 and "4242" not in text and "RuntimeError" in text


def test_rehearsal_shows_integrity_counts(tmp_path, capsys):
    code, _, files = rehearse(tmp_path, capsys, tweaks=rejected("n1", REHEARSAL_SEEDS[1]))
    assert code == 1
    doc = assert_no_statistic(files)
    mk4 = [r for r in doc["integrity"] if r["id"] == "MK4" and r["config"] == "n1 evaluate"]
    assert mk4[0]["status"] == "fail" and mk4[0]["note"] == "3 seeds pass, 1 fail"


@pytest.mark.parametrize(
    "tweaks",
    [
        set_in("eval_meta", "plumbing", False),
        set_in("final", "synthetic", False),
        set_in("eval_meta", "seeds", {"first": 1_950, "last": 1_953}),
    ],
)
def test_rehearsal_accepts_only_plumbing_runs_on_synthetic_inputs(tmp_path, capsys, tweaks):
    code, _, files = rehearse(tmp_path, capsys, tweaks=tweaks)
    assert code == 2 and files == {}


def test_rehearsal_needs_no_thresholds_file(tmp_path, capsys):
    repo = make_repo(tmp_path)
    (repo / ".10x" / "sanity" / "phase-4c-thresholds.md").unlink()
    world = build(tmp_path, repo=repo, rehearsal=True)
    assert run(world, tmp_path / "out") == 0


# --------------------------------------------------------------------------------------
# Checks 1 and 2 (learning runs)
# --------------------------------------------------------------------------------------


def learning_argv(world: World, out: Path, pops=("ff", "n4")) -> list[str]:
    args = ["learning", "--out", str(out)]
    for p in pops:
        args += [f"--{p}-learn", str(world.root / f"{p}_learn")]
        args += [f"--expect-{p}-config-hash", CONFIG_HASH[p]]
        args += [f"--expect-{p}-learn-hash", LEARN_HASH[p]]
    return args


def test_learning_reports_regret_and_stability(tmp_path):
    world = build(tmp_path)
    out = tmp_path / "learn_out"
    assert e.main(learning_argv(world, out), settings=world.settings()) == 0
    doc = json.loads((out / "learning.json").read_text(encoding="utf-8"))
    assert len(items(doc, "CHECK1")) == 5 and len(items(doc, "CHECK2")) == 5
    ff = one(doc, "CHECK1", "ff seat 4")
    lines = [
        json.loads(x)
        for x in (world.root / "ff_learn" / "episodes.jsonl").read_text("utf-8").splitlines()
    ][1:]
    totals = np.zeros(12)
    for line in lines:
        u = np.array(line["u"][0])
        totals += u - u[line["profile"][0]]
    assert ff["detail"]["raw_regret"] == pytest.approx(max(0.0, totals.max()) / 10)
    assert ff["detail"]["e_ok"] == 10
    assert ff["detail"]["bound"] == pytest.approx(2 * np.sqrt(12 / 10))
    assert ff["detail"]["bound_label"] == "expectation bound, not gated"
    stab = one(doc, "CHECK2", "ff seat 4")["detail"]
    assert stab["l1_half"] == pytest.approx(0.0)  # the mix in force never moves
    assert stab["played_frequencies"] == pytest.approx([1 / 12] * 12)


def test_learning_labels_the_bound_after_an_s_reset(tmp_path):
    world = build(tmp_path)
    out = tmp_path / "learn_out"
    argv = [*learning_argv(world, out, ("ff",)), "--s-reset", "ff"]
    assert e.main(argv, settings=world.settings()) == 0
    doc = json.loads((out / "learning.json").read_text(encoding="utf-8"))
    assert one(doc, "CHECK1", "ff seat 4")["detail"]["bound_label"] == "reference curve only"


def test_learning_is_void_on_an_integrity_count_and_refuses_bad_inputs(tmp_path):
    world = build(tmp_path, tweaks={"clip": voided_learning})
    out = tmp_path / "learn_out"
    assert e.main(learning_argv(world, out, ("n1",)), settings=world.settings()) == 1
    assert json.loads((out / "learning.json").read_text("utf-8"))["void"]
    argv = learning_argv(world, tmp_path / "x", ("ff",))
    argv[argv.index("--expect-ff-learn-hash") + 1] = "wrong"
    assert e.main(argv, settings=world.settings()) == 2
    assert e.main(["learning", "--out", str(tmp_path / "y")], settings=world.settings()) == 2
