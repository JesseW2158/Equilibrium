"""Distinctness of the Phase 4c strategy grid (ADR-010 s4, ADR-011 s1), from shadow JSONL.

One JSON line per seed: the strategies in the order placement (improve, join, behind) x s (1, 4)
x f (the grid's floors), the quote counts ``differ[qi][pair]`` over the pairs (i < j,
lexicographic) at q in {-5, 0, +5} lots, and the number of acts. The counts are pooled over seeds.
Two strategies are distinct if they differ on at least 10% of acts at some q.

``--grid 4b`` (the default): floors 1, 2, 4, 8 (276 pairs), seeds in 1,200-1,299. The rule:

* ``f_high`` is the first candidate in {2, 4, 8} for which (1) every pair differing only in f
  (1 against f_high, same placement and s) is distinct and (2) every pair differing only in s, or
  only in placement, is distinct at f = 1 and at f = f_high (ADR-010 s4, clarification of
  2026-12-01);
* if no candidate meets both, ``f_high`` = 8 and ``grid_not_fully_distinct`` is true (exit code 3;
  the 4c header review decides). The report lists, per candidate, the failing pairs with their
  minimum and maximum differing share over q.

``--grid 4c``: floors 0, 1 (66 pairs), seeds exactly 1,400-1,499, 10,000 steps each. Every pair
differing only in f, and every pair differing only in s or only in placement at f = 0 and at f = 1,
must be distinct; a failing pair sets ``grid_not_fully_distinct`` (exit code 3). Every pair with no
differing act at any q is listed as a behavioural duplicate.

``--grid 4c --regime light`` (ADR-012 step 3): the 4c rule on seeds exactly 2,600-2,699.
"""

from __future__ import annotations

import argparse
import dataclasses
import itertools
import json
import sys
from collections.abc import Sequence
from dataclasses import dataclass, field
from functools import cached_property
from pathlib import Path
from typing import Any

from equilibrium_analysis import seeds as seedrange

PLACEMENTS = ("improve", "join", "behind")
SKEWS = (1, 4)
F_CANDIDATES = (2, 4, 8)
Q_LOTS = (-5, 0, 5)
MIN_FRACTION_NUM, MIN_FRACTION_DEN = 1, 10  # at least 10% of acts


@dataclass(frozen=True)
class Grid:
    """The floor set of a strategy grid and the seeds its shadow run must use."""

    floors: tuple[int, ...]
    seed_range: tuple[int, int]
    every_seed: bool = False  # every seed of seed_range must be present
    steps: int | None = None  # the steps every line must have run; None: not checked

    @cached_property
    def strategies(self) -> tuple[tuple[tuple[str, Any], ...], ...]:
        return tuple(
            tuple({"placement": p, "s": s, "f": f}.items())
            for p in PLACEMENTS
            for s in SKEWS
            for f in self.floors
        )

    @cached_property
    def pairs(self) -> tuple[tuple[int, int], ...]:
        return tuple(itertools.combinations(range(len(self.strategies)), 2))

    def index(self, placement: str, s: int, f: int) -> int:
        block = PLACEMENTS.index(placement) * len(SKEWS) + SKEWS.index(s)
        return block * len(self.floors) + self.floors.index(f)

    def pair_index(self, i: int, j: int) -> int:
        lo, hi = min(i, j), max(i, j)
        return lo * (2 * len(self.strategies) - lo - 1) // 2 + (hi - lo - 1)

    def name(self, i: int) -> str:
        s = dict(self.strategies[i])
        return f"{s['placement']}/s{s['s']}/f{s['f']}"


GRID_4B = Grid(floors=(1, 2, 4, 8), seed_range=(1_200, 1_299))
GRID_4C = Grid(floors=(0, 1), seed_range=(1_400, 1_499), every_seed=True, steps=10_000)
GRID_4C_LIGHT = dataclasses.replace(GRID_4C, seed_range=(2_600, 2_699))  # ADR-012 step 3
GRIDS = {"4b": GRID_4B, "4c": GRID_4C}
STRATEGIES = GRID_4B.strategies
PAIRS = GRID_4B.pairs


class DistinctError(ValueError):
    """The shadow output is malformed or inconsistent."""


@dataclass
class Result:
    n_seeds: int
    acts: int
    counts: list[list[int]]  # [qi][pair]
    f_high: int | None  # None for a grid without candidates (4c), as floor_inert
    floor_inert: bool | None
    grid_not_fully_distinct: bool
    # higher f of the pair rule -> failed pairs, each "kind: a vs b (min share, max share over q)"
    failures: dict[int, list[str]] = field(default_factory=dict)
    estimators_consistent: bool = True
    config_hash: str = ""
    grid: Grid = GRID_4B
    duplicates: list[str] = field(default_factory=list)  # 4c only

    def fraction(self, i: int, j: int, qi: int) -> float:
        return self.counts[qi][self.grid.pair_index(i, j)] / self.acts

    def distinct(self, i: int, j: int) -> bool:
        k = self.grid.pair_index(i, j)
        return any(row[k] * MIN_FRACTION_DEN >= self.acts * MIN_FRACTION_NUM for row in self.counts)

    def share_range(self, i: int, j: int) -> tuple[float, float]:
        shares = [self.fraction(i, j, qi) for qi in range(len(self.counts))]
        return min(shares), max(shares)

    def to_dict(self) -> dict[str, Any]:
        out: dict[str, Any] = {"n_seeds": self.n_seeds, "acts": self.acts}
        if self.grid == GRID_4C_LIGHT:  # absent otherwise, so that the others are as before
            out = {"regime": "light", **out}
        if self.f_high is not None:
            out |= {"f_high": self.f_high, "floor_inert": self.floor_inert}
        out["grid_not_fully_distinct"] = self.grid_not_fully_distinct
        if self.f_high is None:
            out["failures"] = self.failures[self.grid.floors[-1]]
            out["duplicates"] = self.duplicates
        else:
            out["failures"] = {str(k): v for k, v in self.failures.items()}
        out["estimators_consistent"] = self.estimators_consistent
        out["config_hash"] = self.config_hash
        return out


def _check_line(line: dict[str, Any], grid: Grid) -> None:
    where = f"seed {line.get('seed')}"
    try:
        if line["strategies"] != [dict(x) for x in grid.strategies]:
            n = len(grid.strategies)
            raise DistinctError(f"{where}: strategies are not the {n} in the agreed order")
        if line["q_lots"] != list(Q_LOTS):
            raise DistinctError(f"{where}: q_lots is not {list(Q_LOTS)}")
        acts = line["acts"]
        if not isinstance(acts, int) or acts < 1:
            raise DistinctError(f"{where}: acts must be a positive integer")
        differ = line["differ"]
        if len(differ) != len(Q_LOTS) or any(len(row) != len(grid.pairs) for row in differ):
            raise DistinctError(f"{where}: differ must be 3 rows of {len(grid.pairs)} counts")
        for row in differ:
            if any(not isinstance(c, int) or c < 0 or c > acts for c in row):
                raise DistinctError(f"{where}: a count is outside 0..acts")
        if grid.steps is not None and line["steps"] != grid.steps:
            raise DistinctError(f"{where}: steps is not {grid.steps}")
        if not isinstance(line["estimators_consistent"], bool):
            raise DistinctError(f"{where}: estimators_consistent must be true or false")
        line["config_hash"], line["seed"]  # noqa: B018
    except (KeyError, TypeError) as err:
        raise DistinctError(f"{where}: malformed line ({err!r})") from err


def analyze_lines(lines: Sequence[dict[str, Any]], grid: Grid = GRID_4B) -> Result:
    if not lines:
        raise DistinctError("no shadow lines")
    for line in lines:
        _check_line(line, grid)
    seedrange.check_range([x["seed"] for x in lines], [grid.seed_range])
    lo, hi = grid.seed_range
    if grid.every_seed and len(lines) != hi - lo + 1:  # check_range refused repeats and others
        raise seedrange.SeedRangeError(f"every seed of {lo}..{hi} is required, got {len(lines)}")
    hashes = {x["config_hash"] for x in lines}
    if len(hashes) != 1:
        raise DistinctError("the seeds were not run on one config")
    acts = sum(x["acts"] for x in lines)
    counts = [
        [sum(x["differ"][qi][k] for x in lines) for k in range(len(grid.pairs))]
        for qi in range(len(Q_LOTS))
    ]
    res = Result(
        n_seeds=len(lines),
        acts=acts,
        counts=counts,
        f_high=None,
        floor_inert=None,
        grid_not_fully_distinct=True,
        estimators_consistent=all(x["estimators_consistent"] for x in lines),
        config_hash=next(iter(hashes)),
        grid=grid,
    )

    def fail(kind: str, i: int, j: int) -> str:
        lo, hi = res.share_range(i, j)
        return f"{kind}: {grid.name(i)} vs {grid.name(j)} (min {lo:.4f}, max {hi:.4f})"

    def failed_pairs(f_low: int, f_up: int) -> tuple[list[str], list[str]]:
        """Pairs differing only in f (f_low against f_up), then those differing only in s or
        only in placement at either floor, that are not distinct."""
        f_bad = []
        for p in PLACEMENTS:
            for s in SKEWS:
                i, j = grid.index(p, s, f_low), grid.index(p, s, f_up)
                if not res.distinct(i, j):
                    f_bad.append(fail("f only", i, j))
        sp_bad: list[str] = []
        for f in (f_low, f_up):
            for p in PLACEMENTS:
                i, j = grid.index(p, 1, f), grid.index(p, 4, f)
                if not res.distinct(i, j):
                    sp_bad.append(fail("s only", i, j))
            for s in SKEWS:
                for pa, pb in itertools.combinations(PLACEMENTS, 2):
                    i, j = grid.index(pa, s, f), grid.index(pb, s, f)
                    if not res.distinct(i, j):
                        sp_bad.append(fail("placement only", i, j))
        return f_bad, sp_bad

    if grid in (GRID_4C, GRID_4C_LIGHT):
        f_bad, sp_bad = failed_pairs(0, 1)
        res.failures[1] = [*f_bad, *sp_bad]
        res.grid_not_fully_distinct = bool(res.failures[1])
        res.duplicates = [
            f"{grid.name(i)} vs {grid.name(j)}"
            for k, (i, j) in enumerate(grid.pairs)
            if all(row[k] == 0 for row in counts)
        ]
        return res

    res.f_high = 8
    f_failed_everywhere = True
    chosen = False
    for fc in F_CANDIDATES:
        f_bad, sp_bad = failed_pairs(1, fc)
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


def analyze(paths: Sequence[Path], grid: Grid = GRID_4B) -> Result:
    return analyze_lines(read_lines(paths), grid)


def _listing(items: list[str], head: str) -> list[str]:
    return [f"{head} {'none' if not items else ''}".rstrip(), *[f"  - {x}" for x in items]]


def report_markdown(res: Result) -> str:
    four_c = res.f_high is None
    title = "# Phase 4c grid distinctness (ADR-010 s4)"
    if four_c:
        title = "# Phase 4c grid distinctness, floors 0 and 1 (ADR-011 s1)"
    if res.grid == GRID_4C_LIGHT:
        title += ", light regime (ADR-012 step 3)"
    out = [
        title,
        "",
        f"{res.n_seeds} shadow seeds, {res.acts} acts pooled. Distinct: at least 10% of acts "
        "differ at some q in {-5, 0, +5} lots.",
        "",
    ]
    if not four_c:
        out.append(f"**f_high = {res.f_high}**")
    out.append(f"grid_not_fully_distinct = {str(res.grid_not_fully_distinct).lower()}")
    if res.floor_inert:
        out.append("floor inert (every candidate has a non-distinct f-only pair)")
    if four_c:
        out += ["", "Required pairs that are not distinct (min and max share over q):", ""]
        out += _listing(res.failures[1], "- pairs:")
        out += ["", "Behavioural duplicates (no differing act at any q), among all pairs:", ""]
        out += _listing(res.duplicates, "- pairs:")
    else:
        out += ["", "Per candidate, pairs that are not distinct (min and max share over q):", ""]
        for fc, bad in res.failures.items():
            out += _listing(bad, f"- f = {fc}:")
    ok = "ok" if res.estimators_consistent else "FAIL"
    out += ["", f"Estimator consistency flags: {ok}", ""]
    return "\n".join(out)


def main_exit_code(res: Result) -> int:
    return 0 if not res.grid_not_fully_distinct and res.estimators_consistent else 3


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="phase4b_distinct", description=__doc__)
    parser.add_argument("--in", dest="inputs", nargs="+", required=True, help="shadow JSONL files")
    parser.add_argument("--out", help="directory for distinct.md and distinct.json")
    parser.add_argument("--grid", choices=tuple(GRIDS), default="4b", help="floor set and seeds")
    parser.add_argument("--regime", choices=("heavy", "light"), default="heavy")
    args = parser.parse_args(argv)
    grid = GRIDS[args.grid]
    if args.regime == "light":
        if grid != GRID_4C:
            print("phase4b_distinct: --regime light needs --grid 4c", file=sys.stderr)
            return 2
        grid = GRID_4C_LIGHT
    try:
        res = analyze([Path(x) for x in args.inputs], grid)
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
