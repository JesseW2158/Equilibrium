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


@pytest.mark.parametrize("flag", ["false", "true", 0, 1, None])
def test_estimators_consistent_must_be_a_bool(tmp_path: Path, flag) -> None:
    line = make_line(1_200, all_distinct)
    line["estimators_consistent"] = flag
    with pytest.raises(bd.DistinctError, match="estimators_consistent"):
        bd.analyze_lines([line])
    assert bd.main(["--in", str(write(tmp_path, [line]))]) == 2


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


# The 4c grid (ADR-011 s1): floors 0 and 1, exactly seeds 1,400-1,499.

STRATS_4C = [{"placement": p, "s": s, "f": f} for p in PLACEMENTS for s in SKEWS for f in (0, 1)]
PAIRS_4C = list(itertools.combinations(range(12), 2))
SEEDS_4C = range(1_400, 1_500)


def idx4c(p: str, s: int, f: int) -> int:
    return STRATS_4C.index({"placement": p, "s": s, "f": f})


def lines_4c(differ_fn, seeds=SEEDS_4C) -> list[dict]:
    differ = [[differ_fn(i, j, qi) for i, j in PAIRS_4C] for qi in range(3)]
    return [
        {
            "seed": seed,
            "config_hash": "h",
            "steps": 10_000,
            "acts": ACTS,
            "strategies": STRATS_4C,
            "q_lots": [-5, 0, 5],
            "differ": differ,
            "estimators_consistent": True,
        }
        for seed in seeds
    ]


def differ_except(bad: dict[tuple[int, int], int]):
    return lambda i, j, qi: bad.get((i, j), ACTS // 2)


def test_4c_strategy_order() -> None:
    assert [dict(x) for x in bd.GRID_4C.strategies] == STRATS_4C
    assert list(bd.GRID_4C.pairs) == PAIRS_4C and len(PAIRS_4C) == 66
    for p, s, f in itertools.product(range(3), range(2), range(2)):
        assert idx4c(PLACEMENTS[p], SKEWS[s], f) == 4 * p + 2 * s + f


def test_4c_all_distinct_and_the_output_has_no_f_high(tmp_path: Path) -> None:
    res = bd.analyze_lines(lines_4c(differ_except({})), bd.GRID_4C)
    assert not res.grid_not_fully_distinct and bd.main_exit_code(res) == 0
    assert res.duplicates == []
    data = res.to_dict()
    assert "f_high" not in data and "floor_inert" not in data
    assert data["duplicates"] == [] and data["failures"] == []
    md = bd.report_markdown(res)
    assert "f_high" not in md and "floor inert" not in md


@pytest.mark.parametrize(
    ("a", "b", "kind"),
    [
        (("join", 4, 0), ("join", 4, 1), "f only"),
        (("join", 1, 0), ("join", 4, 0), "s only"),
        (("join", 1, 1), ("join", 4, 1), "s only"),
        (("improve", 4, 0), ("behind", 4, 0), "placement only"),
        (("improve", 1, 1), ("join", 1, 1), "placement only"),
    ],
)
def test_4c_every_required_pair_is_checked(a, b, kind: str) -> None:
    pair = (idx4c(*a), idx4c(*b))
    res = bd.analyze_lines(lines_4c(differ_except({pair: 99})), bd.GRID_4C)  # 9.9%
    assert res.grid_not_fully_distinct and bd.main_exit_code(res) == 3
    failures = res.to_dict()["failures"]
    assert len(failures) == 1 and failures[0].startswith(f"{kind}: ")
    assert res.duplicates == []
    assert failures[0] in bd.report_markdown(res)


def test_4c_exactly_ten_percent_at_one_q_is_distinct() -> None:
    pair = (idx4c("join", 4, 0), idx4c("join", 4, 1))

    def fn(i: int, j: int, qi: int) -> int:
        if (i, j) == pair:
            return ACTS // 10 if qi == 0 else 0
        return ACTS // 2

    res = bd.analyze_lines(lines_4c(fn), bd.GRID_4C)
    assert not res.grid_not_fully_distinct


def test_4c_duplicates_are_listed_among_all_66_pairs() -> None:
    # differs in all of placement, s and f: not a required pair, but still a duplicate
    pair = (idx4c("improve", 1, 0), idx4c("behind", 4, 1))
    res = bd.analyze_lines(lines_4c(differ_except({pair: 0})), bd.GRID_4C)
    assert res.duplicates == ["improve/s1/f0 vs behind/s4/f1"]
    assert not res.grid_not_fully_distinct and bd.main_exit_code(res) == 0
    assert "improve/s1/f0 vs behind/s4/f1" in bd.report_markdown(res)

    def one_act(i: int, j: int, qi: int) -> int:
        if (i, j) == pair:
            return 1 if qi == 2 else 0
        return ACTS // 2

    assert bd.analyze_lines(lines_4c(one_act), bd.GRID_4C).duplicates == []


@pytest.mark.parametrize(
    "seeds",
    [
        range(1_400, 1_499),  # one missing
        [*range(1_400, 1_499), 1_400],  # a repeat in place of the last
        [*SEEDS_4C, 1_400],
        [*range(1_401, 1_500), 1_500],
        [*range(1_401, 1_500), 1_399],
        range(1_200, 1_300),
    ],
)
def test_4c_requires_exactly_seeds_1400_to_1499(seeds) -> None:
    with pytest.raises(seedrange.SeedRangeError):
        bd.analyze_lines(lines_4c(differ_except({}), seeds), bd.GRID_4C)


@pytest.mark.parametrize("steps", [9_999, 10_001, 2_000, "10000", None])
def test_4c_refuses_a_line_that_is_not_10000_steps(steps) -> None:
    lines = lines_4c(differ_except({}))
    lines[50] = {**lines[50], "steps": steps}
    if steps is None:
        del lines[50]["steps"]
    with pytest.raises(bd.DistinctError, match="steps"):
        bd.analyze_lines(lines, bd.GRID_4C)


def test_4b_does_not_look_at_steps() -> None:
    line = make_line(1_200, all_distinct)
    line["steps"] = 2_000
    assert bd.analyze_lines([line]).f_high == 2


def test_the_grids_do_not_accept_each_others_lines() -> None:
    with pytest.raises(bd.DistinctError):
        bd.analyze_lines(lines_4c(differ_except({})))
    with pytest.raises(bd.DistinctError):
        bd.analyze_lines([make_line(1_400, all_distinct)], bd.GRID_4C)


def test_cli_grid_4c(tmp_path: Path, capsys) -> None:
    src = write(tmp_path, lines_4c(differ_except({})))
    out = tmp_path / "rep"
    assert bd.main(["--grid", "4c", "--in", str(src), "--out", str(out)]) == 0
    data = json.loads((out / "distinct.json").read_text(encoding="utf-8"))
    assert set(data) == {
        "n_seeds",
        "acts",
        "grid_not_fully_distinct",
        "failures",
        "duplicates",
        "estimators_consistent",
        "config_hash",
    }
    assert data["n_seeds"] == 100
    assert bd.main(["--in", str(src)]) == 2  # the default grid is 4b
    assert "phase4b_distinct:" in capsys.readouterr().err


def test_cli_4b_json_keys_are_unchanged(tmp_path: Path) -> None:
    src = write(tmp_path, [make_line(1_200, all_distinct)])
    out = tmp_path / "rep"
    assert bd.main(["--grid", "4b", "--in", str(src), "--out", str(out)]) == 0
    data = json.loads((out / "distinct.json").read_text(encoding="utf-8"))
    assert list(data) == [
        "n_seeds",
        "acts",
        "f_high",
        "floor_inert",
        "grid_not_fully_distinct",
        "failures",
        "estimators_consistent",
        "config_hash",
    ]


# The light regime's 4c analysis (ADR-012 Decision 2, step 3): the same pairs and threshold on
# exactly seeds 2,600-2,699.

SEEDS_LIGHT = range(2_600, 2_700)


def test_light_grid_is_4cs_grid_on_its_own_seeds() -> None:
    light, heavy = bd.GRID_4C_LIGHT, bd.GRID_4C
    assert (light.floors, light.every_seed, light.steps) == (heavy.floors, True, 10_000)
    assert light.seed_range == (2_600, 2_699) and heavy.seed_range == (1_400, 1_499)
    assert list(light.pairs) == PAIRS_4C


def test_light_applies_the_4c_rule() -> None:
    pair = (idx4c("join", 4, 0), idx4c("join", 4, 1))
    bad = lines_4c(differ_except({pair: 99}), SEEDS_LIGHT)  # 9.9%
    res = bd.analyze_lines(bad, bd.GRID_4C_LIGHT)
    assert res.grid_not_fully_distinct and res.f_high is None
    assert res.failures[1] == ["f only: join/s4/f0 vs join/s4/f1 (min 0.0990, max 0.0990)"]


@pytest.mark.parametrize(
    "seeds",
    [range(1_400, 1_500), range(2_600, 2_699), range(2_601, 2_701), [*SEEDS_LIGHT, 2_699]],
)
def test_light_requires_exactly_seeds_2600_to_2699(seeds) -> None:
    with pytest.raises(seedrange.SeedRangeError):
        bd.analyze_lines(lines_4c(differ_except({}), seeds), bd.GRID_4C_LIGHT)


def test_cli_light_regime(tmp_path: Path, capsys) -> None:
    src = write(tmp_path, lines_4c(differ_except({}), SEEDS_LIGHT))
    out = tmp_path / "rep"
    argv = ["--grid", "4c", "--in", str(src), "--out", str(out)]
    assert bd.main([*argv, "--regime", "light"]) == 0
    data = json.loads((out / "distinct.json").read_text(encoding="utf-8"))
    assert data["regime"] == "light" and data["grid_not_fully_distinct"] is False
    assert "light regime" in (out / "distinct.md").read_text(encoding="utf-8").splitlines()[0]
    assert bd.main(argv) == 2  # the heavy regime's seeds are 1,400-1,499
    capsys.readouterr()
    assert bd.main(["--grid", "4b", "--in", str(src), "--regime", "light"]) == 2
    assert "--grid 4c" in capsys.readouterr().err
