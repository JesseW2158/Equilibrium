"""Phase 4c population config generator (ADR-011 s4; ADR-009 s3 seat order).

FF, the fixed field, is ``configs/phase4b/D.json`` (read, never modified) with one change: one
competitive dealer at seat 4 among three fixed-spread makers. N4, N2 and N1 keep D's run, market and
noise blocks and its trader seats, first and unchanged, then N copies of FF's dealer seat and no
fixed-spread maker. The change is the dealer's sigma half-life, 1e6 steps instead of 100, in all
four populations: a short memory feeds on the dealer's own quotes (ADR-011 s1). The learning seats
of a population are its competitive-dealer seats.
"""

from __future__ import annotations

import argparse
import copy
import sys
from collections.abc import Sequence
from pathlib import Path

from equilibrium_analysis import phase4a_configs as pc
from equilibrium_analysis import phase4b_configs as bc

D_PATH = bc.CONFIG_DIR / "phase4b" / "D.json"
SIGMA_HALF_LIFE_STEPS = 1e6
LEARNER_COUNTS = {"N4": 4, "N2": 2, "N1": 1}

Config = pc.Config


def fixed_field() -> Config:
    """FF: D with 4c's sigma half-life."""
    cfg = pc.load_base(D_PATH)
    [dealer] = [s for s in cfg["seats"] if s["type"] == bc.DEALER_TYPE]
    dealer["sigma_half_life_steps"] = SIGMA_HALF_LIFE_STEPS
    return cfg


def all_learners(n: int) -> Config:
    """D's trader seats, then ``n`` copies of FF's dealer seat."""
    cfg = fixed_field()
    traders = [s for s in cfg["seats"] if s["type"] not in (bc.DEALER_TYPE, pc.MAKER_TYPE)]
    [dealer] = [s for s in cfg["seats"] if s["type"] == bc.DEALER_TYPE]
    cfg["seats"] = [*traders, *(copy.deepcopy(dealer) for _ in range(n))]
    return cfg


def configs() -> dict[str, Config]:
    """The four committed configs by file stem."""
    return {"FF": fixed_field(), **{name: all_learners(n) for name, n in LEARNER_COUNTS.items()}}


def learning_seats(cfg: Config) -> list[int]:
    """Indices into ``cfg["seats"]`` of the learning (competitive-dealer) seats."""
    return [i for i, s in enumerate(cfg["seats"]) if s["type"] == bc.DEALER_TYPE]


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="phase4c_configs", description=__doc__)
    parser.add_argument("--out", default=str(bc.CONFIG_DIR / "phase4c"))
    args = parser.parse_args(argv)
    for name, cfg in configs().items():
        pc.write_config(cfg, Path(args.out) / f"{name}.json")
    return 0


if __name__ == "__main__":
    sys.exit(main())
