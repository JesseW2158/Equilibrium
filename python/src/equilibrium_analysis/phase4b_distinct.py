"""Distinctness of the Phase 4c strategy grid (ADR-010 s4), from the shadow tool's JSONL.

One JSON line per seed (seeds 1,200-1,299 only): the 24 strategies in the order placement
(improve, join, behind) x s (1, 4) x f (1, 2, 4, 8), the quote counts ``differ[qi][pair]`` over the
276 pairs (i < j, lexicographic) at q in {-5, 0, +5} lots, and the number of acts. The counts are
pooled over seeds. The rule:

* two strategies are distinct if they differ on at least 10% of acts at some q;
* ``f_high`` is the first candidate in {2, 4, 8} for which (1) every pair differing only in f
  (1 against f_high, same placement and s) is distinct and (2) every pair differing only in s, or
  only in placement, is distinct at f = 1 and at f = f_high (ADR-010 s4, clarification of
  2026-12-01);
* if no candidate meets both, ``f_high`` = 8 and ``grid_not_fully_distinct`` is true (exit code 3;
  the 4c header review decides). The report lists, per candidate, the failing pairs with their
  minimum and maximum differing share over q.
"""

from __future__ import annotations

import argparse
import itertools
import json
import sys
from collections.abc import Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from equilibrium_analysis import seeds as seedrange

SEED_RANGE = (1_200, 1_299)
PLACEMENTS = ("improve", "join", "behind")
SKEWS = (1, 4)
FLOORS = (1, 2, 4, 8)
F_CANDIDATES = (2, 4, 8)
Q_LOTS = (-5, 0, 5)
MIN_FRACTION_NUM, MIN_FRACTION_DEN = 1, 10  # at least 10% of acts

STRATEGIES: tuple[tuple[tuple[str, Any], ...], ...] = tuple(
    tuple({"placement": p, "s": s, "f": f}.items())
    for p in PLACEMENTS
    for s in SKEWS
    for f in FLOORS
)
PAIRS: tuple[tuple[int, int], ...] = tuple(itertools.combinations(range(len(STRATEGIES)), 2))
_PAIR_INDEX = {pair: k for k, pair in enumerate(PAIRS)}


class DistinctError(ValueError):
    """The shadow output is malformed or inconsistent."""


def _strategy(i: int) -> dict[str, Any]:
    return dict(STRATEGIES[i])


def strategy_index(placement: str, s: int, f: int) -> int:
    return PLACEMENTS.index(placement) * 8 + SKEWS.index(s) * 4 + FLOORS.index(f)


@dataclass
class Result:
    n_seeds: int
    acts: int
    counts: list[list[int]]  # [qi][pair]
    f_high: int
    floor_inert: bool
    grid_not_fully_distinct: bool
    # candidate f -> failed pairs, each "kind: a vs b (min share, max share over q)"
    failures: dict[int, list[str]] = field(default_factory=dict)
    estimators_consistent: bool = True
    config_hash: str = ""

    def fraction(self, i: int, j: int, qi: int) -> float:
        return self.counts[qi][_PAIR_INDEX[(min(i, j), max(i, j))]] / self.acts

    def distinct(self, i: int, j: int) -> bool:
        k = _PAIR_INDEX[(min(i, j), max(i, j))]
        return any(row[k] * MIN_FRACTION_DEN >= self.acts * MIN_FRACTION_NUM for row in self.counts)

    def share_range(self, i: int, j: int) -> tuple[float, float]:
        shares = [self.fraction(i, j, qi) for qi in range(len(self.counts))]
        return min(shares), max(shares)

    def to_dict(self) -> dict[str, Any]:
        return {
            "n_seeds": self.n_seeds,
            "acts": self.acts,
            "f_high": self.f_high,
            "floor_inert": self.floor_inert,
            "grid_not_fully_distinct": self.grid_not_fully_distinct,
            "failures": {str(k): v for k, v in self.failures.items()},
            "estimators_consistent": self.estimators_consistent,
            "config_hash": self.config_hash,
        }


def _name(i: int) -> str:
    s = _strategy(i)
    return f"{s['placement']}/s{s['s']}/f{s['f']}"


def _check_line(line: dict[str, Any]) -> None:
    where = f"seed {line.get('seed')}"
    try:
        if line["strategies"] != [dict(x) for x in STRATEGIES]:
            raise DistinctError(f"{where}: strategies are not the 24 in the agreed order")
        if line["q_lots"] != list(Q_LOTS):
            raise DistinctError(f"{where}: q_lots is not {list(Q_LOTS)}")
        acts = line["acts"]
        if not isinstance(acts, int) or acts < 1:
            raise DistinctError(f"{where}: acts must be a positive integer")
        differ = line["differ"]
        if len(differ) != len(Q_LOTS) or any(len(row) != len(PAIRS) for row in differ):
            raise DistinctError(f"{where}: differ must be 3 rows of {len(PAIRS)} counts")
        for row in differ:
            if any(not isinstance(c, int) or c < 0 or c > acts for c in row):
                raise DistinctError(f"{where}: a count is outside 0..acts")
        line["config_hash"], line["estimators_consistent"], line["seed"]  # noqa: B018
    except (KeyError, TypeError) as err:
        raise DistinctError(f"{where}: malformed line ({err!r})") from err


def analyze_lines(lines: Sequence[dict[str, Any]]) -> Result:
    if not lines:
        raise DistinctError("no shadow lines")
    for line in lines:
        _check_line(line)
    seedrange.check_range([x["seed"] for x in lines], [SEED_RANGE])
    hashes = {x["config_hash"] for x in lines}
    if len(hashes) != 1:
        raise DistinctError("the seeds were not run on one config")
    acts = sum(x["acts"] for x in lines)
    counts = [
        [sum(x["differ"][qi][k] for x in lines) for k in range(len(PAIRS))]
        for qi in range(len(Q_LOTS))
    ]
    res = Result(
        n_seeds=len(lines),
        acts=acts,
        counts=counts,
        f_high=8,
        floor_inert=False,
        grid_not_fully_distinct=True,
        estimators_consistent=all(x["estimators_consistent"] for x in lines),
        config_hash=next(iter(hashes)),
    )

    def fail(kind: str, i: int, j: int) -> str:
        lo, hi = res.share_range(i, j)
        return f"{kind}: {_name(i)} vs {_name(j)} (min {lo:.4f}, max {hi:.4f})"

    def failed_pairs(fc: int) -> tuple[list[str], list[str]]:
        f_bad = []
        for p in PLACEMENTS:
            for s in SKEWS:
                i, j = strategy_index(p, s, 1), strategy_index(p, s, fc)
                if not res.distinct(i, j):
                    f_bad.append(fail("f only", i, j))
        sp_bad: list[str] = []
        for f in (1, fc):
            for p in PLACEMENTS:
                i, j = strategy_index(p, 1, f), strategy_index(p, 4, f)
                if not res.distinct(i, j):
                    sp_bad.append(fail("s only", i, j))
            for s in SKEWS:
                for pa, pb in itertools.combinations(PLACEMENTS, 2):
                    i, j = strategy_index(pa, s, f), strategy_index(pb, s, f)
                    if not res.distinct(i, j):
                        sp_bad.append(fail("placement only", i, j))
        return f_bad, sp_bad

    f_failed_everywhere = True
    chosen = False
    for fc in F_CANDIDATES:
        f_bad, sp_bad = failed_pairs(fc)
        res.failures[fc] = [*f_bad, *sp_bad]
        f_failed_everywhere = f_failed_everywhere and bool(f_bad)
        if not chosen and not f_bad and not sp_bad:
            res.f_high, res.grid_not_fully_distinct, chosen = fc, False, True
    res.floor_inert = f_failed_everywhere
    return res


def read_lines(paths: Sequence[Path]) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for path in paths:
        text = Path(path).read_text(encoding="utf-8")
        try:
            out.extend(json.loads(x) for x in text.splitlines() if x.strip())
        except json.JSONDecodeError as err:
            raise DistinctError(f"{path}: {err}") from err
    return out


def analyze(paths: Sequence[Path]) -> Result:
    return analyze_lines(read_lines(paths))


def report_markdown(res: Result) -> str:
    out = [
        "# Phase 4c grid distinctness (ADR-010 s4)",
        "",
        f"{res.n_seeds} shadow seeds, {res.acts} acts pooled. Distinct: at least 10% of acts "
        "differ at some q in {-5, 0, +5} lots.",
        "",
        f"**f_high = {res.f_high}**",
        f"grid_not_fully_distinct = {str(res.grid_not_fully_distinct).lower()}",
    ]
    if res.floor_inert:
        out.append("floor inert (every candidate has a non-distinct f-only pair)")
    out += ["", "Per candidate, pairs that are not distinct (min and max share over q):", ""]
    for fc, bad in res.failures.items():
        out.append(f"- f = {fc}: {'none' if not bad else ''}".rstrip())
        out += [f"  - {x}" for x in bad]
    ok = "ok" if res.estimators_consistent else "FAIL"
    out += ["", f"Estimator consistency flags: {ok}", ""]
    return "\n".join(out)


def main_exit_code(res: Result) -> int:
    return 0 if not res.grid_not_fully_distinct and res.estimators_consistent else 3


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="phase4b_distinct", description=__doc__)
    parser.add_argument("--in", dest="inputs", nargs="+", required=True, help="shadow JSONL files")
    parser.add_argument("--out", help="directory for distinct.md and distinct.json")
    args = parser.parse_args(argv)
    try:
        res = analyze([Path(x) for x in args.inputs])
    except (DistinctError, seedrange.SeedRangeError, OSError) as err:
        print(f"phase4b_distinct: {err}", file=sys.stderr)
        return 2
    text = report_markdown(res)
    if args.out:
        out = Path(args.out)
        out.mkdir(parents=True, exist_ok=True)
        (out / "distinct.md").write_text(text, "utf-8")
        (out / "distinct.json").write_text(json.dumps(res.to_dict(), indent=2) + "\n", "utf-8")
    else:
        print(text)
    return main_exit_code(res)


if __name__ == "__main__":
    sys.exit(main())
