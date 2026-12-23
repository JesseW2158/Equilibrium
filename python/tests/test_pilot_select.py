"""Tests for equilibrium_analysis.pilot_select (ADR-011 s2 U3 rule, s5 aggregator)."""

from __future__ import annotations

import hashlib
import itertools
import json
import math
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

from equilibrium_analysis import pilot_select as ps

ROLES = ("ff", "n4", "n2", "n1")
SEATS = {"ff": [4], "n4": [4, 5, 6, 7], "n2": [4, 5], "n1": [4]}
HASHES = {"ff": "00000000000000ff", "n4": "0000000000000004",
          "n2": "0000000000000002", "n1": "0000000000000001"}  # fmt: skip
PAIRS = list(itertools.combinations(range(12), 2))
COMMIT = "0123456789abcdef0123456789abcdef01234567"
COUNTS = (
    "halted",
    "reproduce_failures",
    "diverged_runs",
    "maker_marketable",
    "rejected_orders",
    "rejected_cancels",
    "conservation_failures",
)

Doc = dict[str, Any]


def pilot(role: str, log_ratio: float = 1.0) -> Doc:
    """A clean pilot file whose 66 pairs of every learner have log(sd_edge/sd_pnl_fund)
    equal to ``log_ratio``."""
    return {
        "format": "equilibrium-pilot-1",
        "provenance": {
            "git_commit": COMMIT,
            "config_hash": HASHES[role],
            "learning_seats": list(SEATS[role]),
            "eta": 0.0,
            "steps": 10_000,
            "seeds": list(range(1500, 1600)),
        },
        "counts": dict.fromkeys(COUNTS, 0),
        "learners": [
            {
                "seat": seat,
                "pairs": [
                    {"k": k, "kp": kp, "sd_edge": math.exp(log_ratio), "sd_pnl_fund": 1.0}
                    for k, kp in PAIRS
                ],
                "edge": {"max_u": 10.0, "min_u": -5.0},
                "pnl_fund": {"max_u": 20.0, "min_u": -30.0},
            }
            for seat in SEATS[role]
        ],
    }


def pilots(log_ratios: dict[str, float] | None = None) -> dict[str, Doc]:
    ratios = log_ratios or {}
    return {role: pilot(role, ratios.get(role, 1.0)) for role in ROLES}


def args_for(tmp_path: Path, docs: dict[str, Doc | str]) -> list[str]:
    args: list[str] = []
    for role in ROLES:
        path = tmp_path / f"{role}.json"
        doc = docs[role]
        path.write_text(doc if isinstance(doc, str) else json.dumps(doc), encoding="utf-8")
        args += [f"--{role}", str(path), f"--expect-{role}", HASHES[role]]
    return [*args, "--out", str(tmp_path / "out")]


def run_ok(tmp_path: Path, docs: dict[str, Doc]) -> Doc:
    assert ps.main(args_for(tmp_path, docs)) == 0
    return json.loads((tmp_path / "out" / "pilot_select.json").read_text(encoding="utf-8"))


def assert_refused(
    tmp_path: Path, args: list[str], capsys: pytest.CaptureFixture[str], message: str
) -> None:
    assert ps.main(args) == 2
    err = capsys.readouterr().err
    assert message in err, err
    assert not (tmp_path / "out").exists()


def test_count_keys_are_in_the_order_the_runner_writes_them() -> None:
    assert ps.COUNT_KEYS == COUNTS


def test_output_keys_and_provenance(tmp_path: Path) -> None:
    out = run_ok(tmp_path, pilots())
    assert set(out) == {"statistic", "counts", "estimator", "S", "provenance"}
    assert out["counts"] == {"pairs": 528, "ties": 0}
    assert set(out["S"]) == set(ROLES)
    assert out["provenance"] == {
        "config_hashes": HASHES,
        "git_commit": COMMIT,
        "eta": 0.0,
        "files_sha256": {
            role: hashlib.sha256((tmp_path / f"{role}.json").read_bytes()).hexdigest()
            for role in ROLES
        },
    }
    assert "mean" not in json.dumps(out)


def test_pooled_median_beats_three_pilots_favouring_pnl_fund(tmp_path: Path) -> None:
    out = run_ok(tmp_path, pilots({"ff": 1.0, "n4": -2.0, "n2": 1.0, "n1": 1.0}))
    assert out["statistic"] == pytest.approx(-0.5)
    assert out["estimator"] == "edge"


def test_positive_statistic_selects_pnl_fund_and_its_extrema(tmp_path: Path) -> None:
    out = run_ok(tmp_path, pilots())
    assert out["statistic"] == pytest.approx(1.0)
    assert out["estimator"] == "pnl_fund"
    assert out["S"] == dict.fromkeys(ROLES, 60.0)


def test_scale_is_twice_the_largest_abs_u_over_the_runs_learners(tmp_path: Path) -> None:
    docs = pilots(dict.fromkeys(ROLES, -1.0))
    docs["n4"]["learners"][2]["edge"] = {"max_u": 7.0, "min_u": -50.0}
    docs["n2"]["learners"][1]["edge"] = {"max_u": 40.0, "min_u": 1.0}
    docs["n4"]["learners"][0]["pnl_fund"] = {"max_u": 1e6, "min_u": 0.0}  # not selected
    out = run_ok(tmp_path, docs)
    assert out["estimator"] == "edge"
    assert out["S"] == {"ff": 20.0, "n4": 100.0, "n2": 80.0, "n1": 20.0}


def test_statistic_exactly_zero_selects_pnl_fund(tmp_path: Path) -> None:
    out = run_ok(tmp_path, pilots(dict.fromkeys(ROLES, 0.0)))
    assert out["statistic"] == 0.0
    assert out["estimator"] == "pnl_fund"
    assert out["counts"]["ties"] == 0


def test_both_sds_zero_is_a_tie_with_log_ratio_zero(tmp_path: Path) -> None:
    docs = pilots({"ff": -1.0, "n4": -1.0, "n2": 1.0, "n1": 1.0})
    for pair in docs["n4"]["learners"][0]["pairs"]:
        pair["sd_edge"] = pair["sd_pnl_fund"] = 0.0
    # 264 values at -1 or 0: 66 (ff) + 198 (n4) at -1, 66 ties, 198 at +1.
    out = run_ok(tmp_path, docs)
    assert out["counts"] == {"pairs": 528, "ties": 66}
    assert out["statistic"] == pytest.approx(-0.5)


@pytest.mark.parametrize("key", ["sd_edge", "sd_pnl_fund"])
def test_exactly_one_sd_zero_stops(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], key: str
) -> None:
    docs = pilots()
    docs["n2"]["learners"][1]["pairs"][3][key] = 0.0
    assert_refused(tmp_path, args_for(tmp_path, docs), capsys, "exactly one sd is 0")


@pytest.mark.parametrize("extreme", [0.0, 1e308])
def test_zero_or_non_finite_scale_stops(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], extreme: float
) -> None:
    docs = pilots()
    docs["n1"]["learners"][0]["pnl_fund"] = {"max_u": extreme, "min_u": -extreme}
    assert_refused(tmp_path, args_for(tmp_path, docs), capsys, "S for n1")


def _set(role: str, *path: str | int, value: Any) -> Callable[[dict[str, Doc]], None]:
    def mutate(docs: dict[str, Doc]) -> None:
        node: Any = docs[role]
        for step in path[:-1]:
            node = node[step]
        node[path[-1]] = value

    return mutate


def _delete(role: str, *path: str | int) -> Callable[[dict[str, Doc]], None]:
    def mutate(docs: dict[str, Doc]) -> None:
        node: Any = docs[role]
        for step in path[:-1]:
            node = node[step]
        del node[path[-1]]

    return mutate


def _all_commits(commit: str) -> Callable[[dict[str, Doc]], None]:
    def mutate(docs: dict[str, Doc]) -> None:
        for doc in docs.values():
            doc["provenance"]["git_commit"] = commit

    return mutate


PAIR = ("learners", 0, "pairs", 0)
REFUSALS: dict[str, tuple[Callable[[dict[str, Doc]], None], str]] = {
    "format": (_set("ff", "format", value="equilibrium-pilot-2"), "format"),
    "config hash": (
        _set("n2", "provenance", "config_hash", value="deadbeefdeadbeef"),
        "config_hash",
    ),
    "seed missing": (
        _set("ff", "provenance", "seeds", value=list(range(1500, 1599))),
        "seeds",
    ),
    "seed block": (
        _set("n4", "provenance", "seeds", value=list(range(1400, 1500))),
        "seeds",
    ),
    "seed repeated": (
        _set("n4", "provenance", "seeds", value=[*range(1500, 1600), 1599]),
        "seeds",
    ),
    "steps": (_set("n1", "provenance", "steps", value=9999), "steps"),
    "eta differs": (_set("n1", "provenance", "eta", value=63.4), "eta"),
    "eta infinite": (_set("ff", "provenance", "eta", value=math.inf), "eta"),
    "commit differs": (_set("n4", "provenance", "git_commit", value="f" * 40), "git_commit"),
    "commit dirty": (_all_commits(COMMIT + "-dirty"), "git_commit"),
    "commit empty": (_all_commits(""), "git_commit"),
    "commit unknown": (_all_commits("unknown"), "git_commit"),
    **{f"count {name}": (_set("n2", "counts", name, value=1), name) for name in COUNTS},
    "learner count": (
        lambda docs: (
            docs["n4"]["learners"].pop(),
            docs["n4"]["provenance"]["learning_seats"].pop(),
        ),
        "4 learners",
    ),
    "learners not the seats": (_set("n2", "learners", 1, "seat", value=6), "learning_seats"),
    "learner missing": (_delete("n2", "learners", 1), "learning_seats"),
    "seat repeated": (
        _set("n2", "provenance", "learning_seats", value=[4, 4]),
        "learning_seats",
    ),
    "unknown key top": (_set("ff", "mean_u", value=1.0), "unknown key"),
    "unknown key provenance": (_set("ff", "provenance", "S", value=1.0), "unknown key"),
    "unknown key counts": (_set("ff", "counts", "clipped", value=0), "unknown key"),
    "unknown key learner": (_set("ff", "learners", 0, "mean_u", value=1.0), "unknown key"),
    "unknown key pair": (_set("ff", *PAIR, "mean_diff", value=1.0), "unknown key"),
    "unknown key extrema": (
        _set("ff", "learners", 0, "edge", "mean_u", value=1.0),
        "unknown key",
    ),
    "missing key top": (_delete("ff", "counts"), "missing key"),
    "missing key provenance": (_delete("ff", "provenance", "eta"), "missing key"),
    "missing key counts": (_delete("ff", "counts", "halted"), "missing key"),
    "a file without diverged_runs": (_delete("n4", "counts", "diverged_runs"), "diverged_runs"),
    "missing key learner": (_delete("ff", "learners", 0, "edge"), "missing key"),
    "missing key pair": (_delete("ff", *PAIR, "sd_edge"), "missing key"),
    "missing key extrema": (_delete("ff", "learners", 0, "pnl_fund", "min_u"), "missing key"),
    "bool as int": (_set("ff", "counts", "halted", value=False), "halted"),
    "float as int": (_set("ff", "learners", 0, "seat", value=4.0), "seat"),
    "string as number": (_set("ff", *PAIR, "sd_edge", value="1.0"), "sd_edge"),
    "bool as number": (_set("ff", "provenance", "eta", value=False), "eta"),
    "commit not a string": (_set("ff", "provenance", "git_commit", value=1), "git_commit"),
    "learners not a list": (_set("ff", "learners", value={}), "learners"),
    "counts not an object": (_set("ff", "counts", value=[]), "counts"),
    "sd negative": (_set("ff", *PAIR, "sd_edge", value=-1.0), "sd_edge"),
    "sd nan": (_set("ff", *PAIR, "sd_pnl_fund", value=math.nan), "sd_pnl_fund"),
    "sd infinite": (_set("ff", *PAIR, "sd_edge", value=math.inf), "sd_edge"),
    "sd huge integer": (_set("ff", *PAIR, "sd_edge", value=10**400), "sd_edge"),
    "max_u nan": (_set("ff", "learners", 0, "edge", "max_u", value=math.nan), "max_u"),
    "max below min": (
        _set("ff", "learners", 0, "edge", value={"max_u": -1.0, "min_u": 1.0}),
        "max_u < min_u",
    ),
    "pair missing": (_delete("ff", *PAIR), "66 pairs"),
    "pair order": (_set("ff", *PAIR, "kp", value=2), "66 pairs"),
}


@pytest.mark.parametrize("case", REFUSALS)
def test_refusals_write_nothing(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], case: str
) -> None:
    mutate, message = REFUSALS[case]
    docs = pilots()
    mutate(docs)
    assert_refused(tmp_path, args_for(tmp_path, docs), capsys, message)


def test_duplicate_json_key_is_refused(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    docs: dict[str, Doc | str] = dict(pilots())
    docs["ff"] = json.dumps(docs["ff"]).replace('"halted": 0', '"halted": 3, "halted": 0')
    assert_refused(tmp_path, args_for(tmp_path, docs), capsys, "duplicate key")


def test_invalid_json_is_refused(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    docs: dict[str, Doc | str] = dict(pilots())
    docs["n1"] = json.dumps(docs["n1"])[:-10]
    assert_refused(tmp_path, args_for(tmp_path, docs), capsys, "n1.json")


def test_missing_file_is_refused(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    args = args_for(tmp_path, pilots())
    (tmp_path / "n2.json").unlink()
    assert_refused(tmp_path, args, capsys, "n2.json")


def test_one_file_in_two_roles_is_refused(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    args = args_for(tmp_path, pilots())
    args[args.index("--ff") + 1] = str(tmp_path / "n1.json")
    args[args.index("--expect-ff") + 1] = HASHES["n1"]
    assert_refused(tmp_path, args, capsys, "distinct")


@pytest.mark.parametrize("flag", [f"--{p}{r}" for p in ("", "expect-") for r in ROLES])
def test_every_role_is_required(tmp_path: Path, flag: str) -> None:
    args = args_for(tmp_path, pilots())
    i = args.index(flag)
    del args[i : i + 2]
    with pytest.raises(SystemExit) as stop:
        ps.main(args)
    assert stop.value.code == 2
    assert not (tmp_path / "out").exists()


def test_existing_output_is_not_overwritten(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    args = args_for(tmp_path, pilots())
    (tmp_path / "out").mkdir()
    target = tmp_path / "out" / "pilot_select.json"
    target.write_text("earlier", encoding="utf-8")
    assert ps.main(args) == 2
    assert "pilot_select.json" in capsys.readouterr().err
    assert target.read_text(encoding="utf-8") == "earlier"
