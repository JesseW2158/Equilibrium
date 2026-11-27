"""Tests for equilibrium_analysis.phase4a_configs (ADR-009 s2-s3, thresholds Setup)."""

from __future__ import annotations

import json
import subprocess
from pathlib import Path

import pytest

from equilibrium_analysis import phase4a_configs as pc

REPO = Path(__file__).resolve().parents[2]
F_PATH = REPO / "configs" / "phase3_f.json"
TRADER_TYPES = ["informed_trader", "informed_trader", "informed_trader", "institutional_trader"]


def widths_of(cfg: dict) -> list[int]:
    return [s["half_spread_ticks"] for s in cfg["seats"] if s["type"] == "fixed_spread_maker"]


def f_traders() -> list[dict]:
    base = json.loads(F_PATH.read_text(encoding="utf-8"))
    return [s for s in base["seats"] if s["type"] != "fixed_spread_maker"]


def test_trader_seats_identical_to_f_and_first() -> None:
    cfg = pc.field([2, 3, 5, 8])
    assert cfg["seats"][:4] == f_traders()
    assert [s["type"] for s in cfg["seats"][:4]] == TRADER_TYPES
    # byte-identical when serialised
    assert json.dumps(cfg["seats"][:4]) == json.dumps(f_traders())
    assert [s["lag_steps"] for s in cfg["seats"][:3]] == [0, 5, 20]


def test_run_market_noise_unchanged_and_f_file_not_modified() -> None:
    before = F_PATH.read_bytes()
    cfg = pc.field([1, 2])
    base = json.loads(before)
    for key in ("run", "market", "noise"):
        assert cfg[key] == base[key]
    assert list(cfg) == ["run", "market", "noise", "seats"]
    assert F_PATH.read_bytes() == before


def test_maker_widths_order_and_shape() -> None:
    cfg = pc.field([8, 1, 2, 4])
    assert widths_of(cfg) == [8, 1, 2, 4]
    makers = cfg["seats"][4:]
    assert all(s["type"] == "fixed_spread_maker" and s["quote_qty"] == 10 for s in makers)
    assert [s["type"] for s in cfg["seats"][:4]] == TRADER_TYPES
    assert list(makers[0]) == ["type", "half_spread_ticks", "quote_qty"]


def test_field_rejects_bad_widths() -> None:
    with pytest.raises(ValueError):
        pc.field([])
    with pytest.raises(ValueError):
        pc.field([0, 2])
    with pytest.raises(ValueError):
        pc.field([2.5])  # type: ignore[list-item]


def test_named_builders() -> None:
    assert widths_of(pc.T(3)) == [3, 3, 3, 3]
    assert widths_of(pc.H()) == [1, 2, 4, 8]
    assert widths_of(pc.H_rotation(1)) == [2, 4, 8, 1]
    assert widths_of(pc.H_rotation(2)) == [4, 8, 1, 2]
    assert widths_of(pc.H_rotation(3)) == [8, 1, 2, 4]
    assert widths_of(pc.H_rotation(0)) == [1, 2, 4, 8]
    assert widths_of(pc.F1()) == [2]
    assert widths_of(pc.F1_star(5)) == [5]
    assert pc.F1_star(2) == pc.F1()
    assert widths_of(pc.TC(1, 6)) == [1, 6, 6, 6]
    assert widths_of(pc.matrix_cell(4, 10)) == [4, 10, 10, 10]
    assert widths_of(pc.N1(12)) == [12]


def test_rotations_are_cyclic() -> None:
    base = widths_of(pc.H())
    for r in range(4):
        rot = widths_of(pc.H_rotation(r))
        assert rot == base[r:] + base[:r]
    with pytest.raises(ValueError):
        pc.H_rotation(4)


def differing_seats(a: dict, b: dict) -> list[int]:
    assert len(a["seats"]) == len(b["seats"])
    return [i for i, (x, y) in enumerate(zip(a["seats"], b["seats"], strict=True)) if x != y]


def test_swap_pairs_differ_in_exactly_one_seat() -> None:
    t = pc.T(4)
    tc = pc.TC(2, 4)
    assert differing_seats(t, tc) == [4]
    assert [k for k in t["seats"][4] if t["seats"][4][k] != tc["seats"][4][k]] == [
        "half_spread_ticks"
    ]
    cell, diag = pc.matrix_cell(5, 8), pc.matrix_cell(8, 8)
    assert differing_seats(cell, diag) == [4]
    assert pc.matrix_cell(8, 8) == pc.T(8)
    assert differing_seats(pc.TC(3, 4), pc.T(4)) == [4]
    assert pc.TC(4, 4) == pc.T(4)


def test_canonical_text_is_runner_format_and_roundtrips() -> None:
    base = json.loads(F_PATH.read_text(encoding="utf-8"))
    assert pc.canonical_text(base).encode() == F_PATH.read_bytes()
    cfg = pc.T(2)
    assert json.loads(pc.canonical_text(cfg)) == cfg
    assert pc.canonical_text(cfg).endswith("}\n")


def test_write_config(tmp_path: Path) -> None:
    path = pc.write_config(pc.T(2), tmp_path / "t.json")
    assert path.read_text(encoding="utf-8") == pc.canonical_text(pc.T(2))


def find_runner() -> Path | None:
    for rel in (
        "build/gcc-release/apps/runner/runner.exe",
        "build/gcc-release/apps/runner/runner",
        "build/gcc/apps/runner/runner.exe",
        "build/gcc/apps/runner/runner",
    ):
        if (REPO / rel).exists():
            return REPO / rel
    return None


def test_generated_config_validates_through_runner(tmp_path: Path) -> None:
    runner = find_runner()
    if runner is None:
        pytest.skip("no built runner under build/gcc-release or build/gcc")
    for name, cfg in (("t", pc.T(3)), ("h", pc.H()), ("f1", pc.F1())):
        path = pc.write_config(cfg, tmp_path / f"{name}.json")
        done = subprocess.run(
            [str(runner), "--config", str(path)], capture_output=True, text=True, check=False
        )
        assert done.returncode == 0, done.stderr
        # the runner prints the canonical form of the resolved config
        assert json.loads(done.stdout) == cfg


def test_gate_config_files_names_and_contents() -> None:
    files = pc.gate_configs(16)
    expected = {
        "T": [16] * 4,
        "H": [1, 2, 4, 8],
        "H-r1": [2, 4, 8, 1],
        "H-r2": [4, 8, 1, 2],
        "H-r3": [8, 1, 2, 4],
        "F1": [2],
        "F1_star": [16],
    }
    for w in (1, 2, 3, 4, 5, 6, 8, 10, 12, 20):
        expected[f"TC_{w}"] = [w, 16, 16, 16]
    assert {k: widths_of(v) for k, v in files.items()} == expected
    for cfg in files.values():
        assert [s["type"] for s in cfg["seats"][:4]] == TRADER_TYPES


def test_write_gate_configs_cli(tmp_path: Path) -> None:
    out = tmp_path / "gate"
    assert pc.main(["--w-star", "16", "--out", str(out)]) == 0
    names = sorted(p.name for p in out.iterdir())
    assert names == sorted(f"{k}.json" for k in pc.gate_configs(16))
    for k, cfg in pc.gate_configs(16).items():
        assert (out / f"{k}.json").read_bytes() == pc.canonical_text(cfg).encode("utf-8")


def test_tc_widths_are_the_grid_minus_w_star() -> None:
    from equilibrium_analysis import phase4a_tune as pt

    for w_star in (4, 16, 20):
        got = sorted(k for k in pc.gate_configs(w_star) if k.startswith("TC_"))
        assert got == sorted(f"TC_{w}" for w in pt.GRID if w != w_star)
