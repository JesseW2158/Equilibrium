"""Phase 4a config generator (ADR-009 s2-s3, ``.10x/sanity/phase-4a-thresholds.md`` Setup).

Every Phase 4a config is population F (``configs/phase3_f.json``, read and never modified) with
its maker dropped, F's four trader seats kept unchanged and first (informed lag 0, 5, 20, then
the institutional seat), and then the maker seats appended in the requested order. The run,
market and noise blocks are copied unchanged.

Canonical form is the runner's: ``json.dumps(indent=2)`` followed by one newline, the same as
``runner --config`` prints (``toJson`` is ``dump(2)``; ``apps/runner/main.cpp`` adds the newline)
and the same bytes as the committed ``configs/phase3_f.json``. A test checks that.
"""

from __future__ import annotations

import copy
import json
from collections.abc import Sequence
from pathlib import Path
from typing import Any

MAKER_TYPE = "fixed_spread_maker"
QUOTE_QTY = 10
H_WIDTHS = (1, 2, 4, 8)
F1_WIDTH = 2
BASE_CONFIG = Path(__file__).resolve().parents[3] / "configs" / "phase3_f.json"

Config = dict[str, Any]


def load_base(path: str | Path | None = None) -> Config:
    """Read population F (a fresh copy each call; the file is never written)."""
    text = Path(path if path is not None else BASE_CONFIG).read_text(encoding="utf-8")
    return json.loads(text)


def _check_widths(widths: Sequence[int]) -> list[int]:
    out = list(widths)
    if not out:
        raise ValueError("at least one maker width is required")
    for w in out:
        if isinstance(w, bool) or not isinstance(w, int) or w < 1:
            raise ValueError(f"half_spread_ticks must be an integer >= 1, got {w!r}")
    return out


def maker_seat(width: int) -> dict[str, Any]:
    return {"type": MAKER_TYPE, "half_spread_ticks": width, "quote_qty": QUOTE_QTY}


def field(widths: Sequence[int], *, base: Config | None = None) -> Config:
    """F's run, market and noise blocks, F's trader seats first and unchanged, then one maker
    seat per width, in the given order."""
    ws = _check_widths(widths)
    source = copy.deepcopy(base if base is not None else load_base())
    traders = [s for s in source["seats"] if s.get("type") != MAKER_TYPE]
    cfg: Config = {key: source[key] for key in ("run", "market", "noise")}
    cfg["seats"] = [*traders, *(maker_seat(w) for w in ws)]
    return cfg


def T(w: int) -> Config:
    """T: four makers at w."""
    return field([w] * 4)


def H() -> Config:
    """H: makers at 1, 2, 4, 8."""
    return field(H_WIDTHS)


def H_rotation(r: int) -> Config:
    """H-r<r>: the maker widths of H rotated left by r (r = 0 is H)."""
    if r not in (0, 1, 2, 3):
        raise ValueError(f"rotation must be 0..3, got {r!r}")
    return field(H_WIDTHS[r:] + H_WIDTHS[:r])


def F1() -> Config:
    """F1: one maker at half-spread 2."""
    return field([F1_WIDTH])


def F1_star(w: int) -> Config:
    """F1*: one maker at w* (equal to F1 when w* = 2)."""
    return field([w])


def TC(w_dev: int, w_star: int) -> Config:
    """TC(w'): the first maker seat at w', the other three at w*."""
    return field([w_dev, w_star, w_star, w_star])


def matrix_cell(w_dev: int, w: int) -> Config:
    """Deviation matrix cell (w', w): first maker seat at w', the other three at w."""
    return field([w_dev, w, w, w])


def N1(w: int) -> Config:
    """N = 1 profile: one maker at w."""
    return field([w])


def canonical_text(cfg: Config) -> str:
    return json.dumps(cfg, indent=2) + "\n"


def write_config(cfg: Config, path: str | Path) -> Path:
    """Write ``cfg`` in canonical form (UTF-8, LF) and return the path."""
    out = Path(path)
    out.parent.mkdir(parents=True, exist_ok=True)
    with out.open("w", encoding="utf-8", newline="\n") as handle:
        handle.write(canonical_text(cfg))
    return out
