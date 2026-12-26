"""Tests for equilibrium_analysis.phase4c_configs (ADR-011 s4; ADR-009 s3 seat order)."""

from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

from equilibrium_analysis import phase4a_configs as pc
from equilibrium_analysis import phase4b_configs as bc
from equilibrium_analysis import phase4c_configs as cc

REPO = Path(__file__).resolve().parents[2]
D_PATH = REPO / "configs" / "phase4b" / "D.json"
COMMITTED = REPO / "configs" / "phase4c"
RUNNER = REPO / "build" / "gcc" / "apps" / "runner" / "runner.exe"
NAMES = ("FF", "N4", "N2", "N1")
TRADERS = ["informed_trader"] * 3 + ["institutional_trader"]


def d_config() -> dict:
    return pc.load_base(D_PATH)


def test_the_four_populations() -> None:
    assert tuple(cc.configs()) == NAMES


def d_dealer_4c() -> dict:
    """D's dealer seat with the one value 4c changes (ADR-011 s1)."""
    dealer = d_config()["seats"][4]
    assert dealer["sigma_half_life_steps"] == 100
    return {**dealer, "sigma_half_life_steps": 1e6}


def test_ff_is_d_except_the_sigma_half_life() -> None:
    ff, d = cc.configs()["FF"], d_config()
    assert ff["seats"][4] == d_dealer_4c()
    d["seats"][4] = d_dealer_4c()
    assert ff == d
    assert [s["type"] for s in ff["seats"]] == [
        *TRADERS,
        "competitive_dealer",
        *["fixed_spread_maker"] * 3,
    ]
    assert [s["half_spread_ticks"] for s in ff["seats"][5:]] == [16, 16, 16]


@pytest.mark.parametrize(("name", "n"), [("N4", 4), ("N2", 2), ("N1", 1)])
def test_all_learner_populations(name: str, n: int) -> None:
    cfg, d, f = cc.configs()[name], d_config(), pc.load_base()
    assert [s["type"] for s in cfg["seats"]] == [*TRADERS, *["competitive_dealer"] * n]
    assert cfg["seats"][:4] == d["seats"][:4]
    assert cfg["seats"][:4] == [s for s in f["seats"] if s["type"] != "fixed_spread_maker"]
    for seat in cfg["seats"][4:]:
        assert seat == d_dealer_4c()
    assert set(cfg) == set(d)
    for key in ("run", "market", "noise"):
        assert cfg[key] == d[key] == f[key]


def test_dealer_seats_are_independent_objects() -> None:
    cfg = cc.configs()["N4"]
    cfg["seats"][4]["placement"] = "behind"
    assert cfg["seats"][5]["placement"] == "join"


@pytest.mark.parametrize(
    ("name", "seats"), [("FF", [4]), ("N4", [4, 5, 6, 7]), ("N2", [4, 5]), ("N1", [4])]
)
def test_learning_seats(name: str, seats: list[int]) -> None:
    assert cc.learning_seats(cc.configs()[name]) == seats


def test_main_writes_the_four_canonical_files(tmp_path: Path) -> None:
    assert cc.main(["--out", str(tmp_path)]) == 0
    assert sorted(p.name for p in tmp_path.iterdir()) == sorted(f"{n}.json" for n in NAMES)
    for name, cfg in cc.configs().items():
        assert (tmp_path / f"{name}.json").read_bytes() == pc.canonical_text(cfg).encode()


def test_committed_files_equal_the_generator_output() -> None:
    # plumbing/ holds the synthetic runner inputs, checked by the C++ tests.
    files = sorted(p.name for p in COMMITTED.iterdir() if p.is_file())
    assert files == sorted(f"{n}.json" for n in NAMES)
    for name, cfg in cc.configs().items():
        path = COMMITTED / f"{name}.json"
        assert path.read_text(encoding="utf-8") == pc.canonical_text(cfg), name


@pytest.mark.skipif(not RUNNER.exists(), reason="runner not built")
def test_runner_validates_every_config() -> None:
    for name in NAMES:
        path = COMMITTED / f"{name}.json"
        done = subprocess.run(
            [str(RUNNER), "--config", str(path)], capture_output=True, text=True, check=False
        )
        assert done.returncode == 0, (name, done.stderr)
        assert done.stdout.replace("\r\n", "\n") == path.read_text(encoding="utf-8"), name


# The light regime (ADR-012 Decision 2): 4c's FF and N4 with the light market's trader seats, FF's
# fixed makers at w* = 20 and the light dealer parameters.

SELECTIVE = {
    "beta_ticks": 5.924345703373227,
    "sigma_prior_ticks": 3.6483129345941356,
    "a_prior_ticks": 4.105729472731587,
    "gamma": 0.007513042302188813,
}
DEALER_DIFFS = set(SELECTIVE)


def differences(a: dict, b: dict) -> dict[str, tuple]:
    """Every leaf that differs, by path; both sides must have the same keys."""
    out: dict[str, tuple] = {}

    def walk(x, y, path: str) -> None:
        if isinstance(x, dict):
            assert list(x) == list(y), path
            for key in x:
                walk(x[key], y[key], f"{path}.{key}" if path else key)
        elif isinstance(x, list):
            assert len(x) == len(y), path
            for i, (v, w) in enumerate(zip(x, y, strict=True)):
                walk(v, w, f"{path}[{i}]")
        elif x != y:
            out[path] = (x, y)

    walk(a, b, "")
    return out


def test_the_selective_parameters_are_the_step_2_results() -> None:
    assert cc.SELECTIVE_PARAMS == SELECTIVE
    assert (cc.SELECTIVE_W_STAR, cc.SELECTIVE_FOCAL) == (20, 19)


@pytest.mark.parametrize(("name", "dealers"), [("FF", [4]), ("N4", [4, 5, 6, 7])])
def test_the_exact_differences_from_the_4c_configs(name: str, dealers: list[int]) -> None:
    heavy, light = cc.configs()[name], cc.selective_configs()[name]
    expected = {f"seats[{i}].entry_threshold_ticks": (3.0, 12.0) for i in range(3)}
    for i in dealers:
        for key, value in SELECTIVE.items():
            expected[f"seats[{i}].{key}"] = (heavy["seats"][i][key], value)
    if name == "FF":
        for i in (5, 6, 7):
            expected[f"seats[{i}].half_spread_ticks"] = (16, 20)
    assert differences(heavy, light) == expected
    assert cc.learning_seats(light) == dealers
    for i in dealers:
        assert light["seats"][i]["sigma_half_life_steps"] == 1e6


def test_only_ff_and_n4_are_selective() -> None:
    assert list(cc.selective_configs()) == ["FF", "N4"]


def test_the_selective_traders_and_makers_are_the_refitted_light_fields() -> None:
    refit = pc.load_base(REPO / "configs" / "phase6" / "light_refit.json")
    ff = cc.selective_configs()["FF"]
    assert [s for i, s in enumerate(ff["seats"]) if i != 4] == [
        s for i, s in enumerate(refit["seats"]) if i != 4
    ]


def test_the_shadow_inputs_are_the_light_analogue_of_4cs() -> None:
    # 4c's distinctness ran B10 (the focal best response against three makers at w*) with D's
    # dealer parameters at the 4c half-life.
    base = cc.selective_shadow_base()
    assert base == bc.light_arm(20, 19)
    assert differences(bc.b10(), base) == {
        **{f"seats[{i}].entry_threshold_ticks": (3.0, 12.0) for i in range(3)},
        "seats[4].half_spread_ticks": (10, 19),
        **{f"seats[{i}].half_spread_ticks": (16, 20) for i in (5, 6, 7)},
    }
    dealer = cc.selective_dealer_params()
    seat = cc.selective_configs()["FF"]["seats"][4]
    skipped = ("type", "placement", "skew_multiplier", "floor_multiplier")
    assert dealer == {k: v for k, v in seat.items() if k not in skipped}
    template = pc.load_base(bc.CONFIG_DIR / "phase4b" / "dealer_params_template.json")
    assert list(dealer) == list(template)


SELECTIVE_FILES = (
    "selective_FF",
    "selective_N4",
    "selective_dealer_params",
    "selective_shadow_base",
)


def test_main_writes_and_the_repo_holds_the_selective_files(tmp_path: Path) -> None:
    assert cc.main(["--regime", "light", "--out", str(tmp_path)]) == 0
    assert sorted(p.name for p in tmp_path.iterdir()) == [f"{n}.json" for n in SELECTIVE_FILES]
    want = {
        "selective_FF": cc.selective_configs()["FF"],
        "selective_N4": cc.selective_configs()["N4"],
        "selective_dealer_params": cc.selective_dealer_params(),
        "selective_shadow_base": cc.selective_shadow_base(),
    }
    for name, value in want.items():
        text = pc.canonical_text(value).encode()
        assert (tmp_path / f"{name}.json").read_bytes() == text, name
        committed = REPO / "configs" / "phase6" / f"{name}.json"
        assert committed.read_text(encoding="utf-8") == pc.canonical_text(value), name
