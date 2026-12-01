"""Tests for equilibrium_analysis.seeds (the shared seed-range definition, ADR-010 s8)."""

from __future__ import annotations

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
