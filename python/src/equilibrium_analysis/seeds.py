"""The shared seed-range definition (ADR-010 s8, ADR-006, ADR-011 s7).

``configs/seeds.json`` says which seeds are reserved (gate blocks, never read by exploration),
which are test seeds (never used for anything but the final test) and which each 4c mode may
use. The Phase 4a, 4b and 4c tools import this module; the C++ side reads the same file
(apps/runner/seed_manifest) and applies the same rules. The one optional key, ``test_interval``,
opens those test seeds to evaluate mode (Phase 6 headline plan, step 9).
"""

from __future__ import annotations

import json
import numbers
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

MODES = ("learn", "plumbing", "pilot", "shadow", "evaluate", "deviations")
_RESERVED_MODES = ("evaluate", "deviations")  # the modes that may read a reserved block
_UINT64_MAX = 2**64 - 1
_MANIFEST_PATH = Path(__file__).resolve().parents[3] / "configs" / "seeds.json"

Intervals = tuple[tuple[int, int], ...]


class SeedRangeError(ValueError):
    """A seed set that the use is not allowed to touch."""


@dataclass(frozen=True)
class SeedManifest:
    reserved: Intervals
    test_from: int
    modes: dict[str, Intervals]
    test_interval: tuple[int, int] | None = None


def _is_uint64(value: Any) -> bool:
    return type(value) is int and 0 <= value <= _UINT64_MAX  # bool is not a seed


def _check_keys(value: Any, name: str, keys: Sequence[str]) -> None:
    if not isinstance(value, dict) or set(value) != set(keys):
        raise SeedRangeError(f"{name}: not an object with exactly the keys {list(keys)}")


def _intervals(value: Any, name: str) -> Intervals:
    if not isinstance(value, list):
        raise SeedRangeError(f"{name}: not an array")
    out: list[tuple[int, int]] = []
    for pair in value:
        if not (isinstance(pair, list) and len(pair) == 2 and all(map(_is_uint64, pair))):
            raise SeedRangeError(f"{name}: each interval must be [lo, hi], non-negative integers")
        lo, hi = pair
        if lo > hi:
            raise SeedRangeError(f"{name}: an interval has lo > hi")
        if any(lo <= other_hi and other_lo <= hi for other_lo, other_hi in out):
            raise SeedRangeError(f"{name}: overlapping intervals")
        out.append((lo, hi))
    return tuple(out)


def parse_manifest(text: str) -> SeedManifest:
    """Strict: unknown or missing keys, wrong types, lo > hi and overlaps raise SeedRangeError."""
    try:
        document = json.loads(text)
    except json.JSONDecodeError as err:
        raise SeedRangeError(f"seed manifest: {err}") from err
    keys = ["reserved", "test_from", "modes"]
    if isinstance(document, dict) and "test_interval" in document:
        keys.append("test_interval")
    _check_keys(document, "seed manifest", keys)
    if not _is_uint64(document["test_from"]):
        raise SeedRangeError("test_from: not a non-negative integer")
    _check_keys(document["modes"], "modes", MODES)
    test_interval = None
    if "test_interval" in document:
        (test_interval,) = _intervals([document["test_interval"]], "test_interval")
        if test_interval[0] < document["test_from"]:
            raise SeedRangeError("test_interval: starts before test_from")
    return SeedManifest(
        reserved=_intervals(document["reserved"], "reserved"),
        test_from=document["test_from"],
        modes={m: _intervals(document["modes"][m], f"modes.{m}") for m in MODES},
        test_interval=test_interval,
    )


_MANIFEST = parse_manifest(_MANIFEST_PATH.read_text(encoding="utf-8"))
RESERVED: Intervals = _MANIFEST.reserved
TEST_FROM = _MANIFEST.test_from


def check_mode_range(mode: str, first: int, count: int, manifest: SeedManifest = _MANIFEST) -> None:
    """Raise SeedRangeError unless [first, first + count - 1] lies inside one interval of
    ``mode``. Test seeds are refused whatever the intervals say, except that evaluate (without
    --plumbing, which is the plumbing mode) accepts a range inside the manifest's test interval.
    Reserved seeds are refused unless the mode is evaluate or deviations."""
    if mode not in MODES:
        raise SeedRangeError(f"unknown seed mode {mode!r}")
    if not (_is_uint64(first) and _is_uint64(count)):
        raise SeedRangeError(f"first and count must be non-negative integers: {first!r}, {count!r}")
    if count == 0:
        raise SeedRangeError("empty seed range")
    last = first + count - 1
    if last > _UINT64_MAX:
        raise SeedRangeError("seed range overflows")
    seeds = f"seeds {first}..{last}"
    if last >= manifest.test_from:
        opened = manifest.test_interval if mode == "evaluate" else None
        if opened is not None and opened[0] <= first and last <= opened[1]:
            return
        raise SeedRangeError(f"{seeds} include test seeds (>= {manifest.test_from})")
    if mode not in _RESERVED_MODES and any(
        first <= hi and lo <= last for lo, hi in manifest.reserved
    ):
        raise SeedRangeError(f"{seeds} touch a reserved block {list(manifest.reserved)}")
    allowed = manifest.modes[mode]
    if not any(lo <= first and last <= hi for lo, hi in allowed):
        raise SeedRangeError(f"{seeds} are not inside one {mode} interval {list(allowed)}")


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
    """Raise SeedRangeError unless ``seeds`` is non-empty, all integers (no bool), free of
    repeats, and every seed lies in one of the inclusive ``allowed_ranges``. Test seeds are always
    refused; reserved seeds are refused unless ``allow_reserved`` (gate use only)."""
    got = list(seeds)
    if not got:
        raise SeedRangeError("no seeds")
    for s in got:  # numpy integers are accepted
        if isinstance(s, bool) or not isinstance(s, numbers.Integral):
            raise SeedRangeError(f"seed {s!r} is not an integer")
    if len(set(got)) != len(got):
        raise SeedRangeError("repeated seeds")
    for s in got:
        if is_test(s):
            raise SeedRangeError(f"seed {s} is a test seed (>= {TEST_FROM})")
        if is_reserved(s) and not allow_reserved:
            raise SeedRangeError(f"seed {s} is in a reserved block {list(RESERVED)}")
        if not any(lo <= s <= hi for lo, hi in allowed_ranges):
            raise SeedRangeError(f"seed {s} is outside the allowed ranges {list(allowed_ranges)}")
