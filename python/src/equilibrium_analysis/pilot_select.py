"""Phase 4c pilot aggregator (ADR-011 s2, the U3 rule, and s5 stage (b)).

Reads the four pilot files (fixed field, N = 4, 2, 1), checks them, and writes
``pilot_select.json``: the pooled median of log(sd_Edge) - log(sd_PnlFund) over every (pilot,
learner, pair), the estimator it selects, and S per learning run. The choice is never revisited, so
any failed check stops the tool (exit code 2) with nothing written. No mean is read or written.
"""

from __future__ import annotations

import argparse
import hashlib
import itertools
import json
import math
import statistics
import sys
from collections.abc import Sequence
from pathlib import Path
from typing import Any

PILOT_FORMAT = "equilibrium-pilot-1"
LEARNER_COUNTS = {"ff": 1, "n4": 4, "n2": 2, "n1": 1}
SEEDS = list(range(1500, 1600))  # the design's pilot block (ADR-011 s5): an exactness check
STEPS = 10_000
PAIRS = list(itertools.combinations(range(12), 2))  # k < kp over the 12 strategies of s1
ESTIMATORS = ("edge", "pnl_fund")
COUNT_KEYS = (
    "halted",
    "reproduce_failures",
    "diverged_runs",
    "maker_marketable",
    "rejected_orders",
    "rejected_cancels",
    "conservation_failures",
)
OUTPUT_NAME = "pilot_select.json"

Pilot = dict[str, Any]


class PilotError(ValueError):
    """The pilot files cannot be used to select the estimator and S."""


def _object(value: Any, keys: Sequence[str], where: str) -> dict[str, Any]:
    if not isinstance(value, dict):
        raise PilotError(f"{where} must be an object")
    for key in value:
        if key not in keys:
            raise PilotError(f"{where}: unknown key {key!r}")
    for key in keys:
        if key not in value:
            raise PilotError(f"{where}: missing key {key!r}")
    return value


def _list(value: Any, where: str) -> list[Any]:
    if not isinstance(value, list):
        raise PilotError(f"{where} must be a list")
    return value


def _str(value: Any, where: str) -> str:
    if not isinstance(value, str):
        raise PilotError(f"{where} must be a string")
    return value


def _int(value: Any, where: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise PilotError(f"{where} must be an integer")
    return value


def _number(value: Any, where: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise PilotError(f"{where} must be a number")
    try:
        out = float(value)
    except OverflowError:
        out = math.inf
    if not math.isfinite(out):
        raise PilotError(f"{where} must be finite")
    return out


def _non_negative(value: Any, where: str) -> float:
    out = _number(value, where)
    if out < 0:
        raise PilotError(f"{where} must not be negative")
    return out


def _unique_keys(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for key, value in pairs:
        if key in out:
            raise PilotError(f"duplicate key {key!r}")
        out[key] = value
    return out


def _check_provenance(value: Any, where: str) -> dict[str, Any]:
    keys = ("git_commit", "config_hash", "learning_seats", "eta", "steps", "seeds")
    p = _object(value, keys, where)
    commit = _str(p["git_commit"], f"{where}.git_commit")
    if commit in ("", "unknown") or commit.endswith("-dirty"):
        raise PilotError(f"{where}.git_commit {commit!r} is not a clean build")
    _str(p["config_hash"], f"{where}.config_hash")
    seats = [
        _int(s, f"{where}.learning_seats")
        for s in _list(p["learning_seats"], f"{where}.learning_seats")
    ]
    if seats != sorted(set(seats)):
        raise PilotError(f"{where}.learning_seats must be strictly increasing")
    _non_negative(p["eta"], f"{where}.eta")
    if _int(p["steps"], f"{where}.steps") != STEPS:
        raise PilotError(f"{where}.steps must be {STEPS}")
    seeds = [_int(s, f"{where}.seeds") for s in _list(p["seeds"], f"{where}.seeds")]
    if seeds != SEEDS:
        raise PilotError(f"{where}.seeds must be exactly {SEEDS[0]}..{SEEDS[-1]}")
    return p


def _check_learner(value: Any, where: str) -> int:
    learner = _object(value, ("seat", "pairs", *ESTIMATORS), where)
    pairs = _list(learner["pairs"], f"{where}.pairs")
    found: list[tuple[int, int]] = []
    for i, item in enumerate(pairs):
        at = f"{where}.pairs[{i}]"
        pair = _object(item, ("k", "kp", "sd_edge", "sd_pnl_fund"), at)
        found.append((_int(pair["k"], f"{at}.k"), _int(pair["kp"], f"{at}.kp")))
        for name in ESTIMATORS:
            _non_negative(pair[f"sd_{name}"], f"{at}.sd_{name}")
    if found != PAIRS:
        raise PilotError(f"{where}.pairs must be the 66 pairs k < kp in lexicographic order")
    for name in ESTIMATORS:
        at = f"{where}.{name}"
        extrema = _object(learner[name], ("max_u", "min_u"), at)
        if _number(extrema["max_u"], f"{at}.max_u") < _number(extrema["min_u"], f"{at}.min_u"):
            raise PilotError(f"{at}: max_u < min_u")
    return _int(learner["seat"], f"{where}.seat")


def parse_pilot(text: str, role: str, expected_hash: str, where: str) -> Pilot:
    """Parse one pilot file strictly and check everything that concerns it alone."""
    try:
        document = json.loads(text, object_pairs_hook=_unique_keys)
    except ValueError as err:  # JSON errors and duplicate keys
        raise PilotError(f"{where}: {err}") from None
    doc = _object(document, ("format", "provenance", "counts", "learners"), where)
    if doc["format"] != PILOT_FORMAT:
        raise PilotError(f"{where}: format must be {PILOT_FORMAT!r}")
    provenance = _check_provenance(doc["provenance"], f"{where}: provenance")
    if provenance["config_hash"] != expected_hash:
        raise PilotError(
            f"{where}: config_hash {provenance['config_hash']!r} is not the expected "
            f"{expected_hash!r} for --{role}"
        )
    counts = _object(doc["counts"], COUNT_KEYS, f"{where}: counts")
    for key in COUNT_KEYS:
        if _int(counts[key], f"{where}: counts.{key}") != 0:
            raise PilotError(f"{where}: counts.{key} is {counts[key]}, not 0")
    learners = _list(doc["learners"], f"{where}: learners")
    seats = [_check_learner(x, f"{where}: learners[{i}]") for i, x in enumerate(learners)]
    if seats != provenance["learning_seats"]:
        raise PilotError(f"{where}: the learners' seats do not match learning_seats")
    if len(seats) != LEARNER_COUNTS[role]:
        raise PilotError(f"{where}: --{role} needs {LEARNER_COUNTS[role]} learners")
    return doc


def _log_ratio(pair: dict[str, Any], where: str) -> tuple[float, bool]:
    """log(sd_edge) - log(sd_pnl_fund), and whether the pair is a tie (both sds 0)."""
    edge, fund = pair["sd_edge"], pair["sd_pnl_fund"]
    if edge == 0 and fund == 0:
        return 0.0, True
    if edge == 0 or fund == 0:
        raise PilotError(f"{where}: exactly one sd is 0 (a defect, ADR-011 s2)")
    return math.log(edge) - math.log(fund), False


def select(pilots: dict[str, Pilot]) -> dict[str, Any]:
    """The statistic, its counts, the estimator and S per run, from the four checked pilots."""
    for key in ("eta", "git_commit"):
        if len({p["provenance"][key] for p in pilots.values()}) != 1:
            raise PilotError(f"{key} is not the same in all four pilot files")
    ratios: list[float] = []
    ties = 0
    for role, doc in pilots.items():
        for learner in doc["learners"]:
            for pair in learner["pairs"]:
                where = f"{role} seat {learner['seat']} pair ({pair['k']}, {pair['kp']})"
                ratio, tie = _log_ratio(pair, where)
                ratios.append(ratio)
                ties += tie
    statistic = statistics.median(ratios)  # even count: the mean of the two middle values
    estimator = "edge" if statistic < 0 else "pnl_fund"
    scales: dict[str, float] = {}
    for role, doc in pilots.items():
        scale = 2.0 * max(
            abs(float(learner[estimator][key]))
            for learner in doc["learners"]
            for key in ("max_u", "min_u")
        )
        if scale == 0 or not math.isfinite(scale):
            raise PilotError(f"S for {role} is {scale} under {estimator}")
        scales[role] = scale
    return {
        "statistic": statistic,
        "counts": {"pairs": len(ratios), "ties": ties},
        "estimator": estimator,
        "S": scales,
    }


def aggregate(files: dict[str, Path], expected: dict[str, str]) -> dict[str, Any]:
    """Check the four files against their expected config hashes and select."""
    if len(set(expected.values())) != len(expected):
        raise PilotError("the four expected config hashes must be distinct")
    pilots: dict[str, Pilot] = {}
    digests: dict[str, str] = {}
    for role, path in files.items():
        try:
            raw = path.read_bytes()
            text = raw.decode("utf-8")
        except (OSError, UnicodeDecodeError) as err:
            raise PilotError(f"{path}: {err}") from None
        digests[role] = hashlib.sha256(raw).hexdigest()
        pilots[role] = parse_pilot(text, role, expected[role], str(path))
    result = select(pilots)
    common = pilots["ff"]["provenance"]
    result["provenance"] = {
        "config_hashes": dict(expected),
        "git_commit": common["git_commit"],
        "eta": common["eta"],
        "files_sha256": digests,
    }
    return result


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="pilot_select", description=__doc__)
    for role in LEARNER_COUNTS:
        parser.add_argument(f"--{role}", required=True, type=Path, help="pilot file")
        parser.add_argument(f"--expect-{role}", required=True, help="its config hash")
    parser.add_argument("--out", required=True, type=Path, help="output directory")
    args = vars(parser.parse_args(argv))
    target = args["out"] / OUTPUT_NAME
    try:
        result = aggregate(
            {role: args[role] for role in LEARNER_COUNTS},
            {role: args[f"expect_{role}"] for role in LEARNER_COUNTS},
        )
        target.parent.mkdir(parents=True, exist_ok=True)
        with target.open("x", encoding="utf-8", newline="\n") as handle:
            handle.write(json.dumps(result, indent=2, allow_nan=False) + "\n")
    except FileExistsError:
        print(f"pilot_select: {target} exists and is never overwritten", file=sys.stderr)
        return 2
    except (OSError, PilotError) as err:
        print(f"pilot_select: {err}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
