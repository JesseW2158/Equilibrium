"""Tests for equilibrium_analysis.seeds (the shared seed-range definition, ADR-010 s8)."""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pytest

from equilibrium_analysis import phase4a_sanity as sn
from equilibrium_analysis import phase4a_tune as pt
from equilibrium_analysis import seeds


def test_constants() -> None:
    assert seeds.RESERVED == ((50_000, 50_999), (51_000, 59_999))
    assert seeds.TEST_FROM == 1_000_000


@pytest.mark.parametrize("seed", [50_000, 50_999, 51_000, 55_555, 59_999])
def test_reserved(seed: int) -> None:
    assert seeds.is_reserved(seed)
    assert not seeds.is_test(seed)


@pytest.mark.parametrize("seed", [0, 1, 1_999, 49_999, 60_000, 999_999, 1_000_000])
def test_not_reserved(seed: int) -> None:
    assert not seeds.is_reserved(seed)


def test_is_test() -> None:
    assert seeds.is_test(1_000_000) and seeds.is_test(5_000_000)
    assert not seeds.is_test(999_999)


def test_check_range_accepts_inside() -> None:
    seeds.check_range(range(1_000, 1_200), [(1_000, 1_199)])
    seeds.check_range([1_005, 1_010], [(1_000, 1_199), (1_300, 1_399)])


@pytest.mark.parametrize(
    "got",
    [[], [999], [1_200], [1_000, 1_200], [1_000, 1_000]],
)
def test_check_range_refuses_outside_empty_or_repeated(got: list[int]) -> None:
    with pytest.raises(seeds.SeedRangeError):
        seeds.check_range(got, [(1_000, 1_199)])


@pytest.mark.parametrize("got", [[5.0], [5.5], [True], [False], ["5"], [None], [[5]], [4, 5.0]])
def test_check_range_refuses_non_integer_seeds(got: list) -> None:
    with pytest.raises(seeds.SeedRangeError, match="integer"):
        seeds.check_range(got, [(0, 10)])


def test_check_range_accepts_numpy_integers() -> None:
    seeds.check_range(np.arange(1_000, 1_005), [(1_000, 1_199)])


def test_check_range_refuses_reserved_and_test_even_if_allowed() -> None:
    for s in (50_500, 51_000, 59_999, 1_000_000):
        with pytest.raises(seeds.SeedRangeError):
            seeds.check_range([s], [(0, 2_000_000)])


def test_check_range_reserved_allowed_only_when_asked() -> None:
    seeds.check_range([51_000, 51_001], [(51_000, 51_199)], allow_reserved=True)
    with pytest.raises(seeds.SeedRangeError):
        seeds.check_range([1_000_000], [(0, 2_000_000)], allow_reserved=True)


def test_seed_range_error_is_value_error() -> None:
    assert issubclass(seeds.SeedRangeError, ValueError)


def test_tune_and_sanity_use_the_shared_definition(monkeypatch) -> None:
    assert pt.TEST_SEEDS_FROM == seeds.TEST_FROM
    assert sn.TEST_SEEDS_FROM == seeds.TEST_FROM
    for s in (51_000, 55_000, 59_999):
        with pytest.raises(pt.SeedRangeError):
            pt.check_seed_range("matrix", s, s)
        monkeypatch.setattr(pt, "_USES", {u: (1, 10**9) for u in pt._USES})
        with pytest.raises(pt.SeedRangeError, match="reserved"):
            pt.check_seed_range("matrix", s, s)
        with pytest.raises(sn.SeedRangeError):
            sn.check_seed_guard("explore", [s])
    with pytest.raises(pt.SeedRangeError):
        pt.check_seed_range("matrix", 900, 51_000)


# The seed manifest (ADR-011 s7, Guards): the Python side of apps/runner/seed_manifest.

MANIFEST = Path(__file__).resolve().parents[2] / "configs" / "seeds.json"
MODES = ("learn", "plumbing", "pilot", "shadow", "evaluate", "deviations")
UINT64_MAX = 2**64 - 1


def repo_intervals() -> list[tuple[str, int, int]]:
    modes = json.loads(MANIFEST.read_text(encoding="utf-8"))["modes"]
    return [(mode, lo, hi) for mode in MODES for lo, hi in modes[mode]]


def accepted(mode: str, first: int, count: int, **kwargs) -> bool:
    try:
        seeds.check_mode_range(mode, first, count, **kwargs)
    except seeds.SeedRangeError:
        return False
    return True


def document() -> dict:
    return {
        "reserved": [[100, 199]],
        "test_from": 1000,
        "modes": {mode: [[50, 2000]] for mode in MODES},
    }


def test_the_committed_manifest() -> None:
    m = seeds.parse_manifest(MANIFEST.read_text(encoding="utf-8"))
    assert m.reserved == ((50_000, 50_999), (51_000, 59_999))
    assert m.test_from == 1_000_000
    # Phase 6 headline test only: removed after the final reading
    assert m.test_interval == (1_000_000, 1_039_699)
    for mode in MODES:
        assert accepted(mode, 1_000_000, 39_700) == (mode == "evaluate")
        assert not accepted(mode, 1_039_699, 2)
        assert not accepted(mode, 1_100_000, 1)  # the void block
    assert m.modes == {
        "learn": ((60_000, 99_999),),
        "plumbing": ((1_600, 1_699), (1_950, 1_999)),
        "pilot": ((1_500, 1_599), (2_800, 2_899)),
        "shadow": ((1_200, 1_299), (1_400, 1_499), (1_900, 1_949), (2_600, 2_699)),
        "evaluate": ((51_200, 51_399), (2_900, 3_499), (3_700, 3_899), (4_100, 5_099)),
        "deviations": ((51_200, 51_399), (3_700, 3_899)),
    }


@pytest.mark.parametrize("mode", MODES)
def test_the_void_block_is_in_no_mode(mode: str) -> None:
    for lo, hi in seeds.parse_manifest(MANIFEST.read_text(encoding="utf-8")).modes[mode]:
        assert hi < 51_400 or lo > 51_599
    assert not accepted(mode, 51_400, 1)
    assert not accepted(mode, 51_599, 1)
    assert not accepted(mode, 51_400, 200)


@pytest.mark.parametrize(("mode", "lo", "hi"), repo_intervals())
def test_interval_ends(mode: str, lo: int, hi: int) -> None:
    n = hi - lo + 1
    assert accepted(mode, lo, 1) and accepted(mode, hi, 1) and accepted(mode, lo, n)
    assert not accepted(mode, lo - 1, 1)
    assert not accepted(mode, hi + 1, 1)
    assert not accepted(mode, lo - 1, 2)
    assert not accepted(mode, hi, 2)
    assert not accepted(mode, lo, n + 1)


def test_a_range_across_two_intervals_is_refused() -> None:
    assert not accepted("shadow", 1_299, 102)
    assert not accepted("shadow", 1_200, 750)
    assert not accepted("plumbing", 1_699, 252)
    doc = document()
    doc["modes"]["learn"] = [[1, 2], [3, 4]]
    m = seeds.parse_manifest(json.dumps(doc))
    assert accepted("learn", 3, 2, manifest=m)
    assert not accepted("learn", 2, 2, manifest=m)


@pytest.mark.parametrize(
    ("first", "count"),
    [
        (60_000, 0),
        (60_000, -1),
        (-1, 1),
        (-60_000, 1),
        (60_000.0, 1),
        (60_000, 1.0),
        (60_000, 1.5),
        ("60000", 1),
        (None, 1),
        (True, 1),
        (60_000, True),
        (60_000, UINT64_MAX),
        (UINT64_MAX, 2),
        (2**64, 1),
    ],
)
def test_mode_range_refuses_overflow_negative_and_non_integer(first, count) -> None:
    with pytest.raises(seeds.SeedRangeError):
        seeds.check_mode_range("learn", first, count)


def test_unknown_mode_is_refused() -> None:
    with pytest.raises(seeds.SeedRangeError):
        seeds.check_mode_range("gate", 60_000, 1)


@pytest.mark.parametrize("mode", MODES)
def test_test_seeds_and_reserved_blocks_override_the_intervals(mode: str) -> None:
    m = seeds.parse_manifest(json.dumps(document()))  # reserved 100..199, test_from 1000
    assert accepted(mode, 999, 1, manifest=m)
    assert not accepted(mode, 1_000, 1, manifest=m)
    assert not accepted(mode, 999, 2, manifest=m)
    may_read_reserved = mode in ("evaluate", "deviations")
    for first, count in ((100, 1), (199, 1), (99, 2)):
        assert accepted(mode, first, count, manifest=m) == may_read_reserved
    assert accepted(mode, 99, 1, manifest=m) and accepted(mode, 200, 1, manifest=m)


def _set(key: str, value):
    return lambda d: d.__setitem__(key, value)


def _set_mode(mode: str, value):
    return lambda d: d["modes"].__setitem__(mode, value)


@pytest.mark.parametrize(
    "mutate",
    [
        _set("extra", 1),
        lambda d: d.pop("reserved"),
        lambda d: d.pop("test_from"),
        lambda d: d.pop("modes"),
        _set_mode("gate", []),
        lambda d: d["modes"].pop("shadow"),
        _set("modes", []),
        _set("test_from", "1000"),
        _set("test_from", -1),
        _set("test_from", 1000.0),
        _set("test_from", True),
        _set("test_from", 2**64),
        _set("reserved", 100),
        _set_mode("learn", {}),
        *[
            _set_mode("learn", [bad])
            for bad in ([1], [1, 2, 3], [1.5, 2], [1, "2"], [-1, 2], [True, 2], 1, [2, 1])
        ],
        _set("reserved", [[2, 1]]),
        _set_mode("learn", [[1, 5], [5, 9]]),
        _set_mode("learn", [[10, 20], [1, 15]]),
        _set("reserved", [[100, 199], [150, 160]]),
    ],
)
def test_manifest_strictness(mutate) -> None:
    doc = document()
    mutate(doc)
    with pytest.raises(seeds.SeedRangeError):
        seeds.parse_manifest(json.dumps(doc))


@pytest.mark.parametrize("text", ["", "{", "[]", "null", "3"])
def test_manifest_that_is_not_an_object_is_refused(text: str) -> None:
    with pytest.raises(seeds.SeedRangeError):
        seeds.parse_manifest(text)


# The one test interval (headline plan, step 9): an optional top-level key, absent today.


def with_test_interval(interval: list) -> dict:
    doc = document()  # test_from 1000
    doc["test_interval"] = interval
    return doc


def test_the_test_interval_opens_test_seeds_to_evaluate_only() -> None:
    manifest = seeds.parse_manifest(json.dumps(with_test_interval([1000, 1199])))
    assert manifest.test_interval == (1000, 1199)
    for mode in MODES:
        opened = mode == "evaluate"
        for first, count in ((1000, 1), (1000, 200), (1199, 1)):
            assert accepted(mode, first, count, manifest=manifest) == opened, (mode, first, count)
        for first, count in ((1200, 1), (1000, 201), (999, 2)):
            assert not accepted(mode, first, count, manifest=manifest), (mode, first, count)


def test_a_later_test_interval_leaves_the_seeds_before_it_refused() -> None:
    manifest = seeds.parse_manifest(json.dumps(with_test_interval([1100, 1199])))
    assert accepted("evaluate", 1100, 100, manifest=manifest)
    assert not accepted("evaluate", 1000, 1, manifest=manifest)
    assert not accepted("evaluate", 1099, 2, manifest=manifest)


def test_without_the_key_there_is_no_test_interval() -> None:
    manifest = seeds.parse_manifest(json.dumps(document()))
    assert manifest.test_interval is None
    assert not accepted("evaluate", 1000, 1, manifest=manifest)


@pytest.mark.parametrize(
    "bad",
    [
        [999, 1199],
        [1199, 1000],
        [1000],
        [1000, 1100, 1199],
        [[1000, 1199]],
        [1000, "1199"],
        1000,
        None,
    ],
)
def test_a_bad_test_interval_is_refused(bad) -> None:
    with pytest.raises(seeds.SeedRangeError, match="test_interval"):
        seeds.parse_manifest(json.dumps(with_test_interval(bad)))
