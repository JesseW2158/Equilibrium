"""Tests for equilibrium_analysis.phase4b_configs (ADR-010 s5)."""

from __future__ import annotations

import hashlib
import json
import subprocess
from pathlib import Path

import pytest

from equilibrium_analysis import phase4b_configs as bc

REPO = Path(__file__).resolve().parents[2]
TC10 = REPO / "configs" / "phase4a" / "TC_10.json"
TC12 = REPO / "configs" / "phase4a" / "TC_12.json"
RUNNER = REPO / "build" / "gcc" / "apps" / "runner" / "runner.exe"
PARAMS = {"beta_ticks": 0.37, "gamma": 0.0125, "sigma_prior_ticks": 1.9, "a_prior_ticks": 0.21}


def sha(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()


def informed(cfg: dict) -> list[tuple[int, dict]]:
    return [(i, s) for i, s in enumerate(cfg["seats"]) if s["type"] == "informed_trader"]


def test_b10_is_tc10_byte_for_byte_and_hash_equal() -> None:
    text = bc.canonical_text(bc.b10())
    assert text == TC10.read_text(encoding="utf-8")
    assert sha(text) == sha(TC10.read_text(encoding="utf-8"))


def test_b12_is_tc12() -> None:
    assert bc.canonical_text(bc.b12()) == TC12.read_text(encoding="utf-8")


def test_b10_off_only_changes_informed_thresholds() -> None:
    base, off = bc.b10(), bc.b10_off()
    assert len(base["seats"]) == len(off["seats"])
    for i, (a, b) in enumerate(zip(base["seats"], off["seats"], strict=True)):
        if a["type"] == "informed_trader":
            assert b["entry_threshold_ticks"] == 10000
            assert b["exit_threshold_ticks"] == 0
            rest_a = {k: v for k, v in a.items() if "threshold" not in k}
            rest_b = {k: v for k, v in b.items() if "threshold" not in k}
            assert rest_a == rest_b, i
        else:
            assert a == b
    assert [i for i, _ in informed(base)] == [i for i, _ in informed(off)]
    assert len(informed(off)) == 3
    assert base["run"] == off["run"] and base["market"] == off["market"]


def test_focal_index_is_the_b10_focal_maker() -> None:
    assert bc.focal_index(bc.b10()) == 4
    assert bc.b10()["seats"][4]["half_spread_ticks"] == 10


def test_dealer_configs() -> None:
    d, d0, doff = bc.d(PARAMS), bc.d0(PARAMS), bc.d_off(PARAMS)
    for cfg, s in ((d, 1.0), (d0, 0.0), (doff, 1.0)):
        seat = cfg["seats"][4]
        assert seat["type"] == "competitive_dealer"
        assert seat["placement"] == "join"
        assert seat["skew_multiplier"] == s
        assert seat["floor_multiplier"] == 1.0
        for k, v in PARAMS.items():
            assert seat[k] == v
        assert seat["quote_qty"] == 10
        assert [x["type"] for x in cfg["seats"]].count("competitive_dealer") == 1
    # other seats are exactly B10's (D, D0) or B10-off's (D-off)
    for cfg, ref in ((d, bc.b10()), (d0, bc.b10()), (doff, bc.b10_off())):
        for i, seat in enumerate(cfg["seats"]):
            if i != 4:
                assert seat == ref["seats"][i]
        assert cfg["run"] == ref["run"]


def test_dealer_params_validated() -> None:
    for bad in (
        {**PARAMS, "sigma_prior_ticks": 0.0},
        {**PARAMS, "gamma": -1.0},
        {**PARAMS, "gamma": float("nan")},
        {**PARAMS, "beta_ticks": 1e5},
        {k: v for k, v in PARAMS.items() if k != "gamma"},
        {**PARAMS, "extra": 1},
    ):
        with pytest.raises(bc.ParamsError):
            bc.d(bad)


def test_main_without_params_writes_three(tmp_path: Path) -> None:
    assert bc.main(["--out", str(tmp_path)]) == 0
    assert sorted(p.name for p in tmp_path.iterdir()) == ["B10-off.json", "B10.json", "B12.json"]
    assert (tmp_path / "B10.json").read_bytes() == TC10.read_bytes()


def test_main_with_params_writes_all_and_template(tmp_path: Path) -> None:
    params = tmp_path / "params.json"
    params.write_text(json.dumps(PARAMS), encoding="utf-8")
    out = tmp_path / "out"
    assert bc.main(["--out", str(out), "--params", str(params)]) == 0
    assert sorted(p.name for p in out.iterdir()) == [
        "B10-off.json",
        "B10.json",
        "B12.json",
        "D-off.json",
        "D.json",
        "D0.json",
        "dealer_params_template.json",
    ]
    tpl = json.loads((out / "dealer_params_template.json").read_text(encoding="utf-8"))
    for k, v in PARAMS.items():
        assert tpl[k] == v
    d = json.loads((out / "D.json").read_text(encoding="utf-8"))
    assert bc.canonical_text(d) == (out / "D.json").read_text(encoding="utf-8")


def test_main_refuses_bad_params_file(tmp_path: Path) -> None:
    params = tmp_path / "p.json"
    params.write_text(json.dumps({"gamma": 1}), encoding="utf-8")
    assert bc.main(["--out", str(tmp_path / "o"), "--params", str(params)]) == 2


def test_generation_leaves_committed_configs_alone(tmp_path: Path) -> None:
    before = TC10.read_bytes()
    bc.main(["--out", str(tmp_path)])
    assert TC10.read_bytes() == before


@pytest.mark.skipif(not RUNNER.exists(), reason="runner not built")
def test_runner_validates_every_config(tmp_path: Path) -> None:
    params = tmp_path / "params.json"
    params.write_text(json.dumps(PARAMS), encoding="utf-8")
    out = tmp_path / "o"
    assert bc.main(["--out", str(out), "--params", str(params)]) == 0
    for name in ("B10", "B12", "B10-off", "D", "D0", "D-off"):
        path = out / f"{name}.json"
        done = subprocess.run(
            [str(RUNNER), "--config", str(path)], capture_output=True, text=True, check=False
        )
        assert done.returncode == 0, (name, done.stderr)
        assert done.stdout.replace("\r\n", "\n") == path.read_text(encoding="utf-8"), name
