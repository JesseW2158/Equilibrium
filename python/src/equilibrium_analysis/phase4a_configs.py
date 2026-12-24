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

import argparse
import copy
import json
import sys
from collections.abc import Sequence
from pathlib import Path
from typing import Any

MAKER_TYPE = "fixed_spread_maker"
QUOTE_QTY = 10
H_WIDTHS = (1, 2, 4, 8)
F1_WIDTH = 2
BASE_CONFIG = Path(__file__).resolve().parents[3] / "configs" / "phase3_f.json"
# ADR-012's two regimes. Heavy is population F; the light one's traders are light_L5.json's.
REGIME_BASES = {
    "heavy": BASE_CONFIG,
    "light": BASE_CONFIG.parent / "phase6" / "light_L5.json",
}

Config = dict[str, Any]


def load_base(path: str | Path | None = None) -> Config:
    """Read population F (a fresh copy each call; the file is never written)."""
    text = Path(path if path is not None else BASE_CONFIG).read_text(encoding="utf-8")
    return json.loads(text)


def regime_base(regime: str) -> Config:
    """The regime's base config, for ``field``'s ``base``."""
    if regime not in REGIME_BASES:
        raise ValueError(f"unknown regime {regime!r}; expected one of {sorted(REGIME_BASES)}")
    return load_base(REGIME_BASES[regime])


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


def matrix_cell(w_dev: int, w: int, *, base: Config | None = None) -> Config:
    """Deviation matrix cell (w', w): first maker seat at w', the other three at w."""
    return field([w_dev, w, w, w], base=base)


def N1(w: int, *, base: Config | None = None) -> Config:
    """N = 1 profile: one maker at w."""
    return field([w], base=base)


def canonical_text(cfg: Config) -> str:
    return json.dumps(cfg, indent=2) + "\n"


def write_config(cfg: Config, path: str | Path) -> Path:
    """Write ``cfg`` in canonical form (UTF-8, LF) and return the path."""
    out = Path(path)
    out.parent.mkdir(parents=True, exist_ok=True)
    with out.open("w", encoding="utf-8", newline="\n") as handle:
        handle.write(canonical_text(cfg))
    return out


def gate_configs(w_star: int) -> dict[str, Config]:
    """The committed gate configs by file stem: T, H, H-r1..H-r3, F1, F1_star (F1* in the
    manifest; no ``*`` in a file name) and TC_<w'> for every tuning-grid width other than
    ``w_star``."""
    from equilibrium_analysis import phase4a_tune as pt  # late: phase4a_tune imports this module

    out: dict[str, Config] = {"T": T(w_star), "H": H()}
    out.update({f"H-r{r}": H_rotation(r) for r in (1, 2, 3)})
    out["F1"] = F1()
    out["F1_star"] = F1_star(w_star)
    out.update({f"TC_{w}": TC(w, w_star) for w in pt.GRID if w != w_star})
    return out


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="phase4a_configs", description="Write the gate configs.")
    parser.add_argument("--w-star", type=int, required=True)
    parser.add_argument("--out", required=True, help="directory (e.g. configs/phase4a)")
    args = parser.parse_args(argv)
    for stem, cfg in gate_configs(args.w_star).items():
        write_config(cfg, Path(args.out) / f"{stem}.json")
    return 0


if __name__ == "__main__":
    sys.exit(main())
