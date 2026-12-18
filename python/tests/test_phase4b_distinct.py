"""Tests for equilibrium_analysis.phase4b_distinct (ADR-010 s4). Synthetic JSONL only."""

from __future__ import annotations

import itertools
import json
from pathlib import Path

import pytest

from equilibrium_analysis import phase4b_distinct as bd
from equilibrium_analysis import seeds as seedrange

PLACEMENTS = ("improve", "join", "behind")
SKEWS = (1, 4)
FLOORS = (1, 2, 4, 8)
STRATS = [{"placement": p, "s": s, "f": f} for p in PLACEMENTS for s in SKEWS for f in FLOORS]
PAIRS = list(itertools.combinations(range(24), 2))
ACTS = 1_000


def idx(p: str, s: int, f: int) -> int:
    return STRATS.index({"placement": p, "s": s, "f": f})


def pair_index(i: int, j: int) -> int:
    return PAIRS.index((min(i, j), max(i, j)))


def make_line(seed: int, differ_fn, *, acts: int = ACTS, consistent: bool = True) -> dict:
    """differ_fn(i, j, qi) -> number of acts that differ."""
    differ = [[differ_fn(i, j, qi) for i, j in PAIRS] for qi in range(3)]
    return {
        "seed": seed,
        "config_hash": "h",
        "steps": 10_000,
        "acts": acts,
        "strategies": STRATS,
        "q_lots": [-5, 0, 5],
        "differ": differ,
        "estimators_consistent": consistent,
    }


def all_distinct(i: int, j: int, qi: int) -> int:
    return ACTS // 2


def write(tmp_path: Path, lines: list[dict], name: str = "a.jsonl") -> Path:
    path = tmp_path / name
    path.write_text("".join(json.dumps(x) + "\n" for x in lines), encoding="utf-8")
    return path


def test_strategy_order_and_pairs() -> None:
    assert len(bd.STRATEGIES) == 24 and len(bd.PAIRS) == 276
    assert [dict(x) for x in bd.STRATEGIES] == STRATS
    assert list(bd.PAIRS) == PAIRS


def test_all_distinct_gives_f_high_2(tmp_path: Path) -> None:
    res = bd.analyze([write(tmp_path, [make_line(1_200, all_distinct)])])
    assert res.f_high == 2 and not res.floor_inert
    assert not res.grid_not_fully_distinct and res.estimators_consistent


def test_f_high_is_first_candidate_with_every_f_pair_distinct() -> None:
    def fn(i: int, j: int, qi: int) -> int:
        a, b = STRATS[i], STRATS[j]
        f_only = a["placement"] == b["placement"] and a["s"] == b["s"] and a["f"] != b["f"]
        if f_only and {a["f"], b["f"]} == {1, 2}:
            return 50  # 5%: not distinct
        if f_only and {a["f"], b["f"]} == {1, 4}:
            return 100  # exactly 10%: distinct
        return ACTS // 2

    res = bd.analyze_lines([make_line(1_200, fn)])
    assert res.f_high == 4 and not res.floor_inert


def test_one_f_pair_failing_rejects_the_candidate() -> None:
    bad = (idx("join", 4, 1), idx("join", 4, 2))

    def fn(i: int, j: int, qi: int) -> int:
        return 0 if (i, j) == bad else ACTS // 2

    res = bd.analyze_lines([make_line(1_200, fn)])
    assert res.f_high == 4


def test_distinct_at_some_q_is_enough() -> None:
    bad = (idx("join", 1, 1), idx("join", 1, 2))

    def fn(i: int, j: int, qi: int) -> int:
        if (i, j) == bad:
            return 200 if qi == 2 else 0  # 20% at q = +5 only
        return ACTS // 2

    assert bd.analyze_lines([make_line(1_200, fn)]).f_high == 2


def test_counts_are_pooled_over_seeds_by_acts() -> None:
    pair = (idx("join", 1, 1), idx("join", 1, 2))

    def fn_a(i: int, j: int, qi: int) -> int:
        return 0 if (i, j) == pair else ACTS // 2

    def fn_b(i: int, j: int, qi: int) -> int:
        return 200 if (i, j) == pair else ACTS // 2

    # seed 1: 0 of 1,000 acts; seed 2: 200 of 3,000 acts -> 5% pooled (not the mean of 0 and 6.7%)
    lines = [make_line(1_200, fn_a), make_line(1_201, fn_b, acts=3 * ACTS)]
    res = bd.analyze_lines(lines)
    assert res.fraction(pair[0], pair[1], 1) == pytest.approx(200 / 4_000)
    assert res.f_high == 4


def test_inconsistent_estimators_reported() -> None:
    res = bd.analyze_lines(
        [make_line(1_200, all_distinct), make_line(1_201, all_distinct, consistent=False)]
    )
    assert not res.estimators_consistent
    assert "FAIL" in bd.report_markdown(res)
    assert bd.main_exit_code(res) == 3


@pytest.mark.parametrize("seed", [1, 1_199, 1_300, 50_000, 1_000_000])
def test_seed_guard(tmp_path: Path, seed: int) -> None:
    with pytest.raises(seedrange.SeedRangeError):
        bd.analyze([write(tmp_path, [make_line(seed, all_distinct)])])
    assert bd.main(["--in", str(write(tmp_path, [make_line(seed, all_distinct)]))]) == 2


def test_seed_guard_accepts_edges_and_refuses_repeats(tmp_path: Path) -> None:
    bd.analyze_lines([make_line(1_200, all_distinct), make_line(1_299, all_distinct)])
    with pytest.raises(seedrange.SeedRangeError):
        bd.analyze_lines([make_line(1_200, all_distinct), make_line(1_200, all_distinct)])


def test_pools_several_files(tmp_path: Path) -> None:
    a = write(tmp_path, [make_line(1_200, all_distinct)], "a.jsonl")
    b = write(tmp_path, [make_line(1_201, all_distinct)], "b.jsonl")
    assert bd.analyze([a, b]).n_seeds == 2


@pytest.mark.parametrize(
    "mutate",
    [
        lambda x: x.update(strategies=list(reversed(x["strategies"]))),
        lambda x: x.update(q_lots=[-5, 0, 6]),
        lambda x: x.update(differ=x["differ"][:2]),
        lambda x: x["differ"][0].pop(),
        lambda x: x.update(acts=0),
        lambda x: x["differ"][1].__setitem__(0, x["acts"] + 1),
        lambda x: x["differ"][1].__setitem__(0, -1),
    ],
)
def test_malformed_lines_refused(mutate) -> None:
    line = make_line(1_200, all_distinct)
    mutate(line)
    with pytest.raises(bd.DistinctError):
        bd.analyze_lines([line])


def test_mixed_config_hashes_refused() -> None:
    a = make_line(1_200, all_distinct)
    b = make_line(1_201, all_distinct)
    b["config_hash"] = "other"
    with pytest.raises(bd.DistinctError):
        bd.analyze_lines([a, b])


def test_cli_writes_report_and_json(tmp_path: Path) -> None:
    src = write(tmp_path, [make_line(1_200, all_distinct)])
    out = tmp_path / "rep"
    assert bd.main(["--in", str(src), "--out", str(out)]) == 0
    assert "f_high = 2" in (out / "distinct.md").read_text(encoding="utf-8")
    data = json.loads((out / "distinct.json").read_text(encoding="utf-8"))
    assert data["f_high"] == 2 and data["floor_inert"] is False


def test_s_only_pair_failing_at_f1_means_no_candidate_passes() -> None:
    s_only = (idx("join", 1, 1), idx("join", 4, 1))

    def fn(i: int, j: int, qi: int) -> int:
        return 0 if (i, j) == s_only else ACTS // 2

    res = bd.analyze_lines([make_line(1_200, fn)])
    assert res.f_high == 8 and res.grid_not_fully_distinct and not res.floor_inert
    assert bd.main_exit_code(res) == 3
    assert all(any("s only" in x for x in v) for v in res.failures.values())
    md = bd.report_markdown(res)
    assert "grid_not_fully_distinct = true" in md and "min 0.0000, max 0.0000" in md


def test_placement_inert_at_larger_f_moves_f_high_up() -> None:
    # placement pairs at f = 2 and 4 are not distinct; at f = 8 they are, so f = 8 passes
    def fn(i: int, j: int, qi: int) -> int:
        a, b = STRATS[i], STRATS[j]
        inert = a["s"] == b["s"] and a["f"] == b["f"] and a["f"] in (2, 4)
        return 20 if inert and a["placement"] != b["placement"] else ACTS // 2

    res = bd.analyze_lines([make_line(1_200, fn)])
    assert res.f_high == 8 and not res.grid_not_fully_distinct
    assert any("placement only" in x for x in res.failures[2])
    assert any("placement only" in x for x in res.failures[4])
    assert res.failures[8] == []
    assert "min 0.0200, max 0.0200" in bd.report_markdown(res)


def test_placement_pair_at_f_high_rejects_that_candidate_only() -> None:
    p_only = (idx("improve", 4, 2), idx("join", 4, 2))

    def fn(i: int, j: int, qi: int) -> int:
        return 0 if (i, j) == p_only else ACTS // 2

    res = bd.analyze_lines([make_line(1_200, fn)])
    assert res.f_high == 4 and not res.grid_not_fully_distinct


def test_pair_at_an_unused_f_is_not_required() -> None:
    s_only_f8 = (idx("join", 1, 8), idx("join", 4, 8))

    def fn(i: int, j: int, qi: int) -> int:
        return 0 if (i, j) == s_only_f8 else ACTS // 2

    res = bd.analyze_lines([make_line(1_200, fn)])
    assert res.f_high == 2 and not res.grid_not_fully_distinct


def test_floor_inert_when_every_candidate_has_a_bad_f_pair() -> None:
    def fn(i: int, j: int, qi: int) -> int:
        a, b = STRATS[i], STRATS[j]
        f_only = a["placement"] == b["placement"] and a["s"] == b["s"] and a["f"] != b["f"]
        return 0 if f_only else ACTS // 2

    res = bd.analyze_lines([make_line(1_200, fn)])
    assert res.floor_inert and res.grid_not_fully_distinct and res.f_high == 8
    assert "floor inert" in bd.report_markdown(res)
