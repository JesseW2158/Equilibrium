"""Phase 4b config generator (ADR-010 s5).

B10 is ``configs/phase4a/TC_10.json`` (read, never modified) and B12 is ``TC_12.json``. B10-off
is B10 with every informed seat inert (entry threshold 10,000 and exit threshold 0, at the same
seat indices). D, D0 and D-off replace B10's focal maker seat (the first fixed-spread maker) by a
competitive dealer at placement join and floor multiplier 1, with skew 1 (D, D-off) or 0 (D0);
the measured parameters come from a ``--params`` JSON. Without ``--params`` only B10, B12 and
B10-off are written: dealer configs cannot exist before the measurement.
"""

from __future__ import annotations

import argparse
import copy
import json
import math
import sys
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from equilibrium_analysis import phase4a_configs as pc

CONFIG_DIR = Path(__file__).resolve().parents[3] / "configs"
TC10_PATH = CONFIG_DIR / "phase4a" / "TC_10.json"
TC12_PATH = CONFIG_DIR / "phase4a" / "TC_12.json"
DEALER_TYPE = "competitive_dealer"
INERT_ENTRY = 10_000.0
INERT_EXIT = 0.0
# The measured parameters and their ranges (config.hpp validate; ADR-010 s7).
# name: (lo, hi, lo_open)
PARAM_RANGES: dict[str, tuple[float, float, bool]] = {
    "beta_ticks": (-1e4, 1e4, False),
    "gamma": (0.0, 1e6, False),
    "sigma_prior_ticks": (0.0, 1e4, True),
    "a_prior_ticks": (-1e4, 1e4, False),
}

Config = dict[str, Any]
canonical_text = pc.canonical_text


class ParamsError(ValueError):
    """The measured-parameter object is not usable."""


def _load(path: Path) -> Config:
    return json.loads(path.read_text(encoding="utf-8"))


def b10() -> Config:
    return _load(TC10_PATH)


def b12() -> Config:
    return _load(TC12_PATH)


def b10_off() -> Config:
    cfg = b10()
    n = 0
    for seat in cfg["seats"]:
        if seat["type"] == "informed_trader":
            seat["entry_threshold_ticks"] = INERT_ENTRY
            seat["exit_threshold_ticks"] = INERT_EXIT
            n += 1
    if n == 0:
        raise ValueError("B10 has no informed seat")
    return cfg


def light_arm(w_star: int, focal: int) -> Config:
    """ADR-012 step 2's measurement arm: the light market with three makers at the light w* and
    the focal seat (seat 4, the first maker) at the light focal best response."""
    return pc.matrix_cell(focal, w_star, base=pc.regime_base("light"))


def focal_index(cfg: Config) -> int:
    for i, seat in enumerate(cfg["seats"]):
        if seat["type"] == pc.MAKER_TYPE:
            return i
    raise ValueError("no fixed-spread maker seat")


def check_params(params: dict[str, Any]) -> dict[str, float]:
    if set(params) != set(PARAM_RANGES):
        raise ParamsError(f"params must have exactly the keys {sorted(PARAM_RANGES)}")
    out: dict[str, float] = {}
    for key, (lo, hi, lo_open) in PARAM_RANGES.items():
        v = params[key]
        if isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v):
            raise ParamsError(f"{key} must be a finite number, got {v!r}")
        if v > hi or v < lo or (lo_open and v <= lo):
            raise ParamsError(f"{key}={v} is outside its range")
        out[key] = float(v)
    return out


def dealer_seat(params: dict[str, Any], skew: float) -> dict[str, Any]:
    """A competitive_dealer seat at ADR-010 s4's conventions (placement join, f = 1)."""
    p = check_params(params)
    return {
        "type": DEALER_TYPE,
        "quote_qty": 10,
        "placement": "join",
        "skew_multiplier": float(skew),
        "floor_multiplier": 1.0,
        "gamma": p["gamma"],
        "beta_ticks": p["beta_ticks"],
        "horizon_steps": 10,
        "ofi_window_steps": 10,
        "sigma_prior_ticks": p["sigma_prior_ticks"],
        "sigma_half_life_steps": 100.0,
        "a_prior_ticks": p["a_prior_ticks"],
        "a_volume_memory_shares": 1000.0,
        "default_markup_ticks": 1.0,
        "inventory_limit_shares": 1000,
    }


def _with_dealer(base: Config, params: dict[str, Any], skew: float) -> Config:
    cfg = copy.deepcopy(base)
    cfg["seats"][focal_index(base)] = dealer_seat(params, skew)
    return cfg


def d(params: dict[str, Any]) -> Config:
    return _with_dealer(b10(), params, 1.0)


def d0(params: dict[str, Any]) -> Config:
    return _with_dealer(b10(), params, 0.0)


def d_off(params: dict[str, Any]) -> Config:
    return _with_dealer(b10_off(), params, 1.0)


def params_template(params: dict[str, Any]) -> dict[str, Any]:
    """The dealer's parameter object for the shadow tool: the measured values and the fixed
    conventions, without the strategy (placement, s, f)."""
    seat = dealer_seat(params, 1.0)
    for key in ("type", "placement", "skew_multiplier", "floor_multiplier"):
        del seat[key]
    return seat


def write_text(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="\n") as handle:
        handle.write(text)


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="phase4b_configs", description=__doc__)
    parser.add_argument("--out", default=str(CONFIG_DIR / "phase4b"))
    parser.add_argument(
        "--params", help="JSON: beta_ticks, gamma, sigma_prior_ticks, a_prior_ticks"
    )
    args = parser.parse_args(argv)
    out = Path(args.out)
    params: dict[str, Any] | None = None
    if args.params:
        try:
            params = json.loads(Path(args.params).read_text(encoding="utf-8"))
            if not isinstance(params, dict):
                raise ParamsError("params must be a JSON object")
            check_params(params)
        except (OSError, ValueError) as err:  # ParamsError and JSON errors are ValueErrors
            print(f"phase4b_configs: {err}", file=sys.stderr)
            return 2
    configs: dict[str, Config] = {"B10": b10(), "B12": b12(), "B10-off": b10_off()}
    if params is not None:
        configs.update({"D": d(params), "D0": d0(params), "D-off": d_off(params)})
    for name, cfg in configs.items():
        write_text(out / f"{name}.json", canonical_text(cfg))
    if params is not None:
        write_text(
            out / "dealer_params_template.json",
            json.dumps(params_template(params), indent=2) + "\n",
        )
    return 0


if __name__ == "__main__":
    sys.exit(main())
