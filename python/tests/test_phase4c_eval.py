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
import sys
from pathlib import Path

import numpy as np
import pytest
from test_phase3_sanity import MAKER, build_seed, informed, write_item
from test_phase4a_sanity import summary_rows, write_summary

from equilibrium_analysis import phase4a_sanity as sn
from equilibrium_analysis import phase4c_eval as e
from equilibrium_analysis import phase4c_load as ld

T = 40
# at least 11: the gate's t quantile needs df >= 10
SEEDS = tuple(range(51_200, 51_212))
REHEARSAL_SEEDS = tuple(range(1_600, 1_612))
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
    """The dealers start at seat 4 in every population; only the fixed field has fixed-spread
    makers, three of them."""
    seats = [informed(0), informed(5), informed(20)]
    if pop == "ff":
        return [*seats, MAKER, dealer(), MAKER, MAKER]
    return [*seats, informed(10), *[dealer() for _ in SEATS[pop]]]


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
    for name, text in (("python/analysis.py", "x = 1\n"), ("configs/seeds.json", "{}\n")):
        (repo / name).parent.mkdir(exist_ok=True)
        (repo / name).write_text(text, encoding="utf-8", newline="\n")
    git(repo, "add", *(["."] if commit else ["other.txt", "python", "configs"]))
    git(repo, "commit", "-q", "-m", "c")
    return repo


def head_of(repo: Path) -> str:
    done = subprocess.run(
        ["git", "-C", str(repo), "rev-parse", "HEAD"], check=True, capture_output=True, text=True
    )
    return done.stdout.strip()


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
) -> list[dict]:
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
    return rows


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
    root: Path, pop: str, source: str, seeds, input_hash, thresholds_hash, plumbing, tweaks,
    rows=(),
) -> Path:  # fmt: skip
    """``rows`` are the evaluate run's summary rows: the frozen lines' payoffs at the played
    strategy are the same numbers, as in the runner."""
    summary = {(r["seed"], r["agent"]): r for r in rows}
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
        if source == "frozen" and line["learners"] is not None:
            for j, learner in enumerate(line["learners"]):
                row = summary.get((seed, SEATS[pop][j] + 1)) if isinstance(learner, dict) else None
                if row is not None:
                    k = line["profile"][j]
                    learner["edge"][k] = row["edge_fund"]
                    learner["pnl_fund"][k] = row["final_pnl_fund"]
        if "tie" in tweaks:
            tweaks["tie"](pop, source, seed, line)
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
        else:
            args += ["--expect-episodes", "10", "--expect-analysis-commit", head_of(self.repo)]
        return args

    def settings(self, **over) -> ld.Settings:
        return settings(self.repo, **over)


def build(
    root: Path, *, repo: Path | None = None, rehearsal: bool = False, tweaks=None, seeds=None
) -> World:
    tweaks = tweaks or {}
    repo = repo or make_repo(root)
    seeds = seeds or (REHEARSAL_SEEDS if rehearsal else SEEDS)
    thresholds = repo / ".10x" / "sanity" / "phase-4c-thresholds.md"
    th = None if rehearsal else ld.fnv1a64(thresholds.read_bytes())
    w = root / "world"
    for p in POPS:
        learn = write_learning(w, p, rehearsal, tweaks)
        final_hash = ld.fnv1a64((learn / "final.json").read_bytes())
        episodes_hash = ld.fnv1a64((learn / "episodes.jsonl").read_bytes())
        rows = write_evaluate(w, p, seeds, final_hash, th, rehearsal, tweaks)
        write_deviations(w, p, "frozen", seeds, final_hash, th, rehearsal, tweaks, rows)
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
    # the payoffs differ by far less than delta, so uniform play would also pass: no claim
    assert report["claim"].startswith(e.CLAIM_NONE) and "not discriminating" in report["claim"]
    assert "approximate CCE" not in report["claim"]
    for id_ in ("CCE-4", "CCE-2"):
        assert one(report, id_)["detail"]["discriminating"] is False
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
    rows = [{"agent": 5, "inventory_fund": 0.0, "edge_fund": 0.0, "final_pnl_fund": 0.0}]
    settings = ld.Settings(steps=T, window=(13, T))
    stats = ld.seed_stats(data, trades, rows, quotes, dealers, [5], settings)
    assert stats.adverse == (-5.0, 15.0)
    assert stats.adverse_window == (5.0, 5.0)  # check 6's a is over the window's fills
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


def makers_in(pop_, change):
    """One evaluate run whose every seed has ``change`` applied to its config seats."""

    def fn(pop, seed, data, tr, parents, quotes):
        if pop == pop_:
            change(data.meta["config"]["seats"])

    return {"eval_seed": fn}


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
    "clip integrity without a key": {
        "clip": lambda p, d: d["integrity"].pop("rejected_orders") if p == "n2" else None
    },
    "clip integrity empty": set_in("clip", "integrity", {}),
    "estimators differ": {
        "final": lambda p, d: d.update(estimator="pnl_fund") if p == "n2" else None,
        "episodes": lambda p, h, lines: h.update(estimator="pnl_fund") if p == "n2" else None,
    },
    "ff with two fixed makers": makers_in("ff", lambda s: s.__setitem__(6, informed(3))),
    "ff with four fixed makers": makers_in("ff", lambda s: s.append(MAKER)),
    "n2 with a fixed maker": makers_in("n2", lambda s: s.__setitem__(3, MAKER)),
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


def quote_field_too_long(pop, seed, data, tr, parents, quotes):
    if (pop, seed) == ("n4", SEEDS[1]):
        quotes[0][2] = "9" * 200_000  # csv.Error: field larger than the limit


def quote_too_large(pop, seed, data, tr, parents, quotes):
    if (pop, seed) == ("n4", SEEDS[1]):
        quotes[0][4] = "9" * 400  # OverflowError on the way into the float array


def learner_not_an_object(pop, source, seed, line):
    if (pop, source, seed) == ("n2", "frozen", SEEDS[0]):
        line["learners"] = [None, 1]


def tie_edge(key, pop_="n4"):
    """The frozen line's payoff at the played strategy differs from the evaluate run's."""

    def fn(pop, source, seed, line):
        if (pop, source, seed) == (pop_, "frozen", SEEDS[1]):
            line["learners"][1][key][line["profile"][1]] += 0.5

    return {"tie": fn}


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
    "quote field too long": ({"eval_seed": quote_field_too_long}, "OUTPUT"),
    "quote too large": ({"eval_seed": quote_too_large}, "OUTPUT"),
    "learner not an object": ({"dev_line": learner_not_an_object}, "DEVIATIONS"),
    "tie edge": (tie_edge("edge"), "TIE"),
    "tie pnl_fund": (tie_edge("pnl_fund"), "TIE"),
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


def leak_tweaks() -> dict:
    """The n1 dealer's extra fill just before V moves in its favour, so LOOK is flagged."""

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

    return {"eval_seed": leak}


def no_gated_number(out: Path, text: str) -> None:
    """A held run: the integrity section only, on disk and on stdout."""
    assert sorted(p.name for p in out.iterdir()) == ["integrity.json", "integrity.md"]
    for blob in (text, *(p.read_text(encoding="utf-8") for p in out.iterdir())):
        for word in (*e.c.GATED, "CHECK", "VERDICT", e.STATISTIC_GAINS):
            assert word not in blob, word


def test_a_look_flag_holds_the_attempt_before_any_gated_number(tmp_path, capsys, monkeypatch):
    def never(*_a, **_k):
        raise AssertionError("a gated number was computed in a held run")

    world = build(tmp_path, tweaks=leak_tweaks())
    out = tmp_path / "out"
    monkeypatch.setattr(e, "gated_items", never)
    monkeypatch.setattr(e, "reported_items", never)
    assert run(world, out) == 1
    text = capsys.readouterr().out
    assert "HELD" in text and "--release" in text
    assert "FLAGGED (advisor)" in text and "replication" not in text
    integrity = json.loads((out / "integrity.json").read_text(encoding="utf-8"))
    assert one(integrity, "LOOK", "n1")["status"] == "flagged"
    assert one(integrity, "LOOK", "n1")["result"] == "FLAGGED (advisor)"
    assert one(integrity, "LOOK", "n4")["status"] == "pass"
    assert integrity["held_for_advisor"] == ["LOOK n1"]
    assert "replication" not in (out / "integrity.md").read_text(encoding="utf-8")
    no_gated_number(out, text)


def test_a_released_look_flag_is_labelled_and_the_verdict_rule_stands(tmp_path):
    world = build(tmp_path, tweaks=leak_tweaks())
    held, out = tmp_path / "held", tmp_path / "out"
    assert run(world, held) == 1
    argv = [*world.argv(out), "--release", "advisor review 8", "--held-run", str(held)]
    assert e.main(argv, settings=world.settings()) == 0
    report = report_of(out)
    assert report["verdict"] == "PASS"
    assert report["release"] == "advisor review 8"
    assert report["held_for_advisor"] == ["LOOK n1"]
    assert "LOOK flagged, no defect found" in report["claim"]
    assert "LOOK flagged, no defect found" in one(report, "HS-4")["note"]
    assert one(report, "LOOK", "n1")["result"] == "FLAGGED (advisor)"
    assert "replication" not in (out / "report.md").read_text(encoding="utf-8")


def test_an_empty_release_reference_is_refused(tmp_path):
    world = build(tmp_path)
    argv = [*world.argv(tmp_path / "out"), "--release", "  ", "--held-run", str(tmp_path)]
    assert e.main(argv, settings=world.settings()) == 2
    assert not (tmp_path / "out").exists()


@pytest.mark.parametrize("args", [["--release", "review 8"], ["--held-run", "."]])
def test_a_release_needs_the_reference_and_the_held_run(tmp_path, args):
    world = build(tmp_path)
    assert e.main([*world.argv(tmp_path / "out"), *args], settings=world.settings()) == 2
    assert not (tmp_path / "out").exists()


@pytest.mark.parametrize("case", ["no run", "not held", "other numbers"])
def test_a_release_is_refused_without_a_held_run_of_the_same_data(tmp_path, capsys, case):
    world = build(tmp_path, tweaks=leak_tweaks())
    held, out = tmp_path / "held", tmp_path / "out"
    if case != "no run":
        assert run(world, held) == 1
        path = held / "integrity.json"
        doc = json.loads(path.read_text(encoding="utf-8"))
        if case == "not held":
            doc["held_for_advisor"] = []
        else:
            doc["items"][0]["note"] = "another run"
        path.write_text(json.dumps(doc), encoding="utf-8")
    capsys.readouterr()
    argv = [*world.argv(out), "--release", "review 8", "--held-run", str(held)]
    assert e.main(argv, settings=world.settings()) == 2
    captured = capsys.readouterr()
    assert "held run" in captured.err and "VERDICT" not in captured.out
    assert not (out / "report.json").exists()


def test_look_uses_bonferroni_k4(good):
    _, _, _, integrity = good
    assert one(integrity, "LOOK", "ff")["level"] == pytest.approx(1 - 0.05 / 4)


def test_too_good_triggers():
    assert e.too_good(130_000.0, {"ff": -0.5, "n4": -1.0}) == []
    assert e.too_good(130_000.5, {"ff": -0.5}) == ["edge"]
    assert e.too_good(0.0, {"ff": -0.5, "n2": 0.0}) == ["adverse n2"]
    assert e.too_good(None, {"n1": None}) == ["edge unevaluable", "adverse n1 unevaluable"]


def test_a_triggered_run_is_held_and_released(tmp_path, capsys):
    world = build(tmp_path)
    out = tmp_path / "out"
    assert run(world, out, too_good_edge=1.0) == 1
    text = capsys.readouterr().out
    integrity = json.loads((out / "integrity.json").read_text(encoding="utf-8"))
    assert integrity["held_for_advisor"] == ["TOO-GOOD edge"]
    no_gated_number(out, text)
    again = tmp_path / "released"
    argv = [*world.argv(again), "--release", "advisor review 9", "--held-run", str(out)]
    assert e.main(argv, settings=world.settings(too_good_edge=1.0)) == 0
    report = report_of(again)
    assert "TOO-GOOD" in report["claim"] and "advisor review 9" in report["claim"]
    assert "LOOK" not in report["claim"]


def test_a_held_run_that_is_void_is_still_reported(tmp_path):
    world = build(tmp_path, tweaks=rejected("n1", SEEDS[1]))
    out = tmp_path / "out"
    assert run(world, out, too_good_edge=1.0) == 1
    assert report_of(out)["verdict"] == "VOID"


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
    assert mk4[0]["status"] == "fail" and mk4[0]["note"] == "11 seeds pass, 1 fail"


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
    args = ["learning", "--out", str(out), "--expect-episodes", "10"]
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


# --------------------------------------------------------------------------------------
# The claim needs both CCE items to pass and to discriminate
# --------------------------------------------------------------------------------------

BAD = 11  # a strategy far worse than the others: uniform play would not pass


def never_play_bad() -> dict:
    """The learning runs of n4 and n2 never play ``BAD``; in their deviations runs it pays
    -100,000. The frozen mixes give it weight, so check 3 (baseline: the mix) and check 3b
    (baseline: the played profile) read differently."""

    def episodes(pop, header, lines):
        if pop in ("n4", "n2"):
            for line in lines:
                line["profile"] = [k % BAD for k in line["profile"]]

    def dev_line(pop, source, seed, line):
        if pop not in ("n4", "n2"):
            return
        if source == "joint":
            line["profile"] = [k % BAD for k in line["profile"]]
        for learner in line["learners"]:
            for key in ld.DEVIATION_KEYS:
                learner[key][BAD] = -100_000.0

    return {"episodes": episodes, "dev_line": dev_line}


@pytest.fixture(scope="module")
def discriminating(tmp_path_factory):
    root = tmp_path_factory.mktemp("discriminating")
    world = build(root, tweaks=never_play_bad())
    code = run(world, root / "out")
    return code, report_of(root / "out")


def test_a_discriminating_world_gets_the_claim(discriminating):
    code, report = discriminating
    assert code == 0 and report["verdict"] == "PASS"
    for id_ in ("CCE-4", "CCE-2"):
        assert one(report, id_)["detail"]["discriminating"] is True
        assert one(report, id_)["detail"]["reading"] == "supports"
    assert report["claim"] == e.CLAIM_CCE


def test_checks_3_and_3b_use_different_baselines(discriminating):
    _, report = discriminating
    for pop, item in (("n4", "CCE-4"), ("n2", "CCE-2")):
        assert one(report, "CHECK3", pop)["detail"]["reading"] == "against"
        assert one(report, item)["detail"]["reading"] == "supports"


def gains_stub(id_: str, status: str, discriminating: bool) -> sn.Item:
    return sn.Item(
        id_, "", "", "", status, True, detail={"discriminating": discriminating}
    )  # fmt: skip


@pytest.mark.parametrize(
    "cce4, cce2, claimed",
    [
        (("pass", True), ("pass", True), True),
        (("pass", True), ("pass", False), False),
        (("pass", False), ("pass", True), False),
        (("fail", True), ("pass", True), False),
        (("unevaluable", True), ("pass", True), False),
    ],
)
def test_claim_of(cce4, cce2, claimed):
    items_ = [gains_stub("CCE-4", *cce4), gains_stub("CCE-2", *cce2)]
    claim = e.claim_of(items_, False, [], None)
    assert (claim == e.CLAIM_CCE) == claimed
    assert claimed or claim.startswith(e.CLAIM_NONE + " (")
    assert e.claim_of(items_, True, [], None) == e.CLAIM_VOID


def test_the_claim_mentions_both_holds():
    items_ = [gains_stub("CCE-4", "pass", True), gains_stub("CCE-2", "pass", True)]
    claim = e.claim_of(items_, False, ["LOOK n1", "TOO-GOOD edge"], "ref 7")
    assert "LOOK flagged, no defect found" in claim
    assert "TOO-GOOD" in claim and "ref 7" in claim


@pytest.mark.parametrize("status", ["fail", "unevaluable"])
def test_an_anchor_that_does_not_pass_labels_the_population(status):
    anchor = sn.Item("ANCHOR", "n4", "", "", status, False)
    gated = sn.Item("HS-4", "n4", "", "", "pass", True)
    other = sn.Item("FF-BR", "ff", "", "", "pass", True)
    e.label_readings([anchor, gated, other], False)
    assert gated.note.startswith("population not anchored")
    assert "anchored" not in other.note


# --------------------------------------------------------------------------------------
# The analysis commit (attempt mode)
# --------------------------------------------------------------------------------------


def commit_file(repo: Path, name: str, text: str) -> None:
    (repo / name).write_text(text, encoding="utf-8", newline="\n")
    git(repo, "add", name)
    git(repo, "commit", "-q", "-m", name)


def with_commit(world: World, out: Path, commit: str) -> list[str]:
    argv = world.argv(out)
    argv[argv.index("--expect-analysis-commit") + 1] = commit
    return argv


def change_python(repo):
    commit_file(repo, "python/analysis.py", "x = 2\n")


DIRTY = {
    "modified analysis file": lambda r: (r / "python/analysis.py").write_text("x = 3\n"),
    "untracked analysis file": lambda r: (r / "python/new.py").write_text("x = 3\n"),
    "modified seeds manifest": lambda r: (r / "configs/seeds.json").write_text("{ }\n"),
    "staged analysis file": lambda r: (
        (r / "python/analysis.py").write_text("x = 3\n"),
        git(r, "add", "python"),
    ),
    "another analysis committed": change_python,
}


@pytest.mark.parametrize("name", list(DIRTY))
def test_the_analysis_must_be_the_named_commits(tmp_path, capsys, name):
    world = build(tmp_path)
    argv = world.argv(tmp_path / "out")  # names the commit before the change
    DIRTY[name](world.repo)
    assert e.main(argv, settings=world.settings()) == 2
    assert not (tmp_path / "out").exists()
    assert capsys.readouterr().err.startswith("refused: ")


def test_head_may_move_while_the_analysis_stays(tmp_path):
    world = build(tmp_path)
    named = head_of(world.repo)
    commit_file(world.repo, "other.txt", "predictions")
    out = tmp_path / "out"
    assert e.main(with_commit(world, out, named), settings=world.settings()) == 0
    report = report_of(out)
    assert report["analysis_commit"] == named
    assert report["head_commit"] == head_of(world.repo) != named


def test_an_unknown_or_missing_analysis_commit_is_refused(tmp_path, capsys):
    world = build(tmp_path)
    argv = with_commit(world, tmp_path / "out", "f" * 40)
    assert e.main(argv, settings=world.settings()) == 2
    argv = world.argv(tmp_path / "out")
    at = argv.index("--expect-analysis-commit")
    del argv[at : at + 2]
    assert e.main(argv, settings=world.settings()) == 2
    assert "--expect-analysis-commit" in capsys.readouterr().err
    assert not (tmp_path / "out").exists()


def test_git_head_is_never_silently_unknown_in_attempt_mode(tmp_path):
    assert ld.git_head(tmp_path / "nowhere") == "unknown"
    with pytest.raises(ld.Refusal):
        ld.git_head(tmp_path / "nowhere", required=True)


# --------------------------------------------------------------------------------------
# E, the estimator and the header
# --------------------------------------------------------------------------------------


def test_the_header_names_e_the_estimator_s_and_the_input_hashes(good):
    world, _, report, integrity = good
    for doc in (report, integrity):
        assert doc["episodes_requested"] == 10
        assert doc["estimator"] == "edge"
        assert doc["s_by_population"] == {p: 1_000.0 for p in POPS}
        for p in POPS:
            learn = world.root / f"{p}_learn"
            for key, name in (("final_json_fnv1a64", "final.json"),
                              ("episodes_jsonl_fnv1a64", "episodes.jsonl")):  # fmt: skip
                assert doc[key][p] == ld.fnv1a64((learn / name).read_bytes())


@pytest.mark.parametrize("value", ["9", None])
def test_the_number_of_episodes_must_be_the_expected_one(tmp_path, capsys, value):
    world = build(tmp_path)
    argv = world.argv(tmp_path / "out")
    at = argv.index("--expect-episodes")
    if value is None:
        del argv[at : at + 2]
    else:
        argv[at + 1] = value
    assert e.main(argv, settings=world.settings()) == 2
    assert not (tmp_path / "out").exists()
    assert "episodes" in capsys.readouterr().err
    learning = learning_argv(world, tmp_path / "learn_out")
    at = learning.index("--expect-episodes")
    if value is None:
        del learning[at : at + 2]
    else:
        learning[at + 1] = value
    assert e.main(learning, settings=world.settings()) == 2
    assert not (tmp_path / "learn_out").exists()


def test_the_learning_command_refuses_two_estimators(tmp_path, capsys):
    world = build(tmp_path, tweaks=BUILD_REFUSALS["estimators differ"])
    assert (
        e.main(learning_argv(world, tmp_path / "out", ("ff", "n2")), settings=world.settings()) == 2
    )
    assert "estimator" in capsys.readouterr().err
    assert not (tmp_path / "out").exists()


def test_swapped_fixed_field_and_n1_inputs_are_refused(tmp_path, capsys):
    """Both have one learner at seat 4 and every input is consistent with itself: only the
    number of fixed-spread makers tells them apart."""
    world = build(tmp_path)
    argv = world.argv(tmp_path / "out")
    swap = {"--ff-": "--n1-", "--n1-": "--ff-", "--expect-ff-": "--expect-n1-",
            "--expect-n1-": "--expect-ff-"}  # fmt: skip
    for i, x in enumerate(argv):
        for old, new in swap.items():
            if x.startswith(old):
                argv[i] = new + x[len(old) :]
                break
    assert e.main(argv, settings=world.settings()) == 2
    assert "fixed_spread_maker" in capsys.readouterr().err
    assert not (tmp_path / "out").exists()


def test_rehearsal_takes_no_attempt_argument(tmp_path, capsys):
    world = build(tmp_path, rehearsal=True)
    for extra in (["--expect-episodes", "10"], ["--expect-analysis-commit", "HEAD"],
                  ["--release", "x"], ["--held-run", "x"]):  # fmt: skip
        argv = [*world.argv(tmp_path / "out"), *extra]
        assert e.main(argv, settings=world.settings()) == 2
    assert not (tmp_path / "out").exists()


def test_rehearsal_scales_the_eligible_seeds_to_95_percent_of_the_block(
    tmp_path, capsys, monkeypatch
):
    seen, intervals = [], []
    gamma, interval = e.c.gamma_side, e._interval

    def spy_gamma(values, *, min_eligible, n_resamples):
        out = gamma(values, min_eligible=min_eligible, n_resamples=n_resamples)
        seen.append((min_eligible, out.evaluable))
        return out

    def spy_interval(id_, config, *args, **kw):
        intervals.append(id_)
        return interval(id_, config, *args, **kw)

    monkeypatch.setattr(e.c, "gamma_side", spy_gamma)
    monkeypatch.setattr(e, "_interval", spy_interval)
    code, text, files = rehearse(tmp_path, capsys, min_eligible=190)
    assert code == 0, text
    assert_no_statistic(files)
    # ceil(0.95 x 12) = 12; CHECK5-DIFF, HS-4 and CHECK6 then run on the made output
    assert seen and set(seen) == {(12, True)}
    assert {"CHECK5-SPREAD-DIFF", "CHECK5-M0-DIFF", "CHECK6"} <= set(intervals)


# --------------------------------------------------------------------------------------
# End to end: the gated family fails for the right reason
# --------------------------------------------------------------------------------------


def ff_deviation(gain) -> dict:
    """Strategy 3 of the fixed-field learner pays ``gain(seed)`` more, on the frozen lines."""

    def dev_line(pop, source, seed, line):
        if pop == "ff":
            for key in ld.DEVIATION_KEYS:
                line["learners"][0][key][3] += gain(seed)

    return {"dev_line": dev_line}


def higher_quotes_with_inventory(pop, seed, data, tr, parents, quotes):
    if pop == "n4":
        for row in quotes:
            i = row[4]
            row[2], row[3] = 9_998 + i, 10_002 + i


FAILS = {
    "against": (ff_deviation(lambda s: 20_000.0), "FF-BR", "against"),
    "inconclusive": (ff_deviation(lambda s: 30_000.0 * (-1) ** s), "FF-BR", "inconclusive"),
    "Ho-Stoll": ({"eval_seed": higher_quotes_with_inventory}, "HS-4", None),
}


@pytest.mark.parametrize(
    "scale, big_u, void_other, status, other_share, payoff_bound",
    [
        (1_000.0, None, False, "pass", 0.2, 1_000.0),
        (100_000.0, None, False, "fail", 0.2, 100_000.0),
        (1_000.0, 60_000.0, False, "fail", 0.2, 60_000.0),  # an evaluation above S raises B
        (1_000.0, None, True, "pass", 1 / 9, 1_000.0),  # voided: neither in p_k nor in B
    ],
)
def test_a_concentrated_learner_is_bounded_and_not_failed_by_its_sampling(
    tmp_path, monkeypatch, scale, big_u, void_other, status, other_share, payoff_bound
):
    """N = 4, learner 0 plays 3 except in episodes 8 and 9, which no evaluation seed draws."""
    plain = episode_profiles

    def concentrated(pop):
        profiles = plain(pop)
        if pop == "n4":
            for ep, profile in enumerate(profiles):
                profile[0] = 5 if ep >= 8 else 3
        return profiles

    monkeypatch.setattr(sys.modules[__name__], "episode_profiles", concentrated)

    def episodes(pop, header, lines):
        header["scale"] = scale
        if pop == "n4" and big_u is not None:
            lines[2]["u"][1][7] = -big_u
        if pop == "n4" and void_other:
            lines[9].update(voided=True, u=None, u_other=None)

    def draw(pop, source, seed, line):
        if pop == "n4" and source == "joint" and line["source_episode"] >= 8:
            line.update(source_episode=0, profile=concentrated(pop)[0])

    world = build(tmp_path, tweaks={
        "episodes": episodes, "final": lambda pop, doc: doc.update(scale=scale), "dev_line": draw,
    })  # fmt: skip
    run(world, tmp_path / "out")
    report = report_of(tmp_path / "out")
    item = one(report, "CCE-4")
    assert item["status"] == status
    (found,) = item["detail"]["concentrated"]
    assert (found["seat"], found["k"], found["payoff_bound"]) == (4, 3, payoff_bound)
    assert found["other_share"] == pytest.approx(other_share)
    assert found["bound"] == pytest.approx(2 * payoff_bound * other_share)
    assert item["detail"]["reading_without_the_rule"] == "inconclusive"
    assert "without the concentrated-play rule: inconclusive" in item["note"]
    # the reported variants keep the zero-variance rule, and check 3 has no such pair
    others = [i for i in report["items"] if "pairs" in i["detail"] and i is not item]
    assert others and all(i["detail"]["concentrated"] == [] for i in others)
    variants = [
        i for i in others
        if i["config"].startswith("n4") and i["detail"]["pairs"][3]["zero_variance"]
    ]  # fmt: skip
    assert len(variants) == 2 and all(i["detail"]["reading"] == "inconclusive" for i in variants)


@pytest.mark.parametrize("name", list(FAILS))
def test_a_gated_item_that_does_not_pass_fails_the_phase(tmp_path, name):
    tweaks, id_, reading = FAILS[name]
    world = build(tmp_path, tweaks=tweaks)
    out = tmp_path / "out"
    assert run(world, out) == 1
    report = report_of(out)
    assert report["verdict"] == "FAIL" and not report["void"]
    assert one(report, id_)["status"] == "fail"
    if reading is not None:
        assert one(report, id_)["detail"]["reading"] == reading
    for other in set(e.c.GATED) - {id_}:
        assert one(report, other)["status"] == "pass"


def test_the_pnl_fund_estimator_is_the_payoff_read(tmp_path):
    """Under pnl_fund a large gain on the edge alone must not reach the gated items."""

    def estimator(*args):
        args[1].update(estimator="pnl_fund")

    def dev_line(pop, source, seed, line):
        for learner in line["learners"]:
            k = (line["profile"][learner["seat"] - line["seats"][0]] + 1) % 12
            learner["edge"][k] += 50_000.0

    tweaks = {"final": estimator, "episodes": estimator, "dev_line": dev_line}
    world = build(tmp_path, tweaks=tweaks)
    out = tmp_path / "out"
    assert run(world, out) == 0
    report = report_of(out)
    assert report["estimator"] == "pnl_fund" and report["verdict"] == "PASS"
    for id_ in ("FF-BR", "CCE-4", "CCE-2"):
        assert one(report, id_)["detail"]["payoff"] == "pnl_fund"
    assert one(report, "CHECK3", "ff unselected")["detail"]["payoff"] == "edge"
    assert one(report, "CHECK3", "ff eta_b")["detail"]["payoff"] == "pnl_fund_eta_b"


def test_a_block_of_200_seeds_needs_190_eligible(tmp_path):
    def flat_inventory(pop, seed, data, tr, parents, quotes):
        if pop == "n4" and seed < 51_210:  # ten seeds with C + D = 0
            for row in quotes:
                row[4] = 0

    world = build(
        tmp_path, tweaks={"eval_seed": flat_inventory}, seeds=tuple(range(51_200, 51_400))
    )
    block = {"1": (51_200, 51_399), "rerun": (51_400, 51_599)}
    out = tmp_path / "out"
    assert run(world, out, blocks=block, min_eligible=190) == 0
    report = report_of(out)
    for side in one(report, "HS-4")["detail"].values():
        assert (side["eligible"], side["excluded"], side["evaluable"]) == (190, 10, True)
    assert one(report, "CHECK5-SPREAD-DIFF", "n1 to n2")["detail"]["n"] == 200
    again = tmp_path / "again"
    assert run(world, again, blocks=block, min_eligible=191) == 1
    report = report_of(again)
    assert one(report, "HS-4")["status"] == "unevaluable" and report["verdict"] == "FAIL"


# --------------------------------------------------------------------------------------
# Check 6, the epsilon ratio and the --s-reset header
# --------------------------------------------------------------------------------------


def test_check6_spread_uses_the_v_based_a_of_the_window_fills(tmp_path):
    """The made dealers buy 10 and sell 5 with V_t - c_t = -1 at both, so the V-based a is
    1/3 and the spread of 4 is 2.33 above 2a + 1. With the dealers' raw markout at 3 the raw
    form says 3 below: the two answers have opposite signs."""

    def raw(pop, seed, data, tr, parents, quotes):
        for d in data.meta["dealers"]:
            d["raw_markout_mean_after_burnin"] = 3.0

    world = build(tmp_path, tweaks={"eval_seed": raw})
    assert run(world, tmp_path / "out") == 0
    item = one(report_of(tmp_path / "out"), "CHECK6-SPREAD", "n4")
    assert item["estimate"] == pytest.approx(4.0 - (2.0 / 3.0 + 1.0))
    assert item["detail"]["mean_a"] == pytest.approx(1.0 / 3.0)
    assert item["detail"]["mean_raw_a"] == pytest.approx(3.0)
    assert item["detail"]["raw_form_estimate"] == pytest.approx(4.0 - 7.0)
    assert "bias" in item["detail"]["raw_form_note"]


def test_the_epsilon_ratio_is_undefined_for_a_mean_payoff_at_or_below_zero(tmp_path):
    def losses(pop, source, seed, line):
        if pop == "ff":
            for key in ld.DEVIATION_KEYS:
                line["learners"][0][key] = [x - 1_000.0 for x in line["learners"][0][key]]

    world = build(tmp_path, tweaks={"dev_line": losses})
    out = tmp_path / "out"
    run(world, out)
    seat = one(report_of(out), "FF-BR")["detail"]["seats"][0]
    assert seat["mean_payoff"] < 0 and seat["ratio"] is None
    assert seat["epsilon_upper"] is not None


def test_the_learning_header_lists_the_s_reset(tmp_path):
    world = build(tmp_path)
    out = tmp_path / "learn_out"
    argv = [*learning_argv(world, out, ("ff", "n4")), "--s-reset", "ff"]
    assert e.main(argv, settings=world.settings()) == 0
    assert json.loads((out / "learning.json").read_text("utf-8"))["s_reset"] == ["ff"]
    assert "s_reset: ['ff']" in (out / "learning.md").read_text("utf-8")
