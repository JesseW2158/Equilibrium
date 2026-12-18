"""The shared seed-range definition (ADR-010 s8, ADR-006).

One place says which seeds are reserved (gate blocks, never read by exploration) and which are
test seeds (never used for anything but the final test). The Phase 4a tools and the Phase 4b
tools all import it.
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence

RESERVED: tuple[tuple[int, int], ...] = ((50_000, 50_999), (51_000, 59_999))
TEST_FROM = 1_000_000


class SeedRangeError(ValueError):
    """A seed set that the use is not allowed to touch."""


def is_reserved(seed: int) -> bool:
    return any(lo <= seed <= hi for lo, hi in RESERVED)


def is_test(seed: int) -> bool:
    return seed >= TEST_FROM


def range_overlaps_reserved(lo: int, hi: int) -> bool:
    return any(lo <= r_hi and hi >= r_lo for r_lo, r_hi in RESERVED)


def check_range(
    seeds: Iterable[int],
    allowed_ranges: Sequence[tuple[int, int]],
    *,
    allow_reserved: bool = False,
) -> None:
    """Raise SeedRangeError unless ``seeds`` is non-empty, free of repeats, and every seed lies
    in one of the inclusive ``allowed_ranges``. Test seeds are always refused; reserved seeds
    are refused unless ``allow_reserved`` (gate use only)."""
    got = list(seeds)
    if not got:
        raise SeedRangeError("no seeds")
    if len(set(got)) != len(got):
        raise SeedRangeError("repeated seeds")
    for s in got:
        if is_test(s):
            raise SeedRangeError(f"seed {s} is a test seed (>= {TEST_FROM})")
        if is_reserved(s) and not allow_reserved:
            raise SeedRangeError(f"seed {s} is in a reserved block {list(RESERVED)}")
        if not any(lo <= s <= hi for lo, hi in allowed_ranges):
            raise SeedRangeError(f"seed {s} is outside the allowed ranges {list(allowed_ranges)}")
