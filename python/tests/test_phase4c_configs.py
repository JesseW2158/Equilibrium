"""Tests for equilibrium_analysis.phase4c_configs (ADR-011 s4; ADR-009 s3 seat order)."""

from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

from equilibrium_analysis import phase4a_configs as pc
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
