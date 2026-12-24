"""Phase 4c population config generator (ADR-011 s4; ADR-009 s3 seat order).

FF, the fixed field, is ``configs/phase4b/D.json`` (read, never modified) with one change: one
competitive dealer at seat 4 among three fixed-spread makers. N4, N2 and N1 keep D's run, market and
noise blocks and its trader seats, first and unchanged, then N copies of FF's dealer seat and no
fixed-spread maker. The change is the dealer's sigma half-life, 1e6 steps instead of 100, in all
four populations: a short memory feeds on the dealer's own quotes (ADR-011 s1). The learning seats
of a population are its competitive-dealer seats.

ADR-012's light ("selective") regime (``--regime light``) is 4c's FF and N4 with the light market's
trader seats, FF's fixed makers at the light w* and the light dealer parameters of step 2, plus the
two inputs of step 3's distinctness run: the light analogue of 4c's B10 and dealer file.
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
SELECTIVE_W_STAR = 20  # ADR-012 step 1
SELECTIVE_FOCAL = 19  # ADR-012 step 1c
SELECTIVE_PARAMS = {  # ADR-012 step 2 (.10x/sanity/phase-6-light-tuning.md, "Step 2 result")
    "beta_ticks": 5.924345703373227,
    "sigma_prior_ticks": 3.6483129345941356,
    "a_prior_ticks": 4.105729472731587,
    "gamma": 0.007513042302188813,
}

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


def selective_configs() -> dict[str, Config]:
    """4c's FF and N4 in the light regime, by file stem without ``selective_``."""
    light = pc.regime_base("light")["seats"]
    traders = [s for s in light if s["type"] != pc.MAKER_TYPE]
    out = {name: configs()[name] for name in ("FF", "N4")}
    for cfg in out.values():
        cfg["seats"][: len(traders)] = copy.deepcopy(traders)
        for seat in cfg["seats"][len(traders) :]:
            if seat["type"] == bc.DEALER_TYPE:
                seat.update(SELECTIVE_PARAMS)
            else:
                seat["half_spread_ticks"] = SELECTIVE_W_STAR
    return out


def selective_shadow_base() -> Config:
    """Step 3's base config: the light B10, the focal best response against three at w*."""
    return bc.light_arm(SELECTIVE_W_STAR, SELECTIVE_FOCAL)


def selective_dealer_params() -> dict[str, float]:
    """Step 3's dealer file: the light parameters at the 4c half-life."""
    params = bc.params_template(SELECTIVE_PARAMS)
    params["sigma_half_life_steps"] = SIGMA_HALF_LIFE_STEPS
    return params


def learning_seats(cfg: Config) -> list[int]:
    """Indices into ``cfg["seats"]`` of the learning (competitive-dealer) seats."""
    return [i for i, s in enumerate(cfg["seats"]) if s["type"] == bc.DEALER_TYPE]


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="phase4c_configs", description=__doc__)
    parser.add_argument("--regime", choices=list(pc.REGIME_BASES), default="heavy")
    parser.add_argument("--out", help="default: configs/phase4c; light: configs/phase6")
    args = parser.parse_args(argv)
    if args.regime == "light":
        files = {f"selective_{name}": cfg for name, cfg in selective_configs().items()}
        files["selective_shadow_base"] = selective_shadow_base()
        files["selective_dealer_params"] = selective_dealer_params()
        default = bc.CONFIG_DIR / "phase6"
    else:
        files, default = configs(), bc.CONFIG_DIR / "phase4c"
    for name, cfg in files.items():
        pc.write_config(cfg, Path(args.out or default) / f"{name}.json")
    return 0


if __name__ == "__main__":
    sys.exit(main())
